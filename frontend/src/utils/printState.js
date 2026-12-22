// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/printState.js
// T45 S6 -- shared builders for the per-view print state.
//
// A card view (list / gallery / kanban) draws its cards from ONE definition -- the
// same `def` MiniatureCard consumes: an optional photo field, a "slot 1" headline and
// "slot 2" detail rows (v2), or the legacy `lines` array. Both shapes stay alive in
// MiniatureCard, so the printout has to understand both -- hence one builder here, used
// by every view, instead of each view inventing its own subset.
//
// fieldIds = every field the SERVER needs to paint that view: the card's fields plus
// whatever the view groups/positions by (kanban stack, calendar date, timeline
// start/end). The server fetches exactly these columns (role-gated, all rows), so a
// field that is not listed is simply never read.

/** The MiniatureCard `def` for a view config (works for list / gallery / kanban). */
export function cardDefOf(config = {}) {
  return {
    photoFieldId: config.photoFieldId ?? null,
    photoSide: config.photoSide ?? 'left',
    // T1487: was missing here and present in the LevelsTree twin, which is why
    // the two existed. MiniatureCard reads `def.photoHeight ?? 128`, so absent
    // and null are the same picture; carrying it lets one function serve both.
    photoHeight: config.photoHeight ?? null,
    slot1FieldId: config.slot1FieldId ?? null,
    slot2Fields: Array.isArray(config.slot2Fields) ? config.slot2Fields : null,
    lines: Array.isArray(config.lines) ? config.lines : null,
  };
}

/** Every fieldId a card definition reads (v2 slots + legacy lines + photo). */
export function cardFieldIds(def = {}) {
  const out = [];
  if (def.slot1FieldId) out.push(def.slot1FieldId);
  for (const f of (def.slot2Fields || [])) if (f?.fieldId) out.push(f.fieldId);
  for (const ln of (def.lines || [])) for (const f of (ln.fields || [])) if (f?.fieldId) out.push(f.fieldId);
  if (def.photoFieldId) out.push(def.photoFieldId);
  return out;
}

/** Union of card fields + the view's own positioning fields, de-duplicated. */
export function printFieldIds(def, extra = []) {
  const all = [...cardFieldIds(def), ...extra.filter(Boolean)];
  return [...new Set(all.map(String))];
}

// ── T288: colour rules on paper ──────────────────────────────────────────────
// The print state may carry the view's colorRules in a PRINT-READY shape: each
// rule's conditions pre-converted to the backend filter JSON (toWhereString --
// the SAME string the widget's own filters travel as), plus the fromField
// channel ids. The server then resolves every rule with its OWN filter engine
// (one id-only query per rule) instead of a second, drift-prone evaluator --
// which also makes virtualization irrelevant: the client never needs the rows,
// only the rule definitions. Rules without evaluable conditions or a colour
// serialize to nothing (inactive on screen too).
import { toWhereString } from '../components/FilterControl/utils';
import { _normRules } from '../components/table/tableHelpers';

export function printableColorRules(colorRules) {
  if (!colorRules || typeof colorRules !== 'object') return null;
  const ser = (channel) => _normRules(colorRules[channel])
    .map((r) => ({ where: toWhereString(r?.conditions), color: r?.color || null }))
    .filter((r) => r.where && r.color);
  const out = {
    background: ser('background'),
    leftBorder: ser('leftBorder'),
    backgroundField: colorRules.backgroundField || null,
    leftBorderField: colorRules.leftBorderField || null,
  };
  return (out.background.length || out.leftBorder.length || out.backgroundField || out.leftBorderField)
    ? out : null;
}
