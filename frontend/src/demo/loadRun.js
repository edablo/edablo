// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/loadRun.js -- T2645: brings an opened demo (DemoRun.jsx) when it is needed.
//
// The start page is a few words and tiles, and it used to wait for every widget of
// the panel. Now DemoRun is a separate load: at once when the address names a demo,
// otherwise at the visitor's first sign of life on the page (a touch, a scroll, the
// mouse, a key), so it is usually there before a tile is clicked. One promise, so
// all callers share one load. The widgets speak through the panel's text files
// (PANEL_NS), so those come with it.
import i18next, { PANEL_NS, initI18n } from '../i18n/core';

let _run = null;
export function loadRun() {
  if (!_run) {
    _run = Promise.all([import('./DemoRun'), initI18n().then(() => i18next.loadNamespaces(PANEL_NS))]).then(([m]) => m);
    _run.catch(() => { _run = null; });      // a lost connection: the next call tries again
  }
  return _run;
}

const SIGNS = ['pointerdown', 'pointermove', 'touchstart', 'wheel', 'scroll', 'keydown'];
/** Load it at the visitor's first sign of life. */
export function loadRunOnFirstSign(win = window) {
  const opts = { capture: true, passive: true };
  const go = () => { SIGNS.forEach(n => win.removeEventListener(n, go, opts)); loadRun().catch(() => {}); };
  SIGNS.forEach(n => win.addEventListener(n, go, opts));
}
