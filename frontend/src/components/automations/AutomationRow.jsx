// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/AutomationRow.jsx — one collapsible automation row for
// the read-only Automations list (T21 S1). Collapsed: trigger summary + action
// count + state badge. Expanded (lazy GET on first open): the trigger and the
// action node chips, the most recent run from /history, and a two-click guarded
// delete. NO editing here — at this slice the panel is a read-only window over
// Baserow's native engine (single source of truth); the visual editor lands in
// S2. Node -> label/icon mapping is substring-based so it is robust to Baserow's
// core_ / local_baserow_ type prefixes.
import { showToast } from '../../utils/toast';   // T2448
import { useState } from 'react';
import {
  ChevronRight, Trash2, Loader2, Zap, Clock, Webhook, Plus, Pencil,
  Search, List, Sigma, Mail, GitBranch, Repeat, Sparkles, MessageSquare,
  AlertCircle, CircleCheck, History, Pause, Play, CopyPlus, PencilLine, FileSpreadsheet, CirclePlay, ListChecks, MousePointerClick,
} from 'lucide-react';
import { ACCENT } from '../../constants';
import { apiGet, apiPatch, apiDelete } from '../../api/client';

export function prettify(t) {
  const s = String(t || '').replace(/^(core_|local_baserow_)/, '').replace(/_/g, ' ').trim();
  return s ? s.replace(/\b\w/g, c => c.toUpperCase()) : 'Node';
}

// Trigger node type -> { Icon, label }. tableName comes from the list summary.
function triggerMeta(type, tableName) {
  const t = String(type || '');
  const where = tableName ? ` in ${tableName}` : '';
  if (t.includes('rows_created')) return { Icon: Plus,    label: `When a row is created${where}` };
  if (t.includes('rows_updated')) return { Icon: Pencil,  label: `When a row is updated${where}` };
  if (t.includes('rows_deleted')) return { Icon: Trash2,  label: `When a row is deleted${where}` };
  if (t.includes('fields_updated')) return { Icon: ListChecks, label: `When a watched field changes${where}` };
  if (t === 'manual')             return { Icon: MousePointerClick, label: 'Started by hand' };
  if (t.includes('periodic'))     return { Icon: Clock,   label: 'On a schedule' };
  if (t.includes('http'))         return { Icon: Webhook, label: 'On incoming webhook' };
  if (!t)                         return { Icon: Zap,     label: 'No trigger set yet' };
  return { Icon: Zap, label: prettify(t) };
}

// Action node type -> { Icon, label }.
function actionMeta(type) {
  const t = String(type || '');
  if (t.includes('update_rows'))  return { Icon: PencilLine,    label: 'Update many rows' };   // T1057: before update_row
  if (t.includes('create_rows'))  return { Icon: CopyPlus,      label: 'Create many rows' };
  if (t.includes('csv_file'))     return { Icon: FileSpreadsheet, label: 'Read a CSV file' };
  if (t.includes('start_workflow')) return { Icon: CirclePlay,  label: 'Start automation' };
  if (t.includes('update_row'))   return { Icon: Pencil,        label: 'Update row' };
  if (t.includes('create_row') || t.includes('upsert_row')) return { Icon: Plus, label: 'Create row' };
  if (t.includes('delete_row'))   return { Icon: Trash2,        label: 'Delete row' };
  if (t.includes('get_row'))      return { Icon: Search,        label: 'Get row' };
  if (t.includes('list_rows'))    return { Icon: List,          label: 'List rows' };
  if (t.includes('aggregate'))    return { Icon: Sigma,         label: 'Aggregate' };
  if (t.includes('http_request')) return { Icon: Webhook,       label: 'HTTP request' };
  if (t.includes('email') || t.includes('smtp')) return { Icon: Mail, label: 'Send email' };
  if (t.includes('router'))       return { Icon: GitBranch,     label: 'Router' };
  if (t.includes('iterator'))     return { Icon: Repeat,        label: 'Loop' };
  if (t.includes('agent') || t.includes('ai_')) return { Icon: Sparkles, label: 'AI agent' };
  if (t.includes('slack'))        return { Icon: MessageSquare, label: 'Slack message' };
  return { Icon: Zap, label: prettify(t) };
}

// state -> badge palette. Greens/ambers are explicit (no semantic text token);
// neutral states fall back to the theme surface so they read in light + dark.
const STATE_BADGE = {
  draft:    { label: 'Draft',    fg: 'var(--fg-muted)', bg: 'var(--surface-2)' },
  live:     { label: 'Live',     fg: '#15803d',         bg: 'rgba(34,197,94,0.14)' },
  paused:   { label: 'Paused',   fg: '#b45309',         bg: 'rgba(245,158,11,0.16)' },
  disabled: { label: 'Disabled', fg: 'var(--fg-faint)', bg: 'var(--surface-2)' },
};
function stateBadge(state) {
  return STATE_BADGE[state] || { label: prettify(state), fg: 'var(--fg-muted)', bg: 'var(--surface-2)' };
}

export function relTime(iso) {
  if (!iso) return null;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return null;
  const s = Math.round((Date.now() - then) / 1000);
  if (s < 60) return 'just now';
  const m = Math.round(s / 60); if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60); if (h < 24) return `${h}h ago`;
  const d = Math.round(h / 24); if (d < 30) return `${d}d ago`;
  return new Date(iso).toLocaleDateString();
}
export function runStatusColor(status) {
  const s = String(status || '').toLowerCase();
  if (s.includes('success') || s.includes('finish') || s.includes('ok')) return '#15803d';
  if (s.includes('error') || s.includes('fail')) return '#dc2626';
  return 'var(--fg-muted)';
}

// T2623 — a run that ended well but did not take every row says so next to its status.
// `incomplete` comes from backend/automation_history.py.
export const LEFT_OUT = { text: 'rows left out', color: 'var(--warn)' };

export default function AutomationRow({ auto, onDeleted, onEdit, onHistory, onStateChange }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState(null);        // null=unloaded, {workflow,nodes}=loaded
  const [lastRun, setLastRun] = useState(undefined); // undefined=unloaded, null=none, obj=run
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [toggleErr, setToggleErr] = useState(null);

  const trig = triggerMeta(auto?.trigger?.type, auto?.trigger?.tableName);
  const badge = stateBadge(auto?.state);
  const TrigIcon = trig.Icon;

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && detail === null && !loading) {
      setLoading(true); setErr(null);
      try {
        const [d, h] = await Promise.all([
          apiGet(`/api/automations/${auto.id}`),
          apiGet(`/api/automations/${auto.id}/history`).catch(() => null),
        ]);
        setDetail(d || { workflow: null, nodes: [] });
        const results = Array.isArray(h?.results) ? [...h.results] : [];
        results.sort((a, b) => new Date(b.started_on || 0) - new Date(a.started_on || 0));
        setLastRun(results[0] || null);
      } catch (e) {
        setErr(e?.message || 'Failed to load');
      } finally {
        setLoading(false);
      }
    }
  }

  async function doDelete() {
    setDeleting(true);
    try {
      const r = await apiDelete(`/api/automations/${auto.id}`);
      if (r?.keysNotRevoked) showToast('The automation is deleted, but ' + r.keysNotRevoked + ' mail key(s) could not be revoked. Ask the workspace owner to check API access.');
      else if (r?.keysUnread) showToast('The automation is deleted, but its mail keys could not be read, so they may still work. Ask the workspace owner to check API access.');   // T2450
      onDeleted?.(auto.id);
    } catch (e) {
      setErr(e?.message || 'Delete failed');
      setDeleting(false);
      setConfirming(false);
    }
  }

  // Quick pause/resume without opening the editor. Only meaningful once the
  // workflow has been published at least once (see router_automations.py
  // UpdateWorkflowReq -- a bare state PATCH is a no-op on a never-published
  // draft; once live it's a real toggle both ways). Optimistic; reverts +
  // surfaces the error if the PATCH fails.
  async function toggleState(e) {
    e.stopPropagation();   // don't also expand/collapse the row
    if (toggling) return;
    const cur = auto?.state;
    const next = cur === 'live' ? 'paused' : 'live';
    setToggling(true); setToggleErr(null);
    onStateChange?.(auto.id, { state: next, enabled: next === 'live' });
    try {
      await apiPatch(`/api/automations/${auto.id}`, { state: next });
    } catch (err2) {
      onStateChange?.(auto.id, { state: cur, enabled: cur === 'live' });
      setToggleErr(err2?.message || 'Failed to update');
    } finally {
      setToggling(false);
    }
  }

  // action chips = every node that is not the trigger (graph root key "0").
  const rootId = detail?.workflow?.graph?.['0'];
  const actions = (detail?.nodes || []).filter(n => n?.id !== rootId);

  return (
    <div className="border border-line rounded-lg overflow-hidden">
      {/* collapsed summary */}
      <div className="flex items-center gap-2.5 px-3 py-2.5 cursor-pointer select-none hover:bg-surface-2"
           onClick={toggle}>
        <ChevronRight size={14} className="text-fg-faint shrink-0"
          style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        <TrigIcon size={14} style={{ color: ACCENT }} className="shrink-0" />
        <div className="flex-1 min-w-0">
          <div className="text-sm text-fg-2 truncate">{auto?.name || 'Untitled automation'}</div>
          <div className="text-xs text-fg-faint truncate">{trig.label}</div>
        </div>
        {auto?.actionCount > 0 && (
          <span className="text-xs text-fg-faint shrink-0">
            {auto.actionCount} {auto.actionCount === 1 ? 'action' : 'actions'}
          </span>
        )}
        {(auto?.state === 'live' || auto?.state === 'paused') && (
          <button onClick={toggleState} disabled={toggling}
            title={auto.state === 'live' ? 'Pause automation (keep it, stop running)' : 'Resume automation'}
            className="text-fg-faint hover:text-fg-2 shrink-0 disabled:opacity-50">
            {toggling ? <Loader2 size={14} className="animate-spin" />
              : auto.state === 'live' ? <Pause size={14} /> : <Play size={14} />}
          </button>
        )}
        <span className="text-2xs font-medium px-2 py-0.5 rounded-full shrink-0"
          style={{ color: badge.fg, background: badge.bg }}>{badge.label}</span>
      </div>
      {toggleErr && (
        <div className="px-3 pb-2 -mt-1 text-xs text-danger">{toggleErr}</div>
      )}

      {/* expanded detail (lazy) */}
      {open && (
        <div className="px-3 py-3 border-t border-line space-y-3 bg-surface-2">
          {loading && (
            <div className="flex items-center gap-2 text-xs text-fg-faint">
              <Loader2 size={14} className="animate-spin" /> Loading…
            </div>
          )}
          {err && (
            <div className="flex items-center gap-2 text-xs text-danger">
              <AlertCircle size={14} /> {err}
            </div>
          )}
          {!loading && !err && detail && (
            <>
              {/* trigger */}
              <div>
                <div className="text-2xs uppercase tracking-wide text-fg-faint mb-1">Trigger</div>
                <div className="flex items-center gap-2 text-sm text-fg-2">
                  <TrigIcon size={14} style={{ color: ACCENT }} /> {trig.label}
                </div>
              </div>

              {/* actions */}
              <div>
                <div className="text-2xs uppercase tracking-wide text-fg-faint mb-1">
                  {actions.length ? 'Actions' : 'No actions'}
                </div>
                {actions.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {actions.map(n => {
                      // T2385: the edablo mail step is an HTTP node inside; it shows the mail icon like in the editor
                      const url = String(n?.service?.url?.formula ?? n?.service?.url ?? '');
                      const isMail = n?.type === 'http_request' && (url.includes('/api/automations/email') || n?.label === 'Send email (edablo)');
                      const m = isMail ? { Icon: Mail, label: 'Send email (edablo)' } : actionMeta(n?.type);
                      const ActIcon = m.Icon;
                      return (
                        <span key={n.id}
                          className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded-lg border border-line text-fg-muted bg-surface">
                          <ActIcon size={12} /> {n?.label || m.label}
                        </span>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* last run */}
              <div className="text-xs text-fg-faint">
                {lastRun === null ? (
                  <span>Not run yet</span>
                ) : lastRun ? (
                  <span className="inline-flex items-center gap-1.5">
                    <CircleCheck size={12} style={{ color: runStatusColor(lastRun.status) }} />
                    Last run {relTime(lastRun.started_on) || '\u2014'}
                    {lastRun.status ? (
                      <span style={{ color: runStatusColor(lastRun.status) }}>{' \u00b7 ' + String(lastRun.status)}</span>
                    ) : null}
                    {lastRun.incomplete ? <span title={lastRun.message} style={{ color: LEFT_OUT.color }}>{' \u00b7 ' + LEFT_OUT.text}</span> : null}
                    {lastRun.is_test_run ? <span className="text-fg-faint">(test)</span> : null}
                  </span>
                ) : null}
              </div>

              {/* delete (two-click confirm) */}
              <div className="pt-1">
                {!confirming ? (
                  <div className="flex items-center gap-3">
                    <button onClick={() => onEdit?.(auto.id)}
                      className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg-2 transition-colors">
                      <Pencil size={14} /> Edit
                    </button>
                    <button onClick={() => onHistory?.(auto)}
                      className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg-2 transition-colors">
                      <History size={14} /> History
                    </button>
                    <button onClick={() => setConfirming(true)}
                      className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-danger transition-colors">
                      <Trash2 size={14} /> Delete
                    </button>
                  </div>
                ) : (
                  <div className="inline-flex items-center gap-2 text-xs">
                    <span className="text-fg-muted">Delete this automation?</span>
                    <button onClick={doDelete} disabled={deleting}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-white bg-danger"
                      style={{ opacity: deleting ? 0.6 : 1 }}>
                      {deleting ? <Loader2 size={12} className="animate-spin" /> : <Trash2 size={12} />}
                      Yes, delete
                    </button>
                    <button onClick={() => setConfirming(false)} disabled={deleting}
                      className="px-2 py-0.5 rounded-lg border border-line text-fg-muted">Cancel</button>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
