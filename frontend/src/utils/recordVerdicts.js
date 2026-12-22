// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordVerdicts.js -- T2242.
//
// The server answers every record-arm condition -- section `header.visibleWhen`
// (T1081) and button `visibleWhen` (T2001, key `btn:<buttonId>`) -- on the WHOLE
// row and ships the booleans in `_sectionRules`. Those verdicts WIN over the
// client's own evaluation (buttonCondition.js, RecordLayoutEngine.sectionCondition),
// so they must move whenever the record moves.
//
// Before T2242 they did not: RecordLayoutEngine lifted `_sectionRules` only in
// the initial load. Measured on northwind 2026-11-18 (Serwisy, PRJ.4920): the
// office changed "Status serwis" and the "Dodaj wydatek" button kept the answer
// from before the change until a page refresh. Two holes, both closed here:
//   - live sync (SSE echo of ANY write, own included) handed the refetched row to
//     setRecord as-is: the fresh verdicts rode inside the record as a bogus field
//     and `secRules` stayed stale -> liftVerdicts;
//   - an own write (commitField / Save) changes the record optimistically and
//     never asks the server again -> refreshVerdicts, a silent refetch that
//     replaces ONLY the verdicts (the record itself stays optimistic, so an
//     in-flight edit of another field is never reverted by this read).
// Pure on purpose (the fetcher is injected) so the test can load it without the
// api layer, and kept outside the engine, whose component is on its length cap.

export const VERDICTS_KEY = '_sectionRules';

// Splits a server row into {record without the verdicts} and pushes the verdicts
// to setSecRules. A row without the key means "no rule on this record" (the
// server omits an empty map), so the old verdicts are cleared, never kept.
export function liftVerdicts(rec, setSecRules) {
  if (!rec || typeof rec !== 'object') return rec;
  const { [VERDICTS_KEY]: verdicts, ...rest } = rec;
  setSecRules(verdicts && typeof verdicts === 'object' ? verdicts : null);
  return rest;
}

// `isCurrent` for refreshVerdicts, read from the engine's recordRef (a server row
// carries `id`). No id on screen -> nothing is "current" -> the answer is dropped.
export const rowIsShown = (recordRef) => (rowId) => {
  const id = recordRef?.current?.id;
  return id != null && String(id) === String(rowId);
};

// After an own write: ask the server for the row once more and take ONLY its
// verdicts. `isCurrent(rowId)` guards the no-remount row switch -- an answer
// for a row that is no longer on screen is dropped, never applied to the next
// one. Fail-silent: a lost read leaves the previous verdicts, which is exactly
// the pre-T2242 behaviour, and the next SSE echo converges anyway.
export function refreshVerdicts(fetchRecord, { tableId, rowId, pageId = null, widgetId = null }, isCurrent, setSecRules) {
  if (tableId == null || rowId == null) return Promise.resolve();
  return Promise.resolve()
    .then(() => fetchRecord(tableId, rowId, pageId, widgetId, { silent: true }))
    .then((rec) => {
      if (!rec || typeof rec !== 'object' || !isCurrent(rowId)) return;
      const v = rec[VERDICTS_KEY];
      setSecRules(v && typeof v === 'object' ? v : null);
    })
    .catch(() => {});
}
