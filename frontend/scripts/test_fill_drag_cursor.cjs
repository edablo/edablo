#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_fill_drag_cursor.cjs -- T1944.
 * The fill-handle drag keeps a crosshair over every cell it passes (cells have
 * their own cursor -- a hand on clickable ones -- that used to win mid-drag).
 * Guarded: the class is toggled on <html> for exactly the length of the fill
 * drag (not for a plain drag-select), and the CSS forces the crosshair on every
 * element while it is on.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const sel = fs.readFileSync(path.join(SRC, 'hooks', 'useCellSelection.js'), 'utf8');
const hook = fs.readFileSync(path.join(SRC, 'hooks', 'useFillDragCursor.js'), 'utf8');
const css = fs.readFileSync(path.join(SRC, 'index.css'), 'utf8');
ok('the selection hook drives it with the FILL drag flag only', /useFillDragCursor\(fillDragging\);/.test(sel) && !/useFillDragCursor\(selDragging/.test(sel));
ok('class added only while active',
   /useEffect\(\(\) => \{\s*if \(!active\) return;\s*document\.documentElement\.classList\.add\('edablo-fill-dragging'\);/.test(hook));
ok('class removed when the drag ends (effect cleanup)',
   /return \(\) => document\.documentElement\.classList\.remove\('edablo-fill-dragging'\);\s*\}, \[active\]\);/.test(hook));
ok('plain drag-select does not toggle it', !/selDragging[^\n]*edablo-fill-dragging/.test(hook));
ok('CSS forces the crosshair on html and every descendant',
   /html\.edablo-fill-dragging,\s*html\.edablo-fill-dragging \* \{ cursor: crosshair !important; \}/.test(css));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
