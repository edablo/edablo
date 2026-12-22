// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/byDay.js
// T1804 S2. Rows in, one bucket per day out.
//
// WHY IT IS A MODULE. Cut out under check_file_size, like fetchFields.js in S1,
// and the seam is real rather than convenient: nothing in the widget reads HOW
// the map is built, only what it is. It closes over no React state -- every name
// it needs arrives as an argument -- which is exactly what lets
// test_calendar_spans.cjs and test_calendar_byday.cjs pull the real function out
// of this file instead of re-implementing it beside the assertions.
//
// TWO SUBJECTS, DELIBERATELY TOGETHER. Bucketing and the within-day sort look
// separable and are not: the sort runs over the finished buckets, and a row now
// appears in SEVERAL of them, so both halves have to agree on what a bucket is.
// Splitting them would put the loop that fills the map and the loop that orders
// it in two files that must be changed together -- the definition of a false
// seam.
//
// T273 is the sort rule and it is unchanged by the span work: events inside a
// day follow the view's Sort tab (`setupSort` from viewToFlat, entries
// {id:'field_XXXX', desc}); ties and the no-sort default fall back to the raw
// date-field string, so datetime events keep chronological order within a day.
import { asStr } from './constants';
// One collation for every label the user reads (T1090 S4) -- it lives in
// utils/, NOT in this directory's constants.
// ⚠ CORRECTION to what this comment said when it landed (T1804 S2). It claimed
// importing this from the wrong module "lints clean" and that the harness was
// what caught it. The first half is FALSE and the second is only what happened:
// `check_named_imports` inside edablo-lint catches it outright --
// "'collatorCompare' is not exported by './constants'", exit 1, measured by
// putting the bad import back. What actually happened is that the fast
// `npx eslint` step ran and edablo-lint did not, so the one gate built for this
// class never got a turn. The lesson is KL-682's shape, not a harness triumph:
// a partial gate run reads exactly like a pass.
import { collatorCompare } from '../../utils/sortingFns';
import { spanKeys } from './spans';

/**
 * @param rows        the loaded rows, or null while loading
 * @param dateTitle   column title of the date field (already resolved from its id)
 * @param endTitle    column title of the end field, or null when none is
 *                    configured -- the case every calendar is in today
 * @param setupSort   the view's Sort tab entries, as viewToFlat hands them over
 * @param titleOf     field id -> column title, for the sort entries
 * @param gridFrom    first day key the grid draws, or null for no clamp
 * @param gridTo      last  day key the grid draws, or null for no clamp
 *
 * A row is bucketed into EVERY day its [start, end] covers, not only its start
 * day. With no end field -- every calendar today -- spanKeys() returns the one
 * start key and this does literally what it did before the span work existed.
 *
 * The clamp is a COST decision, not a display one: the fetch window pads 92 days
 * on each side (WINDOW_PAD_DAYS), so an event running across a quarter would
 * otherwise fill buckets nothing ever reads. spanSeg() reports an event's TRUE
 * edges, so a run continuing past the page still draws as a continuation there
 * rather than appearing to end at the page break.
 */
export function buildByDay({ rows, dateTitle, endTitle, setupSort, titleOf, gridFrom = null, gridTo = null }) {
  const map = {};
  if (!rows || !dateTitle) return map;
  for (const r of rows) {
    for (const k of spanKeys(r[dateTitle], endTitle ? r[endTitle] : null, gridFrom, gridTo)) {
      (map[k] = map[k] || []).push(r);
    }
  }
  const sorts = (Array.isArray(setupSort) ? setupSort : [])
    .map((s) => ({ title: titleOf ? titleOf(s.id) : null, desc: !!s.desc }))
    .filter((s) => !!s.title);
  const cmpVals = (a, b) => {
    const na = parseFloat(a); const nb = parseFloat(b);
    if (!isNaN(na) && !isNaN(nb) && String(na) === String(a).trim() && String(nb) === String(b).trim()) return na - nb;
    return collatorCompare(a, b);
  };
  const cmp = (ra, rb) => {
    for (const s of sorts) {
      const c = cmpVals(asStr(ra[s.title]), asStr(rb[s.title]));
      if (c !== 0) return s.desc ? -c : c;
    }
    return cmpVals(asStr(ra[dateTitle]), asStr(rb[dateTitle]));
  };
  Object.values(map).forEach((list) => list.sort(cmp));
  return map;
}
