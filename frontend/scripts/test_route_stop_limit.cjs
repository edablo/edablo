#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1717 -- the stop limit lives in TWO files, and this is what makes that safe.
 *
 * backend/route_order.py::MAX_STOPS is the cap the API enforces; RouteMap's
 * MAX_ROUTE_STOPS is the one that greys the Plan button. Its own comment says
 * "mirrors backend/route_order.MAX_STOPS" -- and a mirror does not update itself.
 *
 * WHY THIS IS NOT COSMETIC. Raise only the backend and the symptom is "the server
 * accepts it and the button will not let me", reported by a driver, three weeks
 * later, by which time nobody connects it to the change. Raise only the front and
 * the request is built and REFUSED by pydantic -- the button works and the plan
 * never comes back. Both failures point away from the file that caused them.
 * the maintainer's usage profile is up to 100 stops a day (T1559), so this pair is going to
 * be raised, and the raise is exactly the moment the copy is forgotten.
 *
 * ⚠ WHAT THIS FILE DELIBERATELY DOES NOT DO: it does not say what the number
 * should BE. T1717 leaves that open on purpose -- the cost of the distance matrix
 * grows quadratically (101x101 = 10 201 cells, 151x151 = 22 801) and the answer
 * needs a measurement against the self-hosted OSRM that does not exist yet
 * (T1559). A gate that also asserted a value would have to be edited by the very
 * change it exists to catch, which is how a guard becomes a formality.
 *
 * The pattern is borrowed, not invented: test_label_sheet.cjs compares the front's
 * label defaults against backend/pdf_labels.py::DEFAULTS the same way.
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

// Readers take TEXT, not paths, so the comparison can be exercised on content
// this file controls -- see the mutation control at the bottom. A reader that can
// only be run against the real tree cannot be shown to fail.
const readPy = (src) => {
  const m = src.match(/^MAX_STOPS\s*=\s*(\d+)/m);
  return m ? Number(m[1]) : null;
};
const readJs = (src) => {
  const m = src.match(/export const MAX_ROUTE_STOPS\s*=\s*(\d+)/);
  return m ? Number(m[1]) : null;
};

const pySrc = fs.readFileSync(path.join(ROOT, 'backend', 'route_order.py'), 'utf8');
const jsSrc = fs.readFileSync(path.join(ROOT, 'frontend', 'src', 'widgets', 'RouteMap', 'index.jsx'), 'utf8');
const geoSrc = fs.readFileSync(path.join(ROOT, 'backend', 'router_geo.py'), 'utf8');

const back = readPy(pySrc);
const front = readJs(jsSrc);

ok('the backend cap is readable at all', typeof back === 'number' && back > 0,
   'backend/route_order.py no longer spells `MAX_STOPS = <n>` -- this gate has gone blind, fix the reader');
ok('the RouteMap cap is readable at all', typeof front === 'number' && front > 0,
   'RouteMap no longer spells `export const MAX_ROUTE_STOPS = <n>` -- fix the reader, do not delete the check');
// The refusal NAMES both sites with their values. "The limits have drifted" sends
// the reader looking; `route_order.py:28 = 150` beside `index.jsx:66 = 98` tells
// them which one they just changed and which one they have to follow.
const pyLine = pySrc.split('\n').findIndex(l => /^MAX_STOPS\s*=/.test(l)) + 1;
const jsLine = jsSrc.split('\n').findIndex(l => /export const MAX_ROUTE_STOPS\s*=/.test(l)) + 1;
ok(`the two caps agree (backend ${back}, RouteMap ${front})`, back === front,
   `backend/route_order.py:${pyLine} = ${back}  vs  frontend/src/widgets/RouteMap/index.jsx:${jsLine} = ${front}`
   + ' -- one of the pair was raised without the other, so the server and the button now disagree'
   + ' about the same request. Raise BOTH; the front one is a mirror and says so in its own comment.');

// The THIRD place the number could hide. The request model must keep deriving its
// limit from the constant; a literal here would be a cap nobody greps for, inside
// validation that fails before any of our code runs.
ok('the request model takes its limit from the constant, not from a literal',
   /max_length\s*=\s*MAX_STOPS/.test(geoSrc),
   'router_geo.py should read `Field(..., max_length=MAX_STOPS)` -- a number typed in here is a third source of truth');

// ── mutation control ────────────────────────────────────────────────────────
// Proving the comparison can fail. Without this, all three assertions above are
// satisfied just as well by readers that return the same thing for everything --
// the failure mode this repo keeps meeting, where a green check was never able to
// go red.
{
  // T1717: the drifted value is DERIVED from the real one. It used to be the literal
  // 150, chosen because the limit was 98 -- and the day the limit became 150 this
  // mutation stopped mutating anything and the check went red for its own staleness
  // rather than for a drifted mirror. A test that hard-codes the number it is guarding
  // has to be edited every time that number changes, and will be edited by whoever is
  // already busy changing it.
  const other = back + 1;
  const drifted = readJs(`export const MAX_ROUTE_STOPS = ${other};   // mirrors backend`);
  ok('MUTATION: a drifted copy is detected, not shrugged at',
     drifted === other && drifted !== back,
     'the reader returned the same value for different source -- the check above proves nothing');
  const gone = readJs('const MAX_ROUTE_STOPS = 98;');   // not exported: a rename, not a mirror
  ok('MUTATION: a reader that stops matching says so instead of returning a number',
     gone === null, 'a silently null-to-zero reader would make the comparison pass on a missing constant');
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
