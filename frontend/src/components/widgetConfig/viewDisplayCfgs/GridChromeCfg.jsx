// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/GridChromeCfg.jsx
// T1140: row numbers and grid lines are how the grid is DRAWN, so they belong to
// View display -- "PRESENTATION ONLY", the rule T1053 wrote for this slot. They
// sat in Interactions instead, and Row numbers sat there under the ROW
// OPERATIONS heading, next to Add row and Delete rows, without adding any
// operation at all.
//
// The test is mechanical, not taste: does the key appear in OP_PERM_KEYS (utils/roles)
// (widgets/ViewRouter.jsx)? Every other row of the Interactions tab does, and is
// forced off for a viewer whose roles its perms exclude. These three carry no
// permKey, because a viewer never performs them -- which is also why they were
// hand-rolled <label> rows rather than renderOpRow: that renderer reserves a
// slot for the role badge, and these had nothing to put in it. Note the
// neighbour that fails the eye test but passes this one: Summary footer looks
// just as decorative and IS listed in OP_PERM_KEYS, so it stays where it is.
//
// ONE component, mounted twice -- GridAppearanceCfg (widgetType 'grid') and
// TableDisplayCfg (table views: flat, enveloped, linked). InteractionsTab served
// both hosts from a single branch (vt === 'table' || vt === 'grid'), so both keep
// the controls. A copy in each file would be the T861 trap, where duplicated
// chrome hid the fact that one of the copies had stopped doing anything.
//
// Verbatim move: same keys, same `!== false` reads (undefined = ON), same
// markup, so a grid configured before this change renders identically after it.
// The defaults live on in constants.js DEFAULT_TABLE_TYPECONFIG -- that block
// holds VALUES, not a location, and is untouched.
import { SetupGroup, Toggle } from '../PanelPrimitives';
import { inputCls } from '../../FieldPrimitives';
import { Hash, Rows3, Columns3, Pin } from 'lucide-react';
import { normFrozenCols, MAX_DESIGN_FROZEN } from '../../table/useColumnFreeze';   // T1941

const GRID_CHROME_ROWS = [
  { key: 'showLeadCol', Icon: Hash,     label: 'Row numbers' },
  { key: 'gridLinesH',  Icon: Rows3,    label: 'Horizontal lines' },
  { key: 'gridLinesV',  Icon: Columns3, label: 'Vertical lines' },
];

function GridChromeCfg({ c, ch }) {
  return (
    <SetupGroup label="Grid">
      <div className="flex flex-col gap-0">
        {GRID_CHROME_ROWS.map(({ key, Icon, label }) => (
          <label key={key} className="flex items-center justify-between py-1.5 cursor-pointer select-none border-b border-line last:border-0">
            <div className="flex items-center gap-2 text-xs text-fg-2"><span className="text-fg-faint"><Icon size={14}/></span>{label}</div>
            <Toggle checked={c[key] !== false} onChange={v=>ch({ [key]: v })}/>
          </label>
        ))}
        {/* T1941 (the maintainer 2026-10-20): pin the first N visible columns while the rest
            scrolls sideways -- for every reader, desktop and phone. 0 keeps today's
            behaviour (the first column pins on narrow screens only). */}
        <div className="flex items-center justify-between gap-2 py-1.5 select-none">
          <div className="flex items-center gap-2 text-xs text-fg-2"><span className="text-fg-faint"><Pin size={14}/></span>Freeze columns</div>
          {/* Also set from any column header ("Freeze up to here") -- same value. */}
          <input type="number" min={0} max={MAX_DESIGN_FROZEN} step={1} aria-label="Frozen columns"
            value={normFrozenCols(c.frozenCols)} onChange={e=>ch({ frozenCols: normFrozenCols(e.target.value) || undefined })}
            className={inputCls('inline', 'w-16 text-right')}/>
        </div>
      </div>
    </SetupGroup>
  );
}

export default GridChromeCfg;
