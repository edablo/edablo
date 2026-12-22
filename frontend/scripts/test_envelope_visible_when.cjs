#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_envelope_visible_when.cjs
 * Regression guard for where an ENVELOPED data widget stores its visibility
 * CONDITION -- T1141. Run: node frontend/scripts/test_envelope_visible_when.cjs
 *
 * Why this test exists. The Visible tab reached data widgets only when
 * NAV_DATA_ACCESS gained `visible_when`; the tab writes a flat patch, and the
 * envelope router files any key it does not recognise into
 * views[editIdx].typeConfig. That default would have been silent and wrong
 * twice over: no reader looks there (SectionedCanvas/useSectionStatVisibility
 * read widget.config.visibleWhen, which is where every OTHER widget type keeps
 * it), and the rule hides the WIDGET, so a per-view home would give one widget
 * as many contradictory answers as it has views. Both halves are asserted here
 * because a tab that saves into a hole looks exactly like a working tab.
 *
 * Extracts the REAL functions from source (same loader pattern as
 * test_stack_layout.cjs): src/components/widgetConfig/envelopeMachinery.js
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'components/widgetConfig/envelopeMachinery.js'), 'utf8');
const code = src.replace(/export function/g, 'function').replace(/export const/g, 'const');
const { applyEnvelopePatch, flattenForPanel } =
  eval('(function(){' + code + '\n;return { applyEnvelopePatch, flattenForPanel };})()');

let pass = 0, fail = 0;
function assert(name, cond) {
  if (cond) { pass++; } else { fail++; console.error('FAIL: ' + name); }
}

const RULE = { source: 'stat', stat: { tableId: 938, aggregation: 'count_records' },
               rule: { operator: 'higher_than', value: 0 } };

const widget = {
  id: 'w1', type: 'data',
  config: { _initViewType: 'table' },
  shared: { tableId: '938', permissions: { visibleTo: ['role1'] } },
  views: [{ viewId: 'v1', type: 'table', typeConfig: { rowHeight: 'M' } },
          { viewId: 'v2', type: 'list',  typeConfig: {} }],
};

// -- writing --------------------------------------------------------------
const w1 = applyEnvelopePatch(widget, 0, { visibleWhen: RULE });
assert('rule lands on the widget config', JSON.stringify(w1.config.visibleWhen) === JSON.stringify(RULE));
assert('rule does NOT land in the edited view typeConfig', w1.views[0].typeConfig.visibleWhen === undefined);
assert('rule does NOT land on the other view', w1.views[1].typeConfig.visibleWhen === undefined);
assert('rule does NOT land on shared', w1.shared.visibleWhen === undefined);
assert('editing view 1 stores in the same one place',
       JSON.stringify(applyEnvelopePatch(widget, 1, { visibleWhen: RULE }).config.visibleWhen) === JSON.stringify(RULE));
assert('existing config keys survive', w1.config._initViewType === 'table');
assert('input widget not mutated', widget.config.visibleWhen === undefined);

// -- clearing: absent key == always visible, never a stored empty rule -----
const w2 = applyEnvelopePatch(w1, 0, { visibleWhen: undefined });
assert('clearing deletes the key', !('visibleWhen' in w2.config));

// -- reading back into the panel ------------------------------------------
assert('flatten surfaces the stored rule',
       JSON.stringify(flattenForPanel(w1, 0).visibleWhen) === JSON.stringify(RULE));
assert('flatten reads the same rule whichever view is being edited',
       JSON.stringify(flattenForPanel(w1, 1).visibleWhen) === JSON.stringify(RULE));
assert('flatten reports no rule when there is none', flattenForPanel(widget, 0).visibleWhen === undefined);

// -- the neighbours it must not disturb ------------------------------------
const w3 = applyEnvelopePatch(widget, 0, { visibleWhen: RULE, visibleTo: ['role2'], rowHeight: 'L' });
assert('a mixed patch still routes visibleTo to shared.permissions',
       JSON.stringify(w3.shared.permissions.visibleTo) === JSON.stringify(['role2']));
assert('a mixed patch still routes an unknown key to the view typeConfig',
       w3.views[0].typeConfig.rowHeight === 'L');
assert('a mixed patch keeps the condition on the widget', !!w3.config.visibleWhen);

console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
