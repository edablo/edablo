#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_chip_unlink_target.cjs (T1460)
 *
 * The unlink button on a linked-record chip is a DESTRUCTIVE control that touch
 * devices show permanently (mouse users only see it on hover), and it measured
 * 20x12 px, two pixels from the chip's text. On the client's own tables that was
 * the only sub-40 target on the page -- and a tap meant for the chip detached the
 * record instead.
 *
 * It may not simply be given `data-tap` (40x40): the strip stacks chips on a
 * 22 px pitch inside a table cell, so a 40 px control pushes its neighbours out.
 * index.css says exactly that, one comment above the rule this guards. So the BOX
 * stays and the HIT AREA reaches outward -- sideways into the cell padding, and
 * only ~1 px vertically, because the next chip is 2 px away and an overlap would
 * make a tap ambiguous about WHICH link it detaches.
 *
 * Measured in headless Chromium (iPhone 13) by sampling elementFromPoint over the
 * button, before and after: hit area 252 -> 522 px2, box 20x12 -> 28x18, gap from
 * the chip text 0 -> 6 px, row heights and strip height UNCHANGED (18/18/18, 58),
 * and zero points inside this chip's row resolving to a neighbour's button in
 * either state. What this file guards is that those four decisions stay made.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

const picker = read('components/LinkedRecordPicker.jsx');
const css = read('index.css');

// The chip strip's unlink button -- the one the cell renders per chip.
// NOT `[^>]*`: this button's attributes contain JSX arrow functions, so the first
// `>` inside `e => e.stopPropagation()` ends the match long before the tag does.
// The guard's own first version failed on correct code for exactly that reason --
// the same shape as the `[^)]*` slip in test_widget_failure_messages.cjs (T1431).
const btnStart = picker.indexOf('<button data-tap-pad');
const btnEnd = btnStart < 0 ? -1 : picker.indexOf("title={t('controls.remove')}", btnStart);
const btn = btnStart >= 0 && btnEnd > btnStart ? picker.slice(btnStart, btnEnd + 14) : '';
ok('the chip unlink button opts into the padded hit area', btn.length > 0,
   "no <button data-tap-pad ... title={t('controls.remove')}> found");
ok('...and is WIDER on touch', /\[@media\(hover:none\)\]:w-7/.test(btn), btn.slice(0, 160));
ok('...and stands away from the chip text on touch', /\[@media\(hover:none\)\]:ml-1\.5/.test(btn), btn.slice(0, 160));
ok('...and fills the row height it already occupies', /\[@media\(hover:none\)\]:self-stretch/.test(btn), btn.slice(0, 160));
// KL-654 / T711: hidden on touch would make it unreachable, not safer.
ok('...and stays VISIBLE on touch (KL-654)', /\[@media\(hover:none\)\]:opacity-100/.test(btn), btn.slice(0, 160));
// data-tap is the 40x40 rule; on this control it would push chips out of the cell.
ok('...and does NOT take the 40px rule that would break the strip',
   !/\bdata-tap\b(?!-pad)/.test(btn), 'data-tap on a chip control');

// Both triggers, like every other touch rule in this file (T997/T711): the media
// query for real touch devices, the html attribute for the ones that lie about it.
// There is more than one such block in this file, so pick the one that CONTAINS
// the rule rather than the first one that matches the header.
const blocks = [...css.matchAll(/@media \(hover: none\), \(pointer: coarse\) \{[\s\S]*?\n\}/g)].map(m => m[0]);
const mq = blocks.find(b => /\[data-tap-pad\]::after/.test(b)) || null;
ok('the padded-hit rule exists under the media query', !!mq,
   blocks.length + ' coarse-pointer block(s), none holding [data-tap-pad]::after');
ok('...and under html[data-pointer="touch"] too',
   /html\[data-pointer="touch"\] \[data-tap-pad\]::after/.test(css), 'second trigger missing');

// The reach itself: sideways yes, vertical almost none.
for (const scope of ['media', 'attr']) {
  const src = scope === 'media' ? (mq || '') : css;
  const rule = (src.match(/\[data-tap-pad\]::after \{[^}]*\}/) || [''])[0];
  const px = (prop) => { const m = rule.match(new RegExp(prop + ':\\s*(-?\\d+)px')); return m ? Math.abs(+m[1]) : null; };
  ok(scope + ': the hit area reaches sideways', (px('left') ?? 0) >= 4 && (px('right') ?? 0) >= 4, rule);
  ok(scope + ': ...but not far enough vertically to reach the next chip',
     (px('top') ?? 99) <= 2 && (px('bottom') ?? 99) <= 2, rule);
  ok(scope + ': ...and the box is positioned so the pseudo-element anchors to it',
     /\[data-tap-pad\] \{[^}]*position: relative/.test(src), 'no position:relative');
}

console.log('\n=== ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
