#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_public_form_switch.cjs -- T2744: when "Show on public form" is there, what it
 * says, and that locking or freeing a field does not change what visitors see behind the author's back.
 * Run: node frontend/scripts/test_public_form_switch.cjs   Exit 0 = pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const ROOT = path.join(__dirname, '..', '..');
const { publicSwitch, publicInput } = loadModule(path.join(ROOT, 'frontend/src/utils/publicFormField.js'));

let fail = 0, pass = 0;
const eq = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; } else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};
const LINK = { uidt: 'LinkToAnotherRecord' }, TEXT = { uidt: 'SingleLineText' };
const s = (c, f, opt) => { const x = publicSwitch(c, f, opt); return [x.has, x.on, x.readOnlyThere]; };

eq('text, free: no switch', s({}, TEXT), [false, false, false]);
eq('text, locked: off until asked', s({ locked: true }, TEXT, false), [true, false, false]);
eq('link, older form: there and on', s({}, LINK, false), [true, true, true]);
eq('link, new form: there and off', s({}, LINK, true), [true, false, true]);
eq('link, switched off in an older form', s({ showLocked: false }, LINK, false), [true, false, true]);
eq('link, switched on in a new form', s({ showLocked: true }, LINK, true), [true, true, true]);
eq('link, locked in an older form: off, as on the server', s({ locked: true }, LINK, false), [true, false, false]);
eq('a type unknown here is not a text box', s({}, { uidt: 'SingleLineText', unmapped: true }, false), [true, true, true]);
eq('a deleted field: no switch', s({}, undefined, false), [false, false, false]);
eq('locking a shown link keeps it shown', publicSwitch({}, LINK, false).lock(true), { locked: true, showLocked: true });
eq('freeing a hidden link keeps it hidden', publicSwitch({ locked: true }, LINK, false).lock(false), { showLocked: false });
eq('a text field: only the lock', publicSwitch({}, TEXT, false).lock(true), { locked: true });

// The same types as the server.
const py = f => fs.readFileSync(path.join(ROOT, 'backend', f), 'utf8');
const editable = new Set(py('router_public_form.py').match(/_EDITABLE_TYPES = \{([\s\S]*?)\}/)[1].match(/"(\w+)"/g).map(x => x.slice(1, -1)));
const MODEL = { boolean: 'booleanfield' };
const map = Object.fromEntries([...py('router_baserow_schema.py').match(/_TYPE_MAP = \{([\s\S]*?)\n\}/)[1].matchAll(/"(\w+)":\s*"(\w+)"/g)].map(m => [m[1], m[2]]));
const modelOf = t => MODEL[t] || t.replace(/_/g, '') + 'field';
eq('every public type is known', [...editable].filter(t => !map[modelOf(t)]), []);
const want = new Set([...editable].map(t => map[modelOf(t)]));
eq('the lists agree', Object.values(map).filter(u => want.has(u) !== publicInput({ uidt: u })), []);

console.log(fail ? `${fail} FAILED` : `all ${pass} passed`);
process.exit(fail ? 1 : 0);
