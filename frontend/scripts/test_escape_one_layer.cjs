#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * T2589: one Escape closes one layer. An editor that cancels from its own input is unmounted by
 * React before the key reaches the document; the layer under it must not take the same key.
 * Runs the REAL hooks/useEscapeKey.js. Order of a real key: capture on document, the input
 * (React), bubble on document.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let fail = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) fail++; console.log((ok ? '  ok  ' : 'FAIL  ') + name + (ok ? '' : ` -- got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`)); };
const capture = [], bubble = [];
const document = { addEventListener: (_k, f, c) => (c ? capture : bubble).push(f) };
let cleanups;
const useEffect = (f) => { const c = f(); if (c) cleanups.push(c); };
const code = fs.readFileSync(path.join(SRC, 'hooks/useEscapeKey.js'), 'utf8').replace(/^import .*$/gm, '').replace(/^export default /m, '');   // anchor-slice-ok: whole module eval'd
const hook = new Function('document', 'useEffect', 'useRef', 'useCallback', code + '\nreturn useEscapeKey;')(document, useEffect, (v) => ({ current: v }), (f) => f);
const log = [];
const mount = (name) => { cleanups = []; const own = cleanups; hook(() => log.push(name)); return () => own.forEach((c) => c()); };
const esc = (input) => { log.length = 0; const e = { key: 'Escape' }; capture.forEach((f) => f(e)); input?.(); bubble.forEach((f) => f(e)); return [...log]; };

mount('selection');
let editor = mount('editor');
eq('an editor that closes itself: the selection stays', esc(() => editor()), []);
eq('the next Escape clears the selection', esc(), ['selection']);
editor = mount('editor');
eq('an editor without a handler of its own: only the editor', esc(), ['editor']);
const picker = mount('picker');
eq('a picker above the editor: only the picker', esc(), ['picker']);
picker(); editor();
eq('nothing above: the selection', esc(), ['selection']);
const cells = fs.readFileSync(path.join(SRC, 'hooks/useCellKeys.js'), 'utf8');
const link = fs.readFileSync(path.join(SRC, 'components/LinkedRecordPicker.jsx'), 'utf8');
eq('Enter on a link cell clicks what opens its picker', [/querySelector\('\[data-cell-open\]'\) \?\? td\)\.click\(\)/.test(cells), /data-cell-open="" onClick=\{open \? undefined : handleOpen\}/.test(link)], [true, true]);
console.log(fail ? `\n${fail} FAILED` : '\nall passed');
process.exit(fail ? 1 : 0);
