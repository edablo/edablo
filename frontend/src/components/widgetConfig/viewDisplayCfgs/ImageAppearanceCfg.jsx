// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ImageAppearanceCfg.jsx
// T1053 S7: how the image is DRAWN, split out of the source picker.
//
// Fit and Align sat in ImageDisplayCfg, which T1048 S3 moved wholesale into the
// Data tab because the picker (upload / URL / alt) is this widget's data. That
// left two presentation controls filed under "Data Source", which is the same
// category error one level down. They belong here.
import { F, Seg, IcoBtn, Ico } from "../PanelPrimitives";
import { HelpTip } from '../../../help/HelpText';   // T1442: an entry nobody can reach is not help

const ALIGNS = [
  { v: 'left',   ico: Ico.alignL, t: 'Left' },
  { v: 'center', ico: Ico.alignC, t: 'Centre' },
  { v: 'right',  ico: Ico.alignR, t: 'Right' },
];

function ImageAppearanceCfg({ c, ch }) {
  return (
    <div className="space-y-3">
      <F label={<>Fit<HelpTip id="image.fit" /></>}>
        <Seg value={c.fit ?? 'contain'} onChange={v=>ch({fit:v})} options={[{value:'contain',label:'Contain'},{value:'cover',label:'Cover'}]}/>
      </F>
      <F label={<>Align<HelpTip id="image.align" /></>}>
        <div className="flex items-center gap-0.5">
          {ALIGNS.map(a=>(<IcoBtn key={a.v} ico={a.ico} active={(c.align??'center')===a.v} onClick={()=>ch({align:a.v})} title={a.t} sq/>))}
        </div>
      </F>
    </div>
  );
}

export default ImageAppearanceCfg;
