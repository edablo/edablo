#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * T2588: the width a person gave an open record card stays until "Restore default width".
 * Runs the REAL hook (hooks/useOverlayWidth.js) on a minimal React stand-in: mounting it again is
 * what Next record, close + open and a page reload do to the card.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let fail = 0;
const eq = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) fail++;
  console.log((ok ? '  ok  ' : 'FAIL  ') + name + (ok ? '' : ` -- got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`));
};

const store = new Map();
const readJSON = (k, f = null) => (store.has(k) ? JSON.parse(store.get(k)) : f);
const writeJSON = (k, v) => { store.set(k, JSON.stringify(v)); };
const removeKey = (k) => { store.delete(k); };
const window = { innerWidth: 1600, dispatchEvent() {}, addEventListener() {}, removeEventListener() {} };
class CustomEvent {}
let dragTo = 0;
const startPointerDrag = (_e, { onMove, onEnd }) => { onMove({ clientX: window.innerWidth - dragTo }); onEnd(); };

let cells, at, effects;
const cell = (init) => { const i = at++; if (!(i in cells)) cells[i] = init(); return i; };
const useState = (init) => {
  const i = cell(() => (typeof init === 'function' ? init() : init));
  return [cells[i], (v) => { cells[i] = v; }];
};
const useRef = (v) => cells[cell(() => ({ current: v }))];
const useEffect = (fn, deps) => {
  const c = cells[cell(() => ({ deps: null }))];
  if (!c.deps || deps.some((d, k) => d !== c.deps[k])) { c.deps = deps; effects.push(fn); }
};

const code = fs.readFileSync(path.join(SRC, 'hooks/useOverlayWidth.js'), 'utf8')
  .replace(/^import .*$/gm, '').replace(/^export default /m, '').replace(/^export /gm, '');   // anchor-slice-ok: whole module eval'd, only import/export keywords dropped
const tableStateKey = (p, t, s) => (t ? p + t + '__' + s : null);
const { hook, cardWidthKey } = new Function('useState', 'useEffect', 'useRef', 'startPointerDrag', 'readJSON', 'writeJSON', 'removeKey', 'tableStateKey', 'window', 'CustomEvent',
  code + '\nreturn { hook: useOverlayWidth, cardWidthKey };')(useState, useEffect, useRef, startPointerDrag, readJSON, writeJSON, removeKey, tableStateKey, window, CustomEvent);

const saved = [];
/** One mounted card. */
const card = (props) => {
  const own = [];
  let p = { min: 640, savedResizable: true, savedPx: 900, onPersist: (x) => saved.push(x), ...props };
  const render = () => {
    cells = own;
    for (let n = 0; n < 3; n++) { at = 0; effects = []; own.api = hook(p); effects.forEach((f) => f()); }
    return own.api;
  };
  render();
  return {
    get px() { return render().widthPx; },
    drag(px) { dragTo = px; cells = own; render().startResize({ button: 0, preventDefault() {} }); return render().widthPx; },
    restore() { render().restoreDefault(); return render().widthPx; },
    set(x) { p = { ...p, ...x }; return render().widthPx; },
  };
};
const anna = cardWidthKey('anna@x', 7, 'rl_1');
const key = (who, id, table = 7) => ({ userKey: cardWidthKey(who, table, id), resetKey: id });
const A = key('anna@x', 'rl_1');

eq('no key without a person, a table or a layout', [cardWidthKey(null, 7, 'rl_1'), cardWidthKey('anna@x', null, 'rl_1'), cardWidthKey('anna@x', 7, null)], [null, null, null]);
eq('first open: the default of the designer', card(A).px, 900);
eq('the drag sets the width', card(A).drag(1200), 1200);
eq('mounted again: the width is kept', card(A).px, 1200);
eq('a user drag is not a change of the design', saved, []);
eq('another person: the default', card(key('ben@x', 'rl_1')).px, 900);
eq('a layout of the same id in another table: the default', card(key('anna@x', 'rl_1', 8)).px, 900);
eq('another layout: the default', card(key('anna@x', 'rl_2')).px, 900);
const swap = card(A);
eq('the same card gets another layout', swap.set({ ...key('anna@x', 'rl_2'), savedPx: 700 }), 700);
eq('resizing switched off: the default counts', card({ ...A, savedResizable: false }).px, 900);
eq('in the Designer the shared default is shown', card({ ...A, editMode: true }).px, 900);
window.innerWidth = 1000;
eq('smaller screen: clamped to the window', card(A).px, 950);
window.innerWidth = 1600;
writeJSON(anna, 100);
eq('never under the minimum', card(A).px, 640);
writeJSON(anna, 'x');
eq('a broken entry is ignored', card(A).px, 900);
writeJSON(anna, 1200);

const live = card({ ...A, editMode: true });
eq('Designer drag', live.drag(1000), 1000);
eq('Designer drag saves the shared default', saved, [{ widthPx: 1000 }]);
eq('Designer drag leaves the own width alone', readJSON(anna), 1200);
eq('Designer -> Live on the open card: the own width', live.set({ editMode: false }), 1200);
eq('restore: the default the designer has just saved, not the one from the opening', live.restore(), 1000);
eq('restore forgets the own width', store.has(anna), false);
eq('mounted again after restore: the default', card(A).px, 900);

// T2590: the list of a stat tile / chart, key = person + that widget
const list = (who, wid) => ({ userKey: cardWidthKey(who, 'list', wid), resetKey: wid, savedPx: undefined });
const L = list('anna@x', 'w_1');
card(L).drag(1100);
eq('list: kept when it opens again', card(L).px, 1100);
eq('list: another tile and another person have the default', [card(list('anna@x', 'w_2')).px, card(list('ben@x', 'w_1')).px], [null, null]);
eq('list: a record card is not touched', card(A).px, 900);
eq('list: resizing switched off: the default', card({ ...L, savedResizable: false }).px, null);
eq('list: restore, then the default also when opened again', [card(L).restore(), card(L).px, store.size], [null, null, 0]);

const plain = card({ resetKey: 'w1' });   // a host without a key
plain.drag(1100);
eq('without a key nothing is stored', [plain.px, store.size, card({ resetKey: 'w1' }).px], [1100, 0, 900]);

const modal = fs.readFileSync(path.join(SRC, 'components/RecordLayoutModal.jsx'), 'utf8');
eq('the card passes a key and no longer says "session only"', [/userKey: cardWidthKey\([^\n]*tableId, layoutId\)/.test(modal), /session only/i.test(modal)], [true, false]);
const panel = fs.readFileSync(path.join(SRC, 'components/ListPanel.jsx'), 'utf8');
eq('the list passes a key, has the limits of the card and no longer says "session only"',
  [/userKey: cardWidthKey\([^\n]*'list', widgetId\)/.test(panel), /min: 640,/.test(panel), /maxFn/.test(panel), /session only/i.test(panel)], [true, true, false, false]);
for (const l of fs.readdirSync(path.join(SRC, 'i18n/locales'))) {
  const t = JSON.parse(fs.readFileSync(path.join(SRC, 'i18n/locales', l, 'table.json'), 'utf8'));
  eq('hint in ' + l, !!t.recordCard?.resizeOwn, true);
}
console.log(fail ? `${fail} FAILED` : 'all passed');
process.exit(fail ? 1 : 0);
