// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/buttonCondition.js
// T2001: the record-scoped "show when" rule of an action BUTTON -- a fourth
// target of the one evaluator (utils/conditionEval.evalNode), after the form
// field (T947), the record section (T1073) and the record widget (T1141).
//
// Why a button needs it at all: two record layouts that differ only in WHICH
// form a header button opens cannot be merged into one, because a button had
// no way to depend on the record it renders in. Measured on northwind 2026-10-23:
// "Pracownik - Panel Pracownika" and "Pracownik - Biuro" (table 859) were the
// same eleven sections save for this one button, so every badge and column had
// to be fixed twice.
//
// Same contract as the other record targets, on purpose:
//   - DECORATION, not security. The button's role gate is still enforced by
//     /api/actions/run; this only decides whether the control is drawn. A rule
//     never grants a button to anybody.
//   - FAIL-OPEN. evalNode returns null when nothing in the tree can be
//     evaluated (controller field deleted, stripped by field_meta.roleAccess,
//     an operator a newer build wrote). All three keep the button VISIBLE: a
//     button that disappears with its controller looks like a bug and looks like
//     security while being neither.
//   - No record (still loading, page surface) == no verdict == visible.
// The DESIGNER never calls this: a button hidden while you configure it could
// not be clicked back into view. The caller (RecordLayoutEngine) skips the
// filter while `editing`, exactly as it does for sections and widgets.
import { evalNode } from './conditionEval';

// A leaf whose controller field is not on the row at all -- deleted, or
// stripped by field_meta.roleAccess for this reader -- is DROPPED (null)
// instead of evaluated. evalLeaf alone would read the missing cell as empty and
// answer a confident `false` for "is checked", hiding the button: measured while
// writing the test for this file. A field that IS on the row with an empty value
// is a real answer and is evaluated normally.
const has = (row, key) => key != null && Object.prototype.hasOwnProperty.call(row, key);

// T2001 (second commit): the SERVER's verdict wins when there is one. The
// record endpoint answers every button rule on the WHOLE row before the
// field_meta strip and ships one boolean per button in `_sectionRules` under
// `btn:<buttonId>` (backend/section_rules.py) -- the T1081 mechanism sections
// already use. Without it a controller that is roleAccess-restricted (all the
// checkboxes on northwind table 859 are owner-only) would be a hole for every other
// role, the leaf would be dropped, and the button shown regardless. The local
// evaluation below stays as the fallback for an older server and for a rule the
// server could not answer (no entry == fail-open, as before).
export const BUTTON_VERDICT_PREFIX = 'btn:';

export function buttonConditionMet(btn, record, schemaMap, verdicts = null) {
  const vw = btn && typeof btn === 'object' ? btn.visibleWhen : null;
  if (!vw) return true;
  const key = BUTTON_VERDICT_PREFIX + (btn.buttonId ?? '');
  if (verdicts && btn.buttonId && Object.prototype.hasOwnProperty.call(verdicts, key)) return !!verdicts[key];
  if (!record || typeof record !== 'object') return true;
  const leafOverride = (c) => {
    if (has(record, c.field) || has(record, schemaMap?.[c.field]?.title)) return undefined;
    return null;
  };
  const hit = evalNode(vw, record, schemaMap, { leafOverride, unknownOp: 'drop' });
  return hit === null || hit === undefined || !!hit;
}

// Returns the SAME array when no button carries a rule, so a memo keyed on the
// list does not churn for the (overwhelmingly common) unconditioned case.
export function filterButtonsForRecord(list, record, schemaMap, verdicts = null) {
  if (!Array.isArray(list) || !list.some(b => b && typeof b === 'object' && b.visibleWhen)) return list;
  return list.filter(b => buttonConditionMet(b, record, schemaMap, verdicts));
}

// Applied by RecordLayoutEngine to anything that HOLDS a `buttons` list -- a
// section header, or a body widget's config (Text, Buttons block) -- so every
// strip that renders the list receives it filtered and none of them needs to
// know the rule exists. `editing` short-circuits it: the Designer draws every
// button, as it draws every conditional section and widget. The same object
// comes back when nothing was removed. Lives here, not in the engine, because
// the engine's component function is on its length cap (check_function_size).
export function withRecordButtons(holder, record, schemaMap, editing = false, verdicts = null) {
  if (editing || !holder || typeof holder !== 'object' || !Array.isArray(holder.buttons)) return holder;
  const kept = filterButtonsForRecord(holder.buttons, record, schemaMap, verdicts);
  return kept === holder.buttons ? holder : { ...holder, buttons: kept };
}
