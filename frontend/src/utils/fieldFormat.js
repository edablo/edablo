// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/fieldFormat.js
// T18 (format clipboard) — record-detail field formatting copy/paste.
//
// "Format" = the presentation of a field widget, NEVER its data binding or text.
// We copy only an explicit allow-list of presentation keys; the field binding
// (fieldId), the label/description TEXT and `required` are never copied —
// the target widget stays bound to its own field and keeps its own label and
// validation rules. `editable` IS copied, because on a WRITABLE field it really
// is a presentational choice (read-only display vs. inline edit).
//
// T1364 — but ONLY onto a writable target. `editable` is the one key on this
// list whose meaning depends on the target field, not on the source: pasted
// onto a formula/rollup/lookup it promises an edit the server silently drops.
// That is how a tenant's computed money columns came to render as input boxes:
// the designer copied formatting from a normal cell, and `editable` rode along.
// The inspector already refuses to offer the toggle there — the paste path was
// the only way left to set it, so it is the one that has to say no.
//
// Two tiers:
//   - UNIVERSAL_FMT_KEYS: field-type-agnostic presentation (size, alignment,
//     label position/visibility) — always safe to paste onto any field.
//   - TYPE_FMT_GROUPS: format that only makes sense for a specific field-type
//     group (number formatting, single-select style, attachment display) —
//     pasted only when the target field's type is in the SAME group as the
//     source's. Mirrors FieldWidget's per-type config reads.

import { isComputedUidt } from './readOnlyFields';   // T1364

export const UNIVERSAL_FMT_KEYS = [
  'size',            // value text size / attachment thumb size (S·M·L·XL)
  'headingSize',     // label size
  'align',           // label alignment
  'valueAlign',      // value alignment
  'labelLayout',     // stacked (Top) vs inline (Side)
  'titleMode',       // label visibility: visible | tooltip | off
  'labelHidden',     // legacy fallback for titleMode
  'descriptionMode', // description visibility: visible | off
  'helperHidden',    // legacy fallback for descriptionMode
  'editable',        // read-only display vs. inline-edit (presentational choice)
];

// T2216 (the maintainer 2026-11-12): the widget's ROLES travel too -- who SEES the widget
// (visibleTo + ownerOnly, the Visibility tab) and who may EDIT it (editablePerms,
// T1367) -- next to `editable`, which always did. This reverses "access never
// travels" for field widgets in the record designer; the page canvas
// (utils/widgetFormat.js) keeps its own rule.
//
// But NOT as paint. Every UNIVERSAL key above is painted: a source that leaves it
// unset resets the target, which for a LOOK is the point. For a role the same rule
// would make one paste of "just the look" from an unrestricted field silently OPEN a
// restricted one to everyone. So a role group is picked only when the SOURCE
// restricts it, and a source without a restriction leaves the target's roles alone.
// Clearing roles stays a deliberate act in the Visibility / Editable controls.
// Excluded on purpose: `visibleWhen` (a condition on this record's data) and the
// link / unlink role gates of a linked widget.
export const ROLE_FMT_KEYS = ['visibleTo', 'ownerOnly', 'editablePerms'];
const _restricts = (p) => !!p && (p.ownerOnly === true || (Array.isArray(p.visibleTo) && p.visibleTo.length > 0));
const _clonePerms = (p) => ({ ...p, visibleTo: Array.isArray(p.visibleTo) ? [...p.visibleTo] : p.visibleTo });

// Field-type-specific formatting, grouped by Baserow uidt. Keys mirror the
// per-type config that FieldWidget reads for that field family.
const TYPE_FMT_GROUPS = {
  number: {
    uidts: ['Currency', 'Decimal', 'Number', 'Percent', 'FormulaNumber'],
    keys:  ['prefix', 'suffix', 'separator', 'decimals', 'progressMode', 'numberDisplay', 'progressMax', 'showValue', 'barColor'],
  },
  select: {
    uidts: ['SingleSelect'],
    keys:  ['selectStyle', 'selectMode'],
  },
  // T2031: own group, not 'select' -- MultiSelect adds 'chips', which a
  // SingleSelect target would not offer in its setup.
  multiselect: {
    uidts: ['MultiSelect'],
    keys:  ['selectMode', 'valueLayout'],
  },
  attachment: {
    uidts: ['Attachment'],
    keys:  ['attachDisplayMode', 'attachShowFileName', 'attachUserSwitch'],
  },
};

function groupOf(uidt) {
  if (!uidt) return null;
  for (const g of Object.keys(TYPE_FMT_GROUPS)) {
    if (TYPE_FMT_GROUPS[g].uidts.includes(uidt)) return g;
  }
  return null;
}

// Extract the copyable format from a widget config given its field's uidt:
// all universal keys present, plus the source group's type-specific keys.
export function pickFieldFormat(config = {}, uidt = null) {
  // Copy raw values (undefined when the source leaves a key at its default).
  // Writing an absent key as undefined on the target makes the renderer fall
  // back to the SAME default the source used, so paste reproduces the source's
  // effective look 1:1 (format-painter) without duplicating FieldWidget's
  // defaults here. undefined values drop out on JSON save -> nothing persists.
  const out = {};
  for (const k of UNIVERSAL_FMT_KEYS) out[k] = config[k];
  const g = groupOf(uidt);
  if (g) for (const k of TYPE_FMT_GROUPS[g].keys) out[k] = config[k];
  // T2216: a role group is carried only when the source restricts it (see above).
  // The visibility pair travels together so the combination arrives exact.
  if (_restricts(config)) {
    const p = _clonePerms(config);
    out.visibleTo = p.visibleTo;
    out.ownerOnly = p.ownerOnly;
  }
  if (_restricts(config.editablePerms)) out.editablePerms = _clonePerms(config.editablePerms);
  return out;
}

// Compute the config partial to apply onto a target field: universal keys
// always, type-specific keys only when source and target share a field-type
// group. Returns a fresh object (empty if nothing applies).
export function applyableFieldFormat(fmt = {}, srcUidt = null, targetUidt = null) {
  const out = {};
  for (const k of UNIVERSAL_FMT_KEYS) out[k] = fmt[k];
  // T1364: never carry an edit affordance onto a column the server won't write.
  // `undefined` (not `false`) so the target keeps falling back to the renderer's
  // own default, exactly like every other key the source left unset.
  if (isComputedUidt(targetUidt)) out.editable = undefined;
  // T2216: roles, only the groups the source carried (a missing key is NOT a reset).
  // Edit roles never land on a computed column, for the same reason `editable` does not.
  for (const k of ROLE_FMT_KEYS) if (k in fmt) out[k] = fmt[k];
  if (isComputedUidt(targetUidt)) delete out.editablePerms;
  const sg = groupOf(srcUidt);
  if (sg && sg === groupOf(targetUidt)) {
    for (const k of TYPE_FMT_GROUPS[sg].keys) out[k] = fmt[k];
  }
  return out;
}
