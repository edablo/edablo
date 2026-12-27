// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiPageHistoryStrip.jsx -- T2073 (AI Builder E): "this page was changed by AI".
//
// Epic T2068 invariant 4: every AI change is in the page's history with a
// one-click undo, and the history says it was AI and at whose request. The
// page editor's own history (hooks/usePageHistory) is in-memory and per tab --
// an AI proposal applied yesterday, or from the connector, is not in it. So the
// durable entry is the panel.ai_proposals row itself, and this strip shows the
// applied ones that touched THIS page: "AI (connector piotr) at the request of
// piotr — applied proposal #prp_… · Undo · Details".
//
// WHY IN Layout AND NOT InterfacePage: InterfacePage's component sits on the
// function-size ratchet (backend/scripts/function_size_baseline.txt), so one
// more line there fails the gate. Layout already knows the route and the user;
// the page id is the first path segment of a page route, the same key
// InterfacePage reads from the '*' route.
//
// Designer only (canEditInterface): in Live the strip is chrome a reader has no
// use for, and Undo writes the draft.
//
// Undo goes through state/aiProposalActions.undoStored -- the same stored
// inverses the review page and the connector run. A page edited by hand after
// the proposal answers 409 there and the strip SAYS so; nothing is overwritten.
import { useCallback, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Sparkles, Undo2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { getProposal, listProposals, rowsOf } from '../api/aiBuilder';
import { canEditInterface } from '../utils/roles';
import { whoLine, fmtWhen } from './AiProposalBits';
import { showToast } from '../utils/toast';
import { ACCENT } from '../constants';

// First path segment of a PAGE route; null on the app's own routes.
const NON_PAGE = new Set(['', 'workspace', 'ai-proposals', 'login', 'invite', 'f']);
export function pageIdFromPath(pathname) {
  const seg = String(pathname || '').replace(/^\/+/, '').split('/')[0];
  const id = decodeURIComponent(seg || '');
  return NON_PAGE.has(id) ? null : id;
}

export default function AiPageHistoryStrip() {
  const { user } = useAuth();
  const { previewMode } = usePreview() || {};
  const loc = useLocation();
  const pageId = pageIdFromPath(loc.pathname);
  const on = !!pageId && canEditInterface(user, previewMode);
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const load = useCallback(async () => {
    if (!on) { setRows([]); return; }
    try {
      const all = rowsOf(await listProposals({ status: 'applied', limit: 50 }));
      setRows(all.filter(r => Array.isArray(r.page_ids) && r.page_ids.map(String).includes(String(pageId))));
    } catch {
      setRows([]);   // no backend / no access: there is simply no strip
    }
  }, [on, pageId]);
  useEffect(() => { setMsg(''); load(); }, [load]);

  if (!on || !rows.length) return null;
  const latest = rows[0];

  async function undo() {
    setBusy(true); setMsg('');
    try {
      // T2647: the undo machinery (85 KB) comes with the click, not with every page.
      const [full, { undoStored }] = await Promise.all([getProposal(latest.id), import('../state/aiProposalActions')]);
      const r = await undoStored(full);
      if (r.ok && !r.message) {
        showToast('AI change undone', 'success');
        // The page holds its config in state; re-read it from the restored draft
        // rather than risk the next autosave writing the pre-undo copy back.
        window.location.reload();
        return;
      }
      setMsg(r.message);
      await load();
    } catch (e) {
      setMsg(e?.message || 'Undo failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div data-ai-page-history={pageId} data-toolbar="1" role="status"
         className="flex-shrink-0 px-4 py-1.5 text-xs text-fg-2 border-b border-line flex items-center gap-2 flex-wrap min-w-0">
      <Sparkles size={12} style={{ color: ACCENT, flexShrink: 0 }} />
      <span className="min-w-0" style={{ overflowWrap: 'anywhere' }}>
        {whoLine(latest)} — applied proposal #{latest.id}{latest.status_at ? ` · ${fmtWhen(latest.status_at)}` : ''}
        {rows.length > 1 ? ` (+${rows.length - 1} earlier)` : ''}
      </span>
      <button type="button" onClick={undo} disabled={busy}
              className="inline-flex items-center gap-1 font-semibold"
              style={{ color: ACCENT, opacity: busy ? 0.55 : 1, cursor: busy ? 'not-allowed' : 'pointer' }}>
        <Undo2 size={12} /> {busy ? 'Undoing…' : 'Undo'}
      </button>
      <Link to={`/ai-proposals/${encodeURIComponent(latest.id)}`} className="text-fg-muted underline">Details</Link>
      {msg && <span className="w-full" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{msg}</span>}
    </div>
  );
}
