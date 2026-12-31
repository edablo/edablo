// SPDX-License-Identifier: AGPL-3.0-or-later
// test_card_fallback.cjs — T1466
//
// A card draws its fields in order, so a record whose slot-1 field is empty came
// out as an 80px blank bar: a list of rectangles the user can neither name nor
// tell apart, and in a tree that also loses the parent's context. Measured on
// x_t1416only — three roots and a node as empty bars, while the SAME records
// outside card mode read "#14 #15 #16".
//
// The fallback already existed and was unreachable: MiniatureCard used
// `fallbackLabel` only when there was no row at all, so a row with an empty
// value never reached it. Tree had been passing labelOf(r) into a dead branch.
//
// Two properties are pinned here, and the second is the one that decays:
//   * the blank case is decided by the SAME question FieldValue asks itself
//     (fieldRendersBlank), so "empty" cannot drift into two definitions;
//   * the last-resort label is derived INSIDE the card, because five of the ten
//     callers (ListView, Gallery, Miniatures, LevelsTree, Kanban) pass no
//     fallbackLabel at all -- and those are the card surfaces the audit named.
//
// Run: node frontend/scripts/test_card_fallback.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const card = fs.readFileSync(path.join(SRC, 'components', 'MiniatureCard.jsx'), 'utf8');
const disp = fs.readFileSync(path.join(SRC, 'components', 'FieldDisplay.jsx'), 'utf8');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── 1. the helper exists, is exported, and the card uses it
ok(/export function fieldRendersBlank\(field, value\)/.test(disp), 'FieldDisplay exports fieldRendersBlank(field, value)');
ok(/import \{ FieldValue, fieldRendersBlank \} from '\.\/FieldDisplay'/.test(card), 'MiniatureCard imports it rather than re-deriving "empty"');
ok(/fieldRendersBlank\(slot1Field, row\[slot1Field\.title\]\)/.test(card), 'the slot-1 branch asks it about the actual slot-1 value');

// ── 2. the helper keeps its hands off the two field kinds that own their empty
// state. A Location renders its own chip; a selectStyle field may resolve a
// configured fallback chip FOR the empty value. Both branches run BEFORE
// FieldValue's blank return, so answering "blank" for them would be wrong.
const helper = disp.slice(disp.indexOf('export function fieldRendersBlank'), disp.indexOf('export function FieldValue'));
ok(/field\?\.location/.test(helper), 'fieldRendersBlank excludes Location (LocationChip owns its empty state)');
ok(/selectStyle\?\.options\?\.length/.test(helper), 'fieldRendersBlank excludes a selectStyle field (a fallback chip may exist for "")');
ok(/value === null \|\| value === undefined \|\| value === ''/.test(helper), 'and otherwise asks exactly what FieldValue asks');

// ── 3. THE pairing that decays: FieldValue's early returns above its blank test
// are what the helper mirrors. A fourth one added later must be reflected here,
// or the helper starts answering for a case it no longer understands. Count the
// branches between the function head and the blank return.
const fv = disp.slice(disp.indexOf('export function FieldValue'));
const blankAt = fv.indexOf("if (value === null || value === undefined || value === '')");
ok(blankAt > 0, "FieldValue still has its blank early return");
const before = fv.slice(0, blankAt);
const earlyReturns = (before.match(/^\s*if \(field\?\./gm) || []).length;
ok(/uidt === 'Button'/.test(helper), 'fieldRendersBlank excludes a Baserow button (it is drawn without a value, T2733)');
ok(earlyReturns === 3,
   `FieldValue has exactly the 3 field-kind branches the helper mirrors (found ${earlyReturns}) -- ` +
   'a new one means fieldRendersBlank needs the same exclusion');

// ── 4. the last resort is derived in the card, not asked of the callers
ok(/const blankSlotLabel = fallbackLabel \|\| \(_rid != null \? '#' \+ _rid : ''\)/.test(card),
   'the card falls back to #id when no caller supplied a label');
ok(/title=\{blankSlotLabel\}>\{blankSlotLabel\}/.test(card), 'the stand-in is what gets rendered (and titled)');
ok(/text-fg-faint italic/.test(card), 'the stand-in reads as a stand-in, not as the field value');

// ── 5. the callers that pass nothing are still covered -- this is the assertion
// that would have been vacuous had the fallback stayed caller-supplied.
const CALLERS = ['widgets/ListView/index.jsx', 'widgets/Gallery/index.jsx', 'widgets/Miniatures/index.jsx',
                 'widgets/ListView/LevelsTree.jsx', 'widgets/Kanban/index.jsx'];
let silent = 0;
for (const f of CALLERS) {
  const src = fs.readFileSync(path.join(SRC, f), 'utf8');
  if (!/<MiniatureCard/.test(src)) { fails.push(`${f} still mounts MiniatureCard`); continue; }
  pass++;
  const block = src.slice(src.indexOf('<MiniatureCard'), src.indexOf('<MiniatureCard') + 700);
  if (!/fallbackLabel/.test(block)) silent++;
}
ok(silent > 0,
   `at least one caller passes no fallbackLabel (found ${silent}) -- if this ever reaches 0, the #id ` +
   'derivation is no longer what covers them and this test is measuring nothing');

// ── 6. the no-row case is untouched: that branch predates T1466 and still owns
// the "row has not arrived yet" state.
ok(/const Body = !row \? \(/.test(card), 'the no-row fallback branch is unchanged');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
