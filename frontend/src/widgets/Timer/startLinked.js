// SPDX-License-Identifier: AGPL-3.0-or-later
/* startLinked.js (T2742) -- when the clock starts, the record one works on moves on.
 *
 * RULE (config.linkStart): { fieldId, from, to } over the LINKED table: a single select that
 * holds `from` ('' = is empty) becomes `to`. Any other value stays: time added to a finished
 * task must not open it again.
 *
 * An ordinary row edit with the person's own rights. Whoever may not read or change the
 * record still gets a running clock: the time is the point, the status is the courtesy. */
import { getBrFields, getBrRecord, patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { currentValue } from '../../utils/cardActions';

export const linkStartOn = (rule) => !!(rule && rule.fieldId && rule.to);

export async function startLinked({ rule, linkF, id, pageId, wid }) {
  const tableId = linkF?.link_row_table_id;
  if (!linkStartOn(rule) || !tableId || !id) return false;
  try {
    const [res, row] = await Promise.all([getBrFields(tableId), getBrRecord(tableId, id, null, null, { silent: true })]);
    const field = (res?.fields ?? []).find((f) => String(f.id) === String(rule.fieldId));
    if (field?.uidt !== 'SingleSelect') return false;
    const was = currentValue(field, row);
    if ((was ?? '') !== (rule.from ?? '') || was === rule.to) return false;
    const write = (v) => patchBrRecord(tableId, id, { [field.title]: v }, pageId, wid);
    await write(rule.to);
    undoStore.recordAction({ label: rule.to, op: 'cell', undo: () => write(was), redo: () => write(rule.to) });
    return true;
  } catch { return false; }   // see above: never in the way of the clock
}
