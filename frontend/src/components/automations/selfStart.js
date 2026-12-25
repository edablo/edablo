// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/selfStart.js — T2623. Does this automation write what starts it?
//
// Measured on Baserow 2.4.1: "Rows are updated" plus a loop that updates rows of the same
// table starts the automation again for EVERY row it writes. Ten runs were working at the
// same time and some rows were done four times before Baserow's own rate limit stopped it.
// Not refused: a condition can end the circle, and only its author knows. Said in the
// editor, before it runs. Pure; covered by scripts/test_automation_new_steps.cjs.

// The sentence for the top of the editor, or null. `nodes` = [{id, type}], `drafts` by node id.
export function selfStart(trigger, draft, nodes, drafts) {
  const table = draft?.tableId == null ? null : String(draft.tableId);
  const type = String(trigger?.type || '');
  if (!table) return null;
  const mine = (nodes || []).map(n => ({ type: String(n.type || ''), d: drafts?.[n.id] }))
    .filter(x => x.d && (x.d.kind === 'row' || x.d.kind === 'batch') && String(x.d.tableId) === table);
  const does = (what) => mine.filter(x => x.type.includes(what + '_row'));
  if (type.includes('rows_created') && does('create').length) {
    return 'A step creates rows in the table this trigger watches, so the automation starts itself again for each new row.';
  }
  if (type.includes('rows_updated') && does('update').length) {
    return 'A step updates rows in the table this trigger watches, so the automation starts itself again for each row it writes, and rows can be done twice. '
      + 'Use “Watched fields change” and watch only fields that no step writes.';
  }
  if (type.includes('fields_updated')) {
    const watched = new Set((draft.fieldIds || []).map(Number));
    const writes = ({ d }) => d.kind === 'batch'
      ? [...String(d.rows?.text || '').matchAll(/field_(\d+)/g)].some(m => watched.has(Number(m[1])))
      : (d.mappings || []).some(m => m.enabled !== false && watched.has(Number(m.fieldId)));
    if (does('update').some(writes)) {
      return 'A step writes a field that this trigger watches, so the automation starts itself again for each row it writes.';
    }
  }
  return null;
}
