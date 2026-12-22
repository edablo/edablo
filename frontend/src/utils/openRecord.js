// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/openRecord.js -- T1305: ONE way for a page widget to open a record.
// T1484: and now it BUILDS that open instead of sending it.
//
// Why the split. This file used to dispatch `edablo:open-record` itself, with
// `sourceDepth = 0` as a default parameter that none of its ten call sites ever
// passed. hooks/useOpenRecord dispatches the same event and STAMPS the real
// nesting depth, and its own docstring says why: "an unstamped open reads as
// page-level depth 0 and would truncate the very surface it came from".
// RecordHostStack does exactly that -- `kept = items.slice(0, depth)` -- so a
// zero wipes the stack. While these widgets were page-only that was harmless and
// even right. T1373 turned four of them (tree, scheduler, matrix, route map)
// into VIEW TYPES, which a linked widget renders INSIDE a record layout, and
// nobody came back to the dispatcher: clicking a node in a Tree view then closed
// the record it was rendered in. The rule was never broken -- the world it was
// true in changed.
//
// So: one dispatcher (the hook, which alone can read the depth), and this file
// keeps the part that has nothing to do with depth -- what a well-formed detail
// looks like, including the T1410 lesson below.

// The `detail` for an `edablo:open-record` event, or null when there is nothing to
// open. Unknown keys are PASSED THROUGH on purpose: RecordHostStack also reads
// `rowIds`/`rowIndex` (row-navigation context) from callers this builder never
// hears about by name.
export function openRecordDetail({
  tableId, rowId, pageId = null, widgetId = null, layoutId = null, sectionId = null, ...rest
} = {}) {
  if (tableId == null || rowId == null) return null;
  const detail = { ...rest, tableId: String(tableId), rowId: String(rowId) };
  if (pageId) detail.pageId = pageId;
  // T1410: widgetId is intent ON ITS OWN and must not ride on layoutId. It used
  // to be attached only inside the layout branch, so a widget whose designer had
  // picked no layout emitted {tableId, rowId} alone -- RecordHostStack dropped it
  // as undeclared and nothing opened, with no error and no URL change. Measured
  // on sandbox: a Scheduler block click sent exactly that.
  if (layoutId) detail.layoutId = layoutId;
  if (widgetId) detail.widgetId = widgetId;
  if (sectionId) detail.sectionId = sectionId;
  return detail;
}
