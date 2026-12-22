// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scanner/Config.jsx -- T1303: the scanner's Data tab.
// Table, the field a code is matched against (text-like or number), the pin
// label, what happens on a hit, whether a miss may append a row, and whether
// the camera starts with the page.
import { useBrMeta } from '../../hooks/useBrMeta';
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup, ToggleRow as Toggle, RolePicker } from '../../components/widgetConfig/PanelPrimitives';
import { HelpNote } from '../../help/HelpText';   // T1349: registry help on the load-bearing settings
import { F } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven
import Slot2FieldsCfg from '../../components/widgetConfig/viewDisplayCfgs/Slot2FieldsCfg';
import { labelFieldOptions } from '../../components/widgetConfig/labelFieldOptions';

function S({ v, o, opts = [] }) {
  return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />;
}

// A code lives in a text-like or a numeric column; anything else cannot be
// compared with "equal" the way a scanner needs.
const CODE_UIDTS = new Set(['SingleLineText', 'LongText', 'Text', 'Number', 'Decimal', 'Formula', 'Email', 'URL', 'PhoneNumber', 'AutoNumber', 'UUID']);
const ON_HIT = [
  { value: 'card', label: 'Show the record with an Open button' },
  { value: 'open', label: 'Open the record straight away' },
];

// T1777: the pin label is PRESENTATION -- it decides what a hit reads as, not
// which rows exist. Exported so viewDisplayCfgs/ScannerDisplayCfg renders it in
// the Display chapter; the Data chapter keeps the table and the code field,
// which together define the LOOKUP.
export function ScannerLabelCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  if (!c.tableId) return <p className="text-xs text-fg-faint">Pick a table in the Data chapter first.</p>;
  return (
    <>
      <F label="Record label" children={<S v={c.labelFieldId} o={v => ch({ labelFieldId: v })} opts={labelFieldOptions(fields)} />} />
      {/* T2311: "scan the product -> see its price" -- the card list editor, not a second one */}
      <Slot2FieldsCfg label="Fields shown on a hit" emptyText="No fields. A hit shows only the record label." help="scanner.hitFields"
        fields={fields} loaded={fields.length > 0} value={c.hitFields} onChange={next => ch({ hitFields: next })} />
    </>
  );
}

// T1777: "On a hit" is literally what happens AFTER a scan, so it belongs in
// Interactions -- it was the clearest single case in the whole Setup review.
// Exported whole, role picker and help note included: splitting it would put the
// add-row toggle away from the role that gates it, and those two are one control
// in two halves (see the comment inside).
export function ScannerOnHitCfg({ c, ch }) {
  return (
    <SetupGroup label="On a hit">
      <F label="When one record matches" children={<S v={c.onHit ?? 'card'} o={v => ch({ onHit: v })} opts={ON_HIT} />} />
      <Toggle label="Offer to add a row when nothing matches" on={c.allowAppend !== false} set={v => ch({ allowAppend: v })}
        aux={c.allowAppend !== false && <RolePicker title="Roles that can add the missing row" value={c.allowAddRowPerms}
          onChange={np => ch({ allowAddRowPerms: np, allowCreateRecordPerms: np })} />} />
      {c.allowAppend !== false && <HelpNote id="scanner.appendOnMiss" />}
      <Toggle label="Start the camera when the page opens" on={!!c.startOnLoad} set={v => ch({ startOnLoad: v })}
        hint="Otherwise the camera starts from the button; a USB scanner needs no camera at all." />
    </SetupGroup>
  );
}

export default function ScannerConfig({ c, ch }) {
  const { tableOpts, fields } = useBrMeta(c.tableId);
  const codeOpts = [{ value: '', label: '— select —' }, ...fields.filter(f => CODE_UIDTS.has(f.uidt)).map(f => ({ value: f.id, label: f.title }))];
  return (
    <div className="space-y-3">
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, codeFieldId: '', labelFieldId: '', hitFields: [] })} opts={tableOpts} />} />
      {c.tableId && (
        <F label="Code field" children={<S v={c.codeFieldId} o={v => ch({ codeFieldId: v })} opts={codeOpts} />} help="scanner.codeField" />
      )}
    </div>
  );
}
