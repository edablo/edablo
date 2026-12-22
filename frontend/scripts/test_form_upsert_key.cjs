#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_form_upsert_key.cjs -- T1071.
 * Run: node frontend/scripts/test_form_upsert_key.cjs   (plain node)
 *
 * The form's upsert key decides whether a submit ADDS a record or OVERWRITES an
 * existing one, so two properties must not drift:
 *
 *  1. it is serialised for FORMS ONLY. A record layout has no submit, so the key
 *     must never enter its envelope -- the same rule submitLabel follows. A key
 *     leaking into a layout would be dead config that a later reader could
 *     mistake for an active setting.
 *  2. only field types the SERVER can match on are offered. validate._UNIQUE_MODELS
 *     excludes select / link / date / boolean / file / collaborator, and offering
 *     one anyway would build a config the submit path silently ignores.
 */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', 'src');
let pass = 0; const fail = [];
const check = (n, ok, d) => { if (ok) { pass++; console.log('  OK   ' + n); }
  else { fail.push(n); console.log('  FAIL ' + n + (d ? '  -- ' + d : '')); } };

const designer = fs.readFileSync(path.join(ROOT, 'components/RecordLayoutDesigner.jsx'), 'utf8');
const bar      = fs.readFileSync(path.join(ROOT, 'components/FormActionBar.jsx'), 'utf8');
// T1479 seam 4: the SERIALISER moved out of the designer into utils/designPayload.js
// (the designer still owns the picker and its type set, checked further down).
const payload  = fs.readFileSync(path.join(ROOT, 'utils/designPayload.js'), 'utf8');

// The anchor is checked FIRST, alone, and a miss is a FAILURE -- not because the
// pattern is precious but because both assertions under it are vacuous without it:
// `split()` on a file that does not contain the pattern returns the WHOLE file, so
// "nothing writes the key outside the branch" would pass over nothing at all, in
// green, forever. A guard that cannot find its subject knows nothing about it; that
// is "I cannot tell", never "OK". If the serialiser moves again, REPOINT this line.
const ser = payload.match(/\.\.\.\(isForm \? \{[^}]*\}/);
check('the isForm spread is where this guard looks (utils/designPayload.js)', !!ser,
      'anchor not found -- the serialiser moved; repoint the guard, do not delete the check');
if (ser) {
  check('the key is serialised only under the isForm branch', /upsertKeyFieldId/.test(ser[0]), ser[0]);
  const outside = payload.split(/\.\.\.\(isForm \?/)[0];
  check('nothing writes the key outside that branch', !/upsertKeyFieldId\s*:/.test(outside));
}

check('the designer restricts the offered types', /UPSERT_KEY_UIDT/.test(designer));
const set = designer.match(/UPSERT_KEY_UIDT = new Set\(\[([^\]]*)\]/);
check('offered types found', !!set, 'no type set in the designer');
if (set) {
  const listed = set[1];
  for (const bad of ['SingleSelect', 'MultiSelect', 'LinkToAnotherRecord', 'Date', 'Checkbox', 'Attachment', 'Collaborator'])
    check(`server-unmatchable type not offered: ${bad}`, !listed.includes(bad));
  for (const good of ['SingleLineText', 'Number', 'Email'])
    check(`matchable type offered: ${good}`, listed.includes(good));
}

check('the picker is designer-only (preview mode)', /preview && typeof onUpsertKeyChange/.test(bar));
check('the picker offers an explicit OFF choice', /value: ''/.test(bar) && /always add/i.test(bar));
check('the picker uses the shared Select, not a raw <select>',
      /<Select\b/.test(bar) && !/<select\b/.test(bar));

console.log();
console.log(`${pass} passed, ${fail.length} failed` + (fail.length ? ': ' + fail.join(', ') : ''));
process.exit(fail.length ? 1 : 0);
