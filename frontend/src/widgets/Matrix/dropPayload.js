// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Matrix/dropPayload.js
// T1569: what a two-axis drop WRITES, out of the component so a test can call it.
//
// Dropping a card in the matrix can move it along BOTH axes at once, and the
// payload is built axis by axis: only the axis that actually changed contributes
// a field, so a drop that shifts a card sideways does not rewrite the row field
// with the value it already had. Two things about that are worth a test rather
// than a reading:
//
//   * A DROP INTO THE SAME CELL WRITES NOTHING. Not "writes the same values" --
//     nothing at all, no request, no undo entry. That is the difference between
//     a no-op and a PATCH that looks like a no-op, and only the first leaves the
//     row's modified-at alone.
//   * THE UNDO ENTRIES ARE PER FIELD and carry the OLD value read from the row,
//     not from the on-screen position. A link axis stores ids, a select axis
//     stores the option text, and the two shapes are not interchangeable -- an
//     undo built from the wrong one restores a plausible, wrong value.

/**
 * @returns {{moved: boolean, payload: object, items: Array}}
 *   moved:false  -- same cell; payload and items are empty and nothing should be sent.
 */
export function dropPayload({ card, cellKey, rowF, colF, rowIsLink, tableId, none }) {
  const [toRow, toCol] = String(cellKey).split('|');
  if (toRow === card.rowKey && toCol === card.colKey) {
    return { moved: false, payload: {}, items: [] };
  }
  const payload = {}, items = [];
  const raw = card.raw || {};
  if (toRow !== card.rowKey) {
    const val = rowIsLink ? (toRow === none ? [] : [Number(toRow)]) : (toRow === none ? null : toRow);
    payload[rowF.title] = val;
    const old = raw[rowF.title];
    items.push({
      tableId, rowId: card.id, ft: rowF.title,
      oldVal: rowIsLink ? (Array.isArray(old) ? old.map(x => x?.id ?? x) : []) : (old ?? null),
      newVal: val,
    });
  }
  if (toCol !== card.colKey) {
    const val = toCol === none ? null : toCol;
    payload[colF.title] = val;
    items.push({ tableId, rowId: card.id, ft: colF.title, oldVal: raw[colF.title] ?? null, newVal: val });
  }
  return { moved: true, payload, items };
}
