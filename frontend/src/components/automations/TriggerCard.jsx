// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/TriggerCard.jsx
// T81 S4: the trigger config card + the trigger-type catalog (TRIGGER_TYPES,
// INTERVALS) relocated 1:1 from AutomationEditor.jsx. The editor imports
// TRIGGER_TYPES for its "Add trigger" picker and renders <TriggerCard> for an
// existing trigger node.
import { useEffect, useState } from 'react';
import { Plus, Pencil, Trash2, Clock, Webhook, ChevronDown, Copy, ListChecks, MousePointerClick } from 'lucide-react';
import { ACCENT } from '../../constants';
import { apiGet } from '../../api/client';
import { showToast } from '../../utils/toast';
import { controlCls, labelCls } from './StepCards';
import { fieldNumId } from './conditionTree';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN

const TRIGGER_TYPES = [
  { type: 'local_baserow_rows_created', label: 'Rows are created', desc: 'Triggered when rows are created in a table.', Icon: Plus, needsTable: true },
  { type: 'local_baserow_rows_updated', label: 'Rows are updated', desc: 'Triggered when rows are updated in a table.', Icon: Pencil, needsTable: true },
  { type: 'local_baserow_fields_updated', label: 'Watched fields change', desc: 'Triggered when the value of a chosen field changes.', Icon: ListChecks, needsTable: true },
  { type: 'local_baserow_rows_deleted', label: 'Rows are deleted', desc: 'Triggered when rows are deleted in a table.', Icon: Trash2, needsTable: true },
  { type: 'http_trigger', label: 'HTTP trigger', desc: 'Receive HTTP requests to trigger workflows.', Icon: Webhook, needsTable: false },
  { type: 'periodic', label: 'Periodic trigger', desc: 'Triggers the workflow on a schedule.', Icon: Clock, needsTable: false },
  { type: 'manual', label: 'Manual trigger', desc: 'Runs when you press Run now, or when another automation starts it.', Icon: MousePointerClick, needsTable: false },
];
const INTERVALS = ['MINUTE', 'HOUR', 'DAY', 'WEEK', 'MONTH'];
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];   // 0 = Monday, as the engine counts
const MY_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone || '';

// The engine serves an HTTP trigger at /api/webhooks/<uid>/ on the BASEROW
// host (verified against the live URL resolver). The host comes from the
// backend at runtime (GET /api/automations/meta — it knows BASEROW_URL;
// on a self-hosted installation the panel takes the call itself, T2504);
// VITE_BASEROW_PUBLIC_URL, if set at build time, overrides. One fetch per
// session, module-cached.
let _metaBase = null;
let _metaPromise = null;
function loadBaserowBase() {
  const envBase = (import.meta.env?.VITE_BASEROW_PUBLIC_URL || '').replace(/\/+$/, '');
  if (envBase) return Promise.resolve(envBase);
  if (_metaBase != null) return Promise.resolve(_metaBase);
  if (!_metaPromise) {
    _metaPromise = apiGet('/api/automations/meta')
      .then(r => { _metaBase = String(r?.baserowPublicUrl || (r?.onPanel ? window.location.origin : '')).replace(/\/+$/, ''); return _metaBase; })
      .catch(() => { _metaPromise = null; return ''; });
  }
  return _metaPromise;
}
const webhookUrl = (base, uid) => (base || '') + '/api/webhooks/' + uid + '/';

// T1057 — which fields start "Watched fields change". Without one it never starts,
// and later steps get only these fields, so both are said here.
function WatchedFields({ ids, fields, onChange }) {
  const on = new Set(ids.map(String));
  return (
    <div className="mt-2.5">
      <label className={labelCls}>Watched fields</label>
      {!fields ? <p className="text-2xs text-fg-faint">Loading…</p> : (
        <div className="max-h-52 overflow-y-auto rounded-lg border border-line p-2 space-y-1">
          {fields.map(f => {
            const id = fieldNumId(f);
            return (
              <label key={id} className="flex items-center gap-2 text-sm text-fg-2">
                <input type="checkbox" checked={on.has(String(id))}
                  onChange={e => onChange(e.target.checked ? [...ids, id] : ids.filter(x => String(x) !== String(id)))} />
                {f.title}
              </label>
            );
          })}
        </div>
      )}
      <p className={'text-2xs mt-1 ' + (ids.length ? 'text-fg-faint' : 'text-danger')}>
        {ids.length ? 'Later steps get only the watched fields and the row ID.' : 'Choose at least one field, or it never starts.'}
      </p>
    </div>
  );
}

// Trigger config card (row trigger -> table picker; periodic -> interval/time).
function TriggerCard({ node, draft, setDraft, tables, fieldsByTable }) {
  const t = TRIGGER_TYPES.find(x => x.type === node?.type);
  const isPeriodic = node?.type === 'periodic';
  const isHttp = node?.type === 'http_trigger';
  const Icon = t?.Icon || (isHttp ? Webhook : Clock);
  // T144 S8 — the webhook host arrives from the backend (see loadBaserowBase).
  const [brBase, setBrBase] = useState(null);
  useEffect(() => { if (isHttp) loadBaserowBase().then(setBrBase); }, [isHttp]);
  return (
    <div className="rounded-lg border border-line overflow-hidden">
      <div className="flex items-center gap-2 px-3 py-2 bg-surface-2">
        <Icon size={14} style={{ color: ACCENT }} />
        <span className="text-sm text-fg-2 flex-1">{t?.label || (isHttp ? 'On incoming webhook' : 'Trigger')}</span>
        <span className="text-2xs text-fg-faint">Trigger</span>
      </div>
      <div className="px-3 py-3">
        {t?.needsTable && draft ? (
          <div>
            <label className={labelCls}>Table</label>
            {/* T1170: the shared control draws its own chevron, so the hand-placed
                one (and the `appearance-none pr-7` it needed) goes with the native
                <select> it was compensating for. */}
            <Select density="form" className="w-full" value={draft.tableId ?? ''}
              onChange={v => setDraft({ ...draft, tableId: v || null, ...(draft.fieldIds ? { fieldIds: [] } : {}) })}
              options={[{ value: '', label: 'Select a table…' },
                ...tables.map(tb => ({ value: String(tb.id), label: tb.name }))]} />
            {draft.fieldIds && draft.tableId && (
              <WatchedFields ids={draft.fieldIds} fields={fieldsByTable?.[String(draft.tableId)]}
                onChange={fieldIds => setDraft({ ...draft, fieldIds })} />
            )}
          </div>
        ) : isPeriodic && draft ? (
          <div>
          <div className="flex flex-wrap gap-2 items-end">
            <div style={{ width: 130 }}>
              <label className={labelCls}>Every</label>
              <div className="relative">
                <select className={controlCls + ' appearance-none pr-7'} value={draft.interval}
                  onChange={e => setDraft({ ...draft, interval: e.target.value })}>
                  {INTERVALS.map(i => <option key={i} value={i}>{i[0] + i.slice(1).toLowerCase()}</option>)}
                </select>
                <ChevronDown size={14} className="absolute right-2 top-2.5 text-fg-faint pointer-events-none" />
              </div>
            </div>
            {/* T1746: the minute was carried by the serde and by the NL
                generator all along (editorSerde reads and writes svc.minute,
                and the NL prompt offers "minute":<0-59>) -- only this input was
                missing, so every schedule silently ran on the hour. HOUR gets
                the minute on its own: that is the offset within the hour the
                audit asked for, and the same field answers both. */}
            {draft.interval === 'WEEK' && (
              <div style={{ width: 130 }}>
                <label className={labelCls}>On</label>
                <Select density="form" className="w-full" value={String(draft.dayOfWeek ?? 0)}
                  onChange={v => setDraft({ ...draft, dayOfWeek: Number(v) })}
                  options={WEEKDAYS.map((d, i) => ({ value: String(i), label: d }))} />
              </div>
            )}
            {draft.interval === 'MONTH' && (
              <div style={{ width: 90 }}>
                <label className={labelCls}>On day</label>
                <input type="number" min="1" max="31" className={controlCls} value={draft.dayOfMonth ?? 1}
                  onChange={e => setDraft({ ...draft, dayOfMonth: e.target.value })} />
              </div>
            )}
            {(draft.interval === 'DAY' || draft.interval === 'WEEK' || draft.interval === 'MONTH') && (
              <div style={{ width: 90 }}>
                <label className={labelCls}>At hour</label>
                <input type="number" min="0" max="23" className={controlCls} value={draft.hour ?? 0}
                  onChange={e => setDraft({ ...draft, hour: e.target.value })} />
              </div>
            )}
            {draft.interval !== 'MINUTE' && (
              <div style={{ width: 90 }}>
                <label className={labelCls}>{draft.interval === 'HOUR' ? 'At minute' : 'Minute'}</label>
                <input type="number" min="0" max="59" className={controlCls} value={draft.minute ?? 0}
                  onChange={e => setDraft({ ...draft, minute: e.target.value })} />
              </div>
            )}
          </div>
          {/* T2494: the hour counts in the zone stored with the step (UTC until somebody says otherwise) */}
          <p className="text-2xs text-fg-faint mt-2">
            Time zone: {draft.timezone || 'UTC'}
            {MY_ZONE && MY_ZONE !== (draft.timezone || 'UTC') && (
              <button type="button" className="ml-2 underline hover:no-underline text-fg-muted"
                onClick={() => setDraft({ ...draft, timezone: MY_ZONE })}>Use {MY_ZONE}</button>
            )}
          </p>
          </div>
        ) : isHttp ? (
          <div className="space-y-1.5">
            <label className={labelCls}>Webhook URL</label>
            {node?.service?.uid ? (
              <div className="flex items-center gap-1.5">
                <code className="flex-1 min-w-0 text-2xs bg-surface-2 border border-line rounded-lg px-2 py-1.5 truncate">
                  {webhookUrl(brBase, node.service.uid)}
                </code>
                <button type="button" title="Copy URL"
                  onClick={() => navigator.clipboard.writeText(webhookUrl(brBase, node.service.uid)).then(() => showToast('Copied to clipboard', 'success')).catch(() => showToast('Could not copy', 'error'))}
                  className="p-1.5 text-fg-faint hover:text-fg-2 border border-line rounded-lg shrink-0">
                  <Copy size={12} />
                </button>
              </div>
            ) : (
              <p className="text-xs text-fg-faint">Save the draft once — Baserow then assigns this trigger its webhook URL.</p>
            )}
            <p className="text-2xs text-fg-faint">
              POST to this URL starts the published automation. While a test run waits, add ?test=true to the
              address. After the first call its data stands in Variables, by name.
            </p>
          </div>
        ) : node?.type === 'manual' ? (
          <p className="text-xs text-fg-faint">
            Press Run now to run the saved draft. Once published, another automation can start it with the step “Start another automation”.
          </p>
        ) : (
          <p className="text-xs text-fg-faint">No configuration.</p>
        )}
      </div>
    </div>
  );
}

export { TRIGGER_TYPES, WEEKDAYS };
export default TriggerCard;
