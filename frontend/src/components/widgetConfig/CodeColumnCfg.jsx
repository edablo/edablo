// SPDX-License-Identifier: AGPL-3.0-or-later
import { BR_FIELD_TYPE_MAP } from '../table/columnHelpers';
import { codeKindOf, codeColumnSupported, CODE_KINDS } from '../../utils/codeColumn';
import { selectCls } from '../fieldDensity';
import { HelpNote } from '../../help/HelpText';   // T1530 DoD p.15: the chapter explains itself

/**
 * T1530: "draw this column's value as a QR code", as its own chapter.
 *
 * Shown for EVERY column and DISABLED WITH A REASON where it cannot work --
 * DESIGN_style / T1123: a setup section the host cannot use is present and greyed,
 * never silently absent and never silently inert.
 *
 * It was measured inert first, which is why the rule matters here: set on a
 * Location column the branch fired and returned 'qr', and the cell still drew
 * plain text, because TableBody paints Location with its own component that never
 * consults the column definition. Nothing errored and nothing showed.
 *
 * The list of such types is NOT written here. `codeColumnSupported` derives it
 * from what TableBody actually dispatches, and a harness reddens when a fifth
 * renderer appears -- a hand-copied list is correct on the day it is written.
 *
 * It is a CHOICE OF SYMBOLOGY, not a switch. `6411f350` taught the server to draw
 * Code 128 and EAN-13 beside QR, and for two days nothing in the panel could ask
 * for either: the chapter wrote 'qr' or nothing. A capability that ships with no
 * way to reach it is the same silent inertness this chapter exists to prevent,
 * one level up -- the option was not greyed out, it was absent.
 */
// The label a reader recognises on a printer or a scanner box, not the wire value.
const CODE_LABELS = { qr: 'QR code', code128: 'Code 128', ean13: 'EAN-13' };

export default function CodeColumnCfg({ uidt, colData, fieldSchema, SectionLabel, Divider, onColPatch }) {
  const editorType = BR_FIELD_TYPE_MAP[uidt] ?? 'text';
  const can = codeColumnSupported({ editorType, schema: fieldSchema || {} });
  const kind = codeKindOf(colData || {});
  const why = can ? '' : 'This column type draws its own cell, so a code cannot replace it';
  return (
    <>
      <Divider />
      <div className="space-y-1.5">
        <SectionLabel>Code</SectionLabel>
        <HelpNote id="columns.codeAs" />
        <label className="flex items-center justify-between gap-2 text-xs text-fg-2">
          <span>Draw the value as</span>
          <select value={kind || ''} disabled={!can} title={why} data-tap
            className={selectCls('inline', 'text-fg-2')}
            onChange={(e) => onColPatch({ codeAs: e.target.value || undefined })}>
            <option value="">Plain value</option>
            {CODE_KINDS.map((k) => <option key={k} value={k}>{CODE_LABELS[k]}</option>)}
          </select>
        </label>
        {kind === 'ean13' && (
          // EAN-13 is the one symbology that refuses most inputs, and it refuses
          // them per ROW rather than here -- the config cannot see the data. Say
          // the rule where the choice is made, so a column of dashes reads as a
          // wrong column rather than a broken panel.
          <div className="text-2xs text-fg-faint">
            EAN-13 encodes 12 digits (the 13th is the check digit, computed or verified).
            Rows whose value is not that say why in the cell.
          </div>
        )}
      </div>
    </>
  );
}
