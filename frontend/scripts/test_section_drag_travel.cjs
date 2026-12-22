#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2480 -- a section drop counts only after real pointer travel. Loads the REAL isRealDrag from components/pointerDrag.jsx.
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const isRealDrag = requireExport(path.join(__dirname, '../src/components/pointerDrag.jsx'), 'isRealDrag');
let fail = 0;
const eq = (w, x, y) => { if (x !== y) fail++; console.log((x === y ? 'PASS  ' : 'FAIL  ') + w); };
eq('a press with no movement is not a drag', isRealDrag({ x: 10, y: 10 }, { x: 10, y: 10 }), false);
eq('an 8 px wobble is not a drag', isRealDrag({ x: 10, y: 10 }, { x: 12, y: 18 }), false);
eq('40 px down is a drag', isRealDrag({ x: 10, y: 10 }, { x: 10, y: 50 }), true);
eq('a drag with no pointer (keyboard) counts', isRealDrag(undefined, undefined), true);
process.exit(fail ? 1 : 0);
