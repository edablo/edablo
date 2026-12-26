// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/AutomationsPage.jsx — Workspace > Automations (owner-only), T21 S1+S2.
// A window over Baserow's native automation engine ("sciezka B": the panel never
// runs anything — Baserow owns execution/retries/scheduling/loops). Lists the
// tenant's automations (its dedicated "Panel Automations" Baserow app) with a
// readable trigger/action summary, and — S2 — lets the owner CREATE one and open
// the visual editor (trigger + HTTP webhook action editable this increment; other
// blocks read-only). Lifecycle: Publish (draft->live, async job) turns a workflow
// on for the first time; once published, a quick pause/resume toggle on the row
// flips it live<->paused directly (verified live 2026-07-05, throwaway wf+cleanup
// — a bare state PATCH is a no-op on a never-published draft, but a REAL toggle
// once published; see PROMPT_T21_automations.md S1 addendum). Owner gate mirrors
// SnapshotsPage; data from /api/automations.
import { useEffect, useState, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Zap, RefreshCw, Loader2, AlertCircle, Plus, Sparkles } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';   // T1151: designer reaches Workspace too
import { ACCENT } from '../constants';
import { apiGet, apiPost } from '../api/client';
import AutomationRow from '../components/automations/AutomationRow';
import AutomationEditor from '../components/automations/AutomationEditor';
import RunHistoryPanel from '../components/automations/RunHistoryPanel';
import GenerateDialog from '../components/automations/GenerateDialog';

export default function AutomationsPage() {
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  // T1151 (the maintainer, 2026-08-26): Automations is a Workspace surface the DESIGNER
  // capability may reach, not owner-only. Mirrors permissions.can_admin_workspace
  // on the server, which is what actually decides; this only picks what to draw.
  // Kept as one local const so the name below still reads as "may I open this".
  // T1746: the GATE was already right (canEditInterface admits the designer);
  // what was wrong was that it was called `isOwner` and told the person it had
  // just turned away that this page is "available to workspace owners only".
  // A designer who lacks the capability read an accurate refusal with a false
  // reason, and anyone reading this file learned a rule that was not the rule.
  const canAdminWorkspace = user?.real_role === 'owner' || user?.role === 'owner'
    || canEditInterface(user, previewMode);

  const [list, setList] = useState(null);   // null=loading, []=empty, [...]=data
  const [err, setErr] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [creating, setCreating] = useState(false);
  // T2632: /workspace/automations?open=12 opens that automation (the report of an uploaded
  // copy links to each one). The server decides whether it is this company's.
  const [params, setParams] = useSearchParams();
  const [editorId, setEditorId] = useState(() => {
    const n = Number(params.get('open'));
    return Number.isInteger(n) && n > 0 ? n : null;
  });
  const [historyAuto, setHistoryAuto] = useState(null); // open run-history panel for this automation
  const [genOpen, setGenOpen] = useState(false);    // NL -> automation generator dialog (T21 S3)

  const load = useCallback(async () => {
    setErr(null);
    try {
      const data = await apiGet('/api/automations');
      setList(Array.isArray(data?.automations) ? data.automations : []);
    } catch (e) {
      setErr(e?.message || 'Failed to load automations');
      setList([]);
    }
  }, []);

  useEffect(() => { if (canAdminWorkspace) load(); }, [canAdminWorkspace, load]);

  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };
  const onDeleted = (id) => setList(cur => (cur || []).filter(a => a.id !== id));
  const onStateChange = (id, patch) =>
    setList(cur => (cur || []).map(a => (a.id === id ? { ...a, ...patch } : a)));

  // T2636: the address must not keep ?open= after closing, or a reload opens the editor again.
  const closeEditor = () => {
    setEditorId(null);
    if (params.has('open')) setParams(p => { p.delete('open'); return p; }, { replace: true });
    load();
  };

  async function newAutomation() {
    setCreating(true); setErr(null);
    try {
      const wf = await apiPost('/api/automations', { name: 'New automation' });
      await load();
      if (wf?.id != null) setEditorId(wf.id);
    } catch (e) {
      setErr(e?.message || 'Could not create automation');
    } finally {
      setCreating(false);
    }
  }

  if (!canAdminWorkspace) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center text-fg-faint">
        <Zap size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners and designers.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        {/* header */}
        <div className="flex items-center gap-2">
          <Zap size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold text-fg">Automations</h1>
          {Array.isArray(list) && list.length > 0 && (
            <span className="text-sm text-fg-faint">{`\u00b7 ${list.length}`}</span>
          )}
          <div className="flex-1" />
          <button onClick={refresh} disabled={refreshing || list === null}
            className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg-2 disabled:opacity-50">
            <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} /> Refresh
          </button>
          <button onClick={() => setGenOpen(true)}
            className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2">
            <Sparkles size={14} style={{ color: ACCENT }} /> Generate with AI
          </button>
          <button onClick={newAutomation} disabled={creating}
            className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg text-accent-fg disabled:opacity-50"
            style={{ background: ACCENT }}>
            {creating ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} New automation
          </button>
        </div>

        <p className="text-sm text-fg-faint -mt-1">
          Build simple automations over your data — when a row changes, fire a
          webhook or run on a schedule. The engine runs in Baserow.
        </p>

        {/* loading */}
        {list === null && (
          <div className="flex items-center gap-2 text-sm text-fg-faint py-10 justify-center">
            <Loader2 size={14} className="animate-spin" /> Loading automations…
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
        {Array.isArray(list) && list.length === 0 && !err && (
          <div className="flex flex-col items-center justify-center gap-3 py-14 text-center text-fg-faint rounded-xl border border-dashed border-line">
            <Zap size={32} style={{ opacity: 0.3, color: ACCENT }} />
            <div className="space-y-1">
              <p className="text-sm font-medium text-fg-2">No automations yet</p>
              <p className="text-xs max-w-sm">
                Create one with “New automation”, or build it directly in this
                workspace's Baserow automation app — both show up here.
              </p>
            </div>
          </div>
        )}

        {/* list */}
        {Array.isArray(list) && list.length > 0 && (
          <div className="space-y-2">
            {list.map(a => (
              <AutomationRow key={a.id} auto={a} onDeleted={onDeleted} onEdit={setEditorId}
                onHistory={setHistoryAuto} onStateChange={onStateChange} />
            ))}
          </div>
        )}
      </div>

      {/* editor */}
      {editorId != null && (
        <AutomationEditor workflowId={editorId} onClose={closeEditor} onSaved={load} />
      )}

      {/* NL -> automation generator (T21 S3): the accepted spec is materialized
          as a draft, then reviewed in the same editor before an explicit Publish. */}
      {genOpen && (
        <GenerateDialog onClose={() => setGenOpen(false)}
          onCreated={async (id) => { setGenOpen(false); await load(); setEditorId(id); }} />
      )}

      {/* run history */}
      {historyAuto && (
        <RunHistoryPanel auto={historyAuto} onClose={() => setHistoryAuto(null)} />
      )}
    </div>
  );
}
