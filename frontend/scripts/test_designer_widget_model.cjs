#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_designer_widget_model.cjs (T1479 slice 5)
 *
 * The eleven decisions the Designer canvas makes about a widget, now that they
 * are a pure function instead of eleven `const`s wedged between a callback's
 * opening brace and the JSX that read them.
 *
 * Why they were untestable before is the whole point of the slice: reaching
 * them meant mounting a 1316-line component with a record, a schema and
 * thirteen closure values. Every rule below -- which widget types take the
 * pointer, which count as attachment-like, which open the setup panel on click
 * -- was therefore carried by code nothing could ask a question of.
 *
 * Loaded through src_module.cjs, not by the source-stripping trick test_scheduler_math
 * uses: that one works on a module with NO imports, and this module legitimately
 * has three -- one of which reaches further still. Stubbing that chain would
 * test the stubs. src_module follows that graph for real, and still no DOM, no browser.
 *
 *     node frontend/scripts/test_designer_widget_model.cjs
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
const SRC = path.join(ROOT, 'frontend', 'src');

let passed = 0, failed = 0;
const ok = (label, cond, extra) => {
  if (cond) { passed++; console.log('PASS  ' + label); }
  else { failed++; console.log('FAIL  ' + label + (extra !== undefined ? '\n      => ' + JSON.stringify(extra) : '')); }
};

// Loaded with its imports followed rather than stripped out of the source.
// The stripping trick the older tests use works when a module has no imports;
// this one legitimately depends on three pure utils, and one of THOSE reaches
// further (formVisibility -> conditionEval, FilterControl/utils). Stubbing that
// chain would test the stubs. Following it gives the real graph, still with no DOM
// and no browser.

// T2425 (KL-1204): loaded through src_module.cjs, not `esbuild --bundle`. Bundling
// parses the package.json of EVERY ancestor directory, so a zero-byte one above the
// worktree failed this test before a line of it ran. src_module FOLLOWS relative
// imports, so the graph is still the real one (no stubs: it has no bare imports).
const { loadModule } = require('./src_module.cjs');
const MOD = loadModule(path.join(SRC, 'utils/designerWidgetModel.js'));
if (MOD.__error) {
  console.error('could not load the module under test:\n' + MOD.__error);
  process.exit(2);
}
const { describeDesignerWidget, badgeRightClass } = MOD;

ok('the module loads and exports both functions',
   typeof describeDesignerWidget === 'function' && typeof badgeRightClass === 'function');

// ------------------------------------------------------------ the pointer rule
// The wrapper is click-through so the drag strip gets the click. These six are
// the exceptions, and each one has something inside a person must reach.
for (const [widget, why] of [
  [{ type: 'section_header' },                              'a section header owns its collapse control'],
  [{ type: 'linked' },                                      'a linked view is browsable in place'],
  [{ type: 'history' },                                     'history scrolls and loads more'],
  [{ type: 'comments' },                                    'comments scroll like history (T36)'],
  [{ type: 'field', config: { titleMode: 'tooltip' } },     'a tooltip label draws a clickable info button'],
]) {
  ok(`interactive: ${why}`, describeDesignerWidget(widget, {}, {}).interactive === true);
}
ok('CONTROL: a plain read-only field is click-through, so the drag strip works',
   describeDesignerWidget({ type: 'field', config: {} }, {}, {}).interactive === false);
ok('CONTROL: so is a text widget', describeDesignerWidget({ type: 'text' }, {}, {}).interactive === false);

// --------------------------------------------------- editable vs locked (T896)
// A form field stores its state as `locked`, a layout field as `editable`. The
// bridge is why widgetCfg is returned rather than left to the caller -- and it
// is exactly the sort of rule that read as noise inline.
ok('a layout field with editable:true is editable',
   describeDesignerWidget({ type: 'field', config: { editable: true } }, {}, { isForm: false }).editableField === true);
ok('a FORM field is editable unless it says locked',
   describeDesignerWidget({ type: 'field', config: {} }, {}, { isForm: true }).editableField === true);
ok('...and a locked form field is not',
   describeDesignerWidget({ type: 'field', config: { locked: true } }, {}, { isForm: true }).editableField === false);
ok('CONTROL: the same config in a LAYOUT is not editable -- the flag differs',
   describeDesignerWidget({ type: 'field', config: {} }, {}, { isForm: false }).editableField === false);

// ------------------------------------------------------ attachment-LIKE (T1286)
// Asks the field meta, never the bare uidt, because a files Lookup renders the
// same branch. Both directions, or the assertion proves nothing.
const schemaAttach = { f1: { uidt: 'Attachment' }, f2: { uidt: 'SingleLineText' } };
ok('a field pointing at an attachment column is attachment-like',
   describeDesignerWidget({ type: 'field', config: { fieldId: 'f1' } }, schemaAttach, {}).isAttachField === true);
ok('CONTROL: one pointing at text is not',
   describeDesignerWidget({ type: 'field', config: { fieldId: 'f2' } }, schemaAttach, {}).isAttachField === false);
ok('CONTROL: a field pointing at nothing does not crash and is not attachment-like',
   describeDesignerWidget({ type: 'field', config: {} }, schemaAttach, {}).isAttachField === false);

// ------------------------------------------------------- what selects on click
// Narrower than `interactive`: a section header and history handle their own
// clicks, so they must NOT open the setup panel.
ok('an editable field opens setup on click',
   describeDesignerWidget({ type: 'field', config: { editable: true } }, {}, {}).selectsOnClick === true);
ok('CONTROL: a section header does NOT -- its own control owns the click',
   describeDesignerWidget({ type: 'section_header' }, {}, {}).selectsOnClick === false);
ok('CONTROL: history does not either',
   describeDesignerWidget({ type: 'history' }, {}, {}).selectsOnClick === false);

// ------------------------------------------------- the conditional marker (T947)
const schemaNames = { fa: { title: 'Status' }, fb: { title: 'Owner' } };
const cond = (conditions) => describeDesignerWidget(
  { type: 'field', config: { visibleWhen: { conditions } } }, schemaNames, {});
ok('no rule -> no marker and no names',
   cond([]).isConditional === false && cond([]).conditionalOn.length === 0);
const one = cond([{ fieldId: 'fa', op: 'eq', value: 'x' }]);
ok('a rule marks the widget and names the field it depends on',
   one.isConditional === true && one.conditionalOn.join() === 'Status', one.conditionalOn);
const twice = cond([{ fieldId: 'fa', op: 'eq', value: 'x' }, { fieldId: 'fa', op: 'ne', value: 'y' }]);
ok('the same field tested twice is named ONCE -- a repeated title reads as a bug',
   twice.conditionalOn.join() === 'Status', twice.conditionalOn);
const unknown = cond([{ fieldId: 'gone', op: 'eq', value: 'x' }]);
ok('a rule on a field that no longer exists still marks, but names nothing',
   unknown.isConditional === true && unknown.conditionalOn.length === 0, unknown.conditionalOn);

// ------------------------------------------------------------ badge positions
// The third badge used to count the first two inline, in a nested ternary,
// twice. One rule now -- and the order is the reading order.
ok('badges stack right-1, right-7, right-13',
   badgeRightClass(0) === 'right-1' && badgeRightClass(1) === 'right-7' && badgeRightClass(2) === 'right-13');
ok('CONTROL: a fourth badge does not fall off the end into undefined',
   typeof badgeRightClass(3) === 'string');

// T2556: these draw values of the record, so without the sample record they look empty.
ok('field, linked, tabs, text, stages and signature get the sample record',
   ['field', 'linked', 'tabs', 'text', 'stages', 'signature'].every((type) => describeDesignerWidget({ type }).showsRecord)
   && !describeDesignerWidget({ type: 'buttons' }).showsRecord);

// ------------------------------------------------------------------ robustness
// The designer renders whatever the layout holds, including entries written by
// older versions. None of these may throw.
for (const [w, why] of [
  [undefined, 'undefined widget'],
  [{}, 'widget with no type'],
  [{ type: 'field' }, 'field with no config'],
]) {
  let threw = false;
  try { describeDesignerWidget(w, undefined, undefined); } catch { threw = true; }
  ok(`survives ${why} without throwing`, !threw);
}

console.log('\n' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
