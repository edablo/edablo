#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_date_editor_format.cjs
 * T1498: the record-layout date editor honours the FIELD's date format.
 * Run: node frontend/scripts/test_date_editor_format.cjs   (plain node)
 *
 * StyledDateInput read `dateFormat` (`const fmt = dateFormat || 'iso'`) and the
 * only call site never passed it, so the editor always ran in ISO while the
 * grid honoured the field. Same field, two formats, depending on where you
 * edited it -- and nothing failed: a European "03/04/2026" simply became the
 * 4th of March instead of the 3rd of April.
 *
 * The assertion is a ROUND TRIP, not "the prop is passed". Another session made
 * that point today and it is the difference that matters here: passing a
 * format which is merely the wrong one would satisfy "the prop is passed", and
 * the user would still get the wrong day.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 160))); };

// Real helpers, lifted from the real file.
const helpers = read('components/table/columnHelpers.jsx');
const grab = (name) => {
  const i = helpers.indexOf('const ' + name + ' = ');
  const body = helpers.slice(i);
  let depth = 0, end = 0, started = false;
  for (let k = 0; k < body.length; k++) {
    if (body[k] === '{') { depth++; started = true; }
    else if (body[k] === '}') { depth--; if (started && depth === 0) { end = k + 1; break; } }
  }
  return body.slice(0, end) + ';';
};
const { isRealIsoDate, applyDateFormat, parseDateInput, brDateFmt } =
  new Function('const _BR_DATE_FMT = ' + JSON.stringify({
    'DD/MM/YYYY': 'dmy_slash', 'MM/DD/YYYY': 'mdy_slash', 'YYYY-MM-DD': 'iso', 'DD.MM.YYYY': 'dmy_dot',
  }) + ';\n' + grab('isRealIsoDate') + grab('applyDateFormat') + grab('parseDateInput') + grab('brDateFmt') +
    'return { isRealIsoDate, applyDateFormat, parseDateInput, brDateFmt };')();

// A day that reads differently in the two conventions -- the whole point.
const ISO = '2026-04-03';                     // 3 April 2026
const EU_FIELD = { date_format: 'DD/MM/YYYY' };
const euFmt = brDateFmt(EU_FIELD);
ok('the field resolves to a non-ISO format', euFmt === 'dmy_slash', euFmt);

const shown = applyDateFormat(ISO, euFmt);
ok('a European field shows 03/04/2026', shown === '03/04/2026', shown);
ok('ROUND TRIP: typed back in the field\'s format, it is the SAME day',
   parseDateInput(shown, euFmt) === ISO, parseDateInput(shown, euFmt));

// CONTROL: the bug. Reading that same text as ISO -- what the editor did before
// -- yields a DIFFERENT day, silently. If this ever stops differing, the test
// above has stopped proving anything.
const asIso = parseDateInput(shown, 'iso');
ok('CONTROL: read as ISO the same text is a DIFFERENT day (the bug)',
   asIso !== ISO, 'ISO reading gave ' + asIso + ', which equals the correct day -- control is dead');

// And the wiring itself: the call site must hand the field's format over.
const fd = read('components/FieldDisplay.jsx');
ok('StyledDateInput still reads dateFormat', /function StyledDateInput\(\{[^)]*dateFormat/.test(fd));
ok('and the call site now passes it from the field',
   /<StyledDateInput[^>]*dateFormat=\{brDateFmt\(field\)\}/.test(fd));
ok('the textCls it never declared is gone from that call',
   !/<StyledDateInput[^>]*textCls=/.test(fd));

// ── T1848: a day that does not EXIST must not leave the editor ──────────────
// V8 rolls '2026-09-31' over to 1 October instead of rejecting it, so the old
// isNaN check passed it and Baserow answered 422 "Date has wrong format"
// (GlitchTip EDABLO-FRONTEND-2V, LIVE, table 873).
for (const [txt, fmt] of [['31.09.2026', 'dmy_dot'], ['30/02/2026', 'dmy_slash'], ['02/30/2026', 'mdy_slash'],
                          ['2026-09-31', 'iso'], ['29.02.2026', 'dmy_dot'], ['2026-04-31', 'iso']]) {
  ok(`"${txt}" (${fmt}) is refused, not rolled over`, parseDateInput(txt, fmt) === null, parseDateInput(txt, fmt));
}
ok('a LEAP day that exists still passes', parseDateInput('29.02.2028', 'dmy_dot') === '2028-02-29', parseDateInput('29.02.2028', 'dmy_dot'));
ok('the last day of a 30-day month still passes', parseDateInput('30.09.2026', 'dmy_dot') === '2026-09-30');
ok('isRealIsoDate: 2026-09-31 is not a day', isRealIsoDate('2026-09-31') === false);
ok('isRealIsoDate: 2026-09-30 is', isRealIsoDate('2026-09-30') === true);
ok('isRealIsoDate: a partial string is not', isRealIsoDate('2026-9-30') === false && isRealIsoDate('') === false);
{
  const ce = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'CellEditor.jsx'), 'utf8');
  ok('DateTimeEditor validates with isRealIsoDate, not an isNaN test',
     /const dOk = isRealIsoDate\(date\)/.test(ce), 'dOk still uses new Date()');
}

// ── T2063: the free-text fallback never emits a year Baserow cannot read ────
// Measured: new Date('30 Oct 202') is year 202, and the unpadded getFullYear()
// sent '202-10-30' -> 422 "Date has wrong format" (GlitchTip EDABLO-FRONTEND-34).
ok('"30 Oct 202" (d_mon_y, half-typed year) is refused',
   parseDateInput('30 Oct 202', 'd_mon_y') === null, parseDateInput('30 Oct 202', 'd_mon_y'));
ok('"30 Oct 2026" (d_mon_y) still parses',
   parseDateInput('30 Oct 2026', 'd_mon_y') === '2026-10-30', parseDateInput('30 Oct 2026', 'd_mon_y'));
ok('an unknown fmt with a 4-digit year still parses',
   parseDateInput('30 Oct 2026', 'whatever') === '2026-10-30', parseDateInput('30 Oct 2026', 'whatever'));
ok('the fallback output is always YYYY-MM-DD or null',
   ['1', '30 Oct 2', '30 Oct 20', '30 Oct 202', 'Oct 30 2026', 'garbage'].every((s) => {
     const v = parseDateInput(s, 'd_mon_y'); return v === null || /^\d{4}-\d{2}-\d{2}$/.test(v); }));

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
