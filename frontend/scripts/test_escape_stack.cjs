#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_escape_stack.cjs -- T1345.
 * Run: node frontend/scripts/test_escape_stack.cjs   (plain node, no framework)
 *
 * The rule "every picker / dropdown / popover: Escape AND click-away" was broken from
 * two directions at once, and neither was visible in review:
 *
 *  (a) SmartPortal handled only `mousedown`, so 16 of its ~70 callers had no Escape at
 *      all -- including three whose own comments PROMISED it. Escape now lives in
 *      SmartPortal, next to click-away, because it is a property of being a floating
 *      layer rather than of any one menu.
 *  (b) 17 sites registered their OWN keydown listener on window/document. Those bypass
 *      the stack in hooks/useEscapeKey.js, where the topmost handler wins -- so one
 *      Escape closed the popover AND whatever it was standing on.
 *
 * This gate holds both halves. A raw keydown listener that tests for 'Escape' is only
 * allowed with an entry in ALLOW below, naming why the stack cannot express it.
 * Inline JSX onKeyDown (Escape typed INSIDE an input) is deliberately out of scope --
 * it is scoped to the focused control and arbitrates nothing.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// file -> why a raw listener is right here. Anything else is a regression.
const ALLOW = {
  'hooks/useEscapeKey.js':
    'the stack itself -- this is the one listener every other Escape rides on',
  'widgets/CadViewer/DxfView.jsx':
    'CAD canvas keyboard (measure/pan/zoom); Escape cancels a measurement in progress, not a layer',
  'widgets/CadViewer/StepView.jsx':
    'same, the 3D viewer canvas',
};

function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.jsx?$/.test(e.name)) out.push(p);
  }
  return out;
}

let pass = 0, fail = 0;
const offenders = [];
for (const file of walk(SRC)) {
  const rel = path.relative(SRC, file).split(path.sep).join('/');
  const lines = fs.readFileSync(file, 'utf8').split('\n');
  lines.forEach((line, i) => {
    if (!/addEventListener\(\s*['"]keydown['"]/.test(line)) return;
    // The handler is defined above its registration in every shape used here; look back
    // far enough to cover a multi-branch handler, and only backwards -- looking forward
    // catches the useEscapeKey call that REPLACED a listener and reports a false hit.
    const before = lines.slice(Math.max(0, i - 25), i + 1).join('\n');
    if (!/key\s*===\s*['"]Escape['"]/.test(before)) return;
    if (ALLOW[rel]) return;
    offenders.push(`${rel}:${i + 1}`);
  });
}
if (offenders.length) {
  fail++;
  console.error('FAIL: raw keydown listener handling Escape, bypassing the useEscapeKey stack:');
  for (const o of offenders) console.error('        ' + o);
  console.error('      Use `useEscapeKey(onClose, active)` instead -- it is a STACK, so the');
  console.error('      topmost open layer takes the key and the ones under it keep theirs.');
  console.error('      A genuine exception goes in ALLOW at the top of this file, with a reason.');
} else pass++;

// The other half: SmartPortal must keep handling Escape itself, or the ~70 callers that
// never wrote one silently lose it again.
const sp = fs.readFileSync(path.join(SRC, 'components/SmartPortal.jsx'), 'utf8');
if (/useEscapeKey\s*\(/.test(sp)) pass++;
else { fail++; console.error('FAIL: SmartPortal no longer registers Escape -- every caller without its own loses it'); }
if (/addEventListener\(\s*['"]mousedown['"]/.test(sp)) pass++;
else { fail++; console.error('FAIL: SmartPortal no longer handles click-away'); }

// And the stack must stay a stack: last registrant wins.
const hook = fs.readFileSync(path.join(SRC, 'hooks/useEscapeKey.js'), 'utf8');
if (/_stack\[_stack\.length - 1\]\(\)/.test(hook)) pass++;
else { fail++; console.error('FAIL: useEscapeKey no longer dispatches to the topmost handler only'); }

console.log(`test_escape_stack: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
