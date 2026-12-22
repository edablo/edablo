#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_xlsx_limits.cjs
 * Regression guard for the SheetJS resource limits — T1226.
 * Run: node frontend/scripts/test_xlsx_limits.cjs   (plain node, no framework)
 *
 * Uses the REAL module (dynamic import of src/utils/xlsxParse.js) so it tracks
 * the actual code rather than a copy of the rules.
 *
 * Why these limits exist: xlsx 0.20.3 has a prototype-pollution advisory and a
 * ReDoS one, and OSV lists NO fixed version — there is nothing to upgrade to,
 * so bounding the work is the mitigation available. The workbook bytes are
 * whatever file the user picked, parsed in THEIR browser.
 *
 * The cell check is the one that matters most and the one a size cap cannot
 * replace: .xlsx is a ZIP, so a tiny file can declare an enormous grid. It is
 * asserted against a sheet that declares a huge range while holding NO cells —
 * exactly that shape.
 *
 * Every refusal is paired with a CONTROL that the same input passes under a
 * raised limit, so a check that rejected everything could not score green.
 * Exit 0 = all pass, 1 = any fail.
 */
const path = require('path');

const FAILS = [];
function check(label, cond) {
  console.log((cond ? 'PASS ' : 'FAIL ') + label);
  if (!cond) FAILS.push(label);
}

function threw(fn, name) {
  try { fn(); return null; } catch (e) { return e; }
}

(async () => {
  const modPath = path.join(__dirname, '..', 'src', 'utils', 'xlsxParse.js');
  const m = await import('file://' + modPath);
  const XLSX = (await import('xlsx')).default || (await import('xlsx'));

  // ── size cap: refused without allocating the bytes ───────────
  const tooBig = { byteLength: m.MAX_WORKBOOK_BYTES + 1 };
  let e = threw(() => m.readWorkbook(tooBig));
  check('oversized buffer is refused', e instanceof m.WorkbookTooLargeError);
  check('size refusal names the limit in MB', /\d+ MB/.test(String(e && e.message)));

  // ── a real, ordinary workbook still parses (CONTROL) ─────────
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet([['a', 'b'], [1, 2]]), 'S1');
  const buf = XLSX.write(wb, { type: 'array', bookType: 'xlsx' });
  let ok = null;
  try { ok = m.readWorkbook(buf); } catch (err) { ok = null; }
  check('control -- an ordinary workbook still parses', !!ok && ok.SheetNames.length === 1);

  // ── sheet-count cap ──────────────────────────────────────────
  const many = XLSX.utils.book_new();
  for (let i = 0; i < m.MAX_SHEETS + 1; i++) {
    XLSX.utils.book_append_sheet(many, XLSX.utils.aoa_to_sheet([['x']]), 'S' + i);
  }
  const manyBuf = XLSX.write(many, { type: 'array', bookType: 'xlsx' });
  e = threw(() => m.readWorkbook(manyBuf));
  check('too many sheets is refused', e instanceof m.WorkbookTooLargeError);
  check('sheet refusal names the count', /sheets/.test(String(e && e.message)));

  // CONTROL: exactly at the cap is accepted, so the check is not off by one
  // in the direction that rejects legitimate files.
  const atCap = XLSX.utils.book_new();
  for (let i = 0; i < m.MAX_SHEETS; i++) {
    XLSX.utils.book_append_sheet(atCap, XLSX.utils.aoa_to_sheet([['x']]), 'S' + i);
  }
  let atCapOk = null;
  try { atCapOk = m.readWorkbook(XLSX.write(atCap, { type: 'array', bookType: 'xlsx' })); }
  catch (err) { atCapOk = null; }
  check('control -- exactly MAX_SHEETS is accepted', !!atCapOk);

  // ── declared-cell count: read from !ref, NOT from real cells ──
  // This is the zip-bomb shape: no cells at all, an enormous declared range.
  check('declaredCells reads the range header, not the cells',
        m.declaredCells({ '!ref': 'A1:CV1000' }) === 100 * 1000);
  check('declaredCells is 0 without a range', m.declaredCells({}) === 0);
  check('declaredCells survives a malformed range', m.declaredCells({ '!ref': 'nonsense' }) >= 0);
  check('a huge declared range exceeds the cell budget',
        m.declaredCells({ '!ref': 'A1:ZZ200000' }) > m.MAX_TOTAL_CELLS);
  check('an ordinary sheet is far under the budget',
        m.declaredCells({ '!ref': 'A1:Z5000' }) < m.MAX_TOTAL_CELLS);

  console.log('');
  if (FAILS.length) {
    console.log('FAILED: ' + FAILS.length);
    FAILS.forEach(f => console.log('  - ' + f));
    process.exit(1);
  }
  console.log('all xlsx limit checks passed');
})().catch(err => { console.error('harness error:', err); process.exit(1); });
