#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_transition_parity.cjs (T1758)
 *
 * THE UI MUST OFFER EXACTLY WHAT THE SERVER ACCEPTS.
 *
 * The stage-transition rule is implemented twice, and on purpose: Python decides
 * (backend/validate.py::_transition_allowed, the boundary), JavaScript decides
 * what to OFFER (stepperModel::allowedTargets, the affordance). Two
 * implementations of one rule drift, and the drift is invisible from either
 * side -- the panel offers a move the server refuses (a button that 422s), or
 * withholds one it would have allowed (a feature that looks broken). Neither
 * shows up in a suite that exercises one language.
 *
 * So both suites read ONE table of cases: backend/scripts/transition_parity_cases.json.
 * This file asserts the JavaScript answer; test_stage_transitions.py asserts the
 * Python one. A case answered differently reddens one of them.
 *
 * It earned its keep before its first green run: the fixture asked about
 * `to: "*"`, which the server has honoured since T1756 and which allowedTargets
 * did not implement at all. A designer writing "from Nowe, to anywhere" got a
 * write the server allowed and a button the panel never drew.
 *
 * ⚠ WHAT THIS IS NOT: proof that the two are the same function. It compares the
 * cases somebody wrote down. It cannot see a disagreement nobody thought to add
 * -- which is why adding a case here is cheap and deleting one needs a reason.
 *
 * Run: node frontend/scripts/test_transition_parity.cjs
 */
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const ROOT = path.join(__dirname, '..', '..');
const SRC = path.join(__dirname, '..', 'src');
const CASES = path.join(ROOT, 'backend', 'scripts', 'transition_parity_cases.json');

const allowedTargets = requireExport(path.join(SRC, 'widgets/recordWidgets/stepperModel.js'), 'allowedTargets');
const reachableTargets = requireExport(path.join(SRC, 'widgets/recordWidgets/stepperModel.js'), 'reachableTargets');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

let data;
try {
  data = JSON.parse(fs.readFileSync(CASES, 'utf8'));
} catch (e) {
  console.log('FAIL  the shared case table could not be read  => ' + e.message);
  console.log('\n=== 0 passed, 1 failed ===');
  process.exit(1);
}
const cases = Array.isArray(data.cases) ? data.cases : [];
ok('the shared case table has cases (an empty one would make this vacuous)', cases.length >= 10, cases.length);

/** The JS reader answers "which steps may I move to", so a single (from -> to)
 *  question is asked by building a two-step path and looking for `to` in the
 *  answer. `to` is added as a step even when no rule names it, because a
 *  destination that is not on the path is a different failure (an option the
 *  field does not have) and not the one under test. */
function jsAllows(c) {
  const steps = [];
  const add = (v) => { if (v && !steps.some((s) => s.value === v)) steps.push({ value: v, label: v }); };
  add(c.from);
  add(c.to);
  (c.rules || []).forEach((r) => { if (r && r.to && r.to !== '*') add(r.to); });
  const index = steps.findIndex((s) => s.value === c.from);
  const targets = allowedTargets({ steps, index, roles: c.roles || [], rules: c.rules || [] });
  return targets.some((t) => t.value === c.to);
}

for (const c of cases) {
  // from === to is not a MOVE, and the two sides say so in different places --
  // Python skips it in _transition_errors, JS in allowedTargets. Parity is about
  // the rule, so those cases assert the rule's answer, which is what both compute.
  const got = jsAllows(c);
  ok(`JS agrees with the recorded answer: ${c.name}`, got === c.allowed,
     `expected ${c.allowed}, got ${got}`);
}

// ── reachableTargets: the presentation wrapper must not widen the rule ───────
// It decides GREY vs clickable; if it ever admits a step allowedTargets refuses,
// the panel offers a 422.
const rules = [{ role: 'role1', from: 'Nowe', to: 'W toku' }];
const steps = [{ value: 'Nowe' }, { value: 'W toku' }, { value: 'Gotowe' }];
const ann = reachableTargets({ steps, value: 'Nowe', roles: ['role1'], rules });
ok('reachableTargets returns EVERY step, annotated -- never a filtered list',
   ann.length === 3, ann.length);
ok('...the current stage is always reachable (writing the same value is not a move)',
   ann.find((s) => s.value === 'Nowe').reachable === true);
ok('...an allowed move is reachable', ann.find((s) => s.value === 'W toku').reachable === true);
ok('...a move nobody wrote is NOT reachable', ann.find((s) => s.value === 'Gotowe').reachable === false);
ok('...and it carries the stage the hint names', ann.every((s) => s.from === 'Nowe'));
const noRules = reachableTargets({ steps, value: 'Nowe', roles: [], rules: [] });
ok('no rules = no workflow: every step reachable', noRules.every((s) => s.reachable));

console.log('\n=== ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
