// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/TreeDisplayCfg.jsx
// T1388 S1: the tree's "View display" chapter -- APPEARANCE, which T1381 had
// mistakenly parked under Data Source. Composed exactly like ListDisplayCfg
// (the shared card editor with the Auto/Fixed control inside it), plus the row
// height ladder the table uses.
//
// The row height is ONE number the tree derives everything from (T1387, the maintainer's
// model): labels are shown from 2 lines up, and the photo is as tall as the
// row (tableHelpers.PX_MAP). Nothing else to set.
import CardContentCfg from './CardContentCfg';
import { useBrMeta } from '../../../hooks/useBrMeta';   // T1373 S1
import { Select } from '../../FieldPrimitives';
import { SetupGroup } from '../PanelPrimitives';
import { HelpTip } from '../../../help/HelpText';
import HeightModeControl from '../HeightModeControl';
import RowHeightControl, { CARD_ROW_HEIGHT_DEFAULT } from '../RowHeightControl';
import { selfLinkFields } from './HierarchyCfg';   // T2085: one answer to "which field can be a parent"

const OPEN = [{ value: 'roots', label: 'First level open' }, { value: 'all', label: 'Everything open' }, { value: 'none', label: 'All closed' }];

// T1373 S1: as a VIEW of a data widget the tree has no Data chapter of its own (the widget
// owns table + filters), so the structure settings that widgets/Tree/Config.jsx keeps under
// Data live here instead. Same keys (parentFieldId, startOpen, showCounts), no migration.
function StructureCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  const selfLinks = selfLinkFields(fields, c.tableId);
  const opts = [{ value: '', label: '— select —' }, ...selfLinks.map(f => ({ value: f.id, label: f.title }))];
  return (
    <SetupGroup label="Structure">
      <div className="space-y-1">
        <label className="text-xs font-medium text-fg-faint uppercase tracking-wide">Parent field<HelpTip id="tree.parentField" /></label>
        <Select density="form" className="w-full" value={c.parentFieldId ?? ''} onChange={v => ch({ parentFieldId: v })} options={opts} />
        {!selfLinks.length && <p className="text-2xs text-fg-faint leading-relaxed">This table has no link to itself yet -- add one in Raw Data (link to the same table).</p>}
      </div>
      <div className="space-y-1">
        <label className="text-xs font-medium text-fg-faint uppercase tracking-wide">On open</label>
        <Select density="form" className="w-full" value={c.startOpen ?? 'roots'} onChange={v => ch({ startOpen: v })} options={OPEN} />
      </div>
      <label className="flex items-start gap-2 text-xs text-fg-2 cursor-pointer">
        <input type="checkbox" checked={c.showCounts !== false} onChange={e => ch({ showCounts: e.target.checked })} className="mt-0.5" />
        <span className="font-medium text-fg">Show descendant counts</span>
      </label>
    </SetupGroup>
  );
}

export default function TreeDisplayCfg({ c, ch, fullBleed = false, structure = false }) {
  return (
    <CardContentCfg c={c} ch={ch}>
      {structure && <StructureCfg c={c} ch={ch} />}
      <HeightModeControl c={c} ch={ch} defaultAuto fullBleed={fullBleed} />
      <RowHeightControl value={c.rowHeight ?? CARD_ROW_HEIGHT_DEFAULT} onChange={v => ch({ rowHeight: v })} />
    </CardContentCfg>
  );
}
