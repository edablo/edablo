#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_field_format.cjs
 * Regression guard for the RECORD-DETAIL field format clipboard — T1364.
 * Run: node frontend/scripts/test_field_format.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/utils/readOnlyFields.js -> COMPUTED_UIDTS, NO_INLINE_EDIT_UIDTS,
 *                                  isComputedUidt, hasNoInlineEditor
 *   src/utils/fieldFormat.js    -> pickFieldFormat, applyableFieldFormat
 *
 * Why this file exists: its sibling test_widget_format.cjs was written for the
 * CANVAS clipboard and says in its own header that neither format clipboard had
 * a test. The FIELD one stayed untested, and that is the half that shipped the
 * bug: `editable` pasted onto a formula column, which then rendered as an input
 * box on a client tenant. The assertions below are the boundary itself — look
 * on one side, writability on the other.
 *
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

function load(rel) {
  return fs.readFileSync(path.join(SRC, rel), 'utf8')
    .replace(/^import[^;\n]*;.*$/gm, '')
    .replace(/export function/g, 'function')
    .replace(/export const/g, 'const');
}
const code = load('utils/readOnlyFields.js') + '\n' + load('utils/fieldFormat.js');
const mod = {};
new Function('m', code + '\nObject.assign(m, {COMPUTED_UIDTS, NO_INLINE_EDIT_UIDTS, isComputedUidt,'
  + ' hasNoInlineEditor, UNIVERSAL_FMT_KEYS, pickFieldFormat, applyableFieldFormat});')(mod);
const { COMPUTED_UIDTS, NO_INLINE_EDIT_UIDTS, isComputedUidt, hasNoInlineEditor,
        UNIVERSAL_FMT_KEYS, pickFieldFormat, applyableFieldFormat } = mod;

let fails = 0;
const ok = (cond, label) => { if (!cond) { fails++; console.log('FAIL: ' + label); } };

// --- 1. the server's own list is the contract -------------------------------
// PARSED from backend/baserow_rows_common.py, never copied. This block used to
// hold a hand-kept copy, which defeated its own purpose twice over (T1530): the
// comment named router_baserow_write.py, a file the list moved out of in T1367,
// and the copy still carried the NocoDB relics QrCode / Barcode. A copy here
// passes happily while the two REAL lists disagree -- the exact failure this
// section claims to prevent. The file header's rule ("extracts the REAL
// functions from source so it tracks the actual code") now holds here too.
const ROOT = path.join(__dirname, '..', '..');
const PY_SRC = path.join(ROOT, 'backend', 'baserow_rows_common.py');
const pyBlock = /^READONLY_UIDT\s*=\s*\{([\s\S]*?)\}/m.exec(fs.readFileSync(PY_SRC, 'utf8'));
if (!pyBlock) {
  console.log('FAIL: READONLY_UIDT not found in backend/baserow_rows_common.py -- '
    + 'the set was renamed or moved; this guard cannot verify parity blind');
  process.exit(1);
}
const SERVER_READONLY = [...pyBlock[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
ok(SERVER_READONLY.length > 0, 'server READONLY_UIDT parsed from the backend source');
for (const u of SERVER_READONLY) ok(isComputedUidt(u), `server-readonly uidt is computed: ${u}`);
ok(COMPUTED_UIDTS.size === SERVER_READONLY.length,
   `COMPUTED_UIDTS has exactly the server's ${SERVER_READONLY.length} entries (got ${COMPUTED_UIDTS.size})`);

// The regression that started T1364: a numeric formula reaches the frontend as
// FormulaNumber, never as bare 'Formula' (router_baserow_schema.py narrows it).
// The old 8-entry list knew only 'Formula', so every real formula column passed
// as writable.
for (const u of ['FormulaNumber', 'FormulaBoolean', 'FormulaDate', 'Count'])
  ok(isComputedUidt(u), `narrowed formula uidt must be computed: ${u}`);

// --- 2. the two predicates differ by exactly the link types ------------------
ok(NO_INLINE_EDIT_UIDTS.size === COMPUTED_UIDTS.size + 2, 'no-inline-edit = computed + 2 link types');
for (const u of ['Links', 'LinkToAnotherRecord']) {
  ok(hasNoInlineEditor(u), `link has no inline text editor: ${u}`);
  ok(!isComputedUidt(u), `link is NOT computed (it is writable via the picker): ${u}`);
}
// Ordinary writable fields are in neither.
for (const u of ['SingleLineText', 'LongText', 'Number', 'Currency', 'SingleSelect', 'Date', 'Attachment'])
  ok(!isComputedUidt(u) && !hasNoInlineEditor(u), `writable field is unrestricted: ${u}`);

// --- 3. `editable` never lands on a computed target --------------------------
const src = { size: 'L', valueAlign: 'right', editable: true, decimals: 2, prefix: '$' };
const onFormula = applyableFieldFormat(pickFieldFormat(src, 'Currency'), 'Currency', 'FormulaNumber');
ok(onFormula.editable === undefined, 'editable is dropped when pasting onto FormulaNumber');
ok(onFormula.size === 'L' && onFormula.valueAlign === 'right', 'look still travels onto a formula');
// Same group (Currency -> FormulaNumber are both `number`), so number format rides along.
ok(onFormula.decimals === 2 && onFormula.prefix === '$', 'number format still applies within the group');

// It must be `undefined`, not `false`: an absent key inherits the renderer's
// default, which is what every other unset format key does. Writing `false`
// would persist a decision the designer never made.
ok(!('editable' in onFormula) || onFormula.editable === undefined,
   'editable is absent/undefined, never a hard false');

// --- 4. ...but still lands on a writable target, including links -------------
const onText = applyableFieldFormat(pickFieldFormat(src, 'Currency'), 'Currency', 'SingleLineText');
ok(onText.editable === true, 'editable still pastes onto a writable field');
const onLink = applyableFieldFormat(pickFieldFormat(src, 'Currency'), 'Currency', 'Links');
ok(onLink.editable === true, 'editable still pastes onto a link (inline link/unlink is a real affordance)');

// --- 5. every computed uidt refuses `editable`, not just the formulas --------
for (const u of SERVER_READONLY) {
  const out = applyableFieldFormat({ editable: true }, 'SingleLineText', u);
  ok(out.editable === undefined, `editable dropped onto computed target: ${u}`);
}

// --- 6. the binding and the text are still never copied ----------------------
for (const k of ['fieldId', 'title', 'description', 'required'])
  ok(!UNIVERSAL_FMT_KEYS.includes(k), `format clipboard never carries: ${k}`);

// --- 7. T2216: roles travel, but only when the source restricts them ---------
const ROLED = { size: 'M', editable: true, visibleTo: ['r1', 'r2'], ownerOnly: false,
                editablePerms: { visibleTo: ['r1'], ownerOnly: false } };
const roledFmt = pickFieldFormat(ROLED, 'SingleLineText');
const rolesOnto = applyableFieldFormat(roledFmt, 'SingleLineText', 'LongText');
ok(Array.isArray(rolesOnto.visibleTo) && rolesOnto.visibleTo.join() === 'r1,r2', 'visibility roles are carried');
ok(rolesOnto.editablePerms && rolesOnto.editablePerms.visibleTo.join() === 'r1', 'edit roles are carried');
ok(rolesOnto.editable === true, 'and editable still rides with them');
ok(roledFmt.visibleTo !== ROLED.visibleTo && roledFmt.editablePerms !== ROLED.editablePerms,
   'the clipboard holds copies, not the source arrays');

// An owner-only source: ownerOnly arrives and clears a role list the target had.
const ownerFmt = pickFieldFormat({ ownerOnly: true }, 'SingleLineText');
const ownerOnto = applyableFieldFormat(ownerFmt, 'SingleLineText', 'SingleLineText');
ok(ownerOnto.ownerOnly === true && 'visibleTo' in ownerOnto && ownerOnto.visibleTo === undefined,
   'the visibility pair is written together (owner-only replaces the role list)');

// The safety rule: an UNRESTRICTED source never clears a restricted target.
const openFmt = pickFieldFormat({ size: 'L', visibleTo: [], ownerOnly: false, editablePerms: { visibleTo: [] } }, 'SingleLineText');
const openOnto = applyableFieldFormat(openFmt, 'SingleLineText', 'SingleLineText');
for (const k of ['visibleTo', 'ownerOnly', 'editablePerms'])
  ok(!(k in openFmt) && !(k in openOnto), `an unrestricted source does not write ${k} (target keeps its roles)`);
ok(openOnto.size === 'L', 'while the look still travels');
const noRolesAtAll = applyableFieldFormat(pickFieldFormat({}, 'SingleLineText'), 'SingleLineText', 'SingleLineText');
ok(!('visibleTo' in noRolesAtAll) && !('editablePerms' in noRolesAtAll), 'a bare source carries no role keys');

// Edit roles stay off computed columns, like `editable`; visibility roles do not.
const rolesOnFormula = applyableFieldFormat(roledFmt, 'SingleLineText', 'FormulaNumber');
ok(!('editablePerms' in rolesOnFormula), 'edit roles are not written onto a formula column');
ok(rolesOnFormula.visibleTo.join() === 'r1,r2', 'visibility roles still land there (a read gate, not an edit one)');
for (const u of SERVER_READONLY)
  ok(!('editablePerms' in applyableFieldFormat(roledFmt, 'SingleLineText', u)), `no edit roles onto computed target: ${u}`);

// What a role never reaches: data-bound visibility and the binding.
const withCond = pickFieldFormat({ visibleWhen: { op: '=', value: 1 }, allowLinkPerms: { ownerOnly: true }, visibleTo: ['r1'] }, 'SingleLineText');
ok(!('visibleWhen' in withCond) && !('allowLinkPerms' in withCond), 'visibleWhen and link/unlink gates stay with the target');

console.log(fails === 0 ? 'test_field_format.cjs: all pass' : `test_field_format.cjs: ${fails} FAILED`);
process.exit(fails === 0 ? 0 : 1);
