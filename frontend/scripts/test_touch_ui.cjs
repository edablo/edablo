#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_touch_ui.cjs (T1514) -- isTouchUI() decides what a finger does.
 *
 * `utils/touchUI.js` had no test and no mention in one. It is seventeen lines,
 * and T1346 hangs the touch gating of the Calendar and the Kanban on it: on an
 * iPad the answer decides whether a drag SCROLLS the page or PATCHES a date. A
 * regression here comes back as KL-655 -- the gesture does the other thing, with
 * no error anywhere.
 *
 * The order of its three signals is the whole contract and each rung exists for
 * a measured reason:
 *   1. <html data-pointer> -- the last REAL pointerdown. It wins because
 *      Chrome's "Desktop site" lies to media queries: a phone reports a fine
 *      pointer and hover, and the finger is still a finger.
 *   2. (hover: none) -- the honest answer on a phone BEFORE any pointerdown has
 *      happened, i.e. on the very first render.
 *   3. anything throws -- false. A render decision must not take the page down.
 *
 * The REAL function is extracted from source, so a rewrite that keeps the name
 * and loses the precedence fails here rather than on somebody's tablet.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src', 'utils', 'touchUI.js');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS  ' : 'FAIL  ') + label + (!cond && extra !== undefined ? '  => ' + extra : ''));
};

const src = fs.readFileSync(SRC, 'utf8').replace(/export function/g, 'function');

/** Run isTouchUI() against a fabricated DOM. `hover` is what (hover: none) says. */
function withEnv({ pointer, hover, boom }) {
  const document = { documentElement: { dataset: pointer === undefined ? {} : { pointer } } };
  const window = {
    matchMedia: (q) => {
      if (boom === 'matchMedia') throw new Error('no matchMedia here');
      return { matches: q === '(hover: none)' ? !!hover : false };
    },
  };
  if (boom === 'document') {
    return new Function('window', 'return (function(){ ' + src + '\nreturn isTouchUI; })();')(window)();
  }
  return new Function('document', 'window', 'return (function(){ ' + src + '\nreturn isTouchUI; })();')(document, window)();
}

// 1. the marker wins, in BOTH directions, whatever the media query says
ok('data-pointer=touch means touch, even when hover says otherwise',
   withEnv({ pointer: 'touch', hover: false }) === true);
ok('data-pointer=fine means NOT touch, even when (hover: none) matches',
   withEnv({ pointer: 'fine', hover: true }) === false,
   'this is the Chrome "Desktop site" case inverted -- the marker is the measurement');

// 2. before any pointerdown, the media query is the honest answer
ok('no marker + (hover: none) -> touch', withEnv({ hover: true }) === true);
ok('no marker + hover available -> not touch', withEnv({ hover: false }) === false);
ok('an unknown marker value falls through to the media query, not to a guess',
   withEnv({ pointer: 'coarse-ish', hover: true }) === true);

// 3. a render decision must not take the page down
ok('matchMedia throwing answers false rather than propagating',
   withEnv({ boom: 'matchMedia' }) === false);
ok('no document at all answers false rather than propagating',
   withEnv({ boom: 'document', hover: true }) === false);

// The precedence itself, stated as one assertion: the marker is consulted
// BEFORE the media query. A rewrite that reads the query first passes every
// case above except this one.
ok('the marker is read BEFORE the media query',
   src.indexOf('dataset.pointer') < src.indexOf('matchMedia'),
   'precedence inverted: Chrome "Desktop site" would win over a real finger');

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
