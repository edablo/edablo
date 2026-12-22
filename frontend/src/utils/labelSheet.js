// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/labelSheet.js -- T1530 S2: what the print screen offers for a label sheet.
//
// The symbology list is IMPORTED, never re-typed: the screen column, the print
// sheet and the server all have to mean the same three words.
//
// The SHAPE lives here; the CLAMPING does not. backend/pdf_labels.py clamps every
// dimension to what the paper can hold, and a second clamp on this side would be a
// second truth that drifts -- the class this ticket has been paying for all day.
// So this module carries defaults and the on/off shape, and lets the server decide
// what is physically possible.
//
// The defaults are asserted against backend/pdf_labels.py::DEFAULTS by
// frontend/scripts/test_label_sheet.cjs, so the two cannot silently disagree about
// what an untouched form means.

import { CODE_KINDS } from './codeColumn';

export const LABEL_DEFAULTS = { cols: 3, wMm: 70, hMm: 37, gapMm: 2, marginMm: 8, showText: true };

// Deliberately NOT in LABEL_DEFAULTS: that object is compared key-by-key against
// backend/pdf_labels.py::DEFAULTS by test_label_sheet.cjs, and those are the
// dimensions of the paper. The symbology is not a dimension -- both sides
// default it to 'qr' in their own code, which is what every caller written
// before 1-D codes existed already sends (nothing).
export const DEFAULT_KIND = 'qr';

/**
 * The object the print request carries. Returns null when the reader did not ask
 * for labels -- the caller then sends nothing, and the server prints the view the
 * way it always has.
 */
export function labelsForPrint(form) {
  if (!form || form.mode !== 'labels') return null;
  if (!form.codeFieldId) return null;   // nothing to encode: not a sheet, just a choice half-made
  return {
    on: true,
    codeFieldId: form.codeFieldId,
    // The sheet and the screen column are drawn by the SAME renderer, so the
    // symbology has to travel with the request or paper silently disagrees with
    // what the reader saw -- the one thing assumption Z2 exists to prevent.
    kind: CODE_KINDS.includes(form.kind) ? form.kind : DEFAULT_KIND,
    cols: form.cols ?? LABEL_DEFAULTS.cols,
    wMm: form.wMm ?? LABEL_DEFAULTS.wMm,
    hMm: form.hMm ?? LABEL_DEFAULTS.hMm,
    gapMm: form.gapMm ?? LABEL_DEFAULTS.gapMm,
    marginMm: form.marginMm ?? LABEL_DEFAULTS.marginMm,
    showText: form.showText !== false,
  };
}

/** Can this column's value be encoded? Anything with a readable value can. */
export function labelFieldOptions(columns = []) {
  return (columns || [])
    .filter(c => c && c.id && c.label)
    .map(c => ({ v: String(c.id), l: String(c.label) }));
}
