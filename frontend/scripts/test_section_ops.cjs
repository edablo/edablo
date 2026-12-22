#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_section_ops.cjs -- T1586, guarding components/recordDesigner/useSectionOps.js.
 *
 * This file is the ONLY place a record layout's `sections` are written, and its
 * own header says why that matters: every one of the fifteen verbs "also has to
 * remember setTouched, which is exactly the kind of thing forgotten once and
 * then behaving like a lost save." That is the failure this guard exists for.
 * It is invisible in every other way -- the widget moves on screen, the undo
 * step is there, the section renders, and the work is gone on reload. Nothing
 * throws, nothing logs, and the person blames the browser.
 *
 * So the assertions come in pairs rather than as a checklist:
 *
 *   1. every op that CHANGES the shape calls setTouched -- driven off the hook's
 *      OWN returned keys, so a sixteenth verb added tomorrow is covered on the
 *      day it is written, not on the day someone remembers this file;
 *   2. copyWidget, which changes NOTHING, must NOT call it. Without this half,
 *      "call setTouched everywhere" passes check 1 and marks a layout dirty for
 *      a copy, which is how a designer gets an unsaved-changes prompt for
 *      pressing Ctrl+C;
 *   3. an op that REFUSES (same section, unknown widget, empty selection, the
 *      last remaining section) must leave BOTH setTouched and snapshot alone --
 *      a refusal that snapshots puts an empty step in the undo stack, and Ctrl+Z
 *      then appears to do nothing.
 *
 * Plus the geometry the drop path depends on, which is silently wrong rather
 * than broken: a dropped widget clamped inside the 24-column grid, rows at or
 * below the drop shifted down by its height, and a dropless move appended at
 * the bottom instead of on top of what is already there.
 *
 * Plain node: the module is loaded with `new Function` after its two imports are
 * stripped, with the REAL ./constants (loaded the same way, so genId/gridSig are
 * the production ones) and a fake storage for the clipboard. No React: the hook
 * is a plain factory over injected setters, which is what makes this testable at
 * all -- and is worth keeping.
 *   node frontend/scripts/test_section_ops.cjs
 */
const path = require('path');
const { loadModule, requireExport } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

let pass = 0; const failures = [];
const ok = (label, cond, detail) => {
  if (cond) pass++; else failures.push(label + (detail === undefined ? '' : '  [' + JSON.stringify(detail) + ']'));
};
const J = x => JSON.stringify(x);
const eq = (label, got, exp) => ok(label, J(got) === J(exp), { got, exp });

// ── load the real constants, then the real hook ───────────────────────────────
// Both come through src_module.cjs, which FOLLOWS the export rather than cutting
// the file at `export function` and at two hand-written import regexes. The old
// way worked and could not survive a seam: useSectionOps is 334 lines against a
// 334 cap, so the next change to it must move code out, and on that day the cut
// would have missed and this file would have reported a hook that "does not
// exist". Measured 2026-09-12: 37 of 37 harnesses written that way break when
// their module is split (T1655).
//
// What is DELIBERATELY not loaded is the storage: the clipboard tests below need
// a fake one they can read back. Those two functions are INJECTED, and the loader
// leaves an injected name alone instead of stubbing it -- if it stubbed them, the
// clipboard assertions would keep passing while measuring nothing. The real
// constants stay real for the same reason in reverse: geometry checked against an
// empty stub is vacuous, so they are loaded, not faked.
const CONSTS = loadModule(path.join(SRC, 'components/recordDesigner/constants.js'),
  { inject: { NAV_SECTION_DEFS: [] } });
ok('the real constants loaded (an empty stub would make every geometry check vacuous)',
   typeof CONSTS.genId === 'function' && typeof CONSTS.gridSig === 'function'
   && Array.isArray(CONSTS.HEADER_WIDGET_TYPES));

const store = {};
const makeHook = requireExport(path.join(SRC, 'components/recordDesigner/useSectionOps.js'),
  'useSectionOps', {
    inject: {
      readJSON: (k, d) => (k in store ? store[k] : d),
      writeJSON: (k, v) => { store[k] = v; },
      HEADER_WIDGET_TYPES: CONSTS.HEADER_WIDGET_TYPES,
      RECORD_CLIP: CONSTS.RECORD_CLIP,
      defaultConfig: CONSTS.defaultConfig,
      genId: CONSTS.genId,
      gridSig: CONSTS.gridSig,
    },
  });
ok('the hook factory loaded', typeof makeHook === 'function');

// ── a harness that behaves like the component the hook was measured against ──
function harness(sections) {
  const st = {
    sections: JSON.parse(JSON.stringify(sections)),
    widgets: {}, grid: [], headerGrid: [], headerWidgets: {},
    touched: 0, snapshots: [], selected: null, setup: null, setupSection: null, justCopied: null,
  };
  const setter = (key) => (v) => { st[key] = typeof v === 'function' ? v(st[key]) : v; };
  const api = makeHook({
    _clipWidgets: (c) => (c ? [c] : []),
    addAtY: () => {},
    fields: [],
    get grid() { return st.grid; },
    get headerGrid() { return st.headerGrid; },
    get headerWidgets() { return st.headerWidgets; },
    recordRegistry: { 'f:field_1': { defaultSize: { w: 12, h: 2 } }, text: { defaultSize: { w: 6, h: 2 } } },
    get sections() { return st.sections; },
    sectionsRef: { get current() { return st.sections; } },
    setGrid: setter('grid'),
    setHeaderGrid: setter('headerGrid'),
    setHeaderPickerY: () => {},
    setHeaderWidgets: setter('headerWidgets'),
    setJustCopied: setter('justCopied'),
    setPickerTarget: () => {},
    setPickerY: () => {},
    setSections: setter('sections'),
    setSelectedId: setter('selected'),
    setSetupId: setter('setup'),
    setSetupSectionId: setter('setupSection'),
    setTouched: () => { st.touched++; },
    setWidgets: setter('widgets'),
    snapshot: (kind, label) => { st.snapshots.push(label); },
    get widgets() { return st.widgets; },
  });
  return { st, api };
}

const TWO = [
  { id: 'sa', header: { title: 'Alfa' }, body: { kind: 'composer', grid: [{ i: 'w1', x: 2, y: 0, w: 12, h: 2 }] } },
  { id: 'sb', header: { title: 'Beta' }, body: { kind: 'composer', grid: [{ i: 'w2', x: 0, y: 0, w: 6, h: 3 }] } },
];
const secById = (st, id) => st.sections.find(s => s.id === id);
const gridOf = (st, id) => (secById(st, id)?.body?.grid ?? []);
// box(): never let a missing widget crash the run. A gutted op leaves nothing to
// read, and `moved.x` would then throw -- red for CI, but it stops the suite and
// names NOTHING, which is the failure mode this whole file is written against.
const box = (st, secId, wid, label) => {
  const g = gridOf(st, secId).find(x => x.i === wid);
  ok(`${label}: the widget is in ${secId} at all`, g !== undefined, gridOf(st, secId));
  return g ?? {};
};

// ── 1+2: setTouched, driven off the hook's own key list ──────────────────────
// A call per verb, each one a REAL shape change, so "it did nothing" cannot be
// mistaken for "it did not need to save".
const CALLS = {
  addSection:              (a) => a.addSection(),
  addToSection:            (a) => a.addToSection('sa', 'f:field_1', null),
  createSectionFromWidget: (a) => a.createSectionFromWidget('sa', 'w1'),
  createSectionFromWidgets:(a) => a.createSectionFromWidgets('sa', ['w1']),
  moveSection:             (a) => a.moveSection('sa', 1),
  moveWidgetBetweenSections:(a) => a.moveWidgetBetweenSections('sa', 'w1', 'sb'),
  moveWidgetsBetweenSections:(a) => a.moveWidgetsBetweenSections('sa', ['w1'], 'sb'),
  pasteFlat:               (a) => a.pasteFlat(),
  pasteToHeader:           (a) => a.pasteToHeader(),
  pasteToSection:          (a) => a.pasteToSection('sa'),
  patchSectionHeader:      (a) => a.patchSectionHeader('sa', { title: 'Nowa' }),
  removeSection:           (a) => a.removeSection('sb'),
  reorderSection:          (a) => a.reorderSection('sa', 'sb'),
  saveSectionLayout:       (a) => a.saveSectionLayout('sa', [{ id: 'w1', x: 0, y: 5, w: 12, h: 2 }]),
};
const returned = Object.keys(harness(TWO).api).sort();
ok('the hook returns the fifteen verbs it says it does', returned.length === 15, returned);
const uncovered = returned.filter(k => k !== 'copyWidget' && !(k in CALLS));
ok('every shape-changing verb has a call here -- a new verb fails this on the day '
   + 'it is added, not on the day someone remembers this file', uncovered.length === 0, uncovered);

for (const [name, call] of Object.entries(CALLS)) {
  const { st, api } = harness(TWO);
  store[CONSTS.RECORD_CLIP] = { type: 'text', config: {}, w: 6, h: 2 };   // the paste verbs need a clipboard
  call(api);
  ok(`${name} marks the layout dirty (a missing setTouched behaves as a lost save)`, st.touched > 0);
}

{ // the other half: an op that changes nothing must NOT mark it dirty
  const { st, api } = harness(TWO);
  st.widgets.w1 = { type: 'field', config: {} };
  api.copyWidget('w1');
  ok('copyWidget does NOT mark the layout dirty -- it changed nothing', st.touched === 0);
  ok('...but it did put something on the clipboard', store[CONSTS.RECORD_CLIP]?.type === 'field',
     store[CONSTS.RECORD_CLIP]);
  ok('...and it takes no undo step either', st.snapshots.length === 0, st.snapshots);
}

// ── 3: a refusal touches nothing -- not the flag, not the undo stack ─────────
const REFUSALS = {
  'a move into the SAME section':        (a) => a.moveWidgetBetweenSections('sa', 'w1', 'sa'),
  'a move of a widget that is not there':(a) => a.moveWidgetBetweenSections('sa', 'nope', 'sb'),
  'a batch move with an empty selection':(a) => a.moveWidgetsBetweenSections('sa', [], 'sb'),
  'a batch move of ids that are not there':(a) => a.moveWidgetsBetweenSections('sa', ['nope'], 'sb'),
  'a new section from a widget that is not there': (a) => a.createSectionFromWidget('sa', 'nope'),
  'a new section from an empty selection':(a) => a.createSectionFromWidgets('sa', []),
  'a reorder onto itself':               (a) => a.reorderSection('sa', 'sa'),
  'adding a registry key that does not exist': (a) => a.addToSection('sa', 'f:nope', null),
};
for (const [label, call] of Object.entries(REFUSALS)) {
  const { st, api } = harness(TWO);
  const before = J(st.sections);
  call(api);
  ok(`${label} changes nothing`, J(st.sections) === before);
  ok(`${label} leaves the dirty flag alone`, st.touched === 0);
  ok(`${label} takes NO undo step (an empty step makes Ctrl+Z look broken)`,
     st.snapshots.length === 0, st.snapshots);
}
{ // the last section is the root and cannot go
  const { st, api } = harness([TWO[0]]);
  api.removeSection('sa');
  ok('the last section survives -- a layout always keeps a root section', st.sections.length === 1);
  ok('...and refusing to remove it takes no undo step', st.snapshots.length === 0, st.snapshots);
}
{ // the no-op layout echo InterfaceCanvas emits on mount must not reach undo
  const { st, api } = harness(TWO);
  api.saveSectionLayout('sa', [{ id: 'w1', x: 2, y: 0, w: 12, h: 2 }]);
  ok('an identical layout echo takes no undo step (gridSig guard, T136 S3)',
     st.snapshots.length === 0, st.snapshots);
  api.saveSectionLayout('sa', [{ id: 'w1', x: 4, y: 0, w: 12, h: 2 }]);
  ok('...but a real move does', st.snapshots.length === 1, st.snapshots);
}

// ── the drop geometry: wrong here is silent, never an error ──────────────────
{
  const { st, api } = harness(TWO);
  api.moveWidgetBetweenSections('sa', 'w1', 'sb', { x: 20, y: 0 });
  const moved = box(st, 'sb', 'w1', 'clamped drop');
  eq('a drop is clamped inside the 24-column grid', moved.x, 12);   // 24 - w(12)
  ok('the widget left the source section', gridOf(st, 'sa').length === 0);
  const resident = box(st, 'sb', 'w2', 'clamped drop');
  eq('rows at or below the drop are pushed down by its height', resident.y, 2);
}
{
  const { st, api } = harness(TWO);
  api.moveWidgetBetweenSections('sa', 'w1', 'sb');            // no drop point
  eq('a move with no drop point lands at the bottom, not on top of what is there',
     box(st, 'sb', 'w1', 'dropless move').y, 3);
  eq('...and nothing already there is moved', box(st, 'sb', 'w2', 'dropless move').y, 0);
}
{
  const { st, api } = harness(TWO);
  api.moveWidgetBetweenSections('sa', 'w1', 'sb', { x: -5, y: -2 });
  const moved = box(st, 'sb', 'w1', 'negative drop');
  ok('a negative drop point is clamped, never negative', moved.x === 0 && moved.y === 0, moved);
}
{ // a batch keeps the group's SHAPE, which is the whole point of the batch path
  const { st, api } = harness([
    { id: 'sa', body: { kind: 'composer', grid: [{ i: 'a', x: 0, y: 0, w: 6, h: 2 }, { i: 'b', x: 6, y: 4, w: 6, h: 2 }] } },
    { id: 'sb', body: { kind: 'composer', grid: [] } },
  ]);
  api.moveWidgetsBetweenSections('sa', ['a', 'b'], 'sb', { x: 2, y: 1 }, 'a');
  const a = box(st, 'sb', 'a', 'batch move'); const b = box(st, 'sb', 'b', 'batch move');
  ok('the anchor lands where it was dropped', a.x === 2 && a.y === 1, a);
  ok('the other widget keeps its offset from the anchor', b.x === 8 && b.y === 5, b);
  ok('both left the source section', gridOf(st, 'sa').length === 0);
}
{ // removing a section takes its widgets with it, or they leak forever
  const { st, api } = harness(TWO);
  st.widgets = { w1: { type: 'field', config: {} }, w2: { type: 'field', config: {} } };
  api.removeSection('sb');
  ok('removing a section deletes the widgets it held', Object.keys(st.widgets).join() === 'w1',
     Object.keys(st.widgets));
}
{ // a new section from a widget carries the widget, and the source loses it
  const { st, api } = harness(TWO);
  api.createSectionFromWidget('sa', 'w1', 0);
  ok('the new section went where it was asked to go', st.sections[0].id !== 'sa', st.sections.map(s => s.id));
  eq('the new section holds the widget at the top',
     (st.sections[0].body?.grid ?? []).map(g => [g.i, g.y]), [['w1', 0]]);
  ok('the source section lost it', gridOf(st, 'sa').length === 0);
}

console.log(`test_section_ops: ${pass} passed, ${failures.length} failed`);
failures.forEach(f => console.log('FAIL: ' + f));
process.exit(failures.length ? 1 : 0);
