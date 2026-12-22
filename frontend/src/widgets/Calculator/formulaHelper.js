// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calculator/formulaHelper.js -- T2195: the pure half of the formula
// helper bar under each result's formula box (FormulaBar.jsx renders it).
//
// Two jobs, both kept out of React so a node harness can call them directly:
//  1. insertToken -- put one token at the caret with the spacing a person would
//     type, and say where the caret goes next.
//  2. explainError -- turn the evaluator's own English message (formula_eval.py,
//     reached through POST /api/calc/eval -- the SAME call the widget makes, so
//     the bar can never accept what the widget refuses) into an i18n key plus
//     its values. Nothing here parses formulas: the server is the one parser.
//
// The formula language is unchanged. An input is read as field('<label>'),
// exactly what the widget's evalRow keys by (label, falling back to key), so
// a formula built with the chips evaluates the way a hand-written one always did.

export const OPERATORS = ['+', '-', '*', '/'];
// T2192: the comparisons the evaluator reads (formula_eval._comparison). Without them
// the if() button led to a condition nobody could finish by clicking.
export const COMPARISONS = ['=', '<>', '<', '>', '<=', '>='];
// Operator glyphs on the buttons; the token inserted stays the ASCII operator.
export const OP_GLYPH = { '+': '+', '-': '−', '*': '×', '/': '÷', '=': '=', '<>': '≠', '<': '<', '>': '>', '<=': '≤', '>=': '≥' };
// Only functions formula_eval already implements; the bar offers nothing the parser
// does not know (backend/scripts/test_calc_eval.py evaluates every one of them).
export const FUNCTIONS = ['if', 'and', 'or', 'not', 'round', 'abs', 'greatest', 'least'];

export const fieldRef = (name) => "field('" + String(name).replace(/\\/g, '\\\\').replace(/'/g, "\\'") + "')";

// The name a formula reads an input or an earlier result by -- the widget's
// evalRow and router_calc.evaluate both key by label first.
export const nameOf = (x) => (x && (x.label || x.key)) || '';

const isDigitTok = (t) => /^[0-9.]$/.test(t);

/** Insert `token` into `text` replacing [start, end); returns {text, caret}.
 *  kinds: 'op' (binary operator), 'open' / 'close' (parentheses), 'comma',
 *  'digit' (one character of a number), 'func' (name + '('), 'value' (a field
 *  reference or any other operand). */
export function insertToken(text, start, end, token, kind) {
  const src = String(text ?? '');
  const s = Math.max(0, Math.min(start ?? src.length, src.length));
  const e = Math.max(s, Math.min(end ?? s, src.length));
  let left = src.slice(0, s);
  let right = src.slice(e);
  let ins;
  const leftEnd = left.slice(-1);
  const needsGap = left.length > 0 && !/[\s(]$/.test(left);
  if (kind === 'op') {
    left = left.replace(/\s+$/, '');
    right = right.replace(/^\s+/, '');
    ins = (left ? ' ' : '') + token + ' ';
  } else if (kind === 'close' || kind === 'comma') {
    left = left.replace(/\s+$/, '');
    ins = token + (kind === 'comma' ? ' ' : '');
  } else if (kind === 'digit') {
    ins = (isDigitTok(leftEnd) || !needsGap ? '' : ' ') + token;
  } else {
    // 'open', 'func', 'value'
    ins = (needsGap ? ' ' : '') + token;
  }
  // An operand dropped right before more text keeps the two apart.
  if ((kind === 'value' || kind === 'close') && right && !/^[\s),]/.test(right)) ins += ' ';
  return { text: left + ins + right, caret: left.length + ins.length };
}

/** The evaluator's message -> {key, values} for t('calculator.helper.' + key).
 *  `names` is the list of names the formula may read; a bare word that matches
 *  one of them gets the most useful hint ("write field('a')"). */
export function explainError(msg, names = []) {
  const m = String(msg || '');
  let r;
  if ((r = /^Unknown field: (.*)$/.exec(m))) return { key: 'unknownInput', values: { name: r[1] } };
  if ((r = /^Unexpected name: (.*)$/.exec(m))) {
    const n = r[1];
    const hit = names.find(x => x === n) || names.find(x => x.toLowerCase() === n.toLowerCase());
    return hit
      ? { key: 'bareName', values: { name: n, ref: fieldRef(hit) } }
      : { key: 'unknownWord', values: { name: n } };
  }
  if (/^Expected '\)'$/.test(m)) return { key: 'unclosed', values: {} };
  if ((r = /^Unexpected character: (.*)$/.exec(m))) return { key: 'badChar', values: { char: r[1] } };
  if (/^Unexpected trailing input$/.test(m)) return { key: 'trailing', values: {} };
  if (/^Unexpected token$/.test(m)) return { key: 'incomplete', values: {} };
  if ((r = /^(\w+)\(\) isn't supported/.exec(m)) || /^Not supported in the calculator$/.test(m)) {
    return { key: 'unsupported', values: { name: r ? r[1] + '()' : '' } };
  }
  if ((r = /^(\w+)\(\) expects (\d+(?:[+-]\d*)?) argument/.exec(m))) return { key: 'arity', values: { name: r[1] + '()', n: r[2] } };
  return { key: 'other', values: { message: m } };
}

/** A division by zero is a property of the sample numbers, not of the formula
 *  (the same exemption builder_schema._calculator_errors makes). */
export const isFormulaError = (err) => !!err && err !== 'Division by zero';

/** Sample row for the check: every input at its default (or 1 / first choice),
 *  keyed by the name the widget's evalRow uses. */
export function sampleInputs(inputs) {
  const row = {};
  for (const i of inputs || []) {
    const name = nameOf(i);
    if (!name) continue;
    if (i.kind === 'select') {
      const v = i.options?.[0]?.value ?? '';
      row[name] = v === '' || isNaN(Number(v)) ? v : Number(v);
    } else {
      const d = i.default;
      row[name] = d === '' || d == null || !Number.isFinite(Number(d)) ? 1 : Number(d);
    }
  }
  return row;
}

/** Parentheses left open (>0) or closed too often (<0), quoted text skipped.
 *  Only a supplement: when the evaluator stops earlier (a bare word before the
 *  missing ')'), the designer still learns about the bracket in the same look. */
export function parenBalance(text) {
  let depth = 0, q = null;
  const s = String(text || '');
  for (let k = 0; k < s.length; k++) {
    const c = s[k];
    if (q) { if (c === '\\') k++; else if (c === q) q = null; continue; }
    if (c === "'" || c === '"') q = c;
    else if (c === '(') depth++;
    else if (c === ')') { depth--; if (depth < 0) return -1; }
  }
  return depth;
}
