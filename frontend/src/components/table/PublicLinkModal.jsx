// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/PublicLinkModal.jsx — T831/T832 mint + manage public form links.
// Opened from the row context menu ("Public link…"). Two tabs on one mechanism:
//   "Update this row"  (T831) — link pinned to THIS record, client edits a whitelist.
//   "Collect new rows" (T832) — table-wide link, every submit creates a row;
//                               server-side prefill + optional max-uses cap.
// The row is only the ENTRY POINT for the create tab — those links belong to the
// table. Revoke here is the kill switch for a leaked URL in both modes.

import { useState, useEffect, useMemo } from 'react';
import { X, Link2, Copy, Check, Ban, Plus, Trash2 } from 'lucide-react';
import useEscapeKey from '../../hooks/useEscapeKey';
import { createPublicLink, listPublicLinks, listPublicLinkFields, revokePublicLink } from '../../api/publicLinks';
import { getRecordForms, getPublishedRecordForms } from '../../api/builder';
import { DENSITY } from '../fieldDensity';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN

// Which fields can be editable / context / prefill comes from the SERVER
// (/api/public-links/fields) -- the same rules the mint endpoint enforces.
// No client-side type mirror: the launch bug was such a mirror reading the
// /api/baserow fields shape ({fields:[{model,...}]}) with REST vocabulary.
const TTL_PRESETS = [
  { h: 24,  label: '1 day' },
  { h: 72,  label: '3 days' },
  { h: 168, label: '7 days' },
  { h: 720, label: '30 days' },
];

const _d = DENSITY.form;
const box = `${_d.box} ${_d.text} ${_d.px} border border-line bg-surface text-fg rounded-lg focus:outline-none focus:border-edablo`;

// Flatten a grid-shaped cell into display text (mirror of the backend's
// _display_value: select objects -> value, lists joined, bool -> Yes/No).
function flatCell(v) {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(flatCell).filter(Boolean).join(', ');
  if (typeof v === 'object') return v.value != null ? String(v.value) : '';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  return String(v);
}

function CheckList({ items, selected, onToggle, emptyText }) {
  if (!items.length) return <div className="text-xs text-fg-faint py-1">{emptyText}</div>;
  return (
    <div className="max-h-36 overflow-y-auto border border-line rounded-lg bg-canvas px-2.5 py-1.5 space-y-0.5">
      {items.map(f => (
        <label key={f.name} className="flex items-center gap-2 text-sm text-fg cursor-pointer py-0.5">
          <input type="checkbox" checked={selected.has(f.name)} onChange={() => onToggle(f.name)}
                 className="w-3.5 h-3.5 accent-accent" />
          <span className="truncate">{f.name}</span>
          <span className="text-2xs text-fg-faint ml-auto shrink-0">{f.type}</span>
        </label>
      ))}
    </div>
  );
}

function CopyBtn({ text }) {
  const [ok, setOk] = useState(false);
  return (
    <button type="button" title="Copy link"
      onClick={() => { navigator.clipboard?.writeText(text).then(() => { setOk(true); setTimeout(() => setOk(false), 1500); }); }}
      className="inline-flex items-center gap-1 text-xs text-fg-2 hover:text-fg border border-line rounded-lg px-2 py-1">
      {ok ? <Check size={12} className="text-green-600" /> : <Copy size={12} />}{ok ? 'Copied' : 'Copy'}
    </button>
  );
}

export default function PublicLinkModal({ tableId, rowId, row = null, defaultFormId = null, onClose }) {
  useEscapeKey(onClose, true);
  const [tab, setTab]         = useState('row');   // 'row' (update) | 'create'
  const [fields, setFields]   = useState([]);
  const [links, setLinks]     = useState([]);
  const [forms, setForms]     = useState([]);      // T846: designed forms for this table
  // T928: ids of the forms that are PUBLISHED. null = the live read failed, so
  // the gate below stands down -- "I could not check" must never render as
  // "nothing is published" (T897).
  const [publishedIds, setPublishedIds] = useState(null);
  const [srcMode, setSrcMode] = useState('fields'); // 'form' | 'fields'
  const [formId, setFormId]   = useState('');
  const [editable, setEditable] = useState(new Set());
  const [context, setContext]   = useState(new Set());
  const [prefill, setPrefill]   = useState([]);    // [{name, value}] (create tab)
  const [pfField, setPfField]   = useState('');
  const [pfValue, setPfValue]   = useState('');
  const [maxUses, setMaxUses]   = useState('');    // '' = unlimited (create tab)
  const [ttl, setTtl]         = useState(24);
  const [singleUse, setSingleUse] = useState(true);
  const [requireLogin, setRequireLogin] = useState(false);   // T851: both modes
  const [label, setLabel]     = useState('');
  const [created, setCreated] = useState(null);   // {url, expiresAt}
  const [error, setError]     = useState('');
  const [busy, setBusy]       = useState(false);

  const isCreate = tab === 'create';

  const reloadLinks = (t = tab) =>
    listPublicLinks(tableId, t === 'row' ? rowId : null, t === 'row' ? 'update' : 'create')
      .then(d => setLinks(d.links || [])).catch(() => setLinks([]));

  useEffect(() => {
    listPublicLinkFields(tableId)
      .then(d => setFields(Array.isArray(d?.fields) ? d.fields : []))
      .catch(() => setFields([]));
    // T928: both namespaces at once. The draft list is what the DESIGNER sees in
    // this dropdown; the live list is what the mint can honour. Reading only one
    // of them is the bug: a form designed and never published showed up here and
    // came back "Form not found." from POST /api/public-links.
    Promise.all([
      getRecordForms(tableId).then(d => (Array.isArray(d?.forms) ? d.forms : [])),
      getPublishedRecordForms(tableId)
        .then(d => new Set((Array.isArray(d?.forms) ? d.forms : []).map(f => String(f.formId))))
        .catch(() => null),   // unknown, not empty
    ])
      .then(([fl, pub]) => {
        setForms(fl);
        setPublishedIds(pub);
        if (fl.length) {
          setSrcMode('form');   // a designed form is the preferred source
          // T846: widget-level default form (Interactions) preselects here;
          // the person minting can still switch per link. T928: only when it is
          // published -- preselecting a draft-only pin arms a button that cannot
          // work and blames the user for pressing it.
          const dflt = fl.find(f => String(f.formId) === String(defaultFormId));
          if (dflt && (!pub || pub.has(String(dflt.formId)))) {
            setFormId(String(dflt.formId));
          }
        }
      })
      .catch(() => { setForms([]); setPublishedIds(null); });
  }, [tableId]); // eslint-disable-line
  useEffect(() => { reloadLinks(tab); }, [tableId, rowId, tab]); // eslint-disable-line

  const switchTab = (t) => {
    if (t === tab) return;
    setTab(t);
    setEditable(new Set()); setContext(new Set());
    setPrefill([]); setPfField(''); setPfValue('');
    setMaxUses(''); setLabel(''); setCreated(null); setError('');
    setRequireLogin(false);
    setFormId(defaultFormId && forms.some(f => String(f.formId) === String(defaultFormId))
      && isPublished(defaultFormId) ? String(defaultFormId) : '');
  };

  // T928: usable on a public link == present in the LIVE namespace. Unknown
  // (null) reads as "no opinion" so a failed live fetch cannot lock the picker.
  const isPublished = (fid) => !publishedIds || publishedIds.has(String(fid));
  const hasUnpublished = useMemo(
    () => forms.some(f => !isPublished(f.formId)), [forms, publishedIds]); // eslint-disable-line

  const editableCandidates = useMemo(
    () => fields.filter(f => f.editable), [fields]);
  const contextCandidates = useMemo(
    () => fields.filter(f => f.context), [fields]);
  const prefillCandidates = useMemo(
    () => fields.filter(f => f.prefill
                          && !editable.has(f.name) && !prefill.some(p => p.name === f.name)),
    [fields, editable, prefill]);

  const toggle = (setter) => (name) => setter(prev => {
    const next = new Set(prev);
    if (next.has(name)) next.delete(name); else next.add(name);
    return next;
  });
  // an editable pick invalidates the same field as prefill (backend rejects the overlap)
  const toggleEditable = (name) => {
    setPrefill(p => p.filter(x => x.name !== name));
    toggle(setEditable)(name);
  };

  const addPrefill = () => {
    if (!pfField || pfValue.trim() === '') return;
    setPrefill(p => [...p, { name: pfField, value: pfValue.trim() }]);
    setPfField(''); setPfValue('');
  };

  const create = async () => {
    setError('');
    const useForm = srcMode === 'form' && forms.length > 0;
    if (useForm && !formId) { setError('Pick a form.'); return; }
    if (useForm && !isPublished(formId)) {
      setError('This form is not published yet - publish the interface to use it on a public link.');
      return;
    }
    if (!useForm && !editable.size) { setError('Pick at least one editable field.'); return; }
    setBusy(true);
    try {
      const payload = {
        mode: isCreate ? 'create' : 'update',
        tableId,
        ttlHours: ttl, label: label.trim() || undefined,
        requireLogin,
      };
      if (useForm) {
        payload.formId = formId;   // T846: the designed form owns the field set
      } else {
        payload.editableFields = [...editable];
        payload.contextFields  = [...context];
      }
      if (isCreate) {
        if (!useForm) payload.prefill = Object.fromEntries(prefill.map(p => [p.name, p.value]));
        if (maxUses !== '') payload.maxUses = Number(maxUses);
      } else {
        payload.rowId = rowId;
        payload.singleUse = singleUse;
      }
      const res = await createPublicLink(payload);
      setCreated({ url: res.url, expiresAt: res.expiresAt });
      reloadLinks();
    } catch (err) {
      const fe = err?.fieldErrors;
      setError(fe && typeof fe === 'object' && Object.keys(fe).length
        ? 'Prefill invalid: ' + Object.entries(fe).map(([k, v]) => `${k} (${typeof v === 'string' ? v : v?.code || 'invalid'})`).join(', ')
        : (err?.message || 'Could not create the link.'));
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (id) => {
    try { await revokePublicLink(id); reloadLinks(); } catch { /* list refresh shows truth */ }
  };

  const fmtExp = (iso) => iso ? new Date(iso).toLocaleString() : '';
  // T846: identify the record in the header -- the primary field's value
  // ("pierwsza kolumna"), so it is obvious WHICH row the link concerns.
  const rowTitle = (() => {
    if (!row) return '';
    const pk = fields.find(f => f.primary)?.name;
    return flatCell(pk ? row[pk] : null);
  })();
  const tabBtn = (t, txt) => (
    <button type="button" onClick={() => switchTab(t)}
      className={`px-3 py-1.5 text-xs font-medium rounded-lg border ${tab === t
        ? 'border-[var(--accent)] text-[var(--accent)]'
        : 'border-line text-fg-2 hover:text-fg'}`}>
      {txt}
    </button>
  );

  return (
    <div className="fixed inset-0 z-[9998] flex items-center justify-center p-4"
         style={{ background: 'rgba(0,0,0,0.35)' }} onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="w-full max-w-lg rounded-2xl border border-line shadow-modal overflow-hidden"
           style={{ background: 'var(--popover)' }}>
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-line">
          <div className="flex items-center gap-2 text-sm font-semibold text-fg min-w-0">
            <Link2 size={14} className="shrink-0" />
            <span className="truncate">Public link{rowTitle ? ` — ${rowTitle}` : ''}</span>
          </div>
          <button onClick={onClose} className="text-fg-faint hover:text-fg"><X size={16} /></button>
        </div>

        <div className="px-5 pt-3 flex gap-2">
          {tabBtn('row', rowTitle ? 'Update this row' : `Update this row (${rowId})`)}
          {tabBtn('create', 'Collect new rows')}
        </div>

        <div className="px-5 py-4 space-y-4 max-h-[68vh] overflow-y-auto">
          {created ? (
            <div className="rounded-xl border border-line bg-canvas px-4 py-3 space-y-2">
              <div className="text-sm font-medium text-fg">Link created</div>
              <div className="text-xs text-fg-2 break-all">{created.url}</div>
              <div className="flex items-center gap-2">
                <CopyBtn text={created.url} />
                <span className="text-2xs text-fg-faint">expires {fmtExp(created.expiresAt)}</span>
              </div>
              <button type="button" onClick={() => setCreated(null)}
                      className="text-xs text-fg-2 underline">Create another</button>
            </div>
          ) : (
            <>
              {forms.length > 0 && (
                <div className="flex gap-2">
                  {[['form', 'Designed form'], ['fields', 'Pick fields manually']].map(([m, txt]) => (
                    <button key={m} type="button" onClick={() => { setSrcMode(m); setError(''); }}
                      className={`px-3 py-1.5 text-xs font-medium rounded-lg border ${srcMode === m
                        ? 'border-[var(--accent)] text-[var(--accent)]'
                        : 'border-line text-fg-2 hover:text-fg'}`}>
                      {txt}
                    </button>
                  ))}
                </div>
              )}
              {srcMode === 'form' && forms.length > 0 ? (
                <div>
                  <div className="text-xs font-medium text-fg-2 mb-1">
                    Form (the form's locked fields stay read-only for the client)
                  </div>
                  <select value={formId} onChange={e => setFormId(e.target.value)} className={`${box} w-full`}>
                    <option value="">— pick a form —</option>
                    {forms.map(f => (
                      <option key={f.formId} value={f.formId} disabled={!isPublished(f.formId)}>
                        {(f.name || f.formId) + (isPublished(f.formId) ? '' : ' - not published')}
                      </option>
                    ))}
                  </select>
                  <div className="text-2xs text-fg-faint mt-1">
                    Editing the form in the designer updates already-shared links automatically.
                  </div>
                  {hasUnpublished && (
                    <div className="text-2xs text-fg-faint mt-1">
                      A form marked &quot;not published&quot; still lives only in your draft, where the
                      client cannot reach it. Publish the interface to share a link with it.
                    </div>
                  )}
                </div>
              ) : (<>
              <div>
                <div className="text-xs font-medium text-fg-2 mb-1">Editable fields (the client can change these)</div>
                <CheckList items={editableCandidates} selected={editable} onToggle={toggleEditable}
                           emptyText="No supported editable fields on this table." />
              </div>
              <div>
                <div className="text-xs font-medium text-fg-2 mb-1">Context fields (shown read-only)</div>
                <CheckList items={contextCandidates} selected={context} onToggle={toggle(setContext)}
                           emptyText="No fields." />
              </div>
              {isCreate && (
                <div>
                  <div className="text-xs font-medium text-fg-2 mb-1">
                    Prefill (hardcoded server-side; every new row gets these values)
                  </div>
                  {prefill.length > 0 && (
                    <div className="space-y-1 mb-1.5">
                      {prefill.map(p => (
                        <div key={p.name} className="flex items-center gap-2 text-xs text-fg border border-line rounded-lg px-2.5 py-1.5">
                          <span className="font-medium">{p.name}</span>
                          <span className="text-fg-2 truncate flex-1">= {p.value}</span>
                          <button type="button" onClick={() => setPrefill(x => x.filter(y => y.name !== p.name))}
                                  className="text-fg-faint hover:text-red-500"><Trash2 size={12} /></button>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="flex items-center gap-2">
                    <Select density="inline" className="flex-1 min-w-0"
                      value={pfField} onChange={setPfField}
                      options={[{ value: '', label: '— field —' },
                        ...prefillCandidates.map(f => ({ value: f.name, label: f.name }))]} />
                    <input className={`${box} flex-1 min-w-0`} placeholder="value"
                           value={pfValue} onChange={e => setPfValue(e.target.value)} />
                    <button type="button" onClick={addPrefill} disabled={!pfField || pfValue.trim() === ''}
                            className="text-fg-2 hover:text-fg border border-line rounded-lg px-2 py-1.5 disabled:opacity-40">
                      <Plus size={14} />
                    </button>
                  </div>
                </div>
              )}
              </>)}
              <div className="flex flex-wrap items-center gap-3">
                <label className="text-xs text-fg-2">Expires
                  <select value={ttl} onChange={e => setTtl(Number(e.target.value))} className={`${box} ml-2`}>
                    {TTL_PRESETS.map(p => <option key={p.h} value={p.h}>{p.label}</option>)}
                  </select>
                </label>
                {isCreate ? (
                  <label className="text-xs text-fg-2">Max submissions
                    <input type="number" min={1} placeholder="∞" value={maxUses}
                           onChange={e => setMaxUses(e.target.value)} className={`${box} ml-2 w-20`} />
                  </label>
                ) : (
                  <label className="inline-flex items-center gap-1.5 text-xs text-fg-2 cursor-pointer">
                    <input type="checkbox" checked={singleUse} onChange={e => setSingleUse(e.target.checked)}
                           className="w-3.5 h-3.5 accent-accent" />
                    Single use
                  </label>
                )}
                <label className="inline-flex items-center gap-1.5 text-xs text-fg-2 cursor-pointer">
                  <input type="checkbox" checked={requireLogin} onChange={e => setRequireLogin(e.target.checked)}
                         className="w-3.5 h-3.5 accent-accent" />
                  Require sign-in
                </label>
              </div>
              <input className={`${box} w-full`} placeholder="Label shown to the client (optional)"
                     value={label} onChange={e => setLabel(e.target.value)} maxLength={120} />
              {error && <div className="text-xs text-red-500">{error}</div>}
              <button type="button" onClick={create} disabled={busy}
                      className="w-full rounded-xl bg-accent text-accent-fg text-sm font-semibold px-4 py-2.5 disabled:opacity-60">
                {busy ? 'Creating…' : 'Create link'}
              </button>
            </>
          )}

          <div>
            <div className="text-xs font-medium text-fg-2 mb-1.5">
              {isCreate ? 'Existing collect links for this table' : 'Existing links for this row'}
            </div>
            {!links.length && <div className="text-xs text-fg-faint">None yet.</div>}
            <div className="space-y-1.5">
              {links.map(l => (
                <div key={l.id} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs text-fg truncate">{l.label || l.editableFields.join(', ')}</div>
                    <div className="text-2xs text-fg-faint">
                      {l.state}{l.singleUse ? ' · single use' : ''}{l.requireLogin ? ' · sign-in' : ''}
                      {l.maxUses != null ? ` · ${l.useCount}/${l.maxUses} used` : ` · used ${l.useCount}×`}
                      {' · exp '}{fmtExp(l.expiresAt)}
                    </div>
                  </div>
                  {l.state === 'active' && l.url && <CopyBtn text={l.url} />}
                  {l.state === 'active' && (
                    <button type="button" title="Revoke" onClick={() => revoke(l.id)}
                            className="inline-flex items-center gap-1 text-xs text-red-500 border border-line rounded-lg px-2 py-1 hover:bg-danger-bg">
                      <Ban size={12} /> Revoke
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
