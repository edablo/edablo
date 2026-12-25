#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2613: the canvas asks "which view is on the screen" the way the renderer does --
// chosen by hand, else the default (star), else the first -- never "the first view".
// Runs the real sources.
'use strict';
const store = new Map();
global.localStorage = { getItem: k => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) };
global.window = Object.assign(global.window || {}, { localStorage: global.localStorage, addEventListener() {}, removeEventListener() {}, dispatchEvent() {} });
const { requireExport } = require('./src_module.cjs');
let failed = 0;
const eq = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) failed++; console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : ` => ${JSON.stringify(got)}, want ${JSON.stringify(want)}`)); };

const shown = requireExport(require('path').join(__dirname, '../src/components/canvasHelpers.js'), '_shownViewType');
const V = (viewId, type, tc) => ({ viewId, type, typeConfig: tc || {} });
const w = (id, views, defaultViewId) => ({ id, type: 'data', views, viewAccess: { defaultViewId } });
const tg = w('w1', [V('t', 'table', { textSize: 'S' }), V('g', 'gallery', { textSize: 'XL' })], 'g');
const gt = w('w2', [V('g', 'gallery'), V('t', 'table')], 'g');

eq('table first, gallery is the default: the gallery is shown', shown(tg, null, null), 'gallery');
eq('gallery first: as before', shown(gt, null, null), 'gallery');
store.set('edablo_view_w1', 't'); store.set('edablo_view_w2', 't');
eq('switched to the table by hand', shown(tg, null, null), 'table');
eq('gallery first, switched to the table by hand', shown(gt, null, null), 'table');
eq('Settings open on the gallery: that view is drawn', shown(tg, 'w1', 'g'), 'gallery');
eq('Settings of another widget do not count', shown(tg, 'w9', 'g'), 'table');
store.clear();
eq('no views', shown({ id: 'w3', type: 'table' }, null, null), null);

const fmt = n => requireExport(require('path').join(__dirname, '../src/utils/widgetFormat.js'), n);
const index = requireExport(require('path').join(__dirname, '../src/hooks/useWidgetViews.js'), 'activeViewIndex');
eq('Copy formatting reads the shown view', [fmt('formatTypeKey')(tg, index(tg, 'w1', true)), fmt('formatBase')(tg, index(tg, 'w1', true)).textSize], ['gallery', 'XL']);
if (failed) { console.error(`${failed} failed`); process.exit(1); }
console.log('OK');
