// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/HierarchyCfg.jsx -- T2085: a table view
// drawn as a tree (rows nested under the row their self-link points at). One
// setting: which self-link is the parent. Off = a plain table, exactly as before.
//
// `selfLinkFields` is the ONE answer to "which fields can be a parent" -- the
// Tree view's Structure group asks the same question and reads it from here.
import { useBrMeta } from '../../../hooks/useBrMeta';
import { Select } from '../../FieldPrimitives';
import { SetupGroup } from '../PanelPrimitives';

export const selfLinkFields = (fields, tableId) => (fields ?? []).filter(f => f.uidt === 'LinkToAnotherRecord'
  && (f.link_row_table_id == null || String(f.link_row_table_id) === String(tableId)));

const LEAD_OPTS = [
  { value: 'level', label: 'Level number (1, 2, 3)' },
  { value: 'letter', label: 'Level letter (A, B, C)' },
  { value: 'outline', label: 'Outline number (2.1.3)' },
  { value: 'none', label: 'Nothing -- chevron and colour only' },
];

export default function HierarchyCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  const links = selfLinkFields(fields, c.tableId);
  const opts = [{ value: '', label: 'Off — plain table' }, ...links.map(f => ({ value: f.id, label: f.title }))];
  const pid = c.hierarchy?.parentFieldId ?? '';
  const grouped = Array.isArray(c.grouping) && c.grouping.length > 0;   // grouping wins in the grid (useRenderItems)
  return (
    <SetupGroup label="Hierarchy" help="table.hierarchy">
      <div className="space-y-1">
        <label className="text-xs font-medium text-fg-faint uppercase tracking-wide">Parent field</label>
        <Select density="form" className="w-full" value={pid} options={opts}
          onChange={v => ch({ hierarchy: v ? { ...(c.hierarchy ?? {}), parentFieldId: v } : undefined })} />
        <p className="text-2xs text-fg-faint leading-relaxed">
          {links.length
            ? 'Rows nest under the row this link points at. Columns stay aligned; the level shows as an indent in the first column. Grouping, when on, takes precedence.'
            : 'This table has no link to itself yet -- add one in Raw Data (link to the same table).'}
        </p>
        {pid && (
          <>
            <label className="text-xs font-medium text-fg-faint uppercase tracking-wide block pt-2">Lead column</label>
            <Select density="form" className="w-full" value={c.hierarchy?.lead ?? 'level'} options={LEAD_OPTS}
              onChange={v => ch({ hierarchy: { ...(c.hierarchy ?? {}), lead: v } })} />
          </>
        )}
        {pid && grouped && (
          <p className="text-2xs leading-relaxed rounded-lg border border-line bg-surface-2 px-2 py-1 text-fg-2">
            Grouping is on for this view, and grouping takes precedence -- switch grouping off (Grouping tab) to see the hierarchy.
          </p>
        )}
      </div>
    </SetupGroup>
  );
}
