// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/WebhooksPage.jsx — Workspace > Webhooks (owner-only), T28.
// Cross-table home for classic Baserow webhooks: one overview of every outbound
// webhook across the tenant's tables (what leaves my system?), plus create /
// manage per table. Sibling of Automations in the Workspace nav.
//
// Classic webhooks are TABLE-scoped in Baserow (no workspace-level endpoint), so
// this page = an aggregate list (GET /api/raw/webhooks, one PG query) grouped by
// table, and a table chooser that opens the per-table WebhookManagerModal (which
// self-fetches that table's schema for the per-field condition). All mutations
// go through the modal — the page only reads the overview and relaunches.
//
// Why webhooks and not the Automations trigger for "checkbox 0 -> 1": webhooks
// carry items + old_items in one payload and fire regardless of write source
// (panel / n8n / API); the Automations trigger sees only the new row.
import { useEffect, useState, useCallback, useMemo } from 'react';
import { Webhook, RefreshCw, Loader2, AlertCircle, Globe, Settings2, Pause, Play, Pencil } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';   // T1151: designer reaches Workspace too
import { ACCENT } from '../constants';
import { apiGet, apiPatch, apiPost } from '../api/client';
import WebhookManagerModal, { eventsSummary } from '../components/WebhookManagerModal';
import { Select } from '../components/FieldPrimitives';   // T1170: searchable past SEARCH_MIN

export default function WebhooksPage() {
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  // T1151 (the maintainer, 2026-08-26): Webhooks is a Workspace surface the DESIGNER
  // capability may reach, not owner-only. Mirrors permissions.can_admin_workspace
  // on the server, which is what actually decides; this only picks what to draw.
  // Kept as one local const so the name below still reads as "may I open this".
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner'
    || canEditInterface(user, previewMode);

  const [hooks, setHooks]   = useState(null);   // null=loading, []=empty, [...]=data
  const [tables, setTables] = useState([]);     // tenant tables (for the "add" chooser)
  const [err, setErr]       = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [manager, setManager] = useState(null); // { id, name, mode, editId } → open modal

  const load = useCallback(async () => {
    setErr(null);
    try {
      const [agg, tbls] = await Promise.all([
        apiGet('/api/raw/webhooks'),
        apiGet('/api/raw/tables').catch(() => []),
      ]);
      setHooks(Array.isArray(agg?.webhooks) ? agg.webhooks : []);
      setTables(Array.isArray(tbls) ? tbls : []);
    } catch (e) {
      setErr(e?.message || 'Failed to load webhooks');
      setHooks([]);
    }
  }, []);

  useEffect(() => { if (isOwner) load(); }, [isOwner, load]);

  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };

  // Group webhooks by table, preserving the PG order (table name asc).
  const groups = useMemo(() => {
    const by = new Map();
    for (const w of (hooks || [])) {
      if (!by.has(w.table_id)) by.set(w.table_id, { table_id: w.table_id, table_name: w.table_name, items: [] });
      by.get(w.table_id).items.push(w);
    }
    return [...by.values()];
  }, [hooks]);

  const openManager = (table_id, table_name, mode = 'list', editId = null) =>
    setManager({ id: table_id, name: table_name, mode, editId });
  // T1978: a row opens ITS webhook's form directly, not the table list.
  const openEdit = (w) => openManager(w.table_id, w.table_name, 'edit', w.id);

  // Quick pause/resume straight from the overview row (mirrors the manager
  // modal's list toggle) -- optimistic, reverts on PATCH failure.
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

  // T2152: Baserow switched this one off after failed deliveries (KL-1134) --
  // distinct from a pause. The server zeroes the failure counter too.
  const reactivate = async (w) => {
    try {
      await apiPost(`/api/raw/webhooks/${w.id}/reactivate`, {});
      setHooks(cur => cur.map(x => x.id === w.id ? { ...x, active: true, failed_triggers: 0 } : x));
    } catch (e) {
      setErr(e?.message || 'Failed to re-activate webhook');
    }
  };

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center text-fg-faint">
        <Webhook size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners and designers.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        {/* header */}
        <div className="flex flex-wrap items-center gap-2">
          <Webhook size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold text-fg">Webhooks</h1>
          {Array.isArray(hooks) && hooks.length > 0 && (
            <span className="text-sm text-fg-faint">{`\u00b7 ${hooks.length}`}</span>
          )}
          <div className="flex-1" />
          <button onClick={refresh} disabled={refreshing || hooks === null}
            className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg-2 disabled:opacity-50">
            <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} /> Refresh
          </button>
          {/* add to any table (incl. tables with no webhook yet) */}
          {/* A command list, not a value picker: it stays on '' and acts on pick.
              T1170 gives it search, which is the difference between "+ New
              webhook on..." over 25 tables and over 3. */}
          <Select density="inline" className="text-fg-2 w-[190px]" value=""
            onChange={v => {
              const t = tables.find(x => String(x.id) === String(v));
              if (t) openManager(t.id, t.name, 'create');
            }}
            options={[{ value: '', label: '+ New webhook on…' },
              ...tables.map(t => ({ value: String(t.id), label: t.name }))]} />
        </div>

        <p className="text-sm text-fg-faint -mt-1">
          Push row / field / view changes to an external URL (e.g. n8n) — regardless
          of where the change was made. Row-update payloads carry both old and new
          values, so an external flow can react to a transition (e.g. a checkbox
          going from unchecked to checked).
        </p>

        {/* loading */}
        {hooks === null && (
          <div className="flex items-center gap-2 text-sm text-fg-faint py-10 justify-center">
            <Loader2 size={14} className="animate-spin" /> Loading webhooks…
          </div>
        )}

        {/* error */}
        {err && (
          <div className="flex items-start gap-2 text-sm rounded-lg border border-line p-3 bg-danger-bg text-danger">
            <AlertCircle size={14} className="mt-0.5 shrink-0" />
            <div>{err}</div>
          </div>
        )}

        {/* empty */}
        {Array.isArray(hooks) && hooks.length === 0 && !err && (
          <div className="flex flex-col items-center justify-center gap-3 py-14 text-center text-fg-faint rounded-xl border border-dashed border-line">
            <Webhook size={32} style={{ opacity: 0.3, color: ACCENT }} />
            <div className="space-y-1">
              <p className="text-sm font-medium text-fg-2">No webhooks yet</p>
              <p className="text-xs max-w-sm">
                Pick a table in “New webhook on…” to add your first one.
              </p>
            </div>
          </div>
        )}

        {/* grouped list */}
        {Array.isArray(hooks) && hooks.length > 0 && (
          <div className="space-y-3">
            {groups.map(g => (
              <div key={g.table_id} className="rounded-xl border border-line bg-surface overflow-hidden">
                <div className="flex items-center gap-2 px-3 py-2 border-b border-line bg-surface-2">
                  <span className="text-sm font-medium text-fg-2 truncate min-w-0">{g.table_name}</span>
                  <span className="text-2xs text-fg-faint flex-shrink-0">
                    {g.items.length} webhook{g.items.length !== 1 ? 's' : ''}
                  </span>
                  <div className="flex-1" />
                  <button onClick={() => openManager(g.table_id, g.table_name, 'list')}
                    className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg-2 flex-shrink-0">
                    <Settings2 size={14} /> Manage
                  </button>
                </div>
                <div className="divide-y divide-line">
                  {g.items.map(w => (
                    <div key={w.id} className="flex items-center gap-3 px-3 py-2.5">
                      <span className={'w-2 h-2 rounded-full flex-shrink-0 ' +
                        (w.active !== false ? 'bg-green-500' : 'bg-line-2')}
                        title={w.active !== false ? 'Active' : 'Inactive'} />
                      <button onClick={() => openEdit(w)} title="Edit webhook"
                        className="min-w-0 flex-1 text-left">
                        <div className="text-sm font-medium text-fg-2 truncate">{w.name}</div>
                        <div className="text-xs text-fg-faint truncate flex items-center gap-1">
                          <Globe size={12} className="flex-shrink-0" />
                          <span className="font-mono">{w.request_method || 'POST'}</span>
                          <span className="truncate">{w.url}</span>
                        </div>
                        <div className="text-2xs text-fg-muted break-words">{eventsSummary(w)}</div>
                        {w.active === false && w.failed_triggers > 0 && (
                          <div className="text-2xs text-danger">
                            Switched off after {w.failed_triggers} failed deliveries
                          </div>
                        )}
                      </button>
                      <button onClick={() => openEdit(w)} title="Edit webhook"
                        className="text-fg-faint hover:text-fg-2 flex-shrink-0">
                        <Pencil size={14} />
                      </button>
                      {w.active === false && w.failed_triggers > 0 && (
                        <button onClick={() => reactivate(w)} title="Turn the webhook back on and reset its failure counter"
                          className="text-xs px-2 py-1 rounded-lg border border-line text-fg-2 hover:bg-surface-2 flex-shrink-0">
                          Re-activate
                        </button>
                      )}
                      <button onClick={() => toggleActive(w)}
                        title={w.active !== false ? 'Pause webhook (keep it, stop deliveries)' : 'Resume webhook'}
                        className="text-fg-faint hover:text-fg-2 flex-shrink-0">
                        {w.active !== false ? <Pause size={14} /> : <Play size={14} />}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {manager && (
        <WebhookManagerModal
          tableId={manager.id}
          tableName={manager.name}
          initialMode={manager.mode}
          initialEditId={manager.editId}
          onClose={() => { setManager(null); load(); }}
        />
      )}
    </div>
  );
}
