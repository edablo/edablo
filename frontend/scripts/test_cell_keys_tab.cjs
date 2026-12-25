#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * T2589, point 3: Tab / Shift+Tab over the cells of a table. Runs the REAL hooks/useCellKeys.js on a
 * minimal document: where the key goes, when it is left to the browser, and that an open editor
 * gets its own Enter first.
 */
'use strict';
const fs = require('fs');
const path = require('path');
let fail = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) fail++; console.log((ok ? '  ok  ' : 'FAIL  ') + name + (ok ? '' : ` -- got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`)); };
const code = fs.readFileSync(path.join(__dirname, '..', 'src', 'hooks/useCellKeys.js'), 'utf8').replace(/^import .*$/gm, '').replace(/^export (default )?/gm, '');   // anchor-slice-ok: whole module eval'd
let keys, log;
const body = { tagName: 'BODY' };
let saveButton = null;
const document = { querySelector: () => saveButton, body, activeElement: body, addEventListener: (_k, f) => { keys.push(f); }, removeEventListener() {} };
class KeyboardEvent { constructor(_t, o) { Object.assign(this, o); } }
const m = new Function('useEffect', '_ensureVisible', 'document', 'KeyboardEvent', 'requestAnimationFrame', code + '\nreturn { tabTarget, useCellKeys };')((f) => f(), () => {}, document, KeyboardEvent, (f) => f());
const size = { rows: 3, cols: 4 };
const t = (ri, ci, back) => { const r = m.tabTarget({ ri, ci }, back, size); return r && [r.ri, r.ci]; };
eq('right', t(0, 1, false), [0, 2]);
eq('left', t(1, 2, true), [1, 1]);
eq('end of a row: first cell of the next', t(0, 3, false), [1, 0]);
eq('start of a row: last cell of the one above', t(2, 0, true), [1, 3]);
eq('very last cell: none', t(2, 3, false), null);
eq('very first cell: none', t(0, 0, true), null);

const inCell = { tagName: 'INPUT', closest: () => true, inside: true };
const cellEditor = (accepts) => ({ ...inCell, dispatchEvent(e) { log.push(e.key); if (accepts) editing.current = null; } });
const editing = { current: null };
const host = { contains: (x) => !!x.inside, scrollLeft: 5, scrollWidth: 900 };
const press = (o = {}) => {
  log = []; keys = []; document.activeElement = o.el ?? body; editing.current = o.editing ? {} : null;
  saveButton = o.box ? { closest: () => ({ contains: (x) => !!x.inBox }), click() { log.push('Save'); editing.current = null; } } : null;
  const at = 'at' in o ? o.at : { ri: 0, ci: 1 };
  m.useCellKeys({ allowFillHandle: true, isOwner: () => o.owner !== false, selAnchorRef: { current: at }, selFocusRef: { current: at }, editingCellRef: editing, gridSizeRef: { current: size }, scrollRef: { current: host },
    isEscTop: () => !o.over, setSelAnchor() {}, setSelFocus: (c) => log.push(`${c.ri}:${c.ci}`) });
  let kept = false; const ev = { key: 'Tab', shiftKey: !!o.shift, preventDefault() { kept = true; } }; keys.forEach((f) => f(ev));
  return [kept ? 'table' : 'browser', ...log];
};
eq('a selected cell', press(), ['table', '0:2']);
eq('Shift+Tab', press({ shift: true }), ['table', '0:0']);
eq('the last cell: the browser', press({ at: { ri: 2, ci: 3 } }), ['browser']);
eq('no cell selected: the browser', press({ at: null }), ['browser']);
eq('another table was used last: the browser', press({ owner: false }), ['browser']);
eq('typing: Enter first, then the next cell', press({ editing: true, el: cellEditor(true) }), ['table', 'Enter', '0:2']);
eq('typing, the value is refused: the editor stays', press({ editing: true, el: cellEditor(false) }), ['table', 'Enter']);
eq('typing in the last cell: saved, the browser moves on', press({ editing: true, el: cellEditor(true), at: { ri: 2, ci: 3 } }), ['browser', 'Enter']);
eq('a list open for the cell: the browser', press({ editing: true }), ['browser']);
const long = { editing: true, box: true };
eq('long text, the caret in it: Save, then the next cell', press({ ...long, el: { tagName: 'DIV', isContentEditable: true, inBox: true } }), ['table', 'Save', '0:2']);
eq('long text as source', press({ ...long, shift: true, el: { tagName: 'TEXTAREA', inBox: true } }), ['table', 'Save', '0:0']);
eq('long text, no caret yet', press(long), ['table', 'Save', '0:2']);
eq('long text in the last cell: saved, the browser moves on', press({ ...long, at: { ri: 2, ci: 3 } }), ['browser', 'Save']);
eq('long text, the focus in its AI window or on a button: the browser', press({ ...long, el: { tagName: 'INPUT' } }), ['browser']);
eq('a picker open over the table: the browser', press({ el: { tagName: 'INPUT' }, over: true }), ['browser']);
eq('a search box of the table: the browser', press({ el: { ...inCell, closest: () => null } }), ['browser']);
console.log(fail ? `\n${fail} FAILED` : '\nall passed');
process.exit(fail ? 1 : 0);
