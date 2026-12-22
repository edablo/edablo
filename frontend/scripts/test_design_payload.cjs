#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_design_payload.cjs -- T1479 seam 4.
 * Run: node frontend/scripts/test_design_payload.cjs   (plain node, no framework)
 *
 * Guards utils/designPayload.js: the SHAPE a record layout / form is saved in.
 * This code used to live inside RecordLayoutDesigner as three nested useCallbacks,
 * where every branch below was reachable only by driving a designer in a browser.
 *
 * Every assertion here is a DISTINCTION, so each one comes with the case that must
 * come out the other way -- an assertion that only ever fires in one direction
 * proves nothing about a rule whose whole job is to tell two situations apart.
 * The two that matter most are the ones a reader would "tidy up":
 *   - a field id MISSING from schemaMap keeps its previously stamped title. That
 *     looks like a stale value and is the entire point (T68/T179 read the name
 *     AFTER the column is gone).
 *   - upsertKeyFieldId/submitLabel must NOT appear for a record layout (T1071).
 *     Dead config in a layout is config a later reader takes for an active setting.
 *
 * Loaded through src_module.cjs rather than by stripping the source: the module has
 * no imports today, but a guard that depends on that stays green only until it does
 * (src_module follows relative imports, so a future one is loaded for real).
 */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const SRC = path.join(ROOT, 'frontend', 'src');

// T2425 (KL-1204): loaded through src_module.cjs, not `esbuild --bundle`. Bundling
// parses the package.json of EVERY ancestor directory, so a zero-byte one above the
// worktree failed this test before a line of it ran. src_module FOLLOWS relative
// imports, so the graph is still the real one (no stubs: it has no bare imports).
const { loadModule } = require('./src_module.cjs');
const MOD = loadModule(path.join(SRC, 'utils/designPayload.js'));
if (MOD.__error) {
  console.error('could not load the module under test:\n' + MOD.__error);
  process.exit(2);
}
const { buildDesignPayload, serializeSections, stampLastKnown } = MOD;

let pass = 0; const failed = [];
const ok = (n, cond, d) => { if (cond) { pass++; console.log('  OK   ' + n); }
  else { failed.push(n); console.log('  FAIL ' + n + (d !== undefined ? '  -- ' + JSON.stringify(d) : '')); } };

const SCHEMA = { 7: { title: 'Client' }, 9: { title: 'Amount' } };
const fieldW = (fid, extra = {}) => ({ type: 'field', config: { fieldId: fid, ...extra } });
const base = {
  isSections: false, sections: [], widgets: {}, grid: [], headerGrid: [],
  headerWidgets: {}, formW: 640, isForm: false, submitLabel: '', upsertKey: '',
  schemaMap: SCHEMA,
};

console.log('=== lastKnownTitle: a diagnostic echo, and the case that looks stale ===');
{
  const out = stampLastKnown({ a: fieldW(7) }, SCHEMA);
  ok('a live field gets the current title stamped', out.a.config.lastKnownTitle, 'Client');
  // The pair: the SAME call with the field gone from the schema.
  const gone = stampLastKnown({ a: fieldW(404, { lastKnownTitle: 'Deleted column' }) }, SCHEMA);
  ok('a field missing from the schema KEEPS what was stamped last',
     gone.a.config.lastKnownTitle === 'Deleted column', gone.a.config);
  // ...and it keeps it by being passed through UNTOUCHED, not by being rewritten
  // with the same string -- the mechanism, not just the visible result.
  const stale = fieldW(404, { lastKnownTitle: 'Deleted column' });
  ok('a field missing from the schema is passed through by reference',
     stampLastKnown({ a: stale }, SCHEMA).a === stale);
  // The pair for "field": a widget that is not a field must not be touched at all.
  const chart = { type: 'chart', config: { fieldId: 7 } };
  const outC = stampLastKnown({ c: chart }, SCHEMA);
  ok('a non-field widget is passed through untouched', outC.c === chart, Object.keys(outC.c.config));
  ok('a non-field widget gets no lastKnownTitle', !('lastKnownTitle' in outC.c.config));
  // Not mutating the input matters: these maps are live component state.
  const input = fieldW(7);
  stampLastKnown({ a: input }, SCHEMA);
  ok('the input widget is not mutated', !('lastKnownTitle' in input.config), input.config);
  ok('an empty/missing map is an empty result', JSON.stringify(stampLastKnown(null, SCHEMA)) === '{}');
}

console.log('\n=== sections carry only their own widgets ===');
{
  const sections = [
    { id: 's1', header: { title: 'One' }, body: { grid: [{ i: 'w1' }] } },
    { id: 's2', header: { title: 'Two' }, body: { grid: [{ i: 'w2' }] } },
  ];
  const widgets = { w1: fieldW(7), w2: fieldW(9), orphan: fieldW(7) };
  const out = serializeSections(sections, widgets, SCHEMA);
  ok('section one keeps its own widget', Object.keys(out[0].body.widgets).join() === 'w1', Object.keys(out[0].body.widgets));
  // The pair: the same map, the other section -- proving the split is per section
  // and not "everything, twice".
  ok('section two keeps its own widget', Object.keys(out[1].body.widgets).join() === 'w2', Object.keys(out[1].body.widgets));
  ok('a widget in NO grid reaches neither section',
     !('orphan' in out[0].body.widgets) && !('orphan' in out[1].body.widgets));
  ok('the widgets it does keep are stamped', out[0].body.widgets.w1.config.lastKnownTitle === 'Client');
  ok('the section header survives serialisation', out[0].header.title === 'One');
  ok('a section with no grid yields no widgets',
     Object.keys(serializeSections([{ id: 's', header: {}, body: {} }], widgets, SCHEMA)[0].body.widgets).length === 0);
}

console.log('\n=== the two modes are exclusive ===');
{
  const sections = [{ id: 's1', header: {}, body: { grid: [{ i: 'w1' }] } }];
  const secOut = buildDesignPayload({ ...base, isSections: true, sections, widgets: { w1: fieldW(7) } });
  ok('sections mode writes sections', Array.isArray(secOut.sections), Object.keys(secOut));
  ok('sections mode writes no flat grid', !('grid' in secOut) && !('widgets' in secOut), Object.keys(secOut));
  // The pair.
  const flatOut = buildDesignPayload({ ...base, grid: [{ i: 'w1' }], widgets: { w1: fieldW(7) } });
  ok('flat mode writes grid + widgets', Array.isArray(flatOut.grid) && !!flatOut.widgets, Object.keys(flatOut));
  ok('flat mode writes no sections', !('sections' in flatOut), Object.keys(flatOut));
  ok('flat mode stamps its widgets', flatOut.widgets.w1.config.lastKnownTitle === 'Client');
  ok('the header travels in BOTH modes',
     'headerGrid' in secOut && 'headerWidgets' in secOut && 'headerGrid' in flatOut && 'headerWidgets' in flatOut);
  const hdr = buildDesignPayload({ ...base, headerWidgets: { h1: fieldW(9) } });
  ok('header widgets are stamped too', hdr.headerWidgets.h1.config.lastKnownTitle === 'Amount');
  ok('formW travels in both modes', secOut.formW === 640 && flatOut.formW === 640);
}

console.log('\n=== form-only keys stay out of a record layout (T1071/T900) ===');
{
  const form = buildDesignPayload({ ...base, isForm: true, submitLabel: 'Send', upsertKey: '42' });
  ok('a form carries its submit label', form.submitLabel === 'Send', form.submitLabel);
  ok('a form carries its upsert key', form.upsertKeyFieldId === '42', form.upsertKeyFieldId);
  // The pair -- the assertion this rule exists for.
  const layout = buildDesignPayload({ ...base, isForm: false, submitLabel: 'Send', upsertKey: '42' });
  ok('a LAYOUT carries no submit label even when one is in state', !('submitLabel' in layout), Object.keys(layout));
  ok('a LAYOUT carries no upsert key even when one is in state', !('upsertKeyFieldId' in layout), Object.keys(layout));
  // An empty key is still a form key: '' means "off", and losing it would read as
  // "never configured" to the submit path.
  const off = buildDesignPayload({ ...base, isForm: true });
  ok('a form with the key OFF still writes the key', 'upsertKeyFieldId' in off, Object.keys(off));
}

console.log();
console.log(`${pass} passed, ${failed.length} failed` + (failed.length ? ': ' + failed.join(', ') : ''));
process.exit(failed.length ? 1 : 0);
