// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * gate_report.cjs (T1606) -- one reporter for the guard scripts, and one rule:
 * TRUNCATE THE ENTRY, NEVER THE COUNT.
 *
 * Six guards carried a byte-identical copy of
 *
 *     const ok = (label, cond, extra) => { cond ? pass++ : fail++;
 *       console.log((cond ? 'PASS' : 'FAIL') + '  ' + label +
 *                   (cond ? '' : '  => ' + String(extra).slice(0, 240))); };
 *
 * and `extra` is where a rule puts its LIST of violations. A rule that finds
 * fourteen showed four and a half of them, with nothing where the rest had been.
 * The reader fixes what is printed, runs the guard again, gets four more, and
 * reads them as NEW -- or as a regression caused by the fix just made.
 *
 * That is the family this audit has been counting for a day: an answer that
 * reads like the whole answer and is a slice of it. It is worse than a count
 * with no unit, because there the CONTEXT was missing; here the FINDINGS are,
 * and nothing says so.
 *
 * So: every entry on its own line, no cap on how many; a single entry may still
 * be shortened for preview, and when it is, the cut is VISIBLE (…). A list of
 * more than one ends with its own size, because that number is what tells the
 * reader whether they are looking at all of it.
 *
 * Fixed in one module rather than in six copies for the reason every duplication
 * gets fixed at the source: the seventh script would have brought the bug back.
 *
 * T1610 adds the other half of the same rule, measured in T1586: the condition
 * itself can THROW, and until now that killed the run. `ok(label, cond)` computes
 * `cond` at the call site, so one assertion reading a field off a value that a
 * mutation made `undefined` took every remaining assertion down with it. The
 * process exits non-zero, so CI is satisfied and the guard looks like it worked
 * -- while naming NOT ONE broken rule, which leaves the reader knowing less than
 * the bug would have told them (KL-766).
 *
 * T1632 adds the third answer, for the same reason the second exists. A check
 * whose INPUT is unknown must not be reported as a failing check. Measured that
 * day: `check_use_before_define`'s self-test read its file counter out of the
 * gate's "OK (N file(s) checked" line and fell back to `|| 0` when the line was
 * absent -- which it always is when the gate FAILS. So a working gate naming a
 * real violation produced "the number is more than one => 0", i.e. "it walked
 * zero files", i.e. the exact signature of a blind gate. Two sessions read it
 * that way within the hour and one of them told three others.
 *
 * So: `skip(label, why)` -- printed, counted apart, and NOT counted in `fail`,
 * because "I could not measure this" must neither pass silently nor masquerade
 * as "this is broken". The summary line carries the number, so a run that
 * skipped everything is visible rather than green.
 *
 * So a condition may also be passed as a FUNCTION: `ok(label, () => expr)`. It is
 * called here, inside a try, and a throw becomes a NAMED entry the run continues
 * past. That entry is reported as ERROR, never as FAIL, because "this rule is
 * broken" and "this rule could not be checked" are different answers and the
 * second must not be read as the first -- the same distinction T1609 keeps
 * between `unknown` and "nobody is there". Both still fail the run.
 */
const MAX_ENTRY = 240;          // per LINE, never per list

/** Anything a caller passes as `extra`, as a list of printable entries. */
function entries(extra) {
  if (extra === undefined || extra === null) return [];
  if (Array.isArray(extra)) return extra.map(String);
  if (typeof extra === 'string') {
    // A multi-line string is already a list; a single line is one entry.
    const lines = extra.split('\n').filter(s => s.trim() !== '');
    return lines.length > 1 ? lines : [extra];
  }
  if (typeof extra === 'object') {
    try { return [JSON.stringify(extra)]; } catch { return [String(extra)]; }
  }
  return [String(extra)];
}

function shorten(s) {
  // The ellipsis is the point: a silent cut is indistinguishable from a short
  // value, which is the smaller version of the bug this module exists for.
  return s.length > MAX_ENTRY ? s.slice(0, MAX_ENTRY) + ' …(+' + (s.length - MAX_ENTRY) + ' chars)' : s;
}

/**
 * makeReport() -> { ok, pass, fail, error }
 *
 *   ok(label, cond)                 -- pass/fail, nothing else to say
 *   ok(label, cond, extra)          -- on FAIL, print `extra` under the label:
 *                                      an array or a multi-line string becomes
 *                                      one line per entry, all of them.
 *   ok(label, () => cond, extra)    -- same, but a THROW in the condition is
 *                                      caught: reported as ERROR with the
 *                                      exception, counted apart from FAIL, and
 *                                      the run carries on to the next check.
 *
 * A function is always treated as a condition to CALL, never as a truthy value.
 * Nothing passed a function before T1610 (measured across every consumer), and a
 * caller who wants to assert that something IS a function should say so --
 * `ok(l, typeof f === 'function')` -- which is clearer either way.
 */
function makeReport() {
  const state = { pass: 0, fail: 0, error: 0, skip: 0 };
  const api = {
    /**
     * The check could not be made, because what it needs was not available.
     * NOT a failure: it must not make the run exit non-zero, and it must not be
     * silent either -- a run that skipped every check has to look different
     * from a run that passed them.
     */
    skip(label, why) {
      state.skip++;
      console.log('SKIP  ' + label + (why ? '  => ' + shorten(String(why)) : ''));
      return false;
    },
    ok(label, cond, extra) {
      let value = cond;
      if (typeof cond === 'function') {
        try {
          value = cond();
        } catch (e) {
          // Counted as its own thing, and the run goes on: the whole point is
          // that the checks AFTER this one still get to speak.
          state.error++;
          console.log('ERROR ' + label + '  => could not be evaluated: '
                      + shorten(String((e && e.stack ? String(e.stack).split('\n')[0] : e))));
          return false;
        }
      }
      if (value) { state.pass++; console.log('PASS  ' + label); return true; }
      state.fail++;
      const list = entries(extra);
      console.log('FAIL  ' + label + (list.length === 1 ? '  => ' + shorten(list[0]) : ''));
      if (list.length > 1) {
        list.forEach(e => console.log('        ' + shorten(e)));
        console.log('        (' + list.length + ' item(s))');
      }
      return false;
    },
  };
  Object.defineProperty(api, 'pass', { get: () => state.pass });
  // `fail` counts everything that must make the run exit non-zero, errors
  // included: a caller doing `process.exit(R.fail ? 1 : 0)` -- which is every
  // consumer today -- must not start passing because a check EXPLODED instead of
  // failing. `error` is the breakdown, for a report that wants to say which.
  Object.defineProperty(api, 'fail', { get: () => state.fail + state.error });
  Object.defineProperty(api, 'error', { get: () => state.error });
  Object.defineProperty(api, 'skipped', { get: () => state.skip });
  return api;
}

module.exports = { makeReport, entries, shorten, MAX_ENTRY };
