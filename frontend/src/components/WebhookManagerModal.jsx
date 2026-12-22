// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WebhookManagerModal.jsx — T28: per-table manager of classic Baserow
// webhooks. Opened owner-only from (a) the RawDataPage table header and (b) the
// Workspace > Webhooks page (cross-table home).
//
// Scope now: list + create + edit(PATCH) + 2-step delete + Test call + Call log.
// Backend (router_rawwebhooks.py, owner-gated by REAL role; Baserow 400 -> 422):
//   GET/POST /api/raw/tables/{tid}/webhooks   list / create
//   POST     /api/raw/tables/{tid}/webhooks/test-call
//   GET/PATCH/DELETE /api/raw/webhooks/{wid}   detail(+calls) / update / delete
//
// Why classic webhooks: they are the ONLY change-push that carries items +
// old_items in one payload (transition detection, e.g. checkbox false -> true),
// fire regardless of the write source (panel / n8n / direct API) and support a
// native per-field condition. The Automations trigger (T21) sees only the NEW
// row. See docs/archive/PROMPT_T28_webhooks.md (Reaktywacja).
//
// UX per project rules: portal + backdrop (zIndex 9000/9001), Escape + click-
// outside, lucide icons, English UI. The per-field condition ("only when these
// fields change") uses a searchable CHECKLIST — a table can have 200+ fields.
// `fields` may be passed by the caller (RawDataPage) or left out, in which case
// the modal fetches the table schema itself (Webhooks page).

import { useState, useEffect } from 'react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { apiGet, apiPost, apiPatch, apiDelete } from '../api/client';
import Spinner from './Spinner';
import { ACCENT, Z } from '../constants';
import {
  Webhook, X, Plus, Trash2, ChevronLeft, ChevronDown, ChevronRight, Globe,
  ToggleLeft, ToggleRight, Search, Send, AlertTriangle, Pause, Play, Pencil,
} from 'lucide-react';
import { inputCls as mkInputCls } from './fieldDensity';

// EventsEnum from the live Baserow schema (confirmed 2026-07-04).
// view.rows_entered is premium-licensed — offered last; Baserow 400 -> 422
// surfaces inline if the license lacks it (graceful, no client-side guess).
const EVENTS = [
  ['rows.created',  'Rows created'],
  ['rows.updated',  'Rows updated'],
  ['rows.deleted',  'Rows deleted'],
  ['field.created', 'Field created'],
  ['field.updated', 'Field updated'],
  ['field.deleted', 'Field deleted'],
  ['view.created',  'View created'],
  ['view.updated',  'View updated'],
  ['view.deleted',  'View deleted'],
  ['view.rows_entered', 'Rows enter view (premium)'],
];

const inputCls = mkInputCls('form', 'w-full text-fg-2');

function eventList(w) {
  if (Array.isArray(w?.events)) return w.events;
  if (w?.events && typeof w.events === 'object') return Object.keys(w.events);
  return [];
}
// T1978: one line naming the events AND the per-field condition, e.g.
// "rows.created, rows.updated (only: Status serwis)". The overview endpoint
// sends field_names; Baserow's own list sends field ids only, so the caller
// passes the table's fields to name them. Shared with WebhooksPage.
export function eventsSummary(w, fields) {
  if (w?.include_all_events) return 'All events';
  const evs = eventList(w);
  if (!evs.length) return 'No events';
  const byId = new Map((fields || []).map(f => [f.id, f.name]));
  const only = {};
  for (const c of (w?.event_config || [])) {
    const names = Array.isArray(c.field_names) && c.field_names.length
      ? c.field_names
      : (c.fields || []).map(id => byId.get(id) ?? `#${id}`);
    if (names.length) only[c.event_type] = names;
  }
  return evs.map(ev => only[ev] ? `${ev} (only: ${only[ev].join(', ')})` : ev).join(', ');
}
function fmtTime(iso) {
  try { return new Date(iso).toLocaleString(); } catch { return iso || ''; }
}
// Status badge colour for a call log entry.
function statusTone(call) {
  if (call.error) return 'bg-red-100 text-red-700';
  const s = Number(call.response_status);
  if (s >= 200 && s < 300) return 'bg-green-100 text-green-700';
  if (s >= 400 || s === 0) return 'bg-red-100 text-red-700';
  if (s) return 'bg-amber-100 text-amber-700';
  return 'bg-surface-2 text-fg-2';
}

// ── Searchable field checklist (column-picker pattern; scales to 200+ fields) ──
function FieldChecklist({ fields, selected, onChange }) {
  const [q, setQ] = useState('');
  const query = q.trim().toLowerCase();
  const shown = query ? fields.filter(f => (f.name || '').toLowerCase().includes(query)) : fields;
  const selSet = new Set(selected);
  const toggle = (id) =>
    onChange(selSet.has(id) ? selected.filter(x => x !== id) : [...selected, id]);
  const allShownSelected = shown.length > 0 && shown.every(f => selSet.has(f.id));
  const toggleAllShown = () => {
    if (allShownSelected) {
      const drop = new Set(shown.map(f => f.id));
      onChange(selected.filter(id => !drop.has(id)));
    } else {
      const add = shown.map(f => f.id).filter(id => !selSet.has(id));
      onChange([...selected, ...add]);
    }
  };
  return (
    <div className="rounded-lg border border-line overflow-hidden">
      <div className="flex items-center gap-2 px-2 py-1.5 border-b border-line bg-surface-2">
        <Search size={14} className="text-fg-faint flex-shrink-0" />
        <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search fields…"
          className="flex-1 bg-transparent text-sm outline-none text-fg-2" />
        <span className="text-2xs text-fg-faint flex-shrink-0">{selected.length} selected</span>
      </div>
      <div className="max-h-48 overflow-y-auto">
        {shown.length === 0 ? (
          <div className="px-3 py-3 text-xs text-fg-faint text-center">No matching fields</div>
        ) : (
          <>
            <label className="flex items-center gap-2 px-2.5 py-1.5 text-xs text-fg-muted cursor-pointer hover:bg-surface-2 border-b border-line">
              <input type="checkbox" className="accent-accent"
                checked={allShownSelected} onChange={toggleAllShown} />
              {allShownSelected ? 'Clear shown' : 'Select all shown'}
            </label>
            {shown.map(f => (
              <label key={f.id}
                className="flex items-center gap-2 px-2.5 py-1.5 text-sm text-fg-2 cursor-pointer hover:bg-surface-2">
                <input type="checkbox" className="accent-accent"
                  checked={selSet.has(f.id)} onChange={() => toggle(f.id)} />
                <span className="truncate">
                  {f.name}{f.primary ? <span className="text-fg-faint"> (primary)</span> : null}
                </span>
              </label>
            ))}
          </>
        )}
      </div>
    </div>
  );
}

// ── Call log (recent deliveries; expandable request/response) ─────────────────
function CallLogList({ calls }) {
  const [open, setOpen] = useState(null);
  if (!calls || !calls.length) {
    return <div className="text-xs text-fg-faint py-6 text-center">No deliveries recorded yet.</div>;
  }
  return (
    <div className="flex flex-col divide-y divide-line">
      {calls.map(c => {
        const isOpen = open === c.id;
        return (
          <div key={c.id} className="py-2">
            <button onClick={() => setOpen(isOpen ? null : c.id)}
              className="flex items-center gap-2 w-full text-left">
              {isOpen ? <ChevronDown size={14} className="text-fg-faint flex-shrink-0" />
                      : <ChevronRight size={14} className="text-fg-faint flex-shrink-0" />}
              <span className={'text-2xs font-semibold px-1.5 py-0.5 rounded-lg ' + statusTone(c)}>
                {c.error ? 'ERROR' : (c.response_status ?? '—')}
              </span>
              <span className="text-xs text-fg-2 truncate flex-1">{c.event_type}</span>
              <span className="text-2xs text-fg-faint flex-shrink-0">{fmtTime(c.called_time)}</span>
            </button>
            {isOpen && (
              <div className="mt-2 ml-5 space-y-2">
                <div className="text-2xs text-fg-faint truncate">{c.called_url}</div>
                {c.error && (
                  <pre className="text-2xs whitespace-pre-wrap break-all bg-red-50 text-red-700 rounded-lg p-2">{c.error}</pre>
                )}
                {c.request && (
                  <div>
                    <div className="text-2xs font-medium text-fg-muted mb-0.5">Request</div>
                    <pre className="text-2xs whitespace-pre-wrap break-all bg-surface-2 text-fg-2 rounded-lg p-2 max-h-40 overflow-y-auto">{c.request}</pre>
                  </div>
                )}
                {c.response && (
                  <div>
                    <div className="text-2xs font-medium text-fg-muted mb-0.5">Response</div>
                    <pre className="text-2xs whitespace-pre-wrap break-all bg-surface-2 text-fg-2 rounded-lg p-2 max-h-40 overflow-y-auto">{c.response}</pre>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ── Form (create + edit) ──────────────────────────────────────────────────────
function WebhookForm({ tableId, fields, webhookId, onSaved, onBack }) {
  const editing = webhookId != null;
  const [loading, setLoading] = useState(editing);  // fetch detail when editing
  const [tab,     setTab]     = useState('settings'); // 'settings' | 'calls'
  const [name,    setName]    = useState('');
  const [url,     setUrl]     = useState('');
  const [method,  setMethod]  = useState('POST');
  const [allEvents, setAllEvents] = useState(false);
  const [events,  setEvents]  = useState(['rows.updated']);
  const [condFields, setCondFields] = useState([]);
  const [headers, setHeaders] = useState([]);
  const [useNames, setUseNames] = useState(true);
  const [active,  setActive]  = useState(true);
  const [calls,   setCalls]   = useState([]);
  const [failed,  setFailed]  = useState(0);
  const [saving,  setSaving]  = useState(false);
  const [err,     setErr]     = useState(null);
  const [testing, setTesting] = useState(false);
  const [testRes, setTestRes] = useState(null);

  // Load the authoritative object (+ calls) when editing.
  useEffect(() => {
    if (!editing) return;
    let alive = true;
    setLoading(true);
    apiGet(`/api/raw/webhooks/${webhookId}`)
      .then(d => {
        if (!alive) return;
        setName(d.name || '');
        setUrl(d.url || '');
        setMethod(d.request_method || 'POST');
        setAllEvents(!!d.include_all_events);
        setEvents(Array.isArray(d.events) ? d.events : []);
        const rc = (d.event_config || []).find(c => c.event_type === 'rows.updated');
        setCondFields(rc?.fields || []);
        setHeaders(Object.entries(d.headers || {}).map(([k, v]) => ({ key: k, value: String(v) })));
        setUseNames(d.use_user_field_names !== false);
        setActive(d.active !== false);
        setCalls(Array.isArray(d.calls) ? d.calls : []);
        setFailed(d.failed_triggers || 0);
      })
      .catch(e => { if (alive) setErr(e?.message || 'Failed to load webhook'); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [editing, webhookId]);

  const toggleEvent = (ev) => setEvents(cur =>
    cur.includes(ev) ? cur.filter(e => e !== ev) : [...cur, ev]);

  function buildBody() {
    const body = {
      name: name.trim(), url: url.trim(), request_method: method,
      include_all_events: allEvents, use_user_field_names: useNames,
      headers: Object.fromEntries(headers.filter(h => h.key.trim()).map(h => [h.key.trim(), h.value])),
    };
    if (allEvents) { body.events = []; body.event_config = []; }
    else {
      body.events = events;
      body.event_config = (events.includes('rows.updated') && condFields.length)
        ? [{ event_type: 'rows.updated', fields: condFields }] : [];
    }
    if (editing) body.active = active;
    return body;
  }

  const save = async () => {
    setErr(null);
    if (!name.trim() || !url.trim()) { setErr('Name and URL are required'); return; }
    if (!allEvents && events.length === 0) { setErr('Pick at least one event (or enable All events)'); return; }
    setSaving(true);
    try {
      if (editing) await apiPatch(`/api/raw/webhooks/${webhookId}`, buildBody());
      else await apiPost(`/api/raw/tables/${tableId}/webhooks`, buildBody());
      onSaved();
    } catch (e) {
      setErr(e?.message || (editing ? 'Failed to save webhook' : 'Failed to create webhook'));
      setSaving(false);
    }
  };

  const runTest = async () => {
    setErr(null); setTestRes(null);
    if (!url.trim()) { setErr('Enter a URL to test'); return; }
    const evt = allEvents ? 'rows.updated' : (events[0] || 'rows.updated');
    setTesting(true);
    try {
      const r = await apiPost(`/api/raw/tables/${tableId}/webhooks/test-call`, {
        url: url.trim(), event_type: evt, request_method: method,
        headers: Object.fromEntries(headers.filter(h => h.key.trim()).map(h => [h.key.trim(), h.value])),
        use_user_field_names: useNames,
      });
      setTestRes(r);
    } catch (e) {
      setTestRes({ error: e?.message || 'Test failed' });
    } finally {
      setTesting(false);
    }
  };

  const showCond = !allEvents && events.includes('rows.updated');

  if (loading) return <div className="flex justify-center py-10"><Spinner /></div>;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-3">
        <button onClick={onBack}
          className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg-2">
          <ChevronLeft size={14} /> Back to list
        </button>
        {editing && (
          <div className="flex items-center gap-1 ml-auto text-xs">
            <button onClick={() => setTab('settings')}
              className={'px-2 py-0.5 rounded-lg ' + (tab === 'settings' ? 'text-accent-strong font-semibold' : 'text-fg-muted hover:text-fg-2')}>
              Settings
            </button>
            <button onClick={() => setTab('calls')}
              className={'px-2 py-0.5 rounded-lg ' + (tab === 'calls' ? 'text-accent-strong font-semibold' : 'text-fg-muted hover:text-fg-2')}>
              Recent calls{calls.length ? ` (${calls.length})` : ''}
            </button>
          </div>
        )}
      </div>

      {editing && failed > 0 && (
        <div className="flex items-center gap-2 text-xs rounded-lg border border-amber-200 bg-amber-50 text-amber-700 px-2.5 py-1.5">
          <AlertTriangle size={14} className="flex-shrink-0" />
          {failed} consecutive failed {failed === 1 ? 'trigger' : 'triggers'} — Baserow disables a webhook after repeated failures.
        </div>
      )}

      {editing && tab === 'calls' ? (
        <CallLogList calls={calls} />
      ) : (
        <>
          <label className="text-xs font-medium text-fg-muted">Name
            <input className={inputCls + ' mt-1'} value={name} autoFocus
              onChange={e => setName(e.target.value)} placeholder="e.g. Notify n8n on status change" />
          </label>

          <div className="flex gap-2">
            <label className="text-xs font-medium text-fg-muted flex-1">URL
              <input className={inputCls + ' mt-1'} value={url}
                onChange={e => setUrl(e.target.value)} placeholder="https://n8n.example.com/webhook/…" />
            </label>
            <label className="text-xs font-medium text-fg-muted w-24">Method
              <select className={inputCls + ' mt-1'} value={method}
                onChange={e => setMethod(e.target.value)}>
                <option>POST</option><option>GET</option>
              </select>
            </label>
          </div>

          {editing && (
            <button onClick={() => setActive(v => !v)}
              className="self-start inline-flex items-center gap-1.5 text-xs text-fg-2">
              {active ? <ToggleRight size={16} style={{ color: ACCENT }} />
                      : <ToggleLeft size={16} className="text-fg-faint" />}
              Active
            </button>
          )}

          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-fg-muted">Events</span>
              <button onClick={() => setAllEvents(v => !v)}
                className="inline-flex items-center gap-1.5 text-xs text-fg-2">
                {allEvents ? <ToggleRight size={16} style={{ color: ACCENT }} />
                           : <ToggleLeft size={16} className="text-fg-faint" />}
                All events
              </button>
            </div>
            {!allEvents && (
              <div className="grid grid-cols-3 gap-x-3 gap-y-1 mt-1.5">
                {EVENTS.map(([ev, label]) => (
                  <label key={ev} className="inline-flex items-center gap-1.5 text-xs text-fg-2 cursor-pointer">
                    <input type="checkbox" className="accent-accent"
                      checked={events.includes(ev)} onChange={() => toggleEvent(ev)} />
                    {label}
                  </label>
                ))}
              </div>
            )}
          </div>

          {showCond && (
            <div>
              <span className="text-xs font-medium text-fg-muted">
                Only when these fields change{' '}
                <span className="font-normal text-fg-faint">(rows.updated; empty = any field)</span>
              </span>
              <div className="mt-1.5">
                <FieldChecklist fields={fields || []} selected={condFields} onChange={setCondFields} />
              </div>
            </div>
          )}

          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-fg-muted">Custom headers</span>
              <button onClick={() => setHeaders(h => [...h, { key: '', value: '' }])}
                className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg-2">
                <Plus size={12} /> Add header
              </button>
            </div>
            {headers.map((h, i) => (
              <div key={i} className="flex gap-2 mt-1.5">
                <input className={inputCls + ' flex-1'} placeholder="Header" value={h.key}
                  onChange={e => setHeaders(cur => cur.map((x, j) => j === i ? { ...x, key: e.target.value } : x))} />
                <input className={inputCls + ' flex-[2]'} placeholder="Value" value={h.value}
                  onChange={e => setHeaders(cur => cur.map((x, j) => j === i ? { ...x, value: e.target.value } : x))} />
                <button onClick={() => setHeaders(cur => cur.filter((_, j) => j !== i))}
                  className="text-fg-faint hover:text-red-500"><Trash2 size={14} /></button>
              </div>
            ))}
          </div>

          <button onClick={() => setUseNames(v => !v)}
            className="self-start inline-flex items-center gap-1.5 text-xs text-fg-2">
            {useNames ? <ToggleRight size={16} style={{ color: ACCENT }} />
                      : <ToggleLeft size={16} className="text-fg-faint" />}
            Use field names instead of ids in the payload
          </button>

          {/* test result */}
          {testRes && (
            <div className="text-xs rounded-lg border border-line p-2 bg-surface-2 space-y-1">
              {testRes.error ? (
                <div className="text-red-600">{testRes.error}</div>
              ) : (
                <>
                  <div className="flex items-center gap-2">
                    <span className={'text-2xs font-semibold px-1.5 py-0.5 rounded-lg ' +
                      statusTone({ response_status: testRes.status_code, error: testRes.is_unreachable ? 'x' : null })}>
                      {testRes.is_unreachable ? 'UNREACHABLE' : (testRes.status_code ?? '—')}
                    </span>
                    <span className="text-fg-muted">Test call result</span>
                  </div>
                  {testRes.response && (
                    <pre className="whitespace-pre-wrap break-all text-2xs text-fg-2 max-h-32 overflow-y-auto">{testRes.response}</pre>
                  )}
                </>
              )}
            </div>
          )}

          {err && <div className="text-xs text-red-500">{err}</div>}

          <div className="flex items-center gap-2 pt-1">
            <button onClick={runTest} disabled={testing}
              className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg border border-line text-fg-2 bg-surface hover:bg-surface-2 disabled:opacity-50">
              <Send size={14} /> {testing ? 'Testing…' : 'Test'}
            </button>
            <div className="flex-1" />
            <button onClick={onBack}
              className="text-xs font-semibold px-3 py-1.5 rounded-lg border border-line text-fg-2 bg-surface hover:bg-surface-2">
              Cancel
            </button>
            <button onClick={save} disabled={saving}
              className="text-xs font-semibold px-3 py-1.5 rounded-lg text-accent-fg disabled:opacity-50"
              style={{ background: ACCENT }}>
              {saving ? 'Saving…' : (editing ? 'Save changes' : 'Create webhook')}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

// ── Manager (list) ────────────────────────────────────────────────────────────
export default function WebhookManagerModal({
  tableId, tableName, fields, onClose, initialMode = 'list', initialEditId = null,
}) {
  const [hooks,   setHooks]   = useState(null);
  const [err,     setErr]     = useState(null);
  // Internal modes are 'list' | 'form'. Callers describe INTENT, so 'create'
  // (WebhooksPage's table chooser: "+ New webhook on <table>") is normalised to
  // the form here. Without this the modal landed on an unknown mode that
  // rendered neither the form nor the list -- the empty state showed with the
  // header's "New webhook" button hidden, so the create path was unreachable.
  // T1978: 'edit' + initialEditId opens that webhook's form straight away
  // (WebhooksPage row click), so nobody has to find it again in the list.
  const [mode,    setMode]    = useState(
    (initialMode === 'create' || (initialMode === 'edit' && initialEditId != null)) ? 'form'
      : initialMode === 'edit' ? 'list' : initialMode);
  const [editId,  setEditId]  = useState(initialMode === 'edit' ? initialEditId : null); // null = create
  const [confirm, setConfirm] = useState(null);         // webhook id in 2-step delete
  const [fetchedFields, setFetchedFields] = useState(null);
  const effFields = fields ?? fetchedFields ?? [];

  useEscapeKey(onClose);

  useEffect(() => {
    if (fields != null) return;
    let alive = true;
    apiGet(`/api/raw/tables/${tableId}/schema`)
      .then(d => { if (alive) setFetchedFields(d?.fields || []); })
      .catch(() => { if (alive) setFetchedFields([]); });
    return () => { alive = false; };
  }, [tableId, fields]);

  const reload = () => {
    setHooks(null); setErr(null);
    apiGet(`/api/raw/tables/${tableId}/webhooks`)
      .then(setHooks)
      .catch(e => setErr(e?.message || 'Failed to load webhooks'));
  };
  useEffect(reload, [tableId]);

  const openCreate = () => { setEditId(null); setMode('form'); };
  const openEdit   = (id) => { setEditId(id); setMode('form'); };
  const backToList = () => { setMode('list'); setEditId(null); };
  const afterSaved = () => { setMode('list'); setEditId(null); reload(); };

  const remove = async (id) => {
    try {
      await apiDelete(`/api/raw/webhooks/${id}`);
      setConfirm(null); reload();
    } catch (e) { setErr(e?.message || 'Failed to delete webhook'); }
  };

  // Quick pause/resume from the list row -- no need to open the edit form just
  // to flip `active`. Optimistic (list already shows a live/inactive dot);
  // reverts + surfaces the error if the PATCH fails.
  const toggleActive = async (w) => {
    const next = !(w.active !== false);
    setHooks(cur => cur.map(x => x.id === w.id ? { ...x, active: next } : x));
    try {
      await apiPatch(`/api/raw/webhooks/${w.id}`, { active: next });
    } catch (e) {
      setHooks(cur => cur.map(x => x.id === w.id ? { ...x, active: !next } : x));
      setErr(e?.message || 'Failed to update webhook');
    }
  };

  return portal(
    <>
      <div style={{ position: 'fixed', inset: 0, zIndex: Z.modal, background: 'var(--backdrop)' }}
        onMouseDown={onClose} />
      <div style={{
        position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: Z.modal + 1,
        background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)',
        width: 620, maxWidth: 'var(--overlay-max-w)', maxHeight: '84vh', display: 'flex', flexDirection: 'column',
      }}>
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line">
          <Webhook size={16} style={{ color: ACCENT }} />
          <span className="text-sm font-semibold text-fg-2 truncate">
            Webhooks — {tableName || `Table ${tableId}`}
          </span>
          <div className="flex-1" />
          {/* Shown outside the form (not just in 'list') so an unexpected mode
              can never hide the only entry point to creating a webhook. */}
          {mode !== 'form' && (
            <button onClick={openCreate}
              className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg text-accent-fg"
              style={{ background: ACCENT }}>
              <Plus size={14} /> New webhook
            </button>
          )}
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2 ml-1"><X size={16} /></button>
        </div>

        <div className="p-4 overflow-y-auto">
          {mode === 'form' ? (
            <WebhookForm tableId={tableId} fields={effFields} webhookId={editId}
              onSaved={afterSaved} onBack={backToList} />
          ) : err ? (
            <div className="text-sm text-red-500">{err}</div>
          ) : hooks === null ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : hooks.length === 0 ? (
            <div className="flex flex-col items-center gap-2 py-8 text-fg-faint">
              <Webhook size={26} style={{ opacity: 0.3 }} />
              <p className="text-sm">No webhooks on this table yet.</p>
              <p className="text-xs max-w-sm text-center">
                A webhook pushes row / field / view changes to an external URL
                (e.g. n8n) — regardless of where the change was made. Row-update
                payloads include both old and new values.
              </p>
            </div>
          ) : (
            <div className="flex flex-col divide-y divide-line">
              {hooks.map(w => (
                <div key={w.id} className="flex items-center gap-3 py-2.5">
                  <span className={'w-2 h-2 rounded-full flex-shrink-0 ' +
                    (w.active !== false ? 'bg-green-500' : 'bg-line-2')}
                    title={w.active !== false ? 'Active' : 'Inactive'} />
                  <button onClick={() => openEdit(w.id)} className="min-w-0 flex-1 text-left">
                    <div className="text-sm font-medium text-fg-2 truncate flex items-center gap-1.5">
                      {w.name}
                      {w.failed_triggers > 0 && (
                        <span className="inline-flex items-center gap-0.5 text-2xs text-amber-700 bg-amber-100 rounded-lg px-1">
                          <AlertTriangle size={12} /> {w.failed_triggers}
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-fg-faint truncate flex items-center gap-1">
                      <Globe size={12} className="flex-shrink-0" />
                      <span className="font-mono">{w.request_method || 'POST'}</span>
                      <span className="truncate">{w.url}</span>
                    </div>
                    <div className="text-2xs text-fg-muted break-words">{eventsSummary(w, effFields)}</div>
                  </button>
                  <button onClick={() => openEdit(w.id)} title="Edit webhook"
                    className="text-fg-faint hover:text-fg-2 flex-shrink-0">
                    <Pencil size={14} />
                  </button>
                  <button onClick={() => toggleActive(w)}
                    title={w.active !== false ? 'Pause webhook (keep it, stop deliveries)' : 'Resume webhook'}
                    className="text-fg-faint hover:text-fg-2 flex-shrink-0">
                    {w.active !== false ? <Pause size={14} /> : <Play size={14} />}
                  </button>
                  {confirm === w.id ? (
                    <div className="flex items-center gap-1.5 flex-shrink-0">
                      <button onClick={() => remove(w.id)}
                        className="text-xs font-semibold px-2 py-1 rounded-lg text-white bg-red-500 hover:bg-red-600">
                        Delete
                      </button>
                      <button onClick={() => setConfirm(null)}
                        className="text-xs px-2 py-1 rounded-lg border border-line text-fg-2">
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button onClick={() => setConfirm(w.id)} title="Delete webhook"
                      className="text-fg-faint hover:text-red-500 flex-shrink-0">
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>,
    document.body,
  );
}
