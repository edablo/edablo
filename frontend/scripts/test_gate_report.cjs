#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_gate_report.cjs (T1606) -- the reporter must never eat a finding.
 *
 * Six guards carried a byte-identical helper that did
 * `String(extra).slice(0, 240)`, and `extra` is where a rule puts its LIST of
 * violations. A rule that found fourteen printed four and a half, with nothing
 * where the rest had been -- so the reader fixed what was shown, ran the guard
 * again, got four more, and read them as NEW findings or as damage done by their
 * own fix.
 *
 * The rule this file pins is one sentence: TRUNCATE THE ENTRY, NEVER THE COUNT.
 * A single long entry may still be shortened for preview -- but the cut is
 * VISIBLE, because a silent cut is indistinguishable from a short value, which
 * is the same bug at a smaller scale.
 *
 * The last two checks are the ones that would catch a well-meant "tidy-up":
 * a cap on the number of lines, and a silent slice.
 *
 * T1610 pins the second half of the same rule. A CONDITION can throw, and until
 * now that ended the run at the first one -- non-zero exit, so CI was satisfied,
 * and not one broken rule named (KL-766, measured twice in T1586). A condition
 * passed as a function is now called inside a try, and the checks below the
 * explosion still get to speak. Two properties are asserted rather than one,
 * because the useful half is easy to lose:
 *   - the run CONTINUES past a throwing condition (this is the whole point);
 *   - it is reported as ERROR and not as FAIL. "This rule is broken" and "this
 *     rule could not be checked" are different answers, and folding the second
 *     into the first would send a reader to fix a rule that may be fine.
 * Both still make the run exit non-zero, and that is asserted too -- an ERROR
 * that let the process exit 0 would turn the reporter into the no-op this whole
 * module exists to prevent.
 */
const { makeReport, entries, shorten, MAX_ENTRY } = require('./gate_report.cjs');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS  ' : 'FAIL  ') + label + (!cond && extra !== undefined ? '  => ' + extra : ''));
};

/** Run a body with console.log captured. */
function captured(body) {
  const lines = [];
  const real = console.log;
  console.log = (...a) => lines.push(a.join(' '));
  try { body(); } finally { console.log = real; }
  return lines;
}

// --- the headline rule ------------------------------------------------------
{
  const many = Array.from({ length: 14 }, (_, i) => `src/file${i}.jsx:${i}  bad thing`);
  const out = captured(() => { makeReport().ok('fourteen findings', false, many); });
  const shown = out.filter(l => l.includes('bad thing'));
  ok('all fourteen findings are printed, not four and a half',
     shown.length === 14, shown.length);
  ok('each on its own line, so a reader can work through them',
     shown.every(l => (l.match(/bad thing/g) || []).length === 1), shown.slice(0, 2));
  ok('and the list says how big it is -- the number is what says "this is all of it"',
     out.some(l => l.includes('(14 item(s))')), out[out.length - 1]);
}

// --- a single entry may be shortened, but never silently --------------------
{
  const long = 'y'.repeat(MAX_ENTRY + 60);
  const out = captured(() => { makeReport().ok('one long entry', false, long); });
  const line = out.join('\n');
  ok('a single over-long entry IS shortened -- a screenful of one value helps nobody',
     !line.includes('y'.repeat(MAX_ENTRY + 1)));
  ok('and the cut is visible, with how much was dropped',
     /…\(\+60 chars\)/.test(line), line.slice(-40));
}
{
  const out = captured(() => { makeReport().ok('short entry', false, 'just this'); });
  ok('a short entry is left exactly as it is',
     out.some(l => l.endsWith('=> just this')), out);
}

// --- what counts as a list --------------------------------------------------
ok('an array is a list', entries(['a', 'b']).length === 2);
ok('a multi-line string is a list too -- guards build them that way',
   entries('a\nb\nc').length === 3, entries('a\nb\nc'));
ok('a single line is ONE entry, not a list of words',
   entries('one two three').length === 1, entries('one two three'));
ok('nothing at all is nothing -- no empty bullet under the label',
   entries(undefined).length === 0 && entries(null).length === 0);
ok('an object is rendered, not printed as [object Object]',
   entries({ a: 1 })[0] === '{"a":1}', entries({ a: 1 }));

// --- counters ---------------------------------------------------------------
{
  const R = makeReport();
  const out = captured(() => { R.ok('a', true); R.ok('b', false, 'x'); R.ok('c', true); });
  ok('passes and failures are counted', R.pass === 2 && R.fail === 1, [R.pass, R.fail]);
  // captured(): these two would otherwise print a real-looking "FAIL f" into a
  // guard that is passing, which is the same disease as a truncated list --
  // output that misleads a reader scanning for failures.
  let answered = null;
  captured(() => {
    answered = makeReport().ok('t', true) === true && makeReport().ok('f', false) === false;
  });
  ok('ok() answers the condition, so a caller can branch on it', answered === true, answered);
  ok('a passing check prints one line and no detail',
     out.filter(l => l.startsWith('PASS')).length === 2, out);
}

// --- the two shapes a "tidy-up" would take ---------------------------------
{
  const many = Array.from({ length: 40 }, (_, i) => 'x' + i);
  const out = captured(() => { makeReport().ok('forty', false, many); });
  ok('forty findings print forty lines -- there is no cap hiding in here',
     out.filter(l => /^ {8}x\d+$/.test(l)).length === 40,
     out.filter(l => /^ {8}x\d+$/.test(l)).length);
}
ok('shorten() never returns a cut string without saying so',
   !shorten('z'.repeat(MAX_ENTRY + 1)).endsWith('z'),
   shorten('z'.repeat(MAX_ENTRY + 1)).slice(-20));

// ── T1610: a condition that THROWS must not end the run ──────────────────────
{
  const R = makeReport();
  const out = captured(() => {
    R.ok('before the explosion', true);
    R.ok('reads a field off nothing', () => { const gone = undefined; return gone.x; });
    R.ok('after the explosion', true);
    R.ok('an ordinary failure still fails', () => 1 === 2, 'because it is');
  });
  ok('the checks BELOW a throwing condition still run -- that is the whole point',
     out.some(l => l.startsWith('PASS  after the explosion')), out);
  ok('a throwing condition is named, with what went wrong',
     out.some(l => l.startsWith('ERROR reads a field off nothing') && /undefined/.test(l)), out);
  ok('...and is reported as ERROR, never as FAIL -- "broken" and "could not be '
     + 'checked" are different answers',
     !out.some(l => l.startsWith('FAIL  reads a field off nothing')), out);
  ok('an ordinary false condition is still a FAIL, with its detail',
     out.some(l => l.startsWith('FAIL  an ordinary failure') && /because it is/.test(l)), out);
  ok('the explosion is counted apart from the failure', R.error === 1, R.error);
  ok('...but still makes the run exit non-zero -- an ERROR that passes would turn '
     + 'the reporter into a no-op', R.fail === 2, [R.fail, R.error]);
  ok('and the passes are the passes', R.pass === 2, R.pass);
}
{
  // The thunk form is an ADDITION: nothing that worked before may change.
  const R = makeReport();
  const out = captured(() => {
    R.ok('value true', true);
    R.ok('value false', false, ['a', 'b']);
  });
  ok('the value form is untouched -- pass, fail, and the full list under the label',
     R.pass === 1 && R.fail === 1 && R.error === 0
     && out.some(l => l.trim() === 'a') && out.some(l => l.trim() === 'b'), [out, R.pass, R.fail]);
  const R2 = makeReport();
  let answered = null;
  captured(() => { answered = [R2.ok('t', () => true), R2.ok('f', () => false),
                              R2.ok('boom', () => { throw new Error('x'); })]; });
  ok('a thunk answers the same way a value does, and a throw answers false',
     JSON.stringify(answered) === JSON.stringify([true, false, false]), answered);
}
{
  // A function is a CONDITION TO CALL, never a truthy value. Measured before the
  // change: no consumer passed one, so nothing relied on the old reading.
  const R = makeReport();
  captured(() => { R.ok('a function returning false', () => false); });
  ok('a function is called, not taken as truthy', R.fail === 1 && R.pass === 0, [R.pass, R.fail]);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
