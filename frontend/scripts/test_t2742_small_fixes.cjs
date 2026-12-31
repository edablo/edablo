#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2742: a set action that is off for named values, a double click over the next card, a form
 * value of the parent record, the clock that moves its record on, one Undo message, and the
 * height of an empty list.   node frontend/scripts/test_t2742_small_fixes.cjs */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const src = (f) => fs.readFileSync(path.join(SRC, f), 'utf8');
let bad = 0;
const ok = (name, cond, extra) => { if (!cond) bad += 1; console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${cond || extra === undefined ? '' : `  ${JSON.stringify(extra)}`}`); };
const bare = (f, names, stubs) => {
  const code = src(f).replace(/^import .*$/gm, '').replace(/^export (async )?(function|const)/gm, '$1$2');   // anchor-slice-ok: runs with fake imports
  return new Function(...Object.keys(stubs), `${code}\nreturn { ${names} };`)(...Object.values(stubs));
};

(async () => {
  const A = loadModule(path.join(SRC, 'utils/cardActions.js'));
  const schema = { field_1: { id: 'field_1', title: 'Status', uidt: 'SingleSelect', options: [{ title: 'New' }, { title: 'Picking' }, { title: 'Packed' }] } };
  const start = A.normalizeCardActions({ left: { type: 'set', fieldId: 'field_1', value: 'Picking', offWhen: ['Packed'] } }).left;
  ok('the values are kept', start.offWhen?.[0] === 'Packed', start);
  ok('off on a packed order', A.planCardAction({ action: start, field: schema.field_1, row: { Id: 1, Status: { value: 'Packed' } } }) === null);
  ok('on for a new one', A.planCardAction({ action: start, field: schema.field_1, row: { Id: 1, Status: { value: 'New' } } }) !== null);
  // T2747: a "Buttons" widget is gone when the rules of all its buttons say no, and stays when it is empty or one is left
  const G = loadModule(path.join(SRC, 'widgets/recordWidgets/useWidgetGate.js')), only = (v) => ({ label: v, visibleWhen: { logicalOperator: 'and', conditions: [{ field: 'field_1', operator: 'equal', value: v }] } });
  const off = (buttons, type = 'buttons') => G.allButtonsOff({ type, config: { buttons } }, { Id: 1, Status: 'Packed' }, schema);
  ok('all buttons off for this record: no widget', off([only('New'), only('Picking')]) === true);
  ok('one left, none at all, or another widget: it stays', !off([only('New'), only('Packed')]) && !off([]) && !off([only('New')], 'text'));
  const last = { x: 100, y: 200, at: 1000, row: 1 }, at = (x, y) => ({ clientX: x, clientY: y });
  ok('the tail of a double click is dropped', A.isTailPress(last, at(103, 201), 2, 1200));
  ok('the same card may be pressed again', !A.isTailPress(last, at(103, 201), 1, 1200));
  ok('another place, a later press and the keyboard count', !A.isTailPress(last, at(100, 260), 2, 1200) && !A.isTailPress(last, at(100, 200), 2, 1600) && !A.isTailPress(last, at(0, 0), 2, 1200));

  const FIELDS = [{ id: 'field_7', title: 'We order', uidt: 'Decimal' }, { id: 'field_8', title: 'Article', uidt: 'SingleLineText' }, { id: 'field_9', title: 'Day', uidt: 'Date' }];
  const P = bare('utils/parentLinks.js', 'linksOfParent, valueOfParent, canTakeFromParent', { getBrFields: async () => ({ fields: FIELDS }), getBrRecord: async () => ({ 'We order': '120', Article: 'Garden gloves', Day: '2026-12-31' }),
    cellText: (v) => (v == null ? '' : String(v)) });
  const got = await P.linksOfParent({ tableId: 1, rowId: 2 }, [{ title: 'Quantity', from: 'field_7', uidt: 'Decimal' }, { title: 'Name', from: '8', uidt: 'SingleLineText' }, { title: 'When', from: 'field_9', uidt: 'Date' }, { title: 'Gone', from: 'field_99', uidt: 'Decimal' }]);
  ok('number, text and date of the parent', got.Quantity === 120 && got.Name === 'Garden gloves' && got.When === '2026-12-31' && !('Gone' in got), got);
  ok('a text is no number', P.valueOfParent(FIELDS[1], { Article: 'abc' }, 'Decimal') === null && !P.canTakeFromParent(FIELDS[1], 'Decimal'));

  // T2747: a choice, an e-mail and a phone number, each from a field of the same type; tomorrow as a date
  const same = (uidt, v, options) => P.valueOfParent({ id: 'field_1', title: 'X', uidt }, { X: v }, uidt, options);
  ok('a choice, an e-mail and a phone number of the parent', same('SingleSelect', 'No fish', [{ title: 'No fish' }]) === 'No fish' && same('Email', 'a@b.example') === 'a@b.example' && same('PhoneNumber', '+1 555') === '+1 555');
  ok('a choice that the form does not have stays empty', same('SingleSelect', 'No fish', [{ title: 'Other' }]) === null);
  ok('only from the same type', !P.canTakeFromParent({ uidt: 'SingleLineText' }, 'Email') && !P.canTakeFromParent({ uidt: 'Email' }, 'PhoneNumber') && P.canTakeFromParent({ uidt: 'SingleSelect' }, 'SingleSelect'));
  const D = loadModule(path.join(SRC, 'utils/formDefaults.js'));
  const day = D.resolveFormDefaults({ a: { type: 'field', config: { fieldId: 'field_9', defaultMode: 'dynamic', dynamicSource: 'tomorrow' } } }, { field_9: FIELDS[2] }, { now: new Date(2026, 11, 31, 23, 30) });
  ok('tomorrow, over the end of the year', day.Day === '2027-01-01', day);
  const empty = src('components/LinkedRecordPicker.jsx');
  ok('"all are linked" is not said about a search', /const allLinked = [^\n]*&& !String\(search \|\| ''\)\.trim\(\);/.test(empty) && /controls\.foundLinked/.test(empty));

  const run = async (status, rule = { fieldId: 'field_1', from: 'To do', to: 'In work' }, fail = false) => {
    const writes = [], steps = [];
    const T = bare('widgets/Timer/startLinked.js', 'startLinked', { getBrFields: async () => ({ fields: [{ id: 'field_1', title: 'Status', uidt: 'SingleSelect' }] }), getBrRecord: async () => { if (fail) throw new Error('403'); return { Status: status && { value: status } }; },
      patchBrRecord: async (t, id, body) => { writes.push([t, id, body.Status]); }, undoStore: { recordAction: (s) => steps.push(s) }, currentValue: A.currentValue });
    const did = await T.startLinked({ rule, linkF: { link_row_table_id: 5 }, id: 3 });
    if (steps[0]) await steps[0].undo();
    return { did, writes, steps: steps.length };
  };
  const moved = await run('To do');
  ok('To do becomes In work, and undo puts it back', moved.did && JSON.stringify(moved.writes) === '[[5,3,"In work"],[5,3,"To do"]]' && moved.steps === 1, moved);
  ok('a finished task stays finished', (await run('Finished')).writes.length === 0);
  ok('no rule, no write', (await run('To do', null)).writes.length === 0);
  ok('a refused read does not stop the clock', (await run('To do', undefined, true)).did === false);

  const timer = src('widgets/Timer/useTimerEntries.js');
  ok('the boxes of a running clock survive a reload', /useState\(\(\) => running\?\.note/.test(timer) && /useState\(\(\) => \(running\?\.linkIds/.test(timer) && timer.indexOf('[running,') < timer.indexOf('running?.note ||'));
  ok('one Undo message at a time', /group: 'undo'/.test(src('hooks/useCardActions.js')) && /prev\.filter\(t => t\.group !== group\)/.test(src('components/Toast.jsx')));

  const steps = src('widgets/recordWidgets/StepperWidget.jsx');
  ok('the grey stage buttons go only where the setup says so and the field has no rules', /pathOnly = false \}/.test(steps) && /\{!\(pathOnly && !transitions\.length\) && stages\.length > 0/.test(steps) && /pathOnly: v/.test(src('components/recordDesigner/StepperWidgetSetup.jsx')));

  const cap = src('widgets/useHeightCap.js');
  ok('an empty list is settled and small, a loading one keeps its place', cap.indexOf('if (ready && !auto && !fullBleed)') > cap.indexOf('if (!ready || contentKey === 0)') && /Math\.min\(totalCap, chromePx \+ 72\)/.test(cap));
  console.log(bad ? `${bad} failed` : 'all passed');
  process.exit(bad ? 1 : 0);
})();
