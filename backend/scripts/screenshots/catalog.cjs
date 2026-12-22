// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2350 -- what the screenshot set has to cover. The list is READ from the sources
 * that ship the types, so a widget added tomorrow is a missing screenshot tomorrow.
 * Used by capture.cjs (what to look for) and by
 * frontend/scripts/test_screenshot_coverage.cjs (what must be in the manifest).
 *
 * Keys:  widget:<type>  a page widget            view:<type>    a view of a data widget
 *        record:<type>  a record-card widget     linked:<type>  a linked view on a card
 *        chart:<type>, chart:bar:<variant>, chart:combo         chart variants
 *        preset:<id>    a widget preset          screen:<name>  a whole screen
 *        feature:<name> a setting worth its own picture
 */
const fs = require('fs');
const path = require('path');

// The only keys allowed to have no picture, each with the reason a reader needs.
const IMPOSSIBLE = {
  'record:section_header': 'Absorbed on save into the header of the card section, shown in every card picture.',
  'view:miniatures': 'Retired: no setup offers it, the renderer is kept only for old snapshots.',
};

// Not in any registry: settings the manual describes as chapters of their own.
const FEATURES = ['table:hierarchy', 'table:tab_counts', 'table:progress_bar',
  'stat:goal', 'stat:comparison', 'stat:sparkline', 'progress:grouped',
  'file:step', 'file:dxf', 'record:card'];
const SCREENS = ['login', 'section', 'designer', 'widget_setup', 'add_widget', 'publish',
  'installation'];   // T2358: Settings > About of a self-hosted installation

function block(src, from, to, what) {
  const i = src.indexOf(from);
  const j = i < 0 ? -1 : src.indexOf(to, i + from.length);
  if (j < 0) throw new Error(`catalog: cannot find ${what} -- the source changed shape, update catalog.cjs`);
  return src.slice(i, j);
}
const all = (txt, re) => [...txt.matchAll(re)].map((m) => m[1]);

function expectedKeys(root) {
  const src = (p) => fs.readFileSync(path.join(root, 'frontend/src', p), 'utf8');
  const some = (list, what, min) => {
    if (list.length < min) throw new Error(`catalog: only ${list.length} ${what} parsed, expected at least ${min}`);
    return list;
  };
  const keys = new Set();
  const add = (prefix, list) => list.forEach((x) => keys.add(prefix + x));

  const reg = src('widgets/registry.js');
  // entries are two-space keys, plus the ones assigned after the table
  add('widget:', some(all(block(reg, 'WIDGET_REGISTRY = {', '\n};', 'WIDGET_REGISTRY'), /^ {2}([a-z_]+): \{/gm), 'page widgets', 15));
  add('widget:', all(reg, /^WIDGET_REGISTRY\.([a-z_]+) = /gm));

  const vt = src('widgets/viewTypes.js');
  add('view:', some(all(block(vt, 'PLANNED_VIEW_TYPES = [', '\n];', 'PLANNED_VIEW_TYPES'), /^ {2}\{ type: '([a-z_]+)'/gm), 'view types', 10));
  add('linked:', some(all(block(vt, 'LINKED_EXTRA_VIEW_TYPES = [', '\n];', 'LINKED_EXTRA_VIEW_TYPES'), /^ {2}\{ type: '([a-z_]+)'/gm), 'linked view types', 2));
  // a renderer nobody can pick is still a type that ships
  const drawn = some(all(block(src('widgets/viewRenderers.js'), 'VIEW_RENDERERS = {', '\n};', 'VIEW_RENDERERS'), /^ {2}([a-z_]+): /gm), 'view renderers', 12);
  drawn.forEach((t) => { if (!keys.has('view:' + t) && !keys.has('linked:' + t)) keys.add('view:' + t); });

  add('record:', some(all(src('widgets/recordWidgets/registry.js'), /^ {2}([a-z_]+): \{/gm), 'record widgets', 10));

  const cd = src('components/widgetConfig/viewDisplayCfgs/ChartDisplayCfg.jsx');
  const opts = (setter, what) => all(block(cd, `onChange={v=>ch({${setter}:v})} options={[`, ']}/>', what), /value:'([a-z0-9]+)'/g);
  add('chart:', some(opts('chartType', 'chart types'), 'chart types', 7));
  add('chart:bar:', some(opts('orientation', 'bar orientations'), 'orientations', 2));
  add('chart:bar:', some(opts('stacking', 'bar stacking'), 'stacking modes', 3));
  if (cd.includes('y2Type')) keys.add('chart:combo');
  add('preset:', some(all(src('widgets/presets.js'), /^ +key: '([a-z_]+)'/gm), 'presets', 1));

  add('screen:', some(all(src('config/systemSections.js'), /^ +\{ id: '(sys_[a-z_]+)'/gm), 'system screens', 8)
    .filter((id) => !OPERATOR_ONLY.has(id)).map((id) => id.slice(4)));
  add('screen:', SCREENS);
  add('feature:', FEATURES);
  return [...keys].sort();
}

// The platform operator's screen; a customer's tenant has no such page.
const OPERATOR_ONLY = new Set(['sys_customers']);

/** Keys one stored page widget (or a linked widget's envelope) shows. */
function widgetKeys(w, viewPrefix = 'view:') {
  const out = [];
  if (w.type !== 'data' && w.type !== 'linked') out.push('widget:' + w.type);
  const views = w.views || [];
  const shown = views.find((v) => v.viewId === w.viewAccess?.defaultViewId) || views[0];
  if (w.type === 'data') out.push('widget:' + (shown?.type === 'table' ? 'table' : 'data'));
  if (shown) {
    out.push(viewPrefix + shown.type);
    const tc = shown.typeConfig || {};
    if (shown.type === 'table') {
      if (tc.hierarchy?.parentFieldId) out.push('feature:table:hierarchy');
      if (tc.showTabCounts) out.push('feature:table:tab_counts');
      if (Object.values(tc.fieldFormats || {}).some((f) => /^bar/.test(f?.progressMode || ''))) out.push('feature:table:progress_bar');
    }
    if (shown.type === 'chart') out.push(...chartKeys(tc));
  }
  if (w.type === 'chart') out.push(...chartKeys(w.config || {}));
  if (w.type === 'stat') {
    if (w.config?.goal?.enabled) out.push('feature:stat:goal');
    if (w.config?.comparison?.enabled) out.push('feature:stat:comparison');
    if (w.config?.sparkline?.enabled) out.push('feature:stat:sparkline');
  }
  return out;
}

function chartKeys(c) {
  const t = c.chartType || 'bar';
  if (t === 'progress') return ['chart:progress', 'preset:progress', ...(c.group?.fieldId ? ['feature:progress:grouped'] : [])];
  if (c.y2?.agg) return ['chart:combo'];
  if (t !== 'bar') return ['chart:' + t];
  const out = ['chart:bar', 'chart:bar:' + (c.orientation || 'vertical')];
  if (c.group?.fieldId) out.push('chart:bar:' + (c.stacking || 'none'));
  return out;
}

module.exports = { expectedKeys, widgetKeys, IMPOSSIBLE };
