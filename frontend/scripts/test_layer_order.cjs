#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_layer_order.cjs (T1600)
 *
 * The z-index scale in constants.js is a list of numbers. What it is FOR is a
 * list of answers to one question, and that question is never the number:
 *
 *     WHAT CAN BE ON SCREEN AT THE SAME TIME, AND WHICH ONE MUST WIN?
 *
 * T1488 named the tiers without moving anything and T1598 migrated with a
 * zero-numeric-change rule, so both deliberately left the ORDER unexamined. It
 * was wrong in two places, and both were user-visible:
 *
 *  1. `DbOfflineOverlay` and `ForceReloadOverlay` sat at 9999, under every
 *     dialog. A user in a bulk edit when the database drops sees the dialog
 *     stop responding and does NOT see "Reconnecting... your work is safe",
 *     which was written for exactly that moment. And the deeper the user is in
 *     their work, the higher the open dialog and the surer the message is
 *     hidden.
 *  2. The two drag ghosts disagreed -- one at 9998 (under every dialog), one at
 *     10000 -- while the drop-target outline of one of them sat at the ghost's
 *     level. One role, three numbers.
 *
 * So this file does not check that the constants exist. It checks the ORDER, and
 * it checks it against the TREE rather than against a copy of the same list:
 * assertion 4 finds every numeric z-index literal still in the source and
 * requires it to be below the alert tier. A modal added tomorrow at 60000 makes
 * the offline overlay invisible again, in a file nobody thinks of as related --
 * that is the failure this exists to catch, and no per-file review would.
 *
 * A note on what is NOT asserted: nothing here says the numbers must be these
 * numbers. Tiers may be renumbered freely as long as the ORDER survives, which
 * is the only part a user can perceive.
 */
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const R = require('./gate_report.cjs').makeReport();   // T1606: one reporter; it truncates the ENTRY, never the list
const ok = R.ok;

// ── read the scale out of constants.js, in source order ──────────────────────
const consts = read('constants.js');
const block = consts.slice(consts.indexOf('export const Z = {'));
const body  = block.slice(0, block.indexOf('};'));
const tiers = [...body.matchAll(/^\s*([a-zA-Z]+)\s*:\s*(\d+)\s*,/gm)].map(m => [m[1], Number(m[2])]);
const Z = Object.fromEntries(tiers);
ok('the scale parses', tiers.length >= 8, 'found ' + tiers.length + ' tiers');

// ── 1. written in the order it applies ───────────────────────────────────────
{
  const outOfOrder = tiers.filter((t, i) => i > 0 && t[1] <= tiers[i - 1][1])
                          .map((t, i) => t[0]);
  ok('the scale is strictly increasing in source order', outOfOrder.length === 0,
     'a tier is written out of order, so reading the list top to bottom lies: ' + outOfOrder.join(', '));
}

// ── 2. the relations that a user can actually perceive ───────────────────────
const rel = (a, op, b, why) => {
  const va = Z[a], vb = Z[b];
  if (va == null || vb == null) { ok(a + ' ' + op + ' ' + b, false, 'missing tier: ' + (va == null ? a : b)); return; }
  ok(a + ' ' + op + ' ' + b + '  (' + why + ')', op === '>' ? va > vb : va < vb, va + ' vs ' + vb);
};
rel('alert', '>', 'dialog',     'the failure message must cover the dialog it froze');
rel('alert', '>', 'inspector',  'a dialog opened FROM a modal sits higher still');
rel('alert', '>', 'drag',       'a drag ghost must not hide the message that the database is gone');
rel('alert', '<', 'toast',      'a toast is the one thing allowed over an alert');
rel('drag',  '>', 'dropTarget', 'you must see what you are carrying, over the outline of where it lands');
rel('drag',  '>', 'dialog',     'a ghost that goes UNDER a dialog is the bug this ticket names');
rel('dropTarget', '>', 'popover', 'the outline is drawn over the page it targets');
rel('toast', '<', 'skiplink',   'the keyboard escape hatch is above everything');

// ── 3. the family uses the names, not numbers ────────────────────────────────
const ASSIGNED = {
  'components/DbOfflineOverlay.jsx':  ['Z.alert'],
  'components/ForceReloadOverlay.jsx':['Z.alert'],
  'components/pointerDrag.jsx':       ['Z.drag'],
  'components/crossSectionDrag.jsx':  ['Z.drag', 'Z.dropTarget'],
};
for (const [f, names] of Object.entries(ASSIGNED)) {
  const src = read(f);
  for (const n of names) ok(f + ' uses ' + n, src.includes(n), 'not found');
  ok(f + ' carries no numeric z-index any more',
     !/zIndex:\s*\d/.test(src) && !/\bz-\[\d/.test(src),
     'a raw layer number is back');
}

// ── 4. nothing in the tree outranks the alert tier ───────────────────────────
// The only assertion here that looks OUTSIDE this ticket's files, and the only
// one that can catch the regression coming back from somewhere unrelated.
{
  // No exemption list. I wrote one ('Toast.jsx', 'SkipLink.jsx') and then
  // measured it: no file in the tree carries a literal at or above the alert
  // tier at all -- Toast uses the NAME, and SkipLink.jsx does not exist. A skip
  // list that skips nothing, half of it pointing at a missing file, is the same
  // shape as a baseline number below its own floor: it reads like a rule and is
  // not one. If a legitimate above-alert layer ever appears, this should go red
  // and make somebody decide, which is the whole point.
  const offenders = [];
  const walk = (dir) => {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) { walk(p); continue; }
      if (!/\.jsx?$/.test(e.name)) continue;
      const rel = path.relative(SRC, p);
      if (rel === 'constants.js') continue;
      const src = fs.readFileSync(p, 'utf8');
      for (const m of src.matchAll(/zIndex:\s*(\d+)|(?<![\w-])z-\[(\d+)\]/g)) {
        const v = Number(m[1] ?? m[2]);
        if (v >= Z.alert) offenders.push(rel + ': ' + v);
      }
    }
  };
  walk(SRC);
  ok('no numeric layer in the tree reaches the alert tier', offenders.length === 0,
     'these would cover "Reconnecting... your work is safe": ' + offenders.join(', '));
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
