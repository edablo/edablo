#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_stepper_model.cjs -- T1531
 *
 * The stage path's rules, which are the half of this widget that can be wrong
 * QUIETLY: a stepper that offers one button too many looks exactly like a
 * stepper that offers the right ones, and the difference only shows when someone
 * moves a record they should not have been able to move.
 *
 * Two of the assertions below come from variants the maintainer REJECTED rather than from
 * the ones he chose, and they are the ones worth reading twice:
 *   - "no per-transition rules for now" was rejected, so NO RULES ALLOWS NOTHING.
 *     The tempting default is the opposite, and it fails open.
 *   - the stamp is optional, so a stepper with no stamp columns must still write
 *     a valid patch rather than an error or an empty one.
 */
'use strict';
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const M = loadModule(path.join(__dirname, '..', 'src', 'widgets', 'recordWidgets', 'stepperModel.js'));
const { pathSteps, currentIndex, allowedTargets, transitionPatch, resolveStamp } = M;

let pass = 0, fail = 0;
const ok = (l, c, d) => { c ? pass++ : fail++; console.log((c ? 'ok    ' : 'FAIL  ') + l + (c ? '' : '  -- ' + JSON.stringify(d))); };

ok('the module loaded', typeof pathSteps === 'function' && typeof allowedTargets === 'function', Object.keys(M));

const field = {
  uidt: 'SingleSelect',
  options: [{ title: 'Nowe' }, { title: 'W toku' }, { title: 'Do akceptacji' }, { title: 'Zamkniete' }],
};
const steps = pathSteps(field);

// ── the path ────────────────────────────────────────────────────────────────
ok('steps follow the option order, which IS the path',
   steps.map((s) => s.value).join('|') === 'Nowe|W toku|Do akceptacji|Zamkniete', steps);
ok('a field that is not a select has no path', pathSteps({ uidt: 'SingleLineText', options: [] }).length === 0);
ok('a select with no options has no path', pathSteps({ uidt: 'SingleSelect', options: [] }).length === 0);
ok('a missing field does not throw', pathSteps(null).length === 0);

// ── where the record stands ─────────────────────────────────────────────────
ok('the stored value locates the record', currentIndex(steps, 'Do akceptacji') === 2);
ok('an object-shaped value (as Baserow returns) is read too', currentIndex(steps, { title: 'W toku' }) === 1);
ok('an empty value is OFF the path, not at its start', currentIndex(steps, '') === -1);
// The failure this guards: an option renamed under a live record. Treating that
// as step 0 would claim progress the record never made.
ok('a value that is no longer an option is -1, NOT 0', currentIndex(steps, 'Skasowany etap') === -1);

// ── who may move it ─────────────────────────────────────────────────────────
const rules = [
  { role: 'technik', from: 'Nowe', to: 'W toku' },
  { role: 'technik', from: 'W toku', to: 'Do akceptacji' },
  { role: 'kierownik', from: 'Do akceptacji', to: 'Zamkniete' },
  { role: 'kierownik', from: '*', to: 'Nowe' },
];
const at = (i, roles) => allowedTargets({ steps, index: i, roles, rules });

ok('a role is offered exactly the move its rule names',
   at(0, ['technik']).map((t) => t.value).join('|') === 'W toku', at(0, ['technik']));
// ⚠ This one is offered nothing for a reason worth naming, because the obvious
// reading is wrong: `kierownik` DOES have a matching rule here ({from:'*',
// to:'Nowe'}), but 'Nowe' IS step 0 -- a move to where the record already stands,
// which allowedTargets drops. Written as a ternary first, it passed for the wrong
// reason and would have kept passing if the role check broke.
ok('a rule whose target IS the current step offers nothing',
   at(0, ['kierownik']).length === 0, at(0, ['kierownik']));
ok('...while the SAME role one step later is offered that move',
   at(2, ['kierownik']).map((t) => t.value).sort().join('|') === 'Nowe|Zamkniete', at(2, ['kierownik']));
ok("a wildcard `from` matches any step", at(2, ['kierownik']).some((t) => t.value === 'Nowe'), at(2, ['kierownik']));
ok('two roles on one account get the union',
   at(2, ['technik', 'kierownik']).map((t) => t.value).sort().join('|') === 'Nowe|Zamkniete', at(2, ['technik', 'kierownik']));
ok('a role with no rule at all is offered nothing', at(1, ['ksiegowa']).length === 0, at(1, ['ksiegowa']));

// ⚠ THE REJECTED VARIANT, asserted directly: "no rules for now" was turned down,
// so an unconfigured stepper is READ-ONLY. The opposite default fails open.
ok('NO RULES CONFIGURED = nothing is offered (the open default was rejected)',
   allowedTargets({ steps, index: 0, roles: ['technik'], rules: [] }).length === 0);
// ⚠ THE ROLE IN THIS FIXTURE IS LOAD-BEARING. The first version asked with
// `technik`, whose rules all name a specific `from` -- so the answer was empty
// whether the off-path guard existed or not, and deleting the guard left the
// suite GREEN. The discriminating case is a role that DOES have a wildcard rule:
// without the guard, an off-path record is offered that move.
ok('a record that is OFF the path offers nothing, because there is no step to move from',
   allowedTargets({ steps, index: -1, roles: ['kierownik'], rules }).length === 0,
   allowedTargets({ steps, index: -1, roles: ['kierownik'], rules }));
ok('a rule pointing at an option that no longer exists is dropped, not rendered',
   allowedTargets({ steps, index: 0, roles: ['x'], rules: [{ role: 'x', from: 'Nowe', to: 'Zniknelo' }] }).length === 0);
ok('a rule that moves to the CURRENT step is dropped',
   allowedTargets({ steps, index: 1, roles: ['x'], rules: [{ role: 'x', from: 'W toku', to: 'W toku' }] }).length === 0);
ok('the same target named by two rules is offered ONCE',
   allowedTargets({ steps, index: 0, roles: ['a', 'b'],
     rules: [{ role: 'a', from: '*', to: 'Zamkniete' }, { role: 'b', from: 'Nowe', to: 'Zamkniete' }] }).length === 1);

// ── what a move writes ──────────────────────────────────────────────────────
const user = { name: 'Anna K', email: 'a@example.org' };
const when = new Date('2026-09-12T10:00:00Z');

ok('without stamp columns the patch is just the field -- the widget must work bare',
   JSON.stringify(transitionPatch({ fieldTitle: 'Status', to: 'W toku' })) === '{"Status":"W toku"}',
   transitionPatch({ fieldTitle: 'Status', to: 'W toku' }));

{
  const p = transitionPatch({ fieldTitle: 'Status', to: 'W toku', stamp: { byField: 'Kto', atField: 'Kiedy' }, user, now: when });
  ok('with stamp columns it writes who and when',
     p.Status === 'W toku' && p.Kto === 'Anna K' && p.Kiedy === '2026-09-12T10:00:00.000Z', p);
}
{
  const p = transitionPatch({ fieldTitle: 'Status', to: 'W toku', stamp: { atField: 'Kiedy' }, now: when });
  ok('ONE stamp column alone is honoured, not treated as all-or-nothing',
     p.Kiedy === '2026-09-12T10:00:00.000Z' && !('Kto' in p), p);
}
ok('a move with nothing to move to writes nothing', transitionPatch({ fieldTitle: 'Status', to: '' }) === null);
// T2063: a date-only stamp column gets 'YYYY-MM-DD' -- a full ISO datetime there
// is Baserow's 422 "Date has wrong format".
{
  const local = new Date(2026, 8, 12, 23, 30);   // late evening LOCAL: the UTC day may differ, the local one must win
  const p = transitionPatch({ fieldTitle: 'Status', to: 'W toku', stamp: { atField: 'Kiedy' }, now: local, atIsDate: true });
  ok('a date-only stamp column is written as the LOCAL day', p.Kiedy === '2026-09-12', p);
  const q = transitionPatch({ fieldTitle: 'Status', to: 'W toku', stamp: { atField: 'Kiedy' }, now: when });
  ok('...while a datetime column keeps the full ISO stamp', q.Kiedy === '2026-09-12T10:00:00.000Z', q);
}
{
  const fs = require('fs');
  const w = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets', 'recordWidgets', 'StepperWidget.jsx'), 'utf8');
  ok('StepperWidget writes the RESOLVED stamp, never the stored ids',
     /const st = resolveStamp\(stamp, schemaMap\)/.test(w) && /transitionPatch\(\{[^}]*stamp: st,[^}]*atIsDate: st\.atIsDate/.test(w));
}
// T2543: the setup stores ids, the server takes titles only.
{
  const map = { field_1: { id: 'field_1', title: 'Kto', uidt: 'SingleLineText' }, field_2: { id: 'field_2', title: 'Kiedy', uidt: 'DateTime' },
    field_3: { id: 'field_3', title: 'Dzien', uidt: 'Date' }, field_4: { id: 'field_4', title: 'Tajne', _restricted: true } };
  const J = JSON.stringify;
  const a = resolveStamp({ byField: 'field_1', atField: 'field_2' }, map);
  ok('stamp ids become live titles', a.byField === 'Kto' && a.atField === 'Kiedy' && !a.atIsDate && !a.missing.length, a);
  const p = transitionPatch({ fieldTitle: 'Status', to: 'W toku', stamp: a, user, now: when });
  ok('...so the patch names no field_<id> key', J(Object.keys(p)) === '["Status","Kto","Kiedy"]', p);
  const b = resolveStamp({ byField: 'Kto', atField: 'Dzien' }, map);
  ok('an old config with titles keeps working, and a date-only column is recognised', b.byField === 'Kto' && b.atField === 'Dzien' && b.atIsDate, b);
  const c = resolveStamp({ byField: 'field_9', atField: 'field_4' }, map);
  ok('a deleted or hidden column is named, not dropped in silence', J(c.missing) === '["Moved by","Moved at"]' && !c.byField && !c.atField, c);
  ok('no stamp configured is not a problem to report', !resolveStamp(null, map).missing.length && !resolveStamp({ byField: '' }, map).missing.length);
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
