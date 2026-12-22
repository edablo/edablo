// SPDX-License-Identifier: AGPL-3.0-or-later
// components/StandingFormLinkModal.jsx — T851: standing public links for ONE
// designed form, opened from the forms manager (Link2 button on a form row).
// A "standing" link is a create-mode public link bound to the form: many
// respondents, longer TTL presets, optional max-uses / require sign-in. The
// list shows every create-link of this form with copy + Revoke (the kill
// switch for a leaked URL). Portals to <body> because the manager itself can
// live inside a modal.
// T941 (child of epic T940): "Preview public form" flips the modal to the
// EXACT render an anonymous visitor gets -- same component (PublicFormBody),
// same server projection, fed by the designer's current draft. Submitting in
// the preview creates a REAL record through the same write path a link
// submit takes; minting stays live-only (T928) and is untouched.

import { useState, useEffect } from 'react';
import portal from '../utils/portal';
import { X, Link2, Copy, Check, Ban, Eye, ArrowLeft } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { createPublicLink, listPublicLinks, revokePublicLink,
         getPublicFormPreview, submitPublicFormPreview } from '../api/publicLinks';
import Attribution from './Attribution';
import PublicFormBody from './PublicFormBody';
import { apiFetch } from '../api/client';
import { DENSITY } from './fieldDensity';

const TTL_PRESETS = [
  { h: 168,  label: '7 days' },
  { h: 720,  label: '30 days' },
  { h: 2160, label: '90 days' },
  { h: 8760, label: '1 year' },
];
const _d = DENSITY.form;
const box = `${_d.box} ${_d.text} ${_d.px} border border-line bg-surface text-fg rounded-lg focus:outline-none focus:border-edablo`;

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

export default function StandingFormLinkModal({ tableId, formId, formName = '', onClose }) {
  useEscapeKey(onClose, true);
  const [links, setLinks]     = useState([]);
  const [ttl, setTtl]         = useState(720);
  const [maxUses, setMaxUses] = useState('');     // '' = unlimited
  const [requireLogin, setRequireLogin] = useState(false);
  // T1165: upsert over a PUBLIC link is opt-in per link, never inherited from
  // the form's "Match on" -- sharing a URL must not silently turn a form that
  // de-duplicates for staff into one the internet can write into existing rows.
  const [allowUpsert, setAllowUpsert] = useState(false);
  const [label, setLabel]     = useState('');
  const [created, setCreated] = useState(null);   // {url, expiresAt}
  const [error, setError]     = useState('');
  const [busy, setBusy]       = useState(false);
  // T941 preview: null | 'loading' | { form } | { error }
  const [preview, setPreview] = useState(null);
  const [previewDone, setPreviewDone] = useState(null);   // submit result
  const [previewKey, setPreviewKey]   = useState(0);      // remount = pristine

  const reload = () =>
    listPublicLinks(tableId, null, 'create')
      .then(d => setLinks((d.links || []).filter(l => String(l.formId) === String(formId))))
      .catch(() => setLinks([]));
  useEffect(() => { reload(); }, [tableId, formId]); // eslint-disable-line

  const create = async () => {
    setError(''); setBusy(true);
    try {
      const res = await createPublicLink({
        mode: 'create', tableId, formId,
        ttlHours: ttl, requireLogin, allowUpsert,
        label: label.trim() || undefined,
        ...(maxUses !== '' ? { maxUses: Number(maxUses) } : {}),
      });
      setCreated({ url: res.url, expiresAt: res.expiresAt });
      reload();
    } catch (err) {
      setError(err?.message || 'Could not create the link.');
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (id) => {
    try { await revokePublicLink(id); reload(); } catch { /* list refresh shows truth */ }
  };
  const fmtExp = (iso) => iso ? new Date(iso).toLocaleString() : '';

  const openPreview = () => {
    setPreviewDone(null);
    setPreview('loading');
    getPublicFormPreview(tableId, formId)
      .then(f => setPreview({ form: f }))
      .catch(err => setPreview({ error: err?.message || 'Could not load the preview.' }));
  };
  const closePreview = () => { setPreview(null); setPreviewDone(null); };

  return portal(
    <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4"
         style={{ background: 'rgba(0,0,0,0.35)' }} onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="w-full max-w-lg rounded-2xl border border-line shadow-modal overflow-hidden"
           style={{ background: 'var(--popover)' }}>
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-line">
          <div className="flex items-center gap-2 text-sm font-semibold text-fg min-w-0">
            <Link2 size={14} className="shrink-0" />
            <span className="truncate">Public link{formName ? ` — ${formName}` : ''}</span>
          </div>
          <button onClick={onClose} className="text-fg-faint hover:text-fg"><X size={16} /></button>
        </div>

        <div className="px-5 py-4 space-y-4 max-h-[68vh] overflow-y-auto">
          {preview ? (
            <div className="space-y-3">
              <button type="button" onClick={closePreview}
                      className="inline-flex items-center gap-1.5 text-xs text-fg-2 hover:text-fg">
                <ArrowLeft size={14} /> Back to link settings
              </button>
              {preview === 'loading' ? (
                <div className="text-sm text-fg-2 text-center py-6">Loading preview…</div>
              ) : preview.error ? (
                <div className="text-xs text-red-500">{preview.error}</div>
              ) : (
                <>
                  <div className="inline-flex items-center gap-1.5 text-2xs text-fg-2 rounded-lg border border-line bg-canvas px-2 py-1">
                    <Eye size={12} className="shrink-0" />
                    Previewing the current draft
                    {preview.form.publishedExists === false ? ' — unpublished (publish before minting a link)' : ''}
                  </div>
                  {previewDone ? (
                    <div className="text-center py-4">
                      <Check size={26} className="mx-auto mb-2 text-green-600" />
                      <div className="text-sm font-semibold text-fg mb-1">Saved — a real record was created.</div>
                      <div className="text-xs text-fg-2 mb-3">Exactly what a respondent would have submitted.</div>
                      <button type="button"
                        onClick={() => { setPreviewDone(null); setPreviewKey(k => k + 1); }}
                        className="rounded-xl border border-line text-fg-2 hover:text-fg text-xs font-medium px-3 py-1.5">
                        Submit another
                      </button>
                    </div>
                  ) : (preview.form.fields || []).length ? (
                    <>
                      <div className="text-2xs text-fg-faint">
                        Rendered by the same component as the public page. Submitting creates a real record in this table.
                      </div>
                      <div className="rounded-xl border border-line bg-surface p-4">
                        <PublicFormBody key={previewKey} form={preview.form}
                          onSubmit={(vals) => submitPublicFormPreview(tableId, formId, vals)}
                          /* T1533: the DESIGNER is signed in and has a role, so the
                             preview uploads through the panel door while a visitor
                             uses the token one. Different door, same result shape --
                             which is what keeps the preview as capable as the page
                             (T941) without handing the panel endpoint to a stranger. */
                          onUpload={async (file) => {
                            const fd = new FormData();
                            fd.append('file', file);
                            const res = await apiFetch('/api/upload-file', { method: 'POST', body: fd, timeoutMs: 0 });
                            if (!res.ok) throw new Error(await res.text());
                            const bf = await res.json();
                            return { ...bf, visible_name: file.name };
                          }}
                          onSubmitted={(res) => setPreviewDone(res)} />
                      </div>
                      {preview.form.attribution && <Attribution className="text-center" />}
                    </>
                  ) : (
                    <div className="text-xs text-fg-2 rounded-xl border border-line bg-canvas px-3 py-2.5">
                      Anonymous visitors would see "This link is not active" — this form has no publicly
                      editable fields yet. Add free (unlocked) fields of public-supported types in the form designer.
                    </div>
                  )}
                </>
              )}
            </div>
          ) : created ? (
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
              <div className="text-xs text-fg-2 leading-snug">
                Every submission through this link creates a new row using this form.
                The form&apos;s locked fields keep their server-side values.
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <label className="text-xs text-fg-2">Expires
                  <select value={ttl} onChange={e => setTtl(Number(e.target.value))} className={`${box} ml-2`}>
                    {TTL_PRESETS.map(p => <option key={p.h} value={p.h}>{p.label}</option>)}
                  </select>
                </label>
                <label className="text-xs text-fg-2">Max submissions
                  <input type="number" min={1} placeholder="∞" value={maxUses}
                         onChange={e => setMaxUses(e.target.value)} className={`${box} ml-2 w-20`} />
                </label>
                <label className="inline-flex items-center gap-1.5 text-xs text-fg-2 cursor-pointer">
                  <input type="checkbox" checked={requireLogin} onChange={e => setRequireLogin(e.target.checked)}
                         className="w-3.5 h-3.5 accent-accent" />
                  Require sign-in
                </label>
                <label className="inline-flex items-center gap-1.5 text-xs text-fg-2 cursor-pointer">
                  <input type="checkbox" checked={allowUpsert} onChange={e => setAllowUpsert(e.target.checked)}
                         className="w-3.5 h-3.5 accent-accent" />
                  Update a matching record instead of adding
                </label>
              </div>
              {allowUpsert && (
                <div className="text-2xs text-fg-faint leading-snug">
                  Uses the form&apos;s &quot;Match on&quot; field. A submission whose key value already
                  exists updates that row instead of adding one — anyone with this link can
                  write into an existing record if they know its key. Blank boxes never clear
                  what the record already holds, and the sender is told the same thing either
                  way, so the form cannot be used to test which values are in the table.
                </div>
              )}
              <input className={`${box} w-full`} placeholder="Label shown to the client (optional)"
                     value={label} onChange={e => setLabel(e.target.value)} maxLength={120} />
              {error && <div className="text-xs text-red-500">{error}</div>}
              <button type="button" onClick={create} disabled={busy}
                      className="w-full rounded-xl bg-accent text-accent-fg text-sm font-semibold px-4 py-2.5 disabled:opacity-60">
                {busy ? 'Creating…' : 'Create link'}
              </button>
              <button type="button" onClick={openPreview}
                      className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-line text-fg-2 hover:text-fg text-xs font-medium px-4 py-2">
                <Eye size={14} /> Preview public form
              </button>
            </>
          )}

          {!preview && (
          <div>
            <div className="text-xs font-medium text-fg-2 mb-1.5">Existing links for this form</div>
            {!links.length && <div className="text-xs text-fg-faint">None yet.</div>}
            <div className="space-y-1.5">
              {links.map(l => (
                <div key={l.id} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs text-fg truncate">{l.label || formName || 'Form link'}</div>
                    <div className="text-2xs text-fg-faint">
                      {l.state}{l.requireLogin ? ' · sign-in' : ''}{l.allowUpsert ? ' · matches' : ''}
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
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
