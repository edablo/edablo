#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_dxf_wmfjs_preload.cjs -- T1350 item 9.
 *
 * three-dxf-viewer renders WMF images embedded in a DXF with its own copy of WMFJS,
 * which it loads by appending `<script src="data:text/javascript;base64,...">` from a
 * constructor that neither awaits nor catches the result. Our CSP (T1230) forbids
 * data: scripts, so every DXF open produced a blocked script, an unhandled rejection
 * and a CSP report -- 160 by 2026-09-03 (GlitchTip EDABLO-FRONTEND-2B, document_uri
 * https://acme.example.com/panel/pg_3194f8/r/875/548). The preview itself worked; it
 * was pure noise.
 *
 * The fix hands the library the module first, relying on ITS OWN short-circuit
 * (`return window.WMFJS || await new Promise(...)`). That premise lives in somebody
 * else's dist bundle, so a version bump could quietly remove it and the noise would
 * come back with nothing to notice it -- there is no DXF in the data today to catch
 * it by hand (measured: zero .dxf rows in core_userfile), which is exactly why this
 * is a gate and not a click-through.
 *
 * Asserts:
 *   1. the installed three-dxf-viewer still short-circuits on `window.WMFJS`;
 *   2. it still would inject a data: script if it did not (the thing we prevent);
 *   3. the module we hand it exists at the path we import;
 *   4. DxfView awaits the preload BEFORE constructing the viewer -- after would be
 *      too late, the constructor is what fires the loader.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
const LIB = path.join(ROOT, 'node_modules', 'three-dxf-viewer', 'dist', 'main.js');
const RTF = path.join(ROOT, 'node_modules', 'rtf.js', 'dist', 'WMFJS.bundle.min.js');
const VIEW = path.join(ROOT, 'src', 'widgets', 'CadViewer', 'DxfView.jsx');

let pass = 0, fail = 0;
const check = (name, cond, detail = '') => {
  if (cond) pass++;
  else { fail++; console.error('FAIL: ' + name + (detail ? ' :: ' + detail : '')); }
};

const lib = fs.readFileSync(LIB, 'utf8');
// 1. the short-circuit the fix depends on. Matched loosely on purpose: the bundle is
//    minified, so only the property read is stable, not the surrounding names.
check('three-dxf-viewer still short-circuits on window.WMFJS',
  /return\s+window\.WMFJS\s*\|\|/.test(lib));
// 2. and the injection it falls back to is still there -- if this ever disappears the
//    library stopped needing the workaround, and the preload can go with it.
check('three-dxf-viewer still falls back to a data: script',
  /createElement\(\s*["']script["']\s*\)/.test(lib) && /data:text\/javascript;base64,/.test(lib));

// 3. the module we hand it. rtf.js is three-dxf-viewer's OWN pinned dependency, so
//    this path comes from the hoisted install rather than a direct entry in our
//    package.json -- which is why its presence is asserted rather than assumed.
check('rtf.js WMFJS bundle is present at the imported path', fs.existsSync(RTF),
  RTF);

const view = fs.readFileSync(VIEW, 'utf8');
check('DxfView imports that exact bundle',
  view.includes("import('rtf.js/dist/WMFJS.bundle.min.js')"));
// 4. ORDER is the whole point: the loader fires from the DXFViewer constructor, so a
//    preload that ran after it would prevent nothing.
const iAwait = view.indexOf('await ensureWmfjs()');
const iNew = view.indexOf('new DXFViewer()');
check('DxfView awaits the preload', iAwait !== -1);
check('DxfView constructs the viewer', iNew !== -1);
check('the preload is awaited BEFORE the constructor',
  iAwait !== -1 && iNew !== -1 && iAwait < iNew, `await@${iAwait} new@${iNew}`);
// the helper must set the global the library reads, not merely import the module
check('the preload assigns window.WMFJS', /window\.WMFJS\s*=/.test(view));

console.log(`test_dxf_wmfjs_preload: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
