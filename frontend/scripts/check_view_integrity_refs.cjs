#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/check_view_integrity_refs.cjs -- T1443: every view type says
 * which of its config keys POINT AT A FIELD, so the deleted-field warning can
 * cover it.
 *
 * WHY. T68 gives the designer a pill when a view points at a column that no
 * longer exists. It was written as an if/else chain over view types -- kanban,
 * calendar, chart -- and the five types added afterwards (timeline, tree,
 * scheduler, matrix, route) were never given a branch. The result is not an
 * error: the designer opens the view, sees NOTHING, and is not told that a
 * deleted column is the reason. A chain grows by somebody remembering; this
 * gate makes forgetting fail instead.
 *
 * A view type must appear in ViewRouter's VIEW_FIELD_REFS, or have its own
 * branch there (the chart does -- its measures share one role across two
 * slots), or be EXCUSED here with the reason.
 *
 * Usage: check_view_integrity_refs.cjs [--root <abs>] [--self-test]
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

// A view type with no type-specific field reference of its own, and why.
const EXCUSED = {
  record_detail: 'renders one record through the record layout -- no view-level field slots',
  master_detail: 'a list plus a record layout; both halves are checked by their own configs',
  pivot:         'dimensions and metrics are checked by the pivot config, not by view-level slots',
  table:         'a table points at fields through its COLUMN list, which is checked as columns',
  // Honest, and deliberately visible rather than absent: these three carry card
  // slots (photo / slot1 / lines) that ARE field references and are NOT covered
  // by the pill either. That gap is older and wider than T1443, which named five
  // view types; it is written down here so the next audit finds a decision
  // instead of a silence.
  list:          'card slots are field references and are NOT covered yet -- gap recorded, wider than T1443',
  gallery:       'card slots are field references and are NOT covered yet -- gap recorded, wider than T1443',
  miniatures:    'card slots are field references and are NOT covered yet -- gap recorded, wider than T1443',
};

function run(root) {
  const vr = fs.readFileSync(path.join(root, 'frontend/src/widgets/viewRenderers.js'), 'utf8');
  const rt = fs.readFileSync(path.join(root, 'frontend/src/widgets/ViewRouter.jsx'), 'utf8');
  const block = (vr.split('export const VIEW_RENDERERS = {')[1] || '').split('\n};')[0];
  const types = [...block.matchAll(/^\s*([a-z_]+):/gm)].map((m) => m[1]);
  if (!types.length) throw new Error('VIEW_RENDERERS parsed to ZERO view types -- refusing to report OK');

  const refsBlock = (rt.split('const VIEW_FIELD_REFS = {')[1] || '').split('\n};')[0];
  if (!refsBlock) throw new Error('VIEW_FIELD_REFS not found in ViewRouter.jsx -- the table moved or was renamed');
  const listed = [...refsBlock.matchAll(/^\s*([a-z_]+):/gm)].map((m) => m[1]);
  // A type may also keep its own branch (the chart does, deliberately).
  const branched = [...rt.matchAll(/v\?\.type === '([a-z_]+)'/g)].map((m) => m[1]);

  const problems = [];
  for (const t of types) {
    if (listed.includes(t) || branched.includes(t) || EXCUSED[t]) continue;
    problems.push(`view type '${t}' has no field-reference entry -- a deleted column it points at `
      + 'will show as an empty view with no warning. Add it to VIEW_FIELD_REFS in ViewRouter.jsx, '
      + 'or to EXCUSED here with the reason');
  }
  for (const t of Object.keys(EXCUSED)) {
    if (!types.includes(t)) problems.push(`EXCUSED names view type '${t}', which no longer exists -- drop it`);
    else if (listed.includes(t)) problems.push(`EXCUSED names '${t}', but VIEW_FIELD_REFS covers it now -- `
      + 'an unneeded exception would excuse it again if the entry were removed');
  }
  return { problems, types: types.length, listed: listed.length };
}

const args = process.argv.slice(2);
const root = (args.find((a) => a.startsWith('--root=')) || '').slice(7)
  || (args.includes('--root') ? args[args.indexOf('--root') + 1] : '')
  || path.join(__dirname, '..', '..');

if (args.includes('--self-test')) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 't1443-'));
  for (const rel of ['frontend/src/widgets/viewRenderers.js', 'frontend/src/widgets/ViewRouter.jsx']) {
    fs.mkdirSync(path.join(tmp, path.dirname(rel)), { recursive: true });
    fs.copyFileSync(path.join(root, rel), path.join(tmp, rel));
  }
  const clean = run(tmp).problems.length;
  const p = path.join(tmp, 'frontend/src/widgets/ViewRouter.jsx');
  fs.writeFileSync(p, fs.readFileSync(p, 'utf8').replace(/^\s*scheduler:\s*\[.*$/m, ''));
  const after = run(tmp).problems;
  fs.rmSync(tmp, { recursive: true, force: true });
  const caught = after.some((x) => x.includes("'scheduler'"));
  console.log(`check_view_integrity_refs --self-test: clean tree ${clean} problem(s); `
    + `removing the scheduler entry is ${caught ? 'CAUGHT' : 'MISSED'}`);
  process.exit(caught && clean === 0 ? 0 : 1);
}

let res;
try { res = run(root); }
catch (e) { console.log('check_view_integrity_refs: ' + e.message); process.exit(2); }
if (res.problems.length) {
  console.log(`check_view_integrity_refs: ${res.problems.length} problem(s) across ${res.types} view type(s)`);
  for (const p of res.problems) console.log('  - ' + p);
  process.exit(1);
}
console.log(`check_view_integrity_refs: OK (${res.types} view type(s); ${res.listed} with field-reference `
  + `entries, ${Object.keys(EXCUSED).length} documented exception(s)) in ${root}`);
