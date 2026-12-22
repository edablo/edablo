#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_undo_repaint.cjs
 * Regression guard for "undo restored the rows on the SERVER and left the grid
 * empty" -- T1092 verification, 2026-08-25.
 * Run: node frontend/scripts/test_undo_repaint.cjs   (plain node, no framework)
 *
 * The class of bug: every undo in useRowOps.execDelete leaned on the SSE echo to
 * repaint, the way the rest of the global undo stack does. That echo never comes
 * for a RESTORE -- Baserow broadcasts only `row_history_updated` when a row
 * leaves the trash, and baserow_ws.py relays rows_created/updated/deleted and
 * nothing else. Measured on sandbox table 1139: Ctrl+Z after a 431-row delete
 * put all 431 rows back (431 x HTTP 200) and the grid still showed an empty
 * table 90 s later. A unit test cannot run a React hook, so this reads the
 * SOURCE and asserts the pairing that has to hold:
 *   - every undo callback that calls restoreBrRows also calls putBack;
 *   - every redo callback that re-deletes also calls takeAway;
 *   - both helpers still exist (renaming them without updating this file fails
 *     loudly instead of silently disarming the guard).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const FILE = path.join(__dirname, '..', 'src', 'hooks', 'useRowOps.js');
const IMPORTER = path.join(__dirname, '..', 'src', 'components', 'excelImport', 'importUndo.js');   // T2433: moved out of ExcelImportModal
const src = fs.readFileSync(FILE, 'utf8');
const impSrc = fs.readFileSync(IMPORTER, 'utf8');

let pass = 0, fail = 0;
const check = (name, ok, detail) => {
  if (ok) { pass++; console.log('  ok   ' + name); }
  else { fail++; console.log('  FAIL ' + name + (detail ? ' -- ' + detail : '')); }
};

// Pull out the body of every `undo:` / `redo:` callback literal. Callbacks here
// are always `undo: async () => { ... }` or a single-expression one-liner, so a
// brace/paren-balanced scan from the arrow is enough -- no parser needed.
function callbacks(kind, text) {
  const text_ = text || src;
  const out = [];
  const re = new RegExp(kind + ':\\s*(?:async\\s*)?\\(\\s*\\)\\s*=>\\s*', 'g');
  let m;
  while ((m = re.exec(text_))) {
    let i = m.index + m[0].length;
    const brace = text_[i] === '{';
    let depth = 0, start = i;
    for (; i < text_.length; i++) {
      const c = text_[i];
      if (c === '{' || c === '(') depth++;
      else if (c === '}' || c === ')') { depth--; if (brace && depth === 0) { i++; break; } if (!brace && depth < 0) break; }
      else if (!brace && c === ',' && depth === 0) break;
    }
    out.push(text_.slice(start, i));
  }
  return out;
}

check('putBack helper exists', /const putBack = \(/.test(src));
check('takeAway helper exists', /const takeAway = \(/.test(src));

const undos = callbacks('undo');
const redos = callbacks('redo');
check('found undo callbacks', undos.length >= 3, 'found ' + undos.length);
check('found redo callbacks', redos.length >= 3, 'found ' + redos.length);

undos.forEach((body, i) => {
  if (!/restoreBrRows\s*\(/.test(body)) return;   // not a row-restore undo
  check('undo #' + (i + 1) + ' repaints after restoreBrRows',
    /putBack\s*\(/.test(body),
    'restores rows but never calls putBack -- the grid will stay empty until a reload');
});

redos.forEach((body, i) => {
  if (!/bulkDeleteBrRows\s*\(|doDelete\s*\(/.test(body)) return;   // not a row-delete redo
  check('redo #' + (i + 1) + ' removes locally before re-deleting',
    /takeAway\s*\(/.test(body),
    're-deletes but leaves the rows painted until the SSE echo lands');
});

// The importer registers its own undo/redo in the same global stack. Its redo
// restores rows the host grid is not showing, and the host is told through the
// onImported callback the summary's Undo button already uses -- Ctrl+Y put 250
// rows back in the database and left the grid empty until a reload without it.
check('importer registers a redo', callbacks('redo', impSrc).length >= 1);
callbacks('redo', impSrc).forEach((body, i) => {
  if (!/restoreBrRows\s*\(/.test(body)) return;
  check('ExcelImportModal redo #' + (i + 1) + ' tells the host to refetch',
    /onImported\?\.\(\)/.test(body),
    'restores rows but never calls onImported -- the grid will stay empty until a reload');
});

console.log('\n' + (fail ? 'FAIL' : 'PASS') + ': ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
