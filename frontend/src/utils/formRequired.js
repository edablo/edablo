// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/formRequired.js -- the required-field check for form-create semantics,
// as a PURE function (T1534 S3).
//
// Extracted from RecordFormModal, which sits at its function cap, but the cap is
// not why this is the right block to move: it is the only sizeable block in that
// component that touches no state at all. It reads three values and returns a
// map; it sets nothing, dispatches nothing, and knows no React. Its neighbours in
// this directory -- formDefaults, formVisibility, formFieldEditable -- are the
// same shape, so it lands where a reader already looks for form rules.
//
// The wizard and the whole-form submit both call it: the wizard passes ONE step's
// widgets so Next validates the step being left, submit passes them all (T1306).

/**
 * @param widgets      map of widget -> {type, config} to check
 * @param hiddenFields Set of field ids hidden by conditional visibility (T152) --
 *                     a field the reader cannot see must never block submit
 * @param schemaMap    field id -> field (needs `title` and `uidt`)
 * @param draft        the current values, keyed by field TITLE
 * @returns            {title: message} for every required field left empty; an
 *                     empty object means nothing is missing
 */
export function missingRequired(widgets, hiddenFields, schemaMap, draft) {
  const missing = {};
  Object.values(widgets || {}).forEach(widget => {
    if (widget?.type === 'field' && widget.config?.required) {
      // T152: a field hidden by conditional visibility never blocks submit.
      if (hiddenFields?.has(widget.config.fieldId)) return;
      // T1931: the server fills a signed-in-person field on submit, so an empty
      // chip here (the name did not load) is not something the person can fix.
      if (widget.config.defaultMode === 'dynamic' && widget.config.dynamicSource === 'currentUser') return;
      const fld = schemaMap?.[widget.config.fieldId];
      const t = fld?.title;
      if (!t) return;
      const val = draft?.[t];
      // T51 S1 (option B): a required checkbox must be explicitly CHECKED
      // (consent pattern, e.g. "I have read the terms"). A boolean is never
      // "empty" -- false is a value -- so it needs a dedicated rule.
      const isBool = fld.uidt === 'Checkbox' || fld.uidt === 'Boolean';
      const empty = isBool
        ? val !== true
        : (val == null || val === '' || (Array.isArray(val) && val.length === 0));
      if (empty) missing[t] = isBool ? 'This must be checked' : 'This field is required';
    }
  });
  return missing;
}

/**
 * T1846: the sentence under a server-refused submit. The server answers 422 with
 * {title: message}; the modal highlights those titles. An error on a field the
 * person can neither see nor change here -- hidden by visibleWhen, LOCKED (the
 * server owns its value), or not on the form at all -- highlights NOTHING, and
 * "Please fix the highlighted fields." then points at an empty screen. Those are
 * named instead, so the reader learns which field and why.
 */
export function submitErrorText(fieldErrors, widgets, hiddenFields, schemaMap) {
  const fixable = new Set(Object.values(widgets || {})
    .filter(w => w?.type === 'field' && !w.config?.locked && !hiddenFields?.has(w.config?.fieldId))
    .map(w => schemaMap?.[w.config?.fieldId]?.title).filter(Boolean));
  const stray = Object.entries(fieldErrors || {}).filter(([k]) => !fixable.has(k));
  if (!stray.length) return 'Please fix the highlighted fields.';
  return stray.map(([k, v]) => (k === '_general' ? String(v) : `${k}: ${v}`)).join(' · ');
}

export default missingRequired;
