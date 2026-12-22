// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/GridAppearanceCfg.jsx
// T1053 S10: how the grid is DRAWN. Row height sat in GridCfg, i.e. inside the
// Data tab next to the table picker and the page size -- the same category
// error the image widget had before S7, and the last entry left in the audit's
// "belongs in another tab" list.
//
// Verbatim move: same rh scale, same keys, same markup, so a grid configured
// before this change is pixel-identical after it.
import { F } from "../PanelPrimitives";
import GridChromeCfg from "./GridChromeCfg";
import { ROW_HEIGHT_DEFAULT } from '../../table/tableHelpers';   // T1389: unset means XS, in one place

const RH = [
  { v: '0', l: 'XS', s: '1 line'  },
  { v: '1', l: 'S',  s: '2 lines' },
  { v: '2', l: 'M',  s: '3 lines' },
  { v: '4', l: 'L',  s: '4 lines' },
];

function GridAppearanceCfg({ c, ch }) {
  return (
    <div className="space-y-3">
      <F label="Row height">
        <div className="text-2xs flex gap-1.5">
          {RH.map(r=>(
            <button key={r.v} onClick={()=>ch({rowHeight:parseInt(r.v)})}
              className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors flex flex-col items-center '+(String(c.rowHeight??ROW_HEIGHT_DEFAULT)===r.v?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>
              <span>{r.l}</span>
              <span style={{opacity:0.6,lineHeight:1,marginTop:2}}>{r.s}</span>
            </button>
          ))}
        </div>
      </F>
      <GridChromeCfg c={c} ch={ch}/>
    </div>
  );
}

export default GridAppearanceCfg;
