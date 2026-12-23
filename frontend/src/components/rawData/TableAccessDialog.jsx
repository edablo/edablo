// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TableAccessDialog.jsx -- T2139: "Who can see this table".
//
// Two faces of one answer:
//   * EDIT one table (opened from the table's menu / right-click in Workspace >
//     Databases): Everyone, or only the ticked roles. The owner is always in.
//   * OVERVIEW (the shield button above the table list): every table with its
//     roles on one screen, so "who sees what" is answered without opening tables
//     one by one -- the maintainer's ask on 2026-11-03 ("jednym kliknieciem widziec, gdzie
//     jaka tabela dla kogo jest udostepniona"). A row opens the editor.
//
// What the setting DOES is enforced on the server (backend/table_access.py): a
// role outside the list cannot read the table in the panel, through a link
// field (it shows "No access", never the record name) or through the assistant,
// and fields added to the table later inherit it.
import { useEffect, useMemo, useState } from 'react';
import portal from '../../utils/portal';
import { Shield, ShieldCheck, Lock, X, ChevronLeft } from 'lucide-react';
import { HelpTip } from '../../help/HelpText';   // T2151
import { ACCENT } from '../../constants';
import useEscapeKey from '../../hooks/useEscapeKey';
import { showToast } from '../../utils/toast';
import { collatorCompare } from '../../utils/sortingFns';
import { EMPTY_LIST } from '../../utils/stableEmpty';
import { useTableAccess, loadTableAccess, saveTableAccess, roleLabel, openTableAccessDialog } from '../../state/tableAccess';

// The shield above the Workspace table list: loads the owner's map (it feeds
// the lock badge on every row) and opens the all-tables overview.
export function TableAccessButton({ tables }) {
  // T2533: again whenever the list is refetched -- a new or duplicated table is born
  // "Owner only", and the map loaded before it does not know it.
  useEffect(() => { loadTableAccess().catch(() => { /* badges are information, not a gate */ }); }, [tables]);
  return (
    <button
      onClick={() => openTableAccessDialog(null, tables)}
      title="Table access — which roles see which table"
      data-testid="table-access-overview"
      className="flex-shrink-0 p-1.5 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-2 transition-colors">
      <Shield size={14} />
    </button>
  );
}

function RoleChips({ st, roles }) {
  if (!roles || !roles.length) return <span className="text-xs text-fg-faint">Everyone</span>;
  const shown = ['owner', ...roles.filter((r) => r !== 'owner')];
  return (
    <span className="flex flex-wrap gap-1">
      {shown.map((r) => (
        <span key={r} className="text-2xs px-1.5 py-0.5 rounded-lg border border-line text-fg-2 leading-tight">
          {roleLabel(st, r)}
        </span>
      ))}
    </span>
  );
}

function Choice({ on, pick, title, children }) {
  return (
    <label className="flex items-start gap-2 cursor-pointer">
      <input type="radio" name="table-access" checked={on} onChange={pick} className="mt-0.5" />
      <span><strong className="text-fg">{title}</strong>
        <span className="block text-xs text-fg-faint">{children}</span></span>
    </label>
  );
}

// `created` (T2561): the table was made a moment ago and the server already closed it, so
// the choice starts on the owner whatever the loaded map says, and leaving changes nothing.
function Editor({ st, table, created, onBack, onClose }) {
  const stored = st.tables[String(table.id)] || [];
  const some = stored.filter((r) => r !== 'owner');
  const [mode, setMode] = useState(created ? 'owner' : !stored.length ? 'all' : some.length ? 'roles' : 'owner');
  const [picked, setPicked] = useState(() => new Set(some));
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const chosen = mode === 'roles' ? [...picked] : [];
    const roles = mode === 'all' ? [] : chosen.length ? chosen : ['owner'];
    setBusy(true);
    try {
      await saveTableAccess(table.id, roles);
      showToast(`"${table.title}" is ` + (mode === 'all' ? 'visible to everyone' : chosen.length ? 'now visible only to the selected roles' : 'visible only to the owner'), 'success');
      if (onBack) onBack(); else onClose();
    } catch (e) {
      showToast(e?.message || 'Could not save table access', 'error');
    } finally { setBusy(false); }
  };

  const toggle = (r) => setPicked((s) => { const n = new Set(s); if (n.has(r)) n.delete(r); else n.add(r); return n; });

  return (
    <>
      <div className="px-5 py-4 space-y-3 text-sm text-fg-2">
        {created && (
          <p className="text-xs">Your new table is ready, and only the owner sees it. Who else needs it? You can change this at any time.</p>
        )}
        <Choice on={mode === 'owner'} pick={() => setMode('owner')} title="Only the owner">
          For now nobody else. On a page, other roles read &quot;You have no access to this table&quot; in its place.
        </Choice>
        <Choice on={mode === 'roles'} pick={() => setMode('roles')} title="Only these roles">
          Other roles cannot see this table anywhere: not in the panel, not through a link
          field (it shows &quot;No access&quot;, without the record name) and not in the assistant.
          New fields added to this table inherit it.
        </Choice>
        {mode === 'roles' && (
          <div className="ml-6 space-y-1.5">
            <label className="flex items-center gap-2 text-fg-faint">
              <input type="checkbox" checked disabled /> Owner <span className="text-2xs">(always)</span>
            </label>
            {st.roles.map((r) => (
              <label key={r} className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={picked.has(r)} onChange={() => toggle(r)} />
                {roleLabel(st, r)}
              </label>
            ))}
            {!st.roles.length && <p className="text-xs text-fg-faint">No roles are set up yet — only the owner will see it.</p>}
          </div>
        )}
        <Choice on={mode === 'all'} pick={() => setMode('all')} title="Everyone">
          Pages, cards and link fields decide what each role reaches.
        </Choice>
      </div>
      <div className="flex justify-end gap-2 px-5 py-3 border-t border-line">
        <button onClick={onBack || onClose} className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2">
          {onBack ? 'Back' : created ? 'Not now' : 'Cancel'}
        </button>
        <button onClick={save} disabled={busy}
          className="px-3 py-1.5 text-sm rounded-lg bg-accent text-accent-fg disabled:opacity-50">
          Save
        </button>
      </div>
    </>
  );
}

export default function TableAccessDialog({ table = null, tables = EMPTY_LIST, created = false, onClose }) {
  useEscapeKey(onClose);
  const st = useTableAccess();
  const [editing, setEditing] = useState(table);
  const [err, setErr] = useState('');
  // T2561: the editor starts from the list as it is now; a map loaded earlier may be older
  // than the table, and the choice would then start on "Everyone".
  const [fresh, setFresh] = useState(false);
  useEffect(() => { loadTableAccess().then(() => setFresh(true)).catch((e) => setErr(e?.message || 'Could not load table access')); }, []);

  const rows = useMemo(() => [...tables]
    .map((t) => ({ ...t, roles: st.tables[String(t.id)] || [] }))
    .sort((a, b) => (b.roles.length > 0) - (a.roles.length > 0) || collatorCompare(a.title || '', b.title || '')),
  [tables, st]);
  const nRestricted = rows.filter((r) => r.roles.length).length;

  return portal(
    <div className="fixed inset-0 z-dialog flex items-center justify-center bg-backdrop" onMouseDown={onClose}>
      <div className="w-[520px] max-w-overlay max-h-[80vh] flex flex-col rounded-2xl bg-surface shadow-modal overflow-hidden"
           onMouseDown={(e) => e.stopPropagation()} data-testid="table-access-dialog">
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="flex items-center gap-2 min-w-0">
            {editing && !table && (
              <button onClick={() => setEditing(null)} title="All tables" className="text-fg-faint hover:text-fg-2">
                <ChevronLeft size={18} />
              </button>
            )}
            <Shield size={18} style={{ color: ACCENT }} />
            <h2 className="text-sm font-semibold text-fg truncate">
              {editing ? <>Who can see <span className="text-fg-2">{editing.title}</span></> : 'Table access'}
            </h2>
            <HelpTip id="table.roleAccess" />
          </div>
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2"><X size={18} /></button>
        </div>
        {err ? <p className="px-5 py-4 text-sm text-danger">{err}</p>
          : !fresh ? <p className="px-5 py-4 text-sm text-fg-faint">Loading…</p>
          : editing ? <Editor key={editing.id} st={st} table={editing} created={created} onClose={onClose}
                              onBack={table ? null : () => setEditing(null)} />
          : (
            <div className="overflow-y-auto">
              <p className="px-5 pt-3 pb-2 text-xs text-fg-faint">
                {nRestricted ? `${nRestricted} of ${rows.length} tables are limited to selected roles.`
                             : 'Every table is visible to every role (pages and fields still decide the rest).'}
                {' '}Click a table to change it.
              </p>
              {rows.map((t) => (
                <button key={t.id} onClick={() => setEditing(t)} data-table-id={t.id}
                  className="w-full flex items-center gap-3 px-5 py-2 text-left hover:bg-surface-2 border-t border-line">
                  {t.roles.length ? <Lock size={14} className="flex-shrink-0" style={{ color: ACCENT }} />
                                  : <ShieldCheck size={14} className="flex-shrink-0 text-fg-faint" />}
                  <span className="text-sm text-fg-2 truncate flex-1 min-w-0">{t.title}</span>
                  <RoleChips st={st} roles={t.roles} />
                </button>
              ))}
            </div>
          )}
      </div>
    </div>
  );
}
