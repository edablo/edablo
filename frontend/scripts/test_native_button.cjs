#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2733: what the browser opens after a press of a Baserow button field.
 * Runs the real openAddresses (components/NativeButton.jsx) and safeHref. */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const openAddresses = requireExport(path.join(SRC, 'components/NativeButton.jsx'), 'openAddresses');

let fail = 0, pass = 0;
const eq = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (ok) pass++; else { fail++; console.log(`FAIL ${name}\n  got  ${JSON.stringify(got)}\n  want ${JSON.stringify(want)}`); }
};

function run(list, { tab = false, blocked = false } = {}) {
  const log = [];
  const win = {
    location: { assign: (u) => log.push(['here', u]), origin: 'https://x.test', href: 'https://x.test/' },
    // as in a browser: with 'noopener' the answer is null although the tab opened
    open: (u, _name, how) => {
      if (blocked) return null;
      if (/noopener/.test(how || '')) { log.push(['new', u]); return null; }
      return { location: { replace: (to) => log.push(['new', to]) } };
    },
  };
  const t = tab ? { location: { replace: (u) => log.push(['tab', u]) }, close: () => log.push(['close']) } : null;
  global.window = win;
  return [openAddresses(list, t), log];
}
const A = 'https://a.test/1', B = 'https://b.test/2';
eq('nothing to open', run([]), [true, []]);
eq('nothing, but a tab was opened: closed again', run([], { tab: true }), [true, [['close']]]);
eq('a new tab uses the one opened by the click', run([{ url: A, newTab: true }], { tab: true }), [true, [['tab', A]]]);
eq('the same tab goes last', run([{ url: A, newTab: false }, { url: B, newTab: true }], { tab: true }), [true, [['tab', B], ['here', A]]]);
eq('blocked by the browser: said', run([{ url: A, newTab: true }], { blocked: true })[0], false);
eq('a new tab without one from the click: opened, and not called blocked', run([{ url: A, newTab: true }]), [true, [['new', A]]]);
eq('two new tabs', run([{ url: A, newTab: true }, { url: B, newTab: true }], { tab: true }), [true, [['tab', A], ['new', B]]]);
eq('the second one blocked: said', run([{ url: A, newTab: true }, { url: B, newTab: true }], { tab: true, blocked: true }), [false, [['tab', A]]]);
eq('javascript: is never opened', run([{ url: 'javascript:alert(1)', newTab: true }, { url: 'javascript:alert(1)', newTab: false }], { tab: true }), [true, [['close']]]);
console.log(fail ? `${fail} FAILED, ${pass} passed` : `ALL PASS (${pass})`);
process.exit(fail ? 1 : 0);
