#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1589 -- the scroll-edge signal, asserted without a browser.
 *
 * What this file can and cannot see, stated up front so nobody reads a green run
 * as more than it is: it exercises the ARITHMETIC (scrollEdgeState.js) and the
 * shape of the overlay component. It cannot see paint, it cannot see whether the
 * CSS class is actually wired, and it cannot see the touch media query. The part
 * that only a browser can answer is listed at the bottom of this file as the
 * manual check, rather than faked here and mistaken for coverage.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const box = loadModule(path.join(SRC, 'hooks', 'scrollEdgeState.js'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { edgeState, EDGE_EPSILON } = box;

// The loader could hand back a Proxy that answers every question truthily, which
// would make every assertion below pass INCLUDING the ones meant to fail (T1655).
ok('edgeState returns a plain object, not a proxy that agrees with everything',
   (() => { const r = edgeState({ scrollLeft: 0, scrollWidth: 10, clientWidth: 10 });
            return r && typeof r.atEnd === 'boolean' && Object.keys(r).length === 3; })(),
   JSON.stringify(edgeState({ scrollLeft: 0, scrollWidth: 10, clientWidth: 10 })));

// ── a box with nothing to reveal ────────────────────────────────────────────
{
  const s = edgeState({ scrollLeft: 0, scrollWidth: 300, clientWidth: 300 });
  ok('a box that fits is NOT scrollable', s.scrollable === false, JSON.stringify(s));
  ok('and a box that fits reports both ends reached, so no hint is drawn',
     s.atStart && s.atEnd, 'a table that happens to fit must not gain a permanent smudge');
}

// ── the phone in the ticket: 694 px of content in a 348 px window ───────────
{
  const at = (left) => edgeState({ scrollLeft: left, scrollWidth: 694, clientWidth: 348 });
  const start = at(0);
  ok('at rest the right edge signals more content', start.scrollable && start.atStart && !start.atEnd,
     JSON.stringify(start));
  const mid = at(150);
  ok('mid-scroll BOTH edges signal', mid.scrollable && !mid.atStart && !mid.atEnd, JSON.stringify(mid));
  const end = at(694 - 348);
  ok('at the far end the right hint is gone', end.atEnd && !end.atStart, JSON.stringify(end));
}

// ── the tolerance, which is the whole reason this is a module ───────────────
{
  // devicePixelRatio 2.625 on the phone in the ticket: scrollLeft lands fractional
  // and `scrollLeft + clientWidth` stops a sliver short of scrollWidth. Without
  // slack the hint stays painted at the true end -- forever, on exactly the
  // screens this ticket exists for.
  const shy = edgeState({ scrollLeft: 345.6, scrollWidth: 694, clientWidth: 348 });
  ok('a fractional scrollLeft a sliver short of the end still counts as the end',
     shy.atEnd === true, `694 - (345.6+348) = ${(694 - (345.6 + 348)).toFixed(2)} px short`);
  // The same sliver at the OTHER end, which is not symmetric by luck: a swipe
  // back to the start also lands fractional, and without slack the LEFT hint
  // stays painted over the first column at rest. Found by mutating `atStart`'s
  // tolerance away and watching this suite stay fully green.
  const shyStart = edgeState({ scrollLeft: 0.4, scrollWidth: 694, clientWidth: 348 });
  ok('a fractional scrollLeft a sliver past zero still counts as the start',
     shyStart.atStart === true, '0.4 px of drift must not leave a hint over column one');
  ok('and a real first step away from the start does signal',
     edgeState({ scrollLeft: 40, scrollWidth: 694, clientWidth: 348 }).atStart === false, '40 px is scrolled');

  const reallyShort = edgeState({ scrollLeft: 300, scrollWidth: 694, clientWidth: 348 });
  ok('but a genuinely unscrolled remainder is NOT swallowed by the tolerance',
     reallyShort.atEnd === false, '46 px left to reveal must still signal');
  ok('the epsilon is a named export, so the two sides cannot drift apart',
     EDGE_EPSILON === 1, String(EDGE_EPSILON));
  const hair = edgeState({ scrollLeft: 0, scrollWidth: 300.5, clientWidth: 300 });
  ok('half a pixel of overflow is not "scrollable"', hair.scrollable === false, JSON.stringify(hair));
}

// ── junk in, defined answer out ─────────────────────────────────────────────
{
  const nothing = edgeState(null);
  ok('a missing measurement reports not-scrollable instead of throwing',
     nothing.scrollable === false, JSON.stringify(nothing));
  const nan = edgeState({ scrollLeft: NaN, scrollWidth: NaN, clientWidth: NaN });
  ok('NaN measurements do not produce a hint', nan.scrollable === false, JSON.stringify(nan));
}

// ── the overlay is a SIBLING of the scroller, never a child ─────────────────
{
  const fs = require('fs');
  const src = fs.readFileSync(path.join(SRC, 'components', 'ScrollEdges.jsx'), 'utf8');
  ok('the overlay renders nothing when there is nothing to scroll',
     /if\s*\(!edges\s*\|\|\s*!edges\.scrollable\)\s*return null/.test(src),
     'an always-mounted overlay would darken every table that fits');
  ok('the overlay cannot eat the swipe it advertises',
     /pointer-events\s*:\s*none/.test(fs.readFileSync(path.join(SRC, 'index.css'), 'utf8')
       .split('.edablo-scroll-edge {')[1].split('}')[0]),
     'pointer-events:none must be on .edablo-scroll-edge itself');
  ok('it is hidden from assistive tech -- it carries no information a screen reader lacks',
     (src.match(/aria-hidden="true"/g) || []).length === 2, 'both strips need it');
}

// ── the box may not exist yet when the hook mounts ──────────────────────────
// This is a SOURCE-SHAPE assertion and therefore a proxy, not proof -- stated
// plainly so nobody reads it as the browser check it replaces. It exists because
// the first version of this hook shipped broken in a way nothing above could see:
// it took a ref OBJECT and read it in a layout effect with stable deps, so for a
// scroller mounted conditionally (Matrix: `{rows && !setupIssue && ...}`) the
// element did not exist at first layout, the effect bailed, and nothing ever
// re-ran. Measured on dev: a 676 px board in a 348 px window with no hint at all.
{
  const fs = require('fs');
  const hook = fs.readFileSync(path.join(SRC, 'hooks', 'useScrollEdges.js'), 'utf8');
  ok('the hook takes a CALLBACK ref, so it fires when the box appears late',
     /const ref = useCallback\(\(el\)/.test(hook),
     'a ref object mutating does not re-run an effect -- the hint never arrives');
  ok('and the layout effect depends on the NODE, not on a ref',
     /\}, \[measure, node\]\);/.test(hook),
     'deps that never change mean the effect runs once, against nothing');
}

// ── the CSS the component names must actually exist ─────────────────────────
{
  const fs = require('fs');
  const css = fs.readFileSync(path.join(SRC, 'index.css'), 'utf8');
  const src = fs.readFileSync(path.join(SRC, 'components', 'ScrollEdges.jsx'), 'utf8');
  for (const cls of new Set(src.match(/edablo-scroll-edge[\w-]*/g) || [])) {
    ok(`the class .${cls} is declared in index.css`, css.includes(`.${cls}`),
       'a classname with no rule behind it fails silently -- nothing renders and nothing errors');
  }
  ok('the signal is gated to touch under BOTH triggers (T997), not one',
     /@media \(hover: none\), \(pointer: coarse\) \{ \.edablo-scroll-edge/.test(css)
     && /html\[data-pointer="touch"\] \.edablo-scroll-edge/.test(css),
     'the media query alone is a LIE in Chrome "Desktop site"');
  ok('the darkening alpha is a named token, not a number inside a gradient (T964)',
     /--shadow-scroll-a:/.test(css) && !/rgb\(0 0 0 \/ 0\.\d+\)[^;]*linear-gradient/.test(css),
     'a literal alpha here would be the one constant nobody can retune');
}

console.log(`\n${pass} passed, ${fail} failed`);
// STILL ONLY A BROWSER CAN ANSWER: that the strip is visible over a group-header
// row and over a frozen cell (z-index 7 vs the frozen cell's 6), and that it sits
// inside a non-scrolling ancestor rather than scrolling away with the content.
process.exit(fail ? 1 : 0);
