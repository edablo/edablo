// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/multiFormula.js
// The preview next to the Formula box of a multi-source Stat tile.
//
// T2375: this used to be `Function('return (' + expr + ')')()`. The page's CSP has no
// 'unsafe-eval', so the browser refused it and EVERY formula, correct ones included,
// was labelled "not valid". A parser needs no exception in the policy.
//
// The tile itself is computed by `_safe_formula_eval` in backend/router_stat.py; the
// grammar here is the same on purpose (+ - * /, brackets, signs, numbers, source
// names, and x / 0 = 0), so the preview never disagrees with the tile.
const TOKEN = /\s*(?:((?:\d+\.?\d*|\.\d+)(?:E[+-]?\d+)?)|([A-Z_][A-Z0-9_]*)|([-+*/()]))/y;

function tokenize(text) {
  const out = [];
  const end = text.trimEnd().length;
  TOKEN.lastIndex = 0;
  while (TOKEN.lastIndex < end) {
    const m = TOKEN.exec(text);
    if (!m) throw new Error('unexpected character');
    out.push(m[1] !== undefined ? { num: Number(m[1]) } : m[2] ? { name: m[2] } : { op: m[3] });
  }
  return out;
}

/** null = nothing to show yet (empty formula, a source still loading);
 *  { error: true } = not a formula; otherwise { value }. */
export function evalFormula(formula, partials, keys) {
  if (!formula || !formula.trim()) return null;
  if (keys.some((k) => partials[k] == null)) return null;
  try {
    const toks = tokenize(formula.toUpperCase());
    let i = 0;
    const take = (...ops) => (ops.includes(toks[i]?.op) ? toks[i++].op : null);
    function sum() {
      let v = product();
      for (let op = take('+', '-'); op; op = take('+', '-')) { const r = product(); v = op === '+' ? v + r : v - r; }
      return v;
    }
    function product() {
      let v = signed();
      for (let op = take('*', '/'); op; op = take('*', '/')) { const r = signed(); v = op === '*' ? v * r : r ? v / r : 0; }
      return v;
    }
    function signed() {
      const op = take('+', '-');
      if (op) return op === '-' ? -signed() : signed();
      return operand();
    }
    function operand() {
      if (take('(')) {
        const v = sum();
        if (!take(')')) throw new Error('missing bracket');
        return v;
      }
      const t = toks[i++];
      if (t?.num !== undefined) return t.num;
      if (t?.name && keys.includes(t.name)) return Number(partials[t.name]);
      throw new Error('a number or a source name expected');
    }
    const value = sum();
    if (i < toks.length || !Number.isFinite(value)) return { error: true };
    return { value };
  } catch {
    return { error: true };
  }
}
