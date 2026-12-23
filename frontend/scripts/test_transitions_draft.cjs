#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* test_transitions_draft.cjs -- T2538: a click on "Add a move" must not store a
 * workflow, the field window must know the stages, and Cancel must change nothing. */
'use strict';
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok, J = JSON.stringify;
const { nextDraft, storableRules } = loadModule(path.join(SRC, 'components/fieldEditor/transitionsDraft.js'));
const { applyFieldMetaEntry } = loadModule(path.join(SRC, 'components/fieldEditor/fieldMetaBuild.js'));

const steps = [{ value: 'New' }, { value: 'Done' }];
const BOT = { role: 'automation', from: '*', to: '*' }, CREATE = { role: '*', from: '__create__', to: 'New' };
const open = { role: '*', from: '*', to: '' }, move = { role: 'role1', from: 'New', to: 'Done' };

const first = nextDraft(null, [open], steps);
ok('the first row brings both seeded rows', J(first) === J([BOT, CREATE, open]), J(first));
ok('...and nothing is stored while it is unfinished', storableRules(null, first, steps) === null, J(storableRules(null, first, steps)));
ok('a finished row stores the whole list', J(storableRules(null, [BOT, CREATE, move], steps)) === J([BOT, CREATE, move]));
ok('a second, unfinished row does not travel with it', J(storableRules(null, [BOT, move, open], steps)) === J([BOT, move]));
ok('a field that HAS rules is never opened by an unfinished row', J(storableRules([BOT, CREATE], [BOT, CREATE, open], steps)) === J([BOT, CREATE]));
ok('seeded rows are not added twice', J(nextDraft([BOT, move], [BOT, move, open], steps)) === J([BOT, move, open]));
ok('the last row removed = no workflow', nextDraft([move], null, steps) === null && storableRules([move], null, steps) === null);

const snap = { type: 'single_select', displayLabel: '', linkText: '', addRolesVal: [], maxFilesCfg: '' };
ok('Save changes stores the edited rules', J(applyFieldMetaEntry({}, { ...snap, transitionsVal: [move] }).transitions) === J([move]));
ok('...null removes them', !('transitions' in applyFieldMetaEntry({ transitions: [move] }, { ...snap, transitionsVal: null })));
ok('...and rules nobody touched stay', J(applyFieldMetaEntry({ transitions: [move] }, snap).transitions) === J([move]));

const read = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');
const modal = read('components/FieldEditorModal.jsx'), panel = read('components/fieldEditor/FieldTransitionsPanel.jsx');
ok('the field window names the stages from the real options', /stageSteps=\{options\./.test(modal) && !/stageSteps=\{selOptions/.test(modal));
ok('...and hands its ref to the panel and to the save', /transitionsRef=\{transitionsRef\}/.test(modal) && /joinCfg, transitionsRef,/.test(modal)
  && /pendingRef=\{transitionsRef\}/.test(read('components/fieldEditor/MetaSections.jsx')));
ok('with a pending ref the panel does not write', /if \(pendingRef\) \{ pendingRef\.current = [^\n]*return; \}/.test(panel));

console.log('\n' + R.pass + ' passed, ' + R.fail + ' failed');
process.exit(R.fail ? 1 : 0);
