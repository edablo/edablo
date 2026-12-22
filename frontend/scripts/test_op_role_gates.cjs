#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_op_role_gates.cjs (T1751)
 *
 * The per-OPERATION role gate, exercised rather than inspected.
 *
 * Every other guard around this machinery asks a STRUCTURAL question -- does the
 * panel still author the key (test_interactions_map), does something read it
 * (test_perm_keys_enforced). Both were green on the day T1751 found six
 * operations with no role axis at all, because a key that was never authored
 * fails neither. So this one asks the BEHAVIOURAL question instead: given a
 * config and a viewer, does the affordance actually come back off?
 *
 * It loads the REAL applyOpRoleGates through requireExport (T1655), so a moved
 * or renamed seam still hands back the function instead of reporting "not
 * found" as if the code were broken. A copy of the predicate here would pass
 * forever after the original changed.
 *
 * The gate LIST (OP_PERM_KEYS) is deliberately NOT read: it is module-private,
 * and asking it "is allowDrag in you" is a weaker question than asking the
 * function "do you deny allowDrag for this viewer". Every op below is checked
 * the second way, which happens to prove membership as a side effect.
 *
 * Run: node frontend/scripts/test_op_role_gates.cjs   (plain node, no framework)
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const applyOpRoleGates = requireExport(path.join(SRC, 'utils/roles.js'), 'applyOpRoleGates');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

const OWNER   = { roles: ['owner'] };
const TECH    = { roles: ['role1'] };
const OFFICE  = { roles: ['role2'] };
const ONLY_TECH = { visibleTo: ['role1'], ownerOnly: false };
const OWNER_ONLY = { visibleTo: [], ownerOnly: true };

// ── 1. the six operations T1751 gave an axis to ──────────────────────────────
// Named one by one, with the toggle key a designer sees, because the failure
// this catches is a LIST entry going missing -- and a list is exactly the shape
// where "one row short" reads like nothing at all.
const T1751_OPS = [
  ['allowDragEdit',      'allowDragEditPerms',  'calendar / timeline / matrix / scheduler: drag = PATCH a row'],
  ['allowDrag',          'allowDragPerms',      'kanban: drop a card in another stack = PATCH the stack field'],
  ['allowSort',          'allowSortPerms',      'kanban: card sorting'],
  ['allowCollapse',      'allowCollapsePerms',  'kanban: collapse stacks'],
  ['manualOrderEnabled', 'manualOrderPerms',    'table / list: drag to reorder = PATCH the position column'],
  ['allowAppend',        'allowAddRowPerms',    'scanner: "add a row with this code" = CREATE'],
];
for (const [opKey, permKey, why] of T1751_OPS) {
  const out = applyOpRoleGates({ [opKey]: true, [permKey]: ONLY_TECH }, OFFICE);
  ok(opKey + ' is denied to an excluded role (' + why + ')', out[opKey] === false,
     'still ' + JSON.stringify(out[opKey]) + ' -- the op or its perm key is missing from the gate list');
}

// The scanner's cross-name is the one that also binds the SERVER: backend
// _require_widget_op reads allowAddRowPerms off the widget config on create, so
// a scanner-private allowAppendPerms would have hidden a button the endpoint
// still honoured. Asserted by name, because "it works" and "it works for the
// same reason the server does" are different facts.
ok('the scanner append reuses the server-read allowAddRowPerms, not a private key',
   applyOpRoleGates({ allowAppend: true, allowAppendPerms: ONLY_TECH }, OFFICE).allowAppend === true,
   'allowAppendPerms gates something -- a private key here would hide the button and leave the endpoint open');

// ...and the SERVER half of that, which the client predicate cannot express and
// which cost a measurement to learn. _require_widget_op gates a create with
// [(allowAddRow, allowAdd), (allowCreateRecord, allowAdd)] and allows the write
// if ANY of them passes, while an ABSENT <op>Perms means "no restriction". So a
// picker writing allowAddRowPerms ALONE denies nothing: measured on beta
// 2026-09-19 with role1 excluded, POST /rows answered 200; with both keys
// written the same request answered 403. The scanner has ONE add affordance, so
// its picker speaks for both ops -- and this asserts it keeps doing so, because
// dropping the second key would leave a role badge that gates the button and
// nothing else, which is the exact shape this ticket existed to remove.
const scannerCfg = require('fs').readFileSync(path.join(SRC, 'widgets/Scanner/Config.jsx'), 'utf8');
ok('the scanner role picker writes BOTH add-op perm keys (the server ORs them)',
   /allowAddRowPerms:\s*np,\s*allowCreateRecordPerms:\s*np/.test(scannerCfg),
   'only one key is written -- _require_widget_op will pass on the other and the gate is client-only');

// ── 2. the predicate itself ──────────────────────────────────────────────────
const cfg = { allowDrag: true, allowDragPerms: ONLY_TECH };
ok('an excluded role gets the affordance forced OFF',
   applyOpRoleGates(cfg, OFFICE).allowDrag === false, JSON.stringify(applyOpRoleGates(cfg, OFFICE)));
ok('a listed role keeps it', applyOpRoleGates(cfg, TECH).allowDrag === true);
ok('owner always passes', applyOpRoleGates(cfg, OWNER).allowDrag === true);
ok('ownerOnly denies a business role',
   applyOpRoleGates({ allowDrag: true, allowDragPerms: OWNER_ONLY }, TECH).allowDrag === false);

// Absent / empty perms must be "no restriction" AND must not clone the config:
// the gate runs on every render, and a fresh object each time would defeat the
// memoisation downstream of it.
const untouched = { allowDrag: true, manualOrderEnabled: true };
ok('an absent perms key is not a restriction', applyOpRoleGates(untouched, OFFICE).allowDrag === true);
ok('...and the config is returned BY IDENTITY when nothing is denied',
   applyOpRoleGates(untouched, OFFICE) === untouched, 'a new object every render breaks memoisation below');
ok('an EMPTY allowlist means everyone, not nobody',
   applyOpRoleGates({ allowSort: true, allowSortPerms: { visibleTo: [], ownerOnly: false } }, OFFICE).allowSort === true);

// One denial must not take its neighbours with it.
const mixed = { allowDrag: true, allowDragPerms: ONLY_TECH, allowCollapse: true, allowSort: true };
const gated = applyOpRoleGates(mixed, OFFICE);
ok('denying one operation leaves the others alone',
   gated.allowDrag === false && gated.allowCollapse === true && gated.allowSort === true, JSON.stringify(gated));
ok('...and the input config is not mutated', mixed.allowDrag === true, JSON.stringify(mixed));

// ── 3. the T302 fallback still works (not new, easy to break from here) ──────
ok('allowAddRow falls back to the legacy shared allowAddPerms',
   applyOpRoleGates({ allowAddRow: true, allowAddPerms: ONLY_TECH }, OFFICE).allowAddRow === false);
ok('...and the specific key wins over the fallback when both are present',
   applyOpRoleGates({ allowAddRow: true, allowAddRowPerms: { visibleTo: ['role2'], ownerOnly: false },
                      allowAddPerms: ONLY_TECH }, OFFICE).allowAddRow === true);

console.log(NL + '=== ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
