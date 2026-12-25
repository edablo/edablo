// SPDX-License-Identifier: AGPL-3.0-or-later
// A press outside the open cell editor closes it (useTableEditing decides how).
//
// T2587: the fill handle stops its mousedown, so it never reached the listener
// below. The editor stayed open and focused through the whole drag, and the next
// Ctrl+Z went to its input instead of taking the fill back. Grabbing a handle is
// a press outside the editor too -- heard in the CAPTURE phase, before the stop.
export function listenOutsideCellEditor(doc, finish) {
  const outside = e => {
    if (e.target.closest('[data-cell-editor]')) return;
    if (e.target.closest('[data-portal]')) return; // calendar/dropdown portals - don't commit on click inside them
    finish();
  };
  // No portal test here: the table itself may stand inside one.
  const grab = e => { if (e.target.closest('[data-fill-handle]')) finish(); };
  doc.addEventListener('mousedown', outside);
  doc.addEventListener('mousedown', grab, true);
  return () => {
    doc.removeEventListener('mousedown', outside);
    doc.removeEventListener('mousedown', grab, true);
  };
}
