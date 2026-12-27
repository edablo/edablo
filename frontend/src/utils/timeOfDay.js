// SPDX-License-Identifier: AGPL-3.0-or-later
// One reading of "what time of day is this instant", for labels.  [T1487]
//
// Two copies existed: Timer took an ISO string and guarded against an invalid
// date, Scheduler took epoch milliseconds and did not -- so a bad value showed
// the user "Invalid Date" in a block tooltip. `new Date()` accepts both, so the
// two callers never needed two functions; they needed one that takes either.
//
// NOT to be merged with `widgets/Timer/timerModel.hhmmLocal`, which looks like
// a third copy and is a different concept: that one is fixed 24-hour
// getHours()/getMinutes() because it round-trips through `isoFromHhmm` when
// someone corrects an entry by typing "09:15". This one is for READING, so it
// follows the reader's locale -- which is exactly why it must not be the same
// function.
// T2647: one formatter for all calls -- toLocaleTimeString builds a new one each time, and
// a planner's day list asks hundreds of times in one drawing.
export function hhmm(value) {
  const d = new Date(value);
  return isFinite(d) ? (hhmm.fmt ??= new Intl.DateTimeFormat([], { hour: '2-digit', minute: '2-digit' })).format(d) : '';
}
