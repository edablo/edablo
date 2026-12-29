// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/composeText.js — T1317: field tokens in short copy.
//
// `{{Field | fn | fn(arg)}}` inside a record Text widget's title / description,
// resolved against the ONE row the widget is mounted on. "Field" is `field_123`
// (what the picker inserts — rename-safe) or the field's exact title.
//
// This file is the MIRROR of backend/compose_text.py: same grammar, same element
// rules, same sort, same fail-soft answers. The screen resolves here, the record
// PDF resolves there, and the two are held together by ONE fixture --
// backend/scripts/compose_text_fixtures.json -- that test_compose_text.cjs and
// test_compose_text.py both run. Change a rule on one side without the fixture
// and the paper stops matching the screen (T940).
//
// Import-free on purpose (like levelsChain.js): the test evals this file as a
// function body. Anything environment-specific comes in through hooks:
//   opts.scalarText(s)  -- a scalar's display text (the widget passes cellText
//                          so a Location cell reads as its address);
//   opts.escape(s)      -- applied to every SUBSTITUTED value, never to the
//                          static copy (the widget passes escapeInlineMd so a
//                          value like `R12*06` does not turn into italics);
//   a per-field formatter -- lookup(ref) may return [found, value, fmt], where
//                          fmt(scalar) is the field's OWN display formatter
//                          (T1326: the widget hands in the same fmtNumber /
//                          fmtDateTimeCell / fmtDuration the field widget uses,
//                          the PDF the same _fmt_num / date_display it prints
//                          with). A token then reads exactly like the field.
//
// Item model (T1326): every element is {raw, text}. `raw` is the unformatted
// string and drives `sort` (numeric when every raw is a number; ISO dates order
// themselves); `text` is what the reader sees and drives unique / join / lines
// / upper / lower. Without the split, `sort` on "123 577,00 zł" would stop being
// numeric the moment a number got its format.
//
// Fail-soft, identically on both sides: an unknown field is an empty string, an
// unknown function is skipped. A token never renders as `{{...}}` for a user.

const _TOKEN = /\{\{([^{}]+)\}\}/g;
const _NUM   = /^\s*-?\d+(?:[.,]\d+)?\s*$/;
const _FN    = /^([A-Za-z_]+)(?:\s*\(([\s\S]*)\)|\s+(\S[\s\S]*))?$/;

// One value -> its list of {raw, text}. Mirrors utils/cellText.js and
// router_export._flatten_cell element by element: a link / lookup / multi-select
// / file is `[{...}]`, a single select is `{...}`, the rest are scalars. Empty
// elements drop out, so `unique` / `count` never see phantoms. `fmt`, when the
// field has one, formats the element's scalar (a dict's `value`) for `text`.
function _scalarOf(x) {
  if (x !== null && typeof x === 'object') {
    for (const k of ['visible_name', 'value', 'name', 'title', 'label', 'url']) {
      if (x[k] !== null && x[k] !== undefined && x[k] !== '') return x[k];
    }
    return '';
  }
  return x;
}
export function tokenItems(v, scalarText, fmt) {
  const st = scalarText || (s => String(s));
  const rawOf = (x) => {
    if (x === null || x === undefined) return '';
    if (typeof x === 'boolean') return x ? 'Yes' : 'No';
    if (typeof x === 'number') return String(x);
    return String(st(x)).trim();
  };
  const one = (el) => {
    const sc = _scalarOf(el);
    const raw = rawOf(sc);
    if (!raw) return null;
    let text = raw;
    if (fmt && sc !== null && sc !== undefined && typeof sc !== 'boolean') {
      const t = fmt(sc);
      if (t !== null && t !== undefined && String(t) !== '') text = String(t);
    }
    return { raw, text };
  };
  if (v === null || v === undefined) return [];
  const list = Array.isArray(v) ? v : [v];
  return list.map(one).filter(Boolean);
}

// Split a token body on `|` outside quotes / parentheses, so `join("|")` keeps
// its argument. Returns [ref, ...fnSpecs] with each part trimmed.
function _splitPipes(inner) {
  const parts = [];
  let cur = '', depth = 0, q = null;
  for (const ch of inner) {
    if (q) { cur += ch; if (ch === q) q = null; continue; }
    if (ch === '"' || ch === "'") { q = ch; cur += ch; continue; }
    if (ch === '(') depth++;
    else if (ch === ')') depth = Math.max(0, depth - 1);
    if (ch === '|' && depth === 0) { parts.push(cur); cur = ''; continue; }
    cur += ch;
  }
  parts.push(cur);
  return parts.map(p => p.trim());
}

// `join(", ")` / `join(', ')` / `join(;)` / `sort desc` -> {name, arg}. A quoted
// argument loses its quotes; `\n` `\t` `\\` inside it are unescaped so a
// separator can be a newline without the editor having to type one.
// T1961: a multi-argument function (`replace("szt.", "pcs")`) reads `args`,
// split from the RAW argument text on commas outside quotes, each part then
// unquoted and unescaped exactly like a single `arg`.
function _unesc(s) { return s.replace(/\\(n|t|\\)/g, (_, c) => (c === 'n' ? '\n' : c === 't' ? '\t' : '\\')); }
function _splitArgs(raw) {
  if (raw === null) return [];
  const out = [];
  let cur = '', q = null;
  for (const ch of raw) {
    if (q) { cur += ch; if (ch === q) q = null; continue; }
    if (ch === '"' || ch === "'") { q = ch; cur += ch; continue; }
    if (ch === ',') { out.push(cur); cur = ''; continue; }
    cur += ch;
  }
  out.push(cur);
  return out.map(a => {
    let s = a.trim();
    if (s.length >= 2 && (s[0] === '"' || s[0] === "'") && s[s.length - 1] === s[0]) s = s.slice(1, -1);
    return _unesc(s);
  });
}

export function parseFn(spec) {
  const m = _FN.exec(spec.trim());
  if (!m) return null;
  let arg = m[2] !== undefined ? m[2] : (m[3] !== undefined ? m[3] : null);
  const args = _splitArgs(arg);          // T1961
  if (arg !== null) {
    arg = arg.trim();
    if (arg.length >= 2 && (arg[0] === '"' || arg[0] === "'") && arg[arg.length - 1] === arg[0]) {
      arg = arg.slice(1, -1);
    }
    arg = arg.replace(/\\(n|t|\\)/g, (_, c) => (c === 'n' ? '\n' : c === 't' ? '\t' : '\\'));
  }
  return { name: m[1].toLowerCase(), arg, args };
}

// T2695: what one widget's copy may grow to (mirror of compose_text.py).
const MAX_FNS = 50;
const MAX_TOKEN_TEXT = 200000;
const MAX_RESOLVED = 1000000;
const _textLength = (list) => list.reduce((n, it) => n + it.text.length, 0);

export function parseToken(inner) {
  const [ref, ...specs] = _splitPipes(inner);
  return { ref, fns: specs.slice(0, MAX_FNS).map(parseFn).filter(Boolean) };
}

function _isNum(s) { return _NUM.test(s); }
function _numOf(s) { return Number(s.trim().replace(',', '.')); }

// Collation WITHOUT a locale. The host has no pl_PL locale and ICU is not a
// declared Python dependency, yet raw code-point order puts Ćma, Łuk and Órka
// after Zebrowski -- visibly broken in an offer that lists contractors
// (measured by edablo-dev-1c, T1317). So both sides rank characters by the
// POLISH ALPHABET (a ą b c ć d e ę … z ź ż, with q v x slotted where a Polish
// reader expects them), any other Latin letter with a diacritic sorts right
// after its base letter, digits come before letters, and everything else
// follows by code point. Same table in compose_text.py -- the fixture carries
// Polish names so a divergence cannot pass.
const _ALPHA = 'aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż';
const _RANK = {};
for (let i = 0; i < _ALPHA.length; i++) _RANK[_ALPHA[i]] = 100 + i * 2;

function _charRank(ch) {
  if (ch in _RANK) return _RANK[ch];
  if (ch >= '0' && ch <= '9') return ch.charCodeAt(0);              // 48..57 < letters
  const base = ch.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  if (base !== ch && base.length === 1 && base in _RANK) return _RANK[base] + 1;   // é -> right after e
  return 1000 + ch.codePointAt(0);
}

export function collationKey(s) {
  return Array.from(String(s).toLowerCase(), _charRank);
}

function _cmpKeys(a, b) {
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) { if (a[i] !== b[i]) return a[i] - b[i]; }
  return a.length - b.length;
}

// `sort`: numeric when EVERY item's raw is a number, else by collationKey of
// the raw -- stable, so equal keys keep their input order; `desc` is the
// ascending result reversed (both sides do exactly that). Raw, not text: the
// formatted "123 577,00 zł" is not a number, and an ISO date orders itself.
export function sortItems(items, desc) {
  const out = items.slice();
  if (out.length && out.every(it => _isNum(it.raw))) {
    out.sort((a, b) => _numOf(a.raw) - _numOf(b.raw));
  } else {
    const keyed = out.map(it => [collationKey(it.raw), it]);
    keyed.sort((p, q) => _cmpKeys(p[0], q[0]));
    for (let i = 0; i < out.length; i++) out[i] = keyed[i][1];
  }
  return desc ? out.reverse() : out;
}

// The functions a token may pipe through. Exported so both test harnesses can
// assert this list equals compose_text.SUPPORTED_FNS -- a function added on one
// side only would otherwise work on screen and silently vanish on paper.
export const SUPPORTED_FNS = ['unique', 'sort', 'join', 'lines', 'count', 'first', 'last', 'upper', 'lower', 'default', 'replace'];

// T1329: what each function does, in the designer's own words. Keyed by the
// same names as SUPPORTED_FNS -- test_compose_text.cjs asserts the two sets are
// equal, so a function cannot ship without its one-line help (or vice versa).
// `insert` is the text the "Add function" picker appends to the token.
export const FN_HELP = {
  unique:  { insert: 'unique',        desc: 'Drop repeated values, keep the first of each' },
  sort:    { insert: 'sort',          desc: 'A-Z (Polish alphabet) or numeric; use sort(desc) for the reverse' },
  join:    { insert: 'join(", ")',    desc: 'Glue the values with the separator you give' },
  lines:   { insert: 'lines',         desc: 'One value per line' },
  count:   { insert: 'count',         desc: 'How many values there are' },
  first:   { insert: 'first',         desc: 'Only the first value' },
  last:    { insert: 'last',          desc: 'Only the last value' },
  upper:   { insert: 'upper',         desc: 'UPPERCASE' },
  lower:   { insert: 'lower',         desc: 'lowercase' },
  default: { insert: 'default(—)',    desc: 'Text to show when the field is empty' },
  replace: { insert: 'replace("from", "to")', desc: 'Swap text inside every value, e.g. replace("szt.", "pcs")' },   // T1961
};

const _lit = (t) => ({ raw: t, text: t });

export function applyFns(items, fns) {
  let cur = items.slice();
  for (const { name, arg, args = [] } of fns) {
    switch (name) {
      case 'unique': { const seen = new Set(); cur = cur.filter(it => (seen.has(it.text) ? false : (seen.add(it.text), true))); break; }
      case 'sort':    cur = sortItems(cur, (arg || '').toLowerCase() === 'desc'); break;
      case 'join': {
        let sep = arg === null ? ', ' : arg;
        if (sep.length > 2 && _textLength(cur) + sep.length * (cur.length - 1) > MAX_TOKEN_TEXT) sep = ', ';
        cur = cur.length ? [_lit(cur.map(it => it.text).join(sep))] : [];
        break;
      }
      case 'lines':   cur = cur.length ? [_lit(cur.map(it => it.text).join('\n'))] : []; break;
      case 'count':   cur = [_lit(String(cur.length))]; break;
      case 'first':   cur = cur.slice(0, 1); break;
      case 'last':    cur = cur.slice(-1); break;
      case 'upper':   cur = cur.map(it => ({ raw: it.raw, text: it.text.toUpperCase() })); break;
      case 'lower':   cur = cur.map(it => ({ raw: it.raw, text: it.text.toLowerCase() })); break;
      case 'default': if (!cur.length) cur = [_lit(arg === null ? '' : arg)]; break;
      case 'replace': {                   // T1961: literal, every occurrence, text only (raw keeps sort)
        const frm = args[0] || '', to = args.length > 1 ? args[1] : '';
        if (!frm) break;
        const grows = (to.length - frm.length) * cur.reduce((n, it) => n + it.text.split(frm).length - 1, 0);
        if (grows <= 0 || _textLength(cur) + grows <= MAX_TOKEN_TEXT) cur = cur.map(it => ({ raw: it.raw, text: it.text.split(frm).join(to) }));
        break;
      }
      default: break;                     // unknown function: skipped, not an error
    }
  }
  return cur;
}

// T1989: block conditionals -- {{if <cond>}} .. {{else}} .. {{end}}, nestable.
// <cond> is `<ref>` (has a value), `not <cond>`, `<ref> = "x"` (any item equals
// x, trimmed, case-insensitive, on text or raw) or `<ref> != "x"`. Keywords are
// LOWERCASE on purpose: a field may be titled "If overdue and days". A tag
// alone on its line takes its line break with it, so a false branch leaves no
// blank line. Fail-soft like tokens: unknown field = empty, an unclosed `if`
// closes at the end, a stray else / end is dropped. Mirror: compose_text.py.
const _BLOCK_SRC   = '\\{\\{\\s*(if\\s[^{}]*|(?:else|end)\\s*)\\}\\}';
const _BLOCK_INNER = /^\s*(if\s[^{}]*|else|end)\s*$/;
const _BLOCK_LINE  = /^[ \t]*\{\{\s*(?:if\s[^{}]*|(?:else|end)\s*)\}\}[ \t]*$/;
const _NOT = /^not\s+([\s\S]+)$/;
const _CMP = /^([\s\S]+?)(!=|=)\s*([\s\S]+)$/;

function _unquote(v) {
  let s = v.trim();
  if (s.length >= 2 && (s[0] === '"' || s[0] === "'") && s[s.length - 1] === s[0]) s = s.slice(1, -1);
  return s;
}

// `[not] <ref> [(=|!=) <value>]` -> {neg, ref, op, want}.
function _parseCond(body) {
  let b = body.trim(), neg = false;
  let m = _NOT.exec(b);
  if (m) { neg = true; b = m[1].trim(); }
  m = _CMP.exec(b);
  if (m) return { neg, ref: m[1].trim(), op: m[2], want: _unquote(m[3]) };
  return { neg, ref: b, op: null, want: null };
}

function _condTrue(body, lookup, scalarText) {
  const { neg, ref, op, want } = _parseCond(body);
  const [found, value, fmt] = lookup(ref);
  const items = found ? tokenItems(value, scalarText, fmt || null) : [];
  let res;
  if (op) {
    const w = want.toLowerCase();
    const hit = items.some(it => it.text.trim().toLowerCase() === w || it.raw.toLowerCase() === w);
    res = op === '=' ? hit : !hit;
  } else {
    res = items.length > 0;
  }
  return neg ? !res : res;
}

function _standalone(s) {
  const lines = s.split('\n');
  return lines.map((line, i) => (_BLOCK_LINE.test(line) ? line.trim()
    : (i === lines.length - 1 ? line : line + '\n'))).join('');
}

function applyBlocks(text, lookup, scalarText) {
  let s = text;
  if (!new RegExp(_BLOCK_SRC).test(s)) return s;
  s = _standalone(s);
  const out = [], stack = [];            // frame: [cond, inElse, parentOn]
  let pos = 0, on = true;
  for (const m of s.matchAll(new RegExp(_BLOCK_SRC, 'g'))) {
    if (on) out.push(s.slice(pos, m.index));
    pos = m.index + m[0].length;
    const tag = m[1].trimEnd();
    if (tag.startsWith('if')) {
      const cond = on ? _condTrue(tag.slice(2), lookup, scalarText) : false;
      stack.push([cond, false, on]);
      on = on && cond;
    } else if (tag === 'else') {
      const fr = stack[stack.length - 1];
      if (fr && !fr[1]) { fr[1] = true; on = fr[2] && !fr[0]; }
    } else if (stack.length) {
      on = stack.pop()[2];
    }
  }
  if (on) out.push(s.slice(pos));
  return out.join('');
}

// record (keyed by field TITLE, as the API hands it out) + {field_N: title}
// [+ {title: fmt}] -> lookup(ref) -> [found, value, fmt]. Resolution order:
// field id, exact title, case-insensitive title. `found` is false only when the
// ref names nothing -- a null cell is found-and-empty, which matters for
// `default(...)`.
export function makeLookup(record, idToTitle, fmtByTitle) {
  const rec = record || {};
  const ids = idToTitle || {};
  const fmts = fmtByTitle || {};
  const lower = {};
  for (const k of Object.keys(rec)) lower[k.toLowerCase()] = k;
  const hit = (t) => [true, rec[t], fmts[t] || null];
  return (ref) => {
    const r = String(ref || '').trim();
    if (!r) return [false, undefined, null];
    if (Object.prototype.hasOwnProperty.call(ids, r)) {
      const t = ids[r];
      return Object.prototype.hasOwnProperty.call(rec, t) ? hit(t) : [false, undefined, null];
    }
    if (Object.prototype.hasOwnProperty.call(rec, r)) return hit(r);
    const lk = lower[r.toLowerCase()];
    if (lk !== undefined) return hit(lk);
    return [false, undefined, null];
  };
}

export function resolveTokens(text, lookup, opts) {
  const s = text === null || text === undefined ? '' : String(text);
  if (s.indexOf('{{') < 0) return s;
  const esc = (opts && opts.escape) || (x => x);
  const st  = opts && opts.scalarText;
  let used = 0;
  return applyBlocks(s, lookup, st).replace(_TOKEN, (_, inner) => {   // T1989: blocks first
    if (used >= MAX_RESOLVED) return '';
    const { ref, fns } = parseToken(inner);
    const [found, value, fmt] = lookup(ref);
    if (!found) return '';
    const items = tokenItems(value, st, fmt || null);
    const text = applyFns(items, fns).map(it => it.text).join(', ');
    used += items.length + text.length;
    return esc(text);
  });
}

// T2650: where "Add function" puts its function: the index of the closing }} of the LAST token that shows a
// value. {{if ...}}, {{else}} and {{end}} are tags of a condition and take no function, so they are passed
// over. -1 = the text has no value token.
export function lastValueTokenEnd(text) {
  const s = text === null || text === undefined ? '' : String(text);
  let at = -1, m;
  _TOKEN.lastIndex = 0;
  while ((m = _TOKEN.exec(s))) {
    if (!_BLOCK_INNER.test(m[1]) && parseToken(m[1]).ref) at = m.index + m[0].length - 2;
  }
  return at;
}

// The text with ` | <insert>` added to that token; unchanged when there is none.
export function addFnToLastValue(text, insert) {
  const s = text === null || text === undefined ? '' : String(text);
  const at = lastValueTokenEnd(s);
  return at < 0 || !insert ? s : s.slice(0, at) + ' | ' + insert + s.slice(at);
}

// Every field reference in the text, in order, without duplicates -- for the
// inspector's "unknown field" hint.
export function tokenRefs(text) {
  const s = text === null || text === undefined ? '' : String(text);
  const refs = [];
  let m;
  _TOKEN.lastIndex = 0;
  while ((m = _TOKEN.exec(s))) {
    const bm = _BLOCK_INNER.exec(m[1]);   // T1989: if -> its field; else / end -> none
    const ref = bm ? (bm[1].startsWith('if') ? _parseCond(bm[1].slice(2)).ref : '') : parseToken(m[1]).ref;
    if (ref && !refs.includes(ref)) refs.push(ref);
  }
  return refs;
}
