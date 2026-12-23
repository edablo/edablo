// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/TableSightNote.jsx -- T2561: said where the table is picked --
// some roles open this page and will not see the table.
//
// The designer sees every table (T2416), so nothing on their screen shows it. A note, not
// a block, and only for a page: silent when every role of the page sees the table. The
// owner opens "Who can see this table" from here; another designer only reads.
import { useContext, useEffect, useState } from 'react';
import { Lock } from 'lucide-react';
import { apiGet } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { PageIdContext } from '../../context/PageIdContext';
import { HelpTip } from '../../help/HelpText';
import { openTableAccessDialog, useTableAccess } from '../../state/tableAccess';
import { isRealOwner, permsOf } from '../../utils/roles';
import { rolesWithoutTable, whoSees, widgetTables } from '../../utils/widgetTables';
import { useTables } from './PanelPrimitives';

export default function TableSightNote({ type, config, widget }) {
  const pageId = useContext(PageIdContext);
  const { user } = useAuth();
  const isOwner = isRealOwner(user);
  const saved = useTableAccess().tables;   // a change made in the dialog: ask again
  const [sight, setSight] = useState(null);
  useEffect(() => {
    if (!pageId) return undefined;
    let alive = true;
    apiGet('/api/interface/table-sight?pageId=' + encodeURIComponent(pageId), { noOfflineReport: true })
      .then((r) => { if (alive) setSight(r); })
      .catch(() => { /* information only: without it the setup works as before */ });
    return () => { alive = false; };
  }, [pageId, saved]);
  const tableOpts = useTables();
  if (!sight) return null;
  const rows = widgetTables(type, config)
    .map((id) => ({ id, allowed: sight.tables?.[id],
                    missing: rolesWithoutTable({ pageRoles: sight.pageRoles, allowed: sight.tables?.[id], perms: permsOf(widget) }) }))
    .filter((r) => r.missing.length);
  if (!rows.length) return null;
  const label = (r) => sight.roleLabels?.[r] || r;
  return (
    <div data-table-sight className="rounded-lg bg-warn-bg px-2.5 py-2 text-2xs text-fg-2 leading-snug space-y-1.5">
      {rows.map((r) => {
        const title = tableOpts.find((o) => String(o.value) === r.id)?.label;
        return (
          <div key={r.id}>
            <div className="flex items-start gap-1.5">
              <Lock size={12} className="shrink-0 mt-0.5 text-warn" />
              <span className="min-w-0 break-words">
                <span className="font-semibold text-warn">{whoSees(r.allowed, sight.roleLabels, rows.length > 1 && title ? `"${title}"` : 'this table')}</span>
                {' '}This page is also open to: {r.missing.map(label).join(', ')}. They will read “You have no access to this table”.
                {!isOwner && ' Ask the owner to open it.'}
              </span>
              <HelpTip id="table.sightNote" />
            </div>
            {isOwner && (
              <button type="button" onClick={() => openTableAccessDialog({ id: Number(r.id), title })}
                className="ml-[18px] mt-1 px-2 py-0.5 rounded-lg border border-line bg-surface text-fg-2 hover:bg-surface-2">
                Who can see this table
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
