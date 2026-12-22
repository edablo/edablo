#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T684: tabs inside one record layout -- the pure rules (utils/recordViews.js), the
 * designer's tab verbs (useViewOps) and section verbs counted within a tab (useSectionOps).
 *   node frontend/scripts/test_record_views.cjs */
const path = require('path');
const { loadModule, requireExport } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0; let fail = 0;
const J = JSON.stringify;
const eq = (n, got, exp) => { if (J(got) === J(exp)) pass++; else { fail++; console.log('FAIL ' + n + '  got ' + J(got) + '  expected ' + J(exp)); } };
const R = loadModule(path.join(SRC, 'utils/recordViews.js'));
const sec = (id, viewId, extra = {}) => ({ id, ...(viewId ? { viewId } : {}), header: { title: id, ...extra }, body: { kind: 'composer', grid: [{ i: 'w_' + id, x: 0, y: 0, w: 6, h: 2 }] } });
const V = [{ id: 'v1', label: 'One' }, { id: 'v2', label: 'Two' }];
const ids = (l) => l.map(x => x.id);

// ── rules ──
eq('no views: every section', ids(R.sectionsIn([sec('a'), sec('b')], [], null)), ['a', 'b']);
eq('an unknown tab reads as the first', ids(R.sectionsIn([sec('a', 'gone'), sec('b', 'v2')], V, 'v1')), ['a']);
const L = { views: [...V, { id: 'v3', label: 'H', hidden: true }], sections: [sec('a', 'v1'), sec('b', 'v2', { secret: 1 }), sec('c', 'v3')] };
eq('a hidden tab is not shown', ids(R.shownViews(L)), ['v1', 'v2']);
eq('a tab with nothing for this reader is not shown', ids(R.shownViews(L, h => !h.secret)), ['v1']);
eq('a hidden tab stays hidden when the server withheld the open one', ids(R.shownViews({ views: [V[0], { ...V[1], hidden: true }], sections: [sec('a', 'v1', { secret: 1 }), sec('b', 'v2')] }, h => !h.secret)), []);
eq('picker label names the tab', R.sectionLabel(sec('b', 'v2'), V), 'Two / b');
eq('picker label without tabs is the title', R.sectionLabel(sec('b'), []), 'b');

// ── the designer hooks, over a fake state ──
const real = { useMemo: (f) => f() };
function rig(sections, views = []) {
  const st = { sections, views, widgets: Object.fromEntries(sections.map(s => ['w_' + s.id, { type: 'text', config: { t: s.id, buttons: [{ buttonId: 'b1' }] } }])), touched: 0, steps: [], wanted: null };
  const set = (k) => (v) => { st[k] = typeof v === 'function' ? v(st[k]) : v; };
  const hook = requireExport(path.join(SRC, 'components/recordDesigner/useViewOps.js'), 'default', { inject: { ...real, showToast: (m) => { st.toast = m; }, useState: () => [st.wanted, set('wanted')] } });
  const secHook = requireExport(path.join(SRC, 'components/recordDesigner/useSectionOps.js'), 'useSectionOps', { inject: { readJSON: () => null, writeJSON: () => {} } });
  const common = { sectionsRef: { get current() { return st.sections; } }, setSections: set('sections'), setWidgets: set('widgets'), snapshot: (k, l) => st.steps.push(l), setTouched: () => { st.touched++; } };
  const ops = () => hook({ ...common, sections: st.sections, views: st.views, viewsRef: { get current() { return st.views; } }, setViews: set('views'), widgets: st.widgets, clearSelection: () => {} });
  const secs = () => secHook({ ...common, scope: ops().scope, sections: st.sections, setSetupSectionId: () => {}, headerGrid: [], headerWidgets: {}, grid: [], fields: [], widgets: st.widgets, recordRegistry: {} });
  return { st, ops, secs };
}
{
  const { st, ops } = rig([sec('a'), sec('b')]);
  eq('untouched layout: one tab on show, nothing stored', [ops().tabs.length, st.views.length, st.touched], [1, 0, 0]);
  ops().tabProps.onAddView();
  eq('first add stores both tabs and stamps old sections', [ids(st.views).length, st.sections[0].viewId, st.sections[1].viewId], [2, 'v_default', 'v_default']);
  eq('the new tab has its own section and is open', [st.sections.length, st.sections[2].viewId === ops().activeId, ops().viewSections.length], [3, true, 1]);
  eq('one undo step, saved', [st.steps, st.touched], [['Add view'], 1]);
}
{
  const { st, ops, secs } = rig([sec('a', 'v1'), sec('x', 'v2'), sec('b', 'v1'), sec('y', 'v2')], V);
  secs().moveSection('a', 1);
  eq('move down swaps with the neighbour of the SAME tab', ids(st.sections), ['b', 'x', 'a', 'y']);
  secs().moveSection('a', 1);
  eq('the last of a tab does not move into another', ids(st.sections), ['b', 'x', 'a', 'y']);
  secs().addSection(1);
  eq('an index counts sections of the tab', [st.sections.length, st.sections[2].viewId, st.sections[3].id], [5, 'v1', 'a']);
  secs().removeSection(st.sections[2].id); secs().removeSection('a'); secs().removeSection('b');
  eq('the last section of a tab stays', ids(st.sections), ['b', 'x', 'y']);
  ops().picker.onMove('b', 'v2');
  eq('nor can it move out', st.sections[0].viewId, 'v1');
  eq('and the picker says so', (st.wanted = null, ops().picker.locked), true);
}
{
  const { st, ops } = rig([sec('a', 'v1'), sec('x', 'v2'), sec('y', 'v2')], V);
  ops().tabProps.onCopyView('v2');
  const nid = st.views[2].id; const cp = st.sections.filter(s => s.viewId === nid);
  const wids = cp.flatMap(s => s.body.grid.map(g => g.i));
  eq('copy: name, place, sections', [st.views[2].label, cp.length, cp[0].header.title], ['Two (copy)', 2, 'x']);
  eq('copy: section and widget ids are new', [new Set(ids(st.sections)).size, Object.keys(st.widgets).length, wids.every(i => st.widgets[i] && !/^w_[xy]$/.test(i))], [5, 5, true]);
  eq('copy: button ids are new', st.widgets[wids[0]].config.buttons[0].buttonId === 'b1', false);
  eq('copy: widget bodies stay in the flat map', 'widgets' in cp[0].body, false);
  ops().picker.onMove(cp[0].id, 'v1');
  eq('move a section to another tab', st.sections.find(s => s.id === cp[0].id).viewId, 'v1');
  ops().tabProps.onDeleteView('v2');
  eq('delete takes its sections and widgets, no others', [ids(st.views), st.sections.some(s => s.viewId === 'v2'), !!st.widgets.w_x, !!st.widgets.w_a], [['v1', nid], false, false, true]);
  ops().tabProps.onDeleteView('v1'); const left = st.views[0].id; const n = st.steps.length;
  ops().tabProps.onDeleteView(left);
  eq('the last tab stays, with no empty undo step', [ids(st.views), st.steps.length], [[left], n]);
  ops().tabProps.onUpdateView(left, { hidden: true });
  eq('the only visible tab cannot be hidden, and says so', [st.views[0].hidden ?? null, st.steps.length, !!st.toast], [null, n, true]);
  ops().tabProps.onAddView(); ops().tabProps.onUpdateView(left, { hidden: true });
  eq('hide', [st.views[0].hidden, st.steps.at(-1)], [true, 'Hide view']);
}
// ── what is saved ──
const { buildDesignPayload } = loadModule(path.join(SRC, 'utils/designPayload.js'));
const base = { isSections: true, sections: [sec('a', 'v1')], widgets: {}, grid: [], headerGrid: [], headerWidgets: {}, formW: 1, isForm: false, schemaMap: {} };
eq('saved: views and the mark on the section', (d => [d.views, d.sections[0].viewId])(buildDesignPayload({ ...base, views: V })), [V, 'v1']);
eq('saved: [] is sent, so an undo reaches the server', buildDesignPayload(base).views, []);
eq('saved: a form never carries views', 'views' in buildDesignPayload({ ...base, isForm: true, views: V }), false);
console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
