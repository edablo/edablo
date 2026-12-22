// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Tree/Config.jsx -- T1308: table, self-link parent field, row content, open state.
// T1381: 'Label' + 'Second column' retired in favour of the shared card editor --
// the maintainer asked for several fields in a chosen order plus a preview image, which is
// exactly what a card definition already expresses. Legacy labelFieldId /
// extraFieldId keep working: the RENDERER falls back to them when no card is set,
// so existing trees need no migration.
import { useBrMeta } from '../../hooks/useBrMeta';
import { Select } from '../../components/FieldPrimitives';
import { F } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven
// T1388 S1: the card editor and the height controls are NOT here any more --
// they are appearance, and appearance lives in the View display chapter
// (viewDisplayCfgs/TreeDisplayCfg), the same place the List keeps its card.
// T1776 finished that move: the parent link and the open state went the same
// way, so this panel is the DATA chapter and holds the TABLE alone.
// T1391: 'Open a record with' moved to Interactions (same key, recordLayoutId).

function S({ v, o, opts = [] }) { return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />; }

// T1776: the Data chapter is the TABLE and nothing else. Parent field, On open
// and Show descendant counts used to live here AND, as a second independent
// editor, in TreeDisplayCfg's StructureCfg -- same three keys (parentFieldId,
// startOpen, showCounts), two implementations, and they had already drifted: one
// warned about a missing self-link in a `hint`, the other in a paragraph under
// the control. StructureCfg is the survivor and now renders for the widget too.
export default function TreeConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  return (
    <div className="space-y-3">
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, parentFieldId: '', slot1FieldId: '', slot2Fields: [], photoFieldId: '' })} opts={tableOpts} />} />
    </div>
  );
}
