#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_portal_zindex.cjs
 * Regression guard for the SmartPortal anchor contract (T888, after T872).
 * Run: node frontend/scripts/test_portal_zindex.cjs   (plain node, no framework)
 *
 * Why this exists. SmartPortal accepts TWO kinds of anchor: a real DOM node (or a
 * ref to one) and a floating-ui VIRTUAL anchor -- a plain { getBoundingClientRect }
 * placed at the cursor, which is what every context menu in the app passes
 * (WidgetWrapper, ViewTabs, SidebarNavMenu, SectionedCanvas, ListPanel,
 * RecordLayoutModal, ListView rows). T872 added an ancestor walk that called
 * getComputedStyle on the anchor. The browser REJECTS a non-Element there, and it
 * throws during render, so React unwound past every widget boundary to the root
 * one in main.jsx: right-clicking a widget blanked the whole app.
 *
 * The fake getComputedStyle below therefore throws on anything that is not a node,
 * exactly as the browser does -- so a future edit that walks the raw anchor again
 * fails here instead of in a user's browser.
 *
 * Extracts the REAL source so it tracks the actual code:
 *   components/SmartPortal.jsx -> asElement, anchorNodeOf, effectiveZIndex
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const PASS = [];
const FAIL = [];

function check(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g !== w) { FAIL.push(label); console.log(`FAIL  ${label}: got ${g}, want ${w}`); }
  else PASS.push(label);
}

// --- fake DOM ---------------------------------------------------------------
// Only what the walk touches: nodeType, parentElement, and a z-index string.
const body = { nodeType: 1, parentElement: null, z: 'auto', _isBody: true };
const el = (z, parent) => ({ nodeType: 1, parentElement: parent ?? body, z: z ?? 'auto' });

const documentStub = { body };
function getComputedStyleStub(node) {
  // Mirrors the browser: a non-Element is a TypeError, not a soft miss.
  if (!node || node.nodeType !== 1) {
    throw new TypeError("Failed to execute 'getComputedStyle' on 'Window': parameter 1 is not of type 'Element'.");
  }
  return { zIndex: node.z };
}

// --- load the helpers out of the .jsx ---------------------------------------
const srcText = fs.readFileSync(path.join(SRC, 'components', 'SmartPortal.jsx'), 'utf8');
function grab(re, what) {
  const m = srcText.match(re);
  if (!m) { console.log(`FAIL  could not extract ${what} from SmartPortal.jsx`); process.exit(1); }
  return m[0];
}
const helpers = [
  grab(/function asElement\([\s\S]*?\n?\}/, 'asElement'),
  grab(/function anchorNodeOf\([\s\S]*?\n?\}/, 'anchorNodeOf'),
  grab(/function effectiveZIndex\(anchorNode, baseZ\) \{[\s\S]*?\n\}/, 'effectiveZIndex'),
].join('\n');

const { anchorNodeOf, effectiveZIndex } = new Function(
  'document', 'getComputedStyle',
  `${helpers}\n   return { anchorNodeOf, effectiveZIndex };`
)(documentStub, getComputedStyleStub);

const virtual = { getBoundingClientRect: () => ({ width: 0, height: 0, top: 7, left: 7, right: 7, bottom: 7, x: 7, y: 7 }) };

// --- anchor resolution ------------------------------------------------------
const node = el(null);
check('real element resolves to itself', anchorNodeOf(node) === node, true);
check('virtual anchor resolves to nothing', anchorNodeOf(virtual), null);
check('virtual anchor with contextElement resolves to it',
  anchorNodeOf({ ...virtual, contextElement: node }) === node, true);
check('null anchor resolves to nothing', anchorNodeOf(null), null);
check('undefined anchor resolves to nothing', anchorNodeOf(undefined), null);
check('a bare rect object is not a node', anchorNodeOf({ top: 0, left: 0 }), null);

// --- the crash itself -------------------------------------------------------
// The whole point: a cursor-anchored menu must never reach getComputedStyle.
let threw = null;
try { effectiveZIndex(anchorNodeOf(virtual), 9999); } catch (e) { threw = String(e && e.message); }
check('virtual anchor does not throw', threw, null);
check('virtual anchor keeps the zIndex prop', effectiveZIndex(anchorNodeOf(virtual), 9999), 9999);

// Raw anchor straight into the walk is the T872 bug -- pinned so the guard itself
// is known to bite (if this ever stops throwing, the fake DOM has gone slack).
let rawThrew = false;
try { effectiveZIndex(virtual, 9999); } catch { rawThrew = true; }
check('walking the RAW virtual anchor still throws (guard is live)', rawThrew, true);

// --- the T872 behaviour that must survive -----------------------------------
const hostModal = el('10100');
const inModal = el('auto', hostModal);
check('stacks above the host modal', effectiveZIndex(inModal, 9999), 10101);
check('style-free wrapper (auto) is skipped', effectiveZIndex(el('auto'), 9999), 9999);
check('a lower ancestor z never lowers the default', effectiveZIndex(el('10'), 9999), 9999);
check('highest ancestor in the chain wins',
  effectiveZIndex(el('auto', el('50', el('10300'))), 9999), 10301);
check('no anchor at all keeps the prop', effectiveZIndex(null, 9999), 9999);

// body carries a z-index in some themes; the walk stops BEFORE it by contract.
body.z = '99999';
check('walk stops at document.body', effectiveZIndex(el('auto'), 9999), 9999);
body.z = 'auto';

// --- report -----------------------------------------------------------------
console.log(`\n${PASS.length} passed, ${FAIL.length} failed`);
process.exit(FAIL.length ? 1 : 0);
