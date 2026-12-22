#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_table_display_defaults.cjs
 * Regression guard for the shared "how a fresh table is DRAWN" block — T1202.
 * Run: node frontend/scripts/test_table_display_defaults.cjs   (plain node, no framework)
 *
 * Extracts the REAL values and the REAL seed function from source, so it tracks
 * the actual code rather than a copy of it:
 *   src/constants.js                            -> DEFAULT_TABLE_DISPLAY,
 *                                                  DEFAULT_TABLE_TYPECONFIG
 *   src/widgets/recordWidgets/LinkedViewWidget.jsx -> lockedEnvelope()
 *
 * Why this guard exists: the linked-records widget builds its OWN fallback
 * envelope, which for a long time seeded `{ allowUserSearch: true }` and nothing
 * else. That is invisible in review -- the widget looks configured -- but it left
 * the grid falling through to widgets/Table/index.jsx's pre-envelope defaults
 * (showLeadCol/gridLinesH/gridLinesV = true, rowHeight = 1), so a linked grid came
 * out with row numbers and vertical lines while a page grid did not, and every
 * designer undid it by hand. A spread is easy to drop in a later edit and nothing
 * else would notice, so the agreement between the two seeds is asserted here.
 *
 * Asserts:
 *   - DEFAULT_TABLE_DISPLAY states all five drawing keys explicitly (no key may
 *     go back to being merely inherited from a runtime fallback);
 *   - the page-table seed (DEFAULT_TABLE_TYPECONFIG) carries every one of them
 *     at the same value -- it spreads the block, so a divergence means someone
 *     re-hardcoded a key on top of the spread;
 *   - the linked-widget fallback envelope carries every one of them too, AND
 *     keeps its own allowUserSearch:true (T92 S1);
 *   - the linked seed's view is a table view with the tableId locked to the
 *     link target, so the assertions above are about the grid that renders.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const read = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

let failures = 0;
function check(name, cond, detail) {
  if (cond) { console.log('  ok   ' + name); return; }
  failures++; console.log('  FAIL ' + name + (detail ? '  -> ' + detail : ''));
}

// ---- extract the two constants from constants.js ---------------------------
const constantsSrc = read('constants.js');
function objectLiteralAfter(src, decl) {
  const i = src.indexOf(decl);
  if (i === -1) throw new Error('not found in source: ' + decl);
  const open = src.indexOf('{', i);
  let depth = 0;
  for (let j = open; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) return src.slice(open, j + 1); }
  }
  throw new Error('unbalanced braces after ' + decl);
}
const displayLiteral = objectLiteralAfter(constantsSrc, 'export const DEFAULT_TABLE_DISPLAY');
const typecfgLiteral = objectLiteralAfter(constantsSrc, 'export const DEFAULT_TABLE_TYPECONFIG');
// eslint-disable-next-line no-new-func
const DEFAULT_TABLE_DISPLAY = new Function('return (' + displayLiteral + ');')();
// eslint-disable-next-line no-new-func
const DEFAULT_TABLE_TYPECONFIG = new Function(
  'DEFAULT_TABLE_DISPLAY', 'return (' + typecfgLiteral + ');')(DEFAULT_TABLE_DISPLAY);

// ---- extract lockedEnvelope() from the linked widget -----------------------
const linkedSrc = read('widgets/recordWidgets/LinkedViewWidget.jsx');
function functionSource(src, name) {
  const i = src.indexOf('function ' + name + '(');
  if (i === -1) throw new Error('function not found: ' + name);
  const open = src.indexOf('{', i);
  let depth = 0;
  for (let j = open; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) return src.slice(i, j + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}
const schemaVersion = Number(/const\s+SCHEMA_VERSION\s*=\s*(\d+)/.exec(linkedSrc)[1]);
// eslint-disable-next-line no-new-func
const lockedEnvelope = new Function(
  'SCHEMA_VERSION', 'DEFAULT_TABLE_DISPLAY',
  functionSource(linkedSrc, 'lockedEnvelope') + '; return lockedEnvelope;'
)(schemaVersion, DEFAULT_TABLE_DISPLAY);

// ---- the drawing keys, and what they must say ------------------------------
// Written out rather than derived from DEFAULT_TABLE_DISPLAY: a guard that reads
// its expectations from the thing it guards asserts nothing. These are the values
// the maintainer chose on 2026-08-27; changing one is a product decision, so it should
// require editing this line and reading this comment.
const EXPECTED = {
  showLeadCol: false,   // no row-number lead column
  gridLinesH:  true,    // horizontal rules stay
  gridLinesV:  false,   // no vertical rules
  rowHeight:   0,       // XS, one line
  autoHeight:  true,    // grow to content
};

console.log('DEFAULT_TABLE_DISPLAY states every drawing key');
for (const [k, v] of Object.entries(EXPECTED)) {
  check(`${k} === ${JSON.stringify(v)}`,
    Object.prototype.hasOwnProperty.call(DEFAULT_TABLE_DISPLAY, k) && DEFAULT_TABLE_DISPLAY[k] === v,
    `got ${JSON.stringify(DEFAULT_TABLE_DISPLAY[k])}`);
}

console.log('page-table seed carries the block unaltered');
for (const [k, v] of Object.entries(EXPECTED)) {
  check(`DEFAULT_TABLE_TYPECONFIG.${k}`, DEFAULT_TABLE_TYPECONFIG[k] === v,
    `got ${JSON.stringify(DEFAULT_TABLE_TYPECONFIG[k])}`);
}

console.log('linked-widget fallback envelope carries the block too');
const env = lockedEnvelope(null, 861);
const view = (env.views || [])[0] || {};
const tc = view.typeConfig || {};
check('seeds exactly one view', (env.views || []).length === 1);
check("view.type === 'table'", view.type === 'table', view.type);
check('shared.tableId locked to the link target', env.shared && env.shared.tableId === 861);
check('allowUserSearch survives the spread (T92 S1)', tc.allowUserSearch === true);
for (const [k, v] of Object.entries(EXPECTED)) {
  check(`typeConfig.${k}`, tc[k] === v, `got ${JSON.stringify(tc[k])}`);
}

console.log('a stored envelope is NOT overwritten by the defaults');
const stored = lockedEnvelope(
  { envelope: { views: [{ viewId: 'v1', type: 'table', typeConfig: { showLeadCol: true, rowHeight: 3 } }] } },
  861);
const storedTc = stored.views[0].typeConfig;
check('designer\'s own showLeadCol:true is kept', storedTc.showLeadCol === true, JSON.stringify(storedTc.showLeadCol));
check('designer\'s own rowHeight:3 is kept', storedTc.rowHeight === 3, JSON.stringify(storedTc.rowHeight));

console.log(failures === 0 ? '\nAll table-display-default checks passed.' : `\n${failures} check(s) FAILED.`);
process.exit(failures === 0 ? 0 : 1);
