// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scanner/scanHit.js
// T2311: what a hit SHOWS besides its label -- the fields the designer picked
// ("scan the product -> see its price"). config.hitFields is the same cell shape
// every card uses ([{fieldId, label, ...progress}], Slot2FieldsCfg), so a value
// looks here as it does on a card and in the table (FieldValue + field_meta).
// Pure: resolving the cells and building the print state, testable without React.
import { cellText } from '../../utils/cellText';
import { fieldFormatter } from '../../utils/fieldTokenFormat';
import { fieldLabel } from '../../utils/fieldMeta';

/** The picked cells that exist in the schema THIS viewer was given, in setup
 *  order. A field that is deleted, or withheld from the viewer's role, is absent
 *  from the schema and therefore from the card -- never an empty named slot. */
export function hitCells(hitFields, schema) {
  if (!Array.isArray(hitFields)) return [];
  const byId = new Map((schema ?? []).map(f => [String(f.id), f]));
  return hitFields
    .map(cell => ({ cell, field: byId.get(String(cell?.fieldId)) }))
    .filter(c => c.field)
    .map(({ cell, field }) => ({ cell, field, label: cell.label ? cell.label : fieldLabel(field) }));
}

/** One value as TEXT (print): number / date / duration format of the field, else
 *  the shared plain-text projection. */
export function hitText(field, value) {
  if (value === null || value === undefined || value === '') return '';
  const plain = Array.isArray(value) ? cellText(value) : value;
  const fmt = fieldFormatter(field);
  return fmt && plain !== '' ? fmt(plain) : cellText(plain);
}

/** T1397: the camera is not paper -- the hit LOG is. What this widget shows is
 *  browser-only history: the codes this viewer scanned, in scan order, with what
 *  each one resolved to. It exists nowhere on the server and no query recomputes
 *  it, so unlike a data view the state IS the sub-object rather than a set of row
 *  ids for the server to re-fetch. The maintainer's rule for instruments, 2026-09-04:
 *  paper carries what is on screen -- the picked fields included (T2311).
 *
 *  Nothing scanned yet -> null, NOT an empty object: the painter then prints a
 *  placeholder saying so, instead of an empty sheet that reads like a scanning
 *  session which found nothing. */
export function scanPrintState({ hit, recent, codeField, cells }) {
  if (!hit && recent.length === 0) return null;
  return {
    kind: 'scanner',
    scanner: {
      codeLabel: codeField?.title || '',
      hit: hit ? {
        code: hit.code, count: (hit.rows || []).length,
        ...(cells.length ? {
          records: (hit.rows || []).filter(r => r.row).map(r => ({
            label: r.label,
            fields: cells.map(c => ({ label: c.label, text: hitText(c.field, r.row[c.field.title]) })),
          })),
        } : {}),
      } : null,
      recent: recent.map(r => ({
        code: r.code, status: r.status,
        rowId: r.rowId ?? null, label: r.label ?? '', at: r.at ?? null,
      })),
    },
  };
}
