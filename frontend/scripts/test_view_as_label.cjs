#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2613: from Apply until the page reloads the pill names the role that was CHOSEN, never the
// owner; a switch the server refuses leaves the mode as it was. Runs the real source.
'use strict';
const mem = () => { const m = new Map(); return { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k), key: i => [...m.keys()][i] ?? null, get length() { return m.size; } }; };
global.sessionStorage = mem(); global.localStorage = mem();
let reloads = 0, answer;
const location = { pathname: '/panel/x', search: '', href: 'https://x.test/panel/x', host: 'x.test', hostname: 'x.test', origin: 'https://x.test', reload: () => { reloads++; }, assign() {} };
global.location = location;
global.window = Object.assign(global.window || {}, { sessionStorage: global.sessionStorage, localStorage: global.localStorage, location, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; } });
global.fetch = () => new Promise((ok, no) => { answer = { ok: () => ok(new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })), no: () => no(new TypeError('Failed to fetch')) }; });
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const iface = loadModule(path.join(__dirname, '../src/state/interfaceView.js'));
if (iface.__error) throw new Error(iface.__error);
const get = n => iface[n];
let failed = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) failed++; console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : ` => ${JSON.stringify(got)}, want ${JSON.stringify(want)}`)); };
const tick = () => new Promise(r => setTimeout(r, 20));

(async () => {
  const [go, shown, mode, moving] = ['switchInterfaceMode', 'shownPreviewRoles', 'getInterfaceMode', 'isModeSwitching'].map(get);
  const user = { view_as: [], roles: ['owner'], designer: true };   // what /me said before Apply
  get('setInterfaceMode')('design');
  const preview = [];
  const setPreviewMode = v => preview.push(v);

  let done = go('viewas', { setPreviewMode, roles: ['role2'] });
  eq('the marker says View-As at once', mode(), 'viewas');
  eq('and the role is the chosen one, not the empty set of the owner', shown(user), ['role2']);
  await tick(); answer.no(); await done;
  eq('refused: back in Designer, edit chrome too', [mode(), preview, moving(), reloads], ['design', [true, false], false, 0]);
  eq('refused: the role is not named any more', shown(user), []);

  done = go('viewas', { setPreviewMode, roles: ['role2'] });
  await tick(); answer.ok(); await done;
  eq('accepted: one reload, the role still named until the page goes', [reloads, shown(user)], [1, ['role2']]);
  if (failed) { console.error(`${failed} failed`); process.exit(1); }
  console.log('OK'); process.exit(0);
})();
