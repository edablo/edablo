#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_record_click_pin.cjs
 * Regression guard for the per-table row-click pin on the CLIENT side -- T1009.
 * Run: node frontend/scripts/test_record_click_pin.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source (same loader pattern as
 * test_stack_layout.cjs):
 *   src/utils/recordLayouts.js  -> clickLayoutIdOf, layoutIssueMessage, resolveLayout
 *   src/utils/rawDataEnvelope.js -> buildRawWidget, stripDerivedRawFlags
 *
 * The three things that must not drift:
 *   - THE PIN IS THE SWITCH. Raw Data's allowEnlarge is derived from it, so no
 *     pin means no expand icon and no "Open record" row-menu entry. Before
 *     T1009 the flag was forced true and every row click hit the T927 "No
 *     record layout selected" panel, because a raw view pins no layout.
 *   - THE DERIVED FLAGS ARE NEVER PERSISTED. Storing them would freeze a copy
 *     of the pin into every saved raw view, stale the moment the pin moves --
 *     and `recordLayoutId` is read by the T944 asset index, so each saved view
 *     would be reported as a place pinning the layout.
 *   - DIAGNOSTICS ARE DESIGNER-ONLY. A live user has no widget setup to open,
 *     so "pick another one in the widget setup" names a surface they cannot
 *     reach; they get one neutral line that asks them to report it instead.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// Telemetry double: the source imports @sentry/react, which is ESM and has no
// business running here. Stubbing it also lets the S6 assertions below read what
// WOULD have been sent.
const sent = [];
const Sentry = { captureMessage: (name, opts) => sent.push({ name, opts }) };   // eslint-disable-line no-unused-vars

const load = (rel, names) => {
  const code = fs.readFileSync(path.join(SRC, rel), 'utf8')
    .replace(/^import .*?;$/gm, '')
    .replace(/export (function|const)/g, '$1')
    .replace(/^export \{[^}]*\};?$/gm, '');
  return eval('(function(){' + code + '\n;return {' + names.join(',') + '};})()');
};

const { clickLayoutIdOf, layoutIssueMessage, LAYOUT_ISSUE_LIVE, resolveLayout, reportDanglingClickPin } =
  load('utils/recordLayouts.js', ['clickLayoutIdOf', 'layoutIssueMessage', 'LAYOUT_ISSUE_LIVE', 'resolveLayout', 'reportDanglingClickPin']);
const { buildRawWidget, stripDerivedRawFlags } =
  load('utils/rawDataEnvelope.js', ['buildRawWidget', 'stripDerivedRawFlags']);

let pass = 0, fail = 0;
function assert(name, cond) {
  if (cond) { pass++; } else { fail++; console.error('FAIL: ' + name); }
}

// ── clickLayoutIdOf: only a real string is a pin ─────────────────────
assert('pin read from the envelope root', clickLayoutIdOf({ clickLayoutId: 'rl_a' }) === 'rl_a');
assert('pin trimmed',                     clickLayoutIdOf({ clickLayoutId: ' rl_a ' }) === 'rl_a');
assert('absent key is no pin',            clickLayoutIdOf({ layouts: [] }) === null);
assert('null is no pin',                  clickLayoutIdOf({ clickLayoutId: null }) === null);
assert('blank is no pin',                 clickLayoutIdOf({ clickLayoutId: '  ' }) === null);
assert('non-object is no pin',            clickLayoutIdOf(null) === null);
assert('the per-item default is NOT the pin',
  clickLayoutIdOf({ layouts: [{ layoutId: 'rl_a', default: true }] }) === null);

// ── Raw Data: allowEnlarge derived, recordLayoutId carried ───────────
const FIELDS = [{ field_key: 'field_1', primary: true }, { field_key: 'field_2' }];
const tcOf = (w) => w.views[0].typeConfig;

let w = buildRawWidget(868, FIELDS, null, null);
assert('no pin -> no expand affordance', tcOf(w).allowEnlarge === false);
assert('no pin -> nothing to open',      tcOf(w).recordLayoutId === null);

w = buildRawWidget(868, FIELDS, null, 'rl_a');
assert('pin -> affordance on',           tcOf(w).allowEnlarge === true);
assert('pin -> the click opens it',      tcOf(w).recordLayoutId === 'rl_a');

// A STORED view must not be able to smuggle the flags back in: they are derived
// per table and re-applied after the saved typeConfig is spread.
const saved = { views: [{ viewId: 'v1', name: 'V', type: 'table', typeConfig: { allowEnlarge: true, recordLayoutId: 'rl_stale' } }] };
w = buildRawWidget(868, FIELDS, saved, null);
assert('a stale stored flag does not resurrect the affordance', tcOf(w).allowEnlarge === false);
assert('a stale stored pin is overridden',                      tcOf(w).recordLayoutId === null);

// ── stripDerivedRawFlags: nothing derived reaches storage ────────────
const stripped = stripDerivedRawFlags(buildRawWidget(868, FIELDS, null, 'rl_a').views);
assert('allowEnlarge stripped before persist',   !('allowEnlarge' in stripped[0].typeConfig));
assert('recordLayoutId stripped before persist', !('recordLayoutId' in stripped[0].typeConfig));
assert('everything else survives the strip',     Array.isArray(stripped[0].typeConfig.colOrder));
const untouched = [{ viewId: 'v', typeConfig: { columns: {} } }];
assert('a view with no derived keys is returned as-is', stripDerivedRawFlags(untouched)[0] === untouched[0]);

// ── diagnostics: designer-only ───────────────────────────────────────
assert('live gets one neutral line (unset)',   layoutIssueMessage('unset', false) === LAYOUT_ISSUE_LIVE);
assert('live gets one neutral line (deleted)', layoutIssueMessage('deleted', false) === LAYOUT_ISSUE_LIVE);
assert('live is never told about widget setup', !/widget setup/.test(layoutIssueMessage('deleted', false)));
assert('designer is told what to do (unset)',   /widget setup/.test(layoutIssueMessage('unset', true)));
assert('designer is told it was deleted',       /deleted/i.test(layoutIssueMessage('deleted', true)));
assert('no issue -> no message',                layoutIssueMessage(null, true) === null);

// ── S6: a dangling pin reports itself, once ──────────────────────────
// A pin whose layout was deleted is deliberately NOT auto-cleared (clearing it
// would turn "missing" into "never set" and silently kill the click -- the T913
// failure), so the only thing standing between a broken table and nobody
// noticing is this event.
const LAYOUTS = { layouts: [{ layoutId: 'rl_a' }, { layoutId: 'rl_b' }] };
assert('no pin -> nothing reported',      reportDanglingClickPin(868, LAYOUTS) === false);
assert('a resolvable pin is not reported', reportDanglingClickPin(868, { ...LAYOUTS, clickLayoutId: 'rl_a' }) === false);
assert('nothing sent yet',                 sent.length === 0);

assert('a dangling pin reports',           reportDanglingClickPin(868, { ...LAYOUTS, clickLayoutId: 'rl_gone' }) === true);
assert('one event sent',                   sent.length === 1);
assert('the event names the table',        sent[0].opts.extra.table_id === '868');
assert('the event names the pin',          sent[0].opts.extra.click_layout_id === 'rl_gone');
assert('the marker is pinned (T1133)',     Array.isArray(sent[0].opts.fingerprint));
assert('same pin does not re-report',      reportDanglingClickPin(868, { ...LAYOUTS, clickLayoutId: 'rl_gone' }) === true && sent.length === 1);
assert('a different table does report',    reportDanglingClickPin(869, { ...LAYOUTS, clickLayoutId: 'rl_gone' }) === true && sent.length === 2);

// ── resolveLayout is untouched by the pin (T913/T927 still hold) ─────
assert('unset stays unset',   resolveLayout([{ layoutId: 'rl_a' }], null).unset === true);
assert('missing stays missing', resolveLayout([{ layoutId: 'rl_a' }], 'rl_gone').missing === true);
assert('an exact pin resolves', resolveLayout([{ layoutId: 'rl_a' }], 'rl_a').layout.layoutId === 'rl_a');

console.log((fail ? 'FAIL' : 'PASS') + ' test_record_click_pin.cjs: ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
