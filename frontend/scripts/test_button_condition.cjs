#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_button_condition.cjs -- T2001.
 *
 * An action button on a record surface may carry `visibleWhen`, a condition on
 * the record it renders in. Guarded here:
 *   - the REAL utils/buttonCondition functions (loaded through src_module.cjs,
 *     which follows the import to the real conditionEval): match / no match,
 *     fail-open (no record, unknown field, empty rule), identity kept when no
 *     button carries a rule, unconditioned buttons never dropped;
 *   - the wiring: RecordLayoutEngine filters header AND widget button lists, and
 *     never while editing; ButtonsTab offers the editor only on meta.canCondition;
 *     the form designer does not set it.
 * Run: node frontend/scripts/test_button_condition.cjs   Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };

const { buttonConditionMet, filterButtonsForRecord, withRecordButtons } = loadModule(path.join(SRC, 'utils/buttonCondition.js'));
if (typeof buttonConditionMet !== 'function' || typeof filterButtonsForRecord !== 'function' || typeof withRecordButtons !== 'function') {
  throw new Error('utils/buttonCondition.js no longer exports buttonConditionMet/filterButtonsForRecord/withRecordButtons');
}

// Rows are keyed by field TITLE; rules reference field ids resolved via schemaMap.
const schemaMap = { field_1: { id: 1, title: 'Office', type: 'boolean' } };
const officeYes = { buttonId: 'a', label: 'Add office task', visibleWhen: { logicalOperator: 'and', conditions: [{ field: 'field_1', fieldUidt: 'Checkbox', operator: 'boolean', value: 'true' }] } };
const officeNo  = { buttonId: 'b', label: 'Add task',        visibleWhen: { logicalOperator: 'and', conditions: [{ field: 'field_1', fieldUidt: 'Checkbox', operator: 'boolean', value: 'false' }] } };
const plain     = { buttonId: 'c', label: 'Always' };
const ewa = { Office: true };
const productionRow = { Office: false };

console.log('== the rule ==');
ok('office record: office button shown', buttonConditionMet(officeYes, ewa, schemaMap) === true);
ok('office record: production button hidden', buttonConditionMet(officeNo, ewa, schemaMap) === false);
ok('production record: office button hidden', buttonConditionMet(officeYes, productionRow, schemaMap) === false);
ok('production record: production button shown', buttonConditionMet(officeNo, productionRow, schemaMap) === true);
ok('no rule: shown', buttonConditionMet(plain, ewa, schemaMap) === true);

console.log('\n== fail-open ==');
ok('no record yet: shown', buttonConditionMet(officeYes, null, schemaMap) === true);
const ghost = { buttonId: 'g', visibleWhen: { logicalOperator: 'and', conditions: [{ field: 'field_999', operator: 'boolean', value: 'true' }] } };
ok('controller field unknown to the row: shown', buttonConditionMet(ghost, ewa, schemaMap) === true);
const stripped = { buttonId: 's', visibleWhen: officeYes.visibleWhen };
ok('controller stripped from the row by role: shown', buttonConditionMet(stripped, { Other: 1 }, schemaMap) === true);
ok('controller on the row but empty: a real answer (hidden)', buttonConditionMet(officeYes, { Office: null }, schemaMap) === false);
const mixed = { buttonId: 'm', visibleWhen: { logicalOperator: 'and', conditions: [officeYes.visibleWhen.conditions[0], { field: 'field_999', operator: 'boolean', value: 'true' }] } };
ok('one missing leaf does not decide an AND with a real one (office row)', buttonConditionMet(mixed, ewa, schemaMap) === true);
ok('one missing leaf does not decide an AND with a real one (production row)', buttonConditionMet(mixed, productionRow, schemaMap) === false);
const weird = { buttonId: 'w', visibleWhen: { logicalOperator: 'and', conditions: [{ field: 'field_1', operator: 'operator_from_the_future', value: 'x' }] } };
ok('unknown operator: shown', buttonConditionMet(weird, ewa, schemaMap) === true);
ok('empty rule: shown', buttonConditionMet({ buttonId: 'e', visibleWhen: { logicalOperator: 'and', conditions: [] } }, ewa, schemaMap) === true);
ok('garbage button object does not throw', buttonConditionMet(null, ewa, schemaMap) === true);

console.log('\n== the list ==');
const all = [officeYes, officeNo, plain];
const forIza = filterButtonsForRecord(all, ewa, schemaMap).map(b => b.buttonId).join(',');
const forK = filterButtonsForRecord(all, productionRow, schemaMap).map(b => b.buttonId).join(',');
ok('office record keeps a,c', forIza === 'a,c', forIza);
ok('production record keeps b,c', forK === 'b,c', forK);
const unconditioned = [plain, { buttonId: 'd' }];
ok('identity kept when no button has a rule', filterButtonsForRecord(unconditioned, ewa, schemaMap) === unconditioned);
ok('non-array passes through', filterButtonsForRecord(undefined, ewa, schemaMap) === undefined);

console.log('\n== server verdicts (controller stripped by roleAccess) ==');
// Ewa's view of her own record: the owner-only controller is NOT on the row, so
// the browser alone would drop the leaf and show both buttons. The server's
// `btn:<id>` verdicts must decide.
const strippedRow = { Name: 'Ewa' };
const verdicts = { 'btn:a': true, 'btn:b': false };
ok('verdict true shows the button even though the row lacks the field', buttonConditionMet(officeYes, strippedRow, schemaMap, verdicts) === true);
ok('verdict false hides the button even though the row lacks the field', buttonConditionMet(officeNo, strippedRow, schemaMap, verdicts) === false);
ok('verdict wins over a contradicting local value', buttonConditionMet(officeYes, productionRow, schemaMap, { 'btn:a': true }) === true);
ok('no verdict for this button: local evaluation as before', buttonConditionMet(officeYes, productionRow, schemaMap, { 'btn:zzz': true }) === false);
ok('verdict for a button WITHOUT a rule is ignored (no rule = always shown)', buttonConditionMet(plain, ewa, schemaMap, { 'btn:c': false }) === true);
const forStripped = filterButtonsForRecord(all, strippedRow, schemaMap, verdicts).map(b => b.buttonId).join(',');
ok('list on the stripped row follows the verdicts (a,c)', forStripped === 'a,c', forStripped);
ok('without verdicts the stripped row fails open (a,b,c) -- the bug the verdicts fix', filterButtonsForRecord(all, strippedRow, schemaMap).map(b => b.buttonId).join(',') === 'a,b,c');

console.log('\n== the holder (section header / widget config) ==');
const header = { title: 'Zadania', defaultCollapsed: true, buttons: all };
const hEwa = withRecordButtons(header, ewa, schemaMap, false);
ok('live: holder filtered, other keys kept', hEwa.buttons.map(b => b.buttonId).join(',') === 'a,c' && hEwa.title === 'Zadania' && hEwa.defaultCollapsed === true, JSON.stringify(hEwa));
ok('live: original holder not mutated', header.buttons.length === 3);
ok('editing (Designer): every button, same object', withRecordButtons(header, ewa, schemaMap, true) === header);
const plainHolder = { buttons: unconditioned };
ok('no rule anywhere: same object back', withRecordButtons(plainHolder, ewa, schemaMap, false) === plainHolder);
ok('holder without buttons: same object back', (() => { const h = { title: 'x' }; return withRecordButtons(h, ewa, schemaMap, false) === h; })());

console.log('\n== wiring ==');
const eng = fs.readFileSync(path.join(SRC, 'widgets/recordWidgets/RecordLayoutEngine.jsx'), 'utf8');
const tab = fs.readFileSync(path.join(SRC, 'components/widgetConfig/ButtonsTab.jsx'), 'utf8');
const si = fs.readFileSync(path.join(SRC, 'components/recordDesigner/SectionInspector.jsx'), 'utf8');
const wi = fs.readFileSync(path.join(SRC, 'components/recordDesigner/WidgetInspector.jsx'), 'utf8');
ok('engine imports the shared filter', /import \{ withRecordButtons \} from '\.\.\/\.\.\/utils\/buttonCondition'/.test(eng));
ok('section header buttons are filtered (editing + server verdicts passed)', /header: withRecordButtons\(sectionCondition\(sec\) === 'collapse'[\s\S]{0,200}?: \(sec\.header \?\? \{\}\), record, schemaMap, editing, secRules\)/.test(eng));
ok('widget button lists are filtered (editing + server verdicts passed)', /config: withRecordButtons\(sec\.body\?\.widgets\?\.\[g\.i\]\?\.config \?\? \{\}, record, schemaMap, editing, secRules\)/.test(eng));
ok('memo depends on record, schemaMap, editing and the verdicts', /\[isSections, visibleSections, roleAllows, sectionCondition, widgetCondition, record, schemaMap, editing, secRules\]/.test(eng));
const be = fs.readFileSync(path.join(__dirname, '..', '..', 'backend', 'section_rules.py'), 'utf8');
ok('server and client agree on the verdict key prefix', /BUTTON_KEY_PREFIX = "btn:"/.test(be) && /export const BUTTON_VERDICT_PREFIX = 'btn:'/.test(fs.readFileSync(path.join(SRC, 'utils/buttonCondition.js'), 'utf8')));
ok('editor offered only on meta.canCondition', /meta\?\.canCondition === true && meta\?\.tableId != null/.test(tab));
ok('section inspector: only in record layouts', /canCondition: isRecord \}/.test(si));
const wiHits = (wi.match(/canCondition: !isForm \}/g) || []).length;
ok('widget inspector: never in a form (both button lists)', wiHits === 2, wiHits);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
