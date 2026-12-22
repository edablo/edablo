#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_format_inherits_from_field.cjs -- T1779
 *
 * One rule, asserted where it is DECIDED and where it is SAID.
 *
 * The decision lives in the renderer and has since T1357: an unset format key on
 * a widget means "take it from the field". The saying lives in four controls, and
 * two of them used to keep it secret -- prefix and suffix invited typing ("e.g.
 * €") while decimals and separator offered a visible "Auto (from field)" row.
 * Same rule, half announced.
 *
 * Why a gate rather than a comment: the two halves are in different files and
 * nothing connects them. A later edit can change the renderer's fallback, or
 * reword a placeholder back to an example, and the other half will not notice.
 *
 * ⚠ This gate asserts the CONTRACT, not the wording of a sentence. It checks that
 * the fallback exists in the renderer and that no format control in either panel
 * advertises an EXAMPLE value where it should advertise inheritance.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── 1. the renderer decides: unset key -> the field's value
const statValue = rd('widgets/StatTile/statValue.js');
ok(/decimals:\s*\(config\?\.decimals\s*!=\s*null\)/.test(statValue),
   'statValue: decimals falls back to the field when the config key is unset');
ok(/separator:\s*\(config\?\.separator\s*!=\s*null\)/.test(statValue),
   'statValue: separator falls back to the field when the config key is unset');
// `!= null`, not `in config`: WidgetConfigPanel merges patches, so a patch
// carrying undefined still creates the key and `in` would read it as set. The
// file says this out loud; the gate keeps it true.
ok(!/'decimals'\s+in\s+config/.test(statValue),
   'statValue: "unset" is null-or-absent, never `in config` (T1357)');

const statIndex = rd('widgets/StatTile/index.jsx');
for (const k of ['prefix', 'suffix']) {
  ok(new RegExp(`fieldMeta\\?\\.${k}`).test(statIndex),
     `StatTile/index.jsx: ${k} falls back to the field`);
}
const pivotIndex = rd('widgets/Pivot/index.jsx');
ok(/fmt\s*&&\s*fmt\.prefix/.test(pivotIndex),
   'Pivot/index.jsx: the metric prefix falls back to the number field');

// ── 2. every format control SAYS it, in the same words
const AUTO = 'Auto (from field)';
const panels = [
  ['widgets/StatTile/Config.jsx', ['prefix', 'suffix', 'decimals', 'separator']],
  ['components/widgetConfig/viewDisplayCfgs/PivotDisplayCfg.jsx', ['prefix', 'suffix', 'decimals', 'separator']],
];
for (const [rel, keys] of panels) {
  const src = rd(rel);
  ok(src.split(AUTO).length - 1 >= keys.length,
     `${rel}: all ${keys.length} format controls offer "${AUTO}" (found ${src.split(AUTO).length - 1})`);
  // The failure this replaces: a placeholder that shows an EXAMPLE reads as
  // "type something here", which is the opposite of what blank does.
  ok(!/placeholder="e\.g\. (€|PLN)"/.test(src),
     `${rel}: no format control advertises an example value instead of inheritance`);
  ok(!/placeholder="auto"/.test(src),
     `${rel}: no format control says a terse lowercase "auto" -- same promise, weaker voice`);
}

if (fails.length) {
  console.error(`FAIL test_format_inherits_from_field: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_format_inherits_from_field (${pass} checks)`);
