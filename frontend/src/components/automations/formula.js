// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/formula.js — helpers for Baserow's RuntimeFormula fields.
// Several automation service fields (HTTP url/body, header values, and — later —
// row-action field values / row_id) are NOT plain strings: Baserow stores them as
// { formula, version:"0.1", mode:"simple" } and PARSES `formula` as a formula
// expression even in "simple" mode. A literal value must therefore be a quoted
// formula string literal: 'text', with interior single quotes doubled to escape.
// These helpers let the editor show plain inputs while sending valid formulas.
// Anything that is not a single plain quoted literal (i.e. a real formula that
// references other nodes) is surfaced raw and flagged `advanced`, so we never
// mangle an existing Baserow-authored formula.

export const FORMULA_VERSION = '0.1';

// Wrap plain literal text as a Baserow formula object.
export function litFormula(text) {
  const s = String(text ?? '');
  return { formula: `'${s.replace(/'/g, "''")}'`, version: FORMULA_VERSION, mode: 'simple' };
}

// True if a formula string is a single simple quoted literal we can show as plain text.
function isSimpleLiteral(formula) {
  const f = String(formula ?? '').trim();
  if (f === '') return true;
  if (f.length < 2 || f[0] !== "'" || f[f.length - 1] !== "'") return false;
  const inner = f.slice(1, -1);
  let i = 0;
  while (i < inner.length) {
    if (inner[i] === "'") {
      if (inner[i + 1] === "'") { i += 2; continue; }
      return false; // a lone interior quote means this is not a single closed literal
    }
    i += 1;
  }
  return true;
}

// Read a formula object -> { text, advanced }.
//   advanced=false -> text is the plain literal (safe to edit + auto-quote on save)
//   advanced=true  -> text is the raw formula (a real expression we preserve verbatim)
export function readFormula(obj) {
  const formula = (obj && typeof obj === 'object') ? obj.formula : obj;
  const f = String(formula ?? '');
  if (isSimpleLiteral(f)) {
    const inner = f.trim() === '' ? '' : f.trim().slice(1, -1).replace(/''/g, "'");
    return { text: inner, advanced: false };
  }
  return { text: f, advanced: true };
}

// Build a formula object from a { text, advanced } field for sending back to Baserow.
export function writeFormula(field) {
  const text = field ? String(field.text ?? '') : '';
  if (field && field.advanced) return { formula: text, version: FORMULA_VERSION, mode: 'simple' };
  return litFormula(text);
}
