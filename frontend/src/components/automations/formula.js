// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/formula.js — helpers for Baserow's RuntimeFormula fields.
// Several automation service fields (HTTP url/body, header values, and — later —
// row-action field values / row_id) are NOT plain strings: Baserow stores them as
// { formula, version:"0.1", mode:"simple" } and PARSES `formula` as a formula
// expression even in "simple" mode. A literal value must therefore be a quoted
// formula string literal: 'text', an apostrophe inside written \'.
// These helpers let the editor show plain inputs while sending valid formulas.
// Anything that is not a single plain quoted literal (i.e. a real formula that
// references other nodes) is surfaced raw and flagged `advanced`, so we never
// mangle an existing Baserow-authored formula.

export const FORMULA_VERSION = '0.1';

// Text <-> string literal, the ONE place that knows the escape (T2622, measured on
// Baserow 2.4.1). Its parser reads \' inside '...' (and \" inside "..."); a doubled
// apostrophe is a syntax error (422 on save). A backslash before anything else is an
// ordinary character: doubling it would write two of them.
export function quoteText(text) {
  const s = String(text ?? '');
  // \' inside the text itself fits only between double quotes
  if (s.includes("\\'") && !s.includes('"')) return `"${s}"`;
  return `'${s.replace(/'/g, "\\'")}'`;
}

// The text of a formula that is one string literal and nothing else; otherwise null.
export function unquoteText(formula) {
  const f = String(formula ?? '').trim();
  const m = f.match(/^(['"])((?:\\[\s\S]|(?!\1)[^\\])*)\1$/);
  return m ? m[2].split('\\' + m[1]).join(m[1]) : null;
}

// Wrap plain literal text as a Baserow formula object.
export function litFormula(text) {
  return { formula: quoteText(text), version: FORMULA_VERSION, mode: 'simple' };
}

// Read a formula object -> { text, advanced }.
//   advanced=false -> text is the plain literal (safe to edit + auto-quote on save)
//   advanced=true  -> text is the raw formula (a real expression we preserve verbatim)
export function readFormula(obj) {
  const formula = (obj && typeof obj === 'object') ? obj.formula : obj;
  const f = String(formula ?? '');
  const text = f.trim() === '' ? '' : unquoteText(f);
  if (text !== null) return { text, advanced: false };
  return { text: f, advanced: true };
}

// Build a formula object from a { text, advanced } field for sending back to Baserow.
export function writeFormula(field) {
  const text = field ? String(field.text ?? '') : '';
  if (field && field.advanced) return { formula: text, version: FORMULA_VERSION, mode: 'simple' };
  return litFormula(text);
}
