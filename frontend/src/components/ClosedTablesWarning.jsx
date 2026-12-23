// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ClosedTablesWarning.jsx -- T2561: in the Publish window, the tables on the
// pages of this publish that some roles of those pages cannot see.
//
// A warning, not a block: a table may be closed on purpose. The owner opens it for the
// roles named here with one click, or picks roles in "Who can see this table"; another
// designer reads whom to ask. Table access works at once, it does not wait for Publish.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Loader2, Lock } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { HelpTip } from '../help/HelpText';
import { loadTableAccess, openTableAccessDialog, saveTableAccess, useTableAccess } from '../state/tableAccess';
import { isRealOwner } from '../utils/roles';
import { showToast } from '../utils/toast';
import { whoSees } from '../utils/widgetTables';

const BTN = 'px-2 py-0.5 rounded-lg border border-line bg-surface text-fg-2 hover:bg-surface-2 disabled:opacity-60';

/** One entry per table: every role that misses it, and the pages where it does. */
function byTable(pages) {
  const out = new Map();
  for (const p of pages) for (const t of p.tables) {
    const e = out.get(t.id) ?? { ...t, missing: [], pages: [] };
    e.missing = [...new Set([...e.missing, ...t.missing])];
    e.pages.push({ id: p.id, label: p.label, missing: t.missing });
    out.set(t.id, e);
  }
  return [...out.values()];
}

export default function ClosedTablesWarning({ data, onChanged }) {
  const { user } = useAuth();
  const isOwner = isRealOwner(user);
  const [busy, setBusy] = useState(null);
  const tables = useMemo(() => byTable(data?.pages ?? []), [data]);
  // The list changed, here or in the dialog above this window: ask the server again.
  const saved = useTableAccess().tables;
  const seen = useRef(saved);
  useEffect(() => { if (seen.current !== saved) { seen.current = saved; onChanged(true); } }, [saved, onChanged]);
  if (data?.unknown) return (
    <div className="mb-3 rounded-lg bg-warn-bg px-2.5 py-2 text-2xs text-fg-2 leading-snug">
      The panel could not check which roles see the tables on these pages. You can still publish.
    </div>
  );
  if (!tables.length) return null;
  const label = (r) => data.roleLabels?.[r] || r;

  const allow = async (t) => {
    setBusy(t.id);
    try {
      const now = (await loadTableAccess()).tables[String(t.id)];
      // Opened to everyone by somebody else meanwhile: a list would close it again.
      if (now?.length) await saveTableAccess(t.id, [...new Set([...now.filter((r) => r !== 'owner'), ...t.missing])]);
      showToast(`"${t.name}" is now visible to ${t.missing.map(label).join(', ')}`, 'success');
    } catch (e) {
      showToast(e?.message || 'Could not save table access', 'error');
    } finally { setBusy(null); }
  };

  return (
    <div data-closed-tables className="mb-3 rounded-lg bg-warn-bg px-2.5 py-2 text-2xs text-fg-2 leading-snug">
      <div className="flex items-center gap-1.5 font-semibold text-warn mb-1">
        <Lock size={12} />
        {`${tables.length} ${tables.length === 1 ? 'table is' : 'tables are'} closed to people who open these pages`}
        <HelpTip id="publish.closedTables" />
      </div>
      <div className="mb-1.5">
        They will read &ldquo;You have no access to this table&rdquo;. You can still publish.
        {!isOwner && ' Only the owner can open a table: ask them.'}
      </div>
      {tables.map((t) => (
        <div key={t.id} data-closed-table={t.id} className="mt-1.5 break-words">
          <div><span className="font-medium text-fg">{t.name}</span> — {whoSees(t.allowed, data.roleLabels, 'it')}</div>
          {t.pages.map((p) => <div key={p.id}>Page {p.label}: closed to {p.missing.map(label).join(', ')}</div>)}
          {isOwner && (
            <div className="mt-1 flex flex-wrap gap-1.5">
              <button type="button" disabled={busy != null} onClick={() => allow(t)} className={BTN + ' inline-flex items-center gap-1'}>
                {busy === t.id && <Loader2 size={12} className="animate-spin" />}
                Let {t.missing.length > 3 ? `these ${t.missing.length} roles` : t.missing.map(label).join(', ')} see it
              </button>
              <button type="button" disabled={busy != null} onClick={() => openTableAccessDialog({ id: t.id, title: t.name })} className={BTN}>
                Choose roles…
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
