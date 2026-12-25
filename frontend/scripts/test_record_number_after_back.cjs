#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * T2589: the number and the arrows of a record card fit the record on the screen, also after
 * Back / Forward of the browser. Runs the REAL hooks part of RecordHostStack (open event, URL ->
 * stack, navigateRecord) on a minimal React stand-in and a browser history made of an array.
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
const cut = (s, a, b) => {
  const i = s.indexOf(a), j = s.indexOf(b, i);
  if (i < 0 || j < 0) { console.error(`FAIL: anchor gone: ${i < 0 ? a : b}`); process.exit(1); }
  return s.slice(i, j);
};
const host = fs.readFileSync(path.join(SRC, 'components/RecordHostStack.jsx'), 'utf8');
const urls = fs.readFileSync(path.join(SRC, 'utils/recordStackPath.js'), 'utf8').replace(/^import .*$/gm, '').replace(/^export /gm, '');   // anchor-slice-ok: whole module eval'd
const head = cut(host, 'let _seq = 0;', 'export default function RecordHostStack');
const body = cut(host, '  const [stack, setStack]', '  // --- Stat: resolve cold entries')
  + cut(host, '  const navigateRecord = useCallback(', '  // --- Resolve the layout for the first pending');

const cells = []; let at = 0, queue = [];
const useState = (v) => { const i = at++; if (!(i in cells)) cells[i] = v; return [cells[i], (x) => { cells[i] = typeof x === 'function' ? x(cells[i]) : x; }]; };
const useRef = (v) => { const i = at++; if (!(i in cells)) cells[i] = { current: v }; return cells[i]; };
const useCallback = (f) => { at++; return f; };
const useEffect = (f, deps) => { const i = at++; if (!cells[i] || deps.some((d, k) => d !== cells[i][k])) { cells[i] = deps; queue.push(f); } };
const on = {};
const window = { addEventListener: (k, f) => { on[k] = f; }, removeEventListener() {} };
const past = ['/page']; let now = 0;
const navigate = ({ pathname }) => { past.splice(++now); past.push(pathname); };
const comp = new Function('useState', 'useRef', 'useCallback', 'useEffect', 'window', 'navigate',
  `${urls}\n${head}\nreturn (location) => { ${body}\nreturn { stack, navigateRecord }; };`)(useState, useRef, useCallback, useEffect, window, navigate);
const render = () => { let r; for (let n = 0; n < 3; n++) { at = 0; queue = []; r = comp({ pathname: past[now], search: '' }); queue.forEach((f) => f()); } return r; };
render();
const open = (tableId, rowId, rowIds, sourceDepth = 0) => { on['edablo:open-record']({ detail: { tableId, rowId, sourceDepth, ...(rowIds ? { rowIds, rowIndex: rowIds.indexOf(rowId) } : {}) } }); render(); };
const step = (level, d) => { render().navigateRecord(level, d); render(); };
const go = (d) => { now += d; render(); };
const top = () => { const e = render().stack.at(-1); return e ? [e.rowId, e.rowContext ? `${e.rowContext.rowIndex + 1}/${e.rowContext.rowIds.length}` : null] : null; };

const A = [11, 12, 13, 14, 15];
open(1, 13, A); eq('record 3 opened', top(), ['13', '3/5']);
step(0, 1); eq('Next', top(), ['14', '4/5']);
go(-1); eq('browser Back', top(), ['13', '3/5']);
go(1); eq('browser Forward', top(), ['14', '4/5']);
go(-1); step(0, 1); eq('Next after Back skips no record', top(), ['14', '4/5']);
const B = [13, 21, 22];   // record 13 of ANOTHER table has the same id
open(2, 21, B, 1); eq('nested card', top(), ['21', '2/3']);
step(1, 1); go(-1); eq('nested card, Back', top(), ['21', '2/3']);
go(-1); eq('Back to the card below', top(), ['14', '4/5']);
open(2, 13, B); go(-1); eq('Back over a list of another table', top(), ['14', '4/5']);
go(1); eq('Forward to it', top(), ['13', '1/3']);
open(1, 14, null); eq('opened without a list: no number of an old one', top(), ['14', null]);
console.log(fail ? `\n${fail} FAILED` : '\nall passed');
process.exit(fail ? 1 : 0);
