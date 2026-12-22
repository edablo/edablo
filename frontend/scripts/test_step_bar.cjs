#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_step_bar.cjs (T1663)
 *
 * The numbered step strip, after T1531 moved it out of RecordFormModal into one
 * shared component with TWO callers (the record form's pages and the stage
 * widget's status path). What this guards is the pair of promises T1663 was
 * opened for, both of which are invisible in a diff and silent when broken:
 *
 *  * THE SCROLLBAR IS HIDDEN **AND** REPLACED. Hiding it alone is the defect:
 *    the strip scrolls, nothing says so, and on a phone steps 3+ are simply
 *    unreachable-looking. The three sibling strips (SectionNav, UserDropdownBar,
 *    UserTabsBar) all hide it and show arrows instead; that is the house idiom
 *    and this one now matches it rather than inventing a fourth.
 *
 *  * THE STRIP SCROLLS TO THE STEP YOU ARE ON. This is the worse half and the
 *    one with no visual tell: at eight stages the current step can sit off-screen
 *    from the moment it becomes current, so the strip is not merely unhelpful,
 *    it is pointing at something you cannot see. It is keyed on `index` and not
 *    on a click BECAUSE both callers move the step programmatically -- the form
 *    jumps to the first page that failed validation, the stage strip follows the
 *    record's status. A pointer-bound version would fix the half that never broke.
 *
 * ⚠ Source assertions, not behaviour: scrollIntoView and edge measurement need a
 * real layout, and this repo's .cjs harnesses are plain node with no DOM. So this
 * pins the AGREEMENT (which hook, which key, which guard) and leaves "does it
 * actually scroll" to a browser check. That limit is the reason each assertion
 * below names the property rather than the spelling wherever it can.
 *
 * ⚠ And per KL-894: the one NEGATIVE assertion here (no private canLeft/canRight)
 * passes when its pattern finds nothing, so a pattern that stopped matching would
 * be indistinguishable from a clean file. Its pattern is proved directly, against
 * the sibling code it exists to keep out.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');

const bar = read('components/StepBar.jsx');

// A regex that matches nothing would make every assertion below vacuously true,
// so prove the file was read and is the file we think it is, first.
ok('StepBar.jsx read and is the step strip (' + bar.length + ' chars)',
   bar.length > 1500 && /function StepBar\(/.test(bar) && /aria-current=/.test(bar), bar.length);

// --- 1. hidden scrollbar, and something in its place -----------------------
ok('the scrollbar is still hidden (a visible bar in a 28px strip eats the labels)',
   /scrollbarWidth:\s*'none'/.test(bar));
// `<ChevronLeft`, not `ChevronLeft`: the bare name also matches the IMPORT, so the
// assertion passed on a file whose arrows had been renamed out of the JSX and only
// the import survived -- caught by the reverse control, which is the only thing that
// could have caught it. Assert the RENDER, not the presence of a symbol.
ok('...and it is REPLACED: both arrows are RENDERED, not merely imported',
   /<ChevronLeft\b/.test(bar) && /<ChevronRight\b/.test(bar),
   'hiding the bar with no affordance is exactly the T1663 defect');
ok('each arrow appears only when that side has more to show',
   /!edges\.atStart/.test(bar) && /!edges\.atEnd/.test(bar),
   'an arrow that is always there points at nothing at the ends');
ok('the arrows are reachable without sight (they are the only way to scroll on a phone)',
   (bar.match(/aria-label="Scroll steps (left|right)"/g) || []).length === 2);

// --- 2. the scroll state is the SHARED one, not a fourth private copy ------
ok('scroll state comes from the shared hook (T1589), which is the copy that also '
   + 'sees `steps` growing while nothing scrolled',
   /useScrollEdges/.test(bar) && /from '\.\.\/hooks\/useScrollEdges'/.test(bar));

const PRIVATE_PAIR = /\bcanLeft\b|\bcanRight\b|\bsetCanRight\b|scrollWidth\s*-\s*/;
// CODE ONLY, comments blanked. The header of StepBar.jsx EXPLAINS that it grew no
// private canLeft/canRight pair, so matching prose would fail this on the very
// sentence promising the opposite -- measured here on the first run, and the same
// trap test_deploy_asset_carry.py sidesteps with its own source_lines().
const code = bar.split('\n')
  .map((ln) => (/^\s*(\/\/|\*|\/\*)/.test(ln) ? '' : ln)).join('\n');
ok('the comment stripper left the code behind (' + code.length + ' of ' + bar.length + ' chars)',
   code.length > 2000 && /function StepBar\(/.test(code) && !/T1589\), not from a private/.test(code),
   'if this over-stripped, the negative assertion below is vacuous');
// POSITIVE CONTROL for the negative assertion that follows. The snippet is the
// shape UserTabsBar actually uses; if this stops matching it, the assertion below
// has stopped meaning anything and would still pass.
ok('the private-bookkeeping pattern still recognises the sibling shape it excludes',
   PRIVATE_PAIR.test("const [canLeft, setCanLeft] = useState(false);"),
   'positive control -- without it the next assertion is vacuous');
ok('...and StepBar grew no such pair of its own',
   !PRIVATE_PAIR.test(code), 'a fourth copy of the scroll bookkeeping');

// --- 3. the strip follows the current step ---------------------------------
ok('the current step is scrolled into view',
   /scrollIntoView\(/.test(bar), 'the worse half of T1663: you cannot see where you are');
ok('...centred, and without dragging the dialog vertically',
   /inline:\s*'center'/.test(bar) && /block:\s*'nearest'/.test(bar),
   "block:'nearest' is what keeps scrollIntoView from moving every scrollable ancestor");
ok('...keyed on the step INDEX, so a programmatic move follows too',
   /useEffect\([\s\S]*?\}, \[index[,\]]/.test(bar),
   'both callers change the step without a click; a pointer-bound version misses them');
ok('...and skipped entirely when the strip fits, so a short form scrolls nothing',
   /if \(!edges\.scrollable/.test(bar),
   'scrollIntoView walks every scrollable ancestor -- on a strip that fits it is all cost, no effect');

// --- 4. what must NOT change -----------------------------------------------
ok('the strip still renders nothing at all for an empty step list',
   /if \(!steps\.length\) return null;/.test(bar));
ok('a step is still only clickable when the caller says so (an inert-looking '
   + 'button beats a pressable one that does nothing)',
   /const pickable = \(i\) => Boolean\(onPick && canPick && canPick\(i\)\)/.test(bar));

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
