// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/fieldMeta.js
// Single source for merging a field's `field_meta` presentation attributes onto
// its raw Baserow schema entry. Used to build the record-detail/form schemaMap
// in BOTH the runtime engine (RecordLayoutEngine) and the DESIGNER
// (RecordLayoutDesigner), so a previewed record renders identically to a live
// one: checkbox/rating glyph styles + display labels + link replacement text.
//
// Bug it closes: the designer built its schemaMap straight from getBrFields
// (raw schema, no field_meta), so boolean fields previewed as the default
// checkbox, rating fields as default stars, and renamed-label fields as their
// raw title -- while the table and the live record (which DO enrich) showed the
// configured glyph/label. Sharing this keeps the two code paths from drifting
// as new field_meta attributes are added.
//
// Behaviour is value-preserving vs the engine's previous inline merge: returns
// the field reference unchanged when there is nothing to merge, otherwise a new
// shallow-merged object (never mutates the input).

// T1286: ONE predicate for "this field renders as attachments". A field that
// shows files is not always a native Attachment column -- a Lookup/Formula whose
// element type is a file carries the backend flag `attachment_lookup`
// (router_baserow_schema.py) and FieldWidget renders it through the very same
// thumbnail branch, header Expand and clickable tiles included. Every surface
// that reasons about that branch has to agree, and three of them each carried
// their own copy: the designer's pointer-events whitelist asked only about
// `uidt`, so a formula-attachment widget went click-through and neither its
// Expand modal nor a file preview opened in Designer mode (same divergence T747
// fixed in the config panel -- fix the source at the third copy, not the fourth).
export function isAttachmentField(field) {
  return !!field && (field.uidt === 'Attachment' || field.attachment_lookup === true);
}

// T1347: the display-label chain, written once. T264 fixed the ORDER (local
// customLabel > global field_meta displayLabel > raw title) but left it hand-
// rolled in twelve places -- and three of them (the Group / Sort / User-filter
// pickers) had no global layer at all, so a field renamed under "Edit field…"
// showed its raw name in exactly the pickers a designer uses to find it.
// `field` is a schema entry (enriched or raw); `colCfg` the widget's per-column
// config, if any. Returns '' only when there is nothing to call the field.
export function fieldLabel(field, colCfg = null) {
  const local = String(colCfg?.customLabel ?? '').trim();
  if (local) return local;
  const global = String(field?.displayLabel ?? '').trim();
  if (global) return global;
  return field?.title || field?.name || (field?.id != null ? String(field.id) : '');
}

export function applyFieldMeta(field, fm = {}) {
  let out = field;
  if (fm.displayLabel)        out = { ...out, displayLabel: fm.displayLabel };
  if (fm.linkReplacementText) out = { ...out, linkReplacementText: fm.linkReplacementText };
  if (fm.displayAsUrl === true) out = { ...out, displayAsUrl: true };   // T175: render http(s) value as a link
  // T981: formula TEXT result rendered as a coloured select chip (value -> colour
  // map + a default option for non-matching output). Presentation only — the field
  // stays text for filters/sort/group. Resolver: utils/selectStyle.resolveSelectChip.
  // (T985: the matching filter-picker pseudo-options are attached SERVER-side in
  // router_baserow_schema, so the config panels reading the raw schema get them too.)
  if (fm.selectStyle?.options?.length) out = { ...out, selectStyle: fm.selectStyle };
  // T1022: deleted by accident in c9cf563d (the comment above selectStyle swallowed
  // the line under it) -- every native boolean fell back to the default check/green
  // glyph in the grid, drill list, record detail, cards and the designer preview for
  // three days. Only a boolean LOOKUP kept its icon, because that one is attached
  // server-side (T310), which is what made the breakage look intermittent.
  if (fm.checkboxStyle)       out = { ...out, checkboxStyle: fm.checkboxStyle };
  if (fm.ratingStyle)         out = { ...out, ratingStyle: fm.ratingStyle };
  // E18-S10 / T26: moved here from the grid's own copy (T829 S5) -- multi-value
  // alphabetical order and the attachment upload cap are GLOBAL field properties.
  if (fm.sortAlphabetically)  out = { ...out, sortAlphabetically: true };
  if (typeof fm.maxFiles === 'number' && fm.maxFiles >= 1) out = { ...out, maxFiles: Math.floor(fm.maxFiles) };
  for (const k of ['maxFileMb', 'maxTotalMb']) {   // T2705: size limits of a file field, MB
    if (typeof fm[k] === 'number' && fm[k] >= 1) out = { ...out, [k]: Math.floor(fm[k]) };
  }
  if (fm.checklist === true)  out = { ...out, checklist: true };  // T701: virtual Checklist type on long_text
  if (fm.location === true)   out = { ...out, location: true };   // T829: virtual Location type on text/long_text
  // T2266: GLOBAL "Date allowance" rule for the panel date picker (date fields) -- one
  // setting, read by every editor (table cell, record view, forms, Pick date) through
  // the field. The legacy key pastDates is read as an alias (same map as
  // utils/dateAllowance.allowanceFromMeta -- inlined: this module stays import-free).
  { const _da = ['future', 'today_future', 'today', 'today_past', 'past'].includes(fm.dateAllowance) ? fm.dateAllowance
      : ({ block_today: 'future', block: 'today_future' })[fm.pastDates];
    if (_da) out = { ...out, dateAllowance: _da }; }
  if (fm.render_mode === 'markdown' || fm.render_mode === 'html') out = { ...out, render_mode: fm.render_mode };  // T159: LongText display mode
  // T101: GLOBAL "+New record from picker" + chosen form (link_row fields) — so a
  // record-detail / form linked widget offers +New identically to a table cell.
  if (fm.allowAddLinked === true) out = { ...out, allowAddLinked: true };
  if (typeof fm.addLinkedFormId === 'string' && fm.addLinkedFormId) out = { ...out, addLinkedFormId: fm.addLinkedFormId };
  // T101-S2: GLOBAL select "+New value" + the +New role allowlist -- so record-
  // detail / form select & linked widgets gate the "+" identically to a table cell.
  if (fm.allowAddOptions === true) out = { ...out, allowAddOptions: true };
  if (Array.isArray(fm.addRoles) && fm.addRoles.length) out = { ...out, addRoles: fm.addRoles };
  // T112: GLOBAL per-field WRITE allowlist -- so record-detail / form widgets
  // gate editability identically to a table cell (canEditByRoles mirror).
  if (Array.isArray(fm.editRoles) && fm.editRoles.length) out = { ...out, editRoles: fm.editRoles };
  // T1756: GLOBAL per-field WORKFLOW -- which stage MOVES are allowed, per role.
  // It rides on the field for the same reason editRoles does: the write boundary
  // is per FIELD, so every surface that can write the field has to be able to see
  // the rule. The Stages widget reads it from here instead of from its own config
  // (one source), and the cell / form dropdown narrows its option list by it.
  if (Array.isArray(fm.transitions) && fm.transitions.length) out = { ...out, transitions: fm.transitions };
  // Silent formula-button: fire the button URL in the background (no new tab) in
  // record-detail / form renderers too, matching the table cell.
  if (fm.webhookSilent === true) out = { ...out, webhookSilent: true };
  // T1963: the field is computed by AI fill -> its cells/fields offer Recompute and
  // show the running state. Only the switch travels; source and prompt stay server-side.
  if (fm.ai_fill?.enabled === true) out = { ...out, aiFill: true };
  // Progress bar (numeric fields): GLOBAL per-field appearance -- colours + max
  // reference. Whether a given placement renders a bar is the widget's choice
  // (progressMode); these just define how the bar looks when it is shown.
  if (typeof fm.progressMax === 'number' && fm.progressMax > 0) out = { ...out, progressMax: fm.progressMax };
  if (typeof fm.progressStart === 'string') out = { ...out, progressStart: fm.progressStart };
  if (typeof fm.progressEnd === 'string')   out = { ...out, progressEnd: fm.progressEnd };
  return out;
}
