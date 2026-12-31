// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/mailParts.js
// T2677: the body of a mail in HTML mode, as a list of parts. The author writes one
// formula, e.g. concat('<p>', get('...'), '</p>'). On the wire it becomes
//   "parts":[{"html":"<p>"},{"text":<the value>},{"html":"</p>"}]
// and the panel puts the mail together (backend/router_automation_email.py):
//   html = written by the author in quotes, sent as it is;
//   text = a value, shown exactly as it stands in the record;
//   rich = a value the author chose to insert as HTML: the panel keeps formatting only.
// concat() and the two answers of if() are followed inside; every other expression that
// reads data is one value. The formula is read back from the parts, so nothing else is stored.
// T2740: the To field goes the same way, with its own two kinds:
//   typed = written by the author, may hold several addresses;
//   value = taken from the data, at most one address (the panel refuses the mail otherwise).
import { splitArgs, unwrapCall } from './conditionTree';
import { unquoteText } from './formula';

export const PARTS_KEY = '), \',"parts":[\', ';
const PARTS_END = ", ']', ',\"html\":', 'true', '}')";
const OPEN = { html: "'{\"html\":'", text: "'{\"text\":'", rich: "'{\"rich\":'",
  typed: "'{\"typed\":'", value: "'{\"value\":'" };
const AUTHORED = ['html', 'typed'];   // the author's own text, no value of the data in it
const CLOSE = "'}'";
const COMMA = "','";

const part = (kind, x) => `concat(${OPEN[kind]}, to_json(${AUTHORED.includes(kind) ? x : `concat(${x}, '')`}), ${CLOSE})`;

function walk(formula, value, literal, list, choice) {
  const f = String(formula ?? '').trim() || "''";
  if (unquoteText(f) !== null || !/\bget\s*\(/.test(f)) return literal(f);
  const joined = unwrapCall(f, 'concat');
  if (joined !== null) return list(splitArgs(joined).map(a => walk(a, value, literal, list, choice)));
  const cond = unwrapCall(f, 'if');
  const args = cond === null ? [] : splitArgs(cond);
  if (args.length === 3) return choice(args[0], ...args.slice(1).map(a => walk(a, value, literal, list, choice)));
  return value(f);
}

// The values the mail takes from the data, each once, in the order they stand.
export function mailValues(bodyF) {
  const out = [];
  walk(bodyF, v => out.push(v), () => {}, () => {}, () => {});
  return [...new Set(out)];
}

const inParts = (formula, value, literal) => walk(formula, value, literal,
  xs => `concat(${xs.join(`, ${COMMA}, `)})`, (c, a, b) => `if(${c}, ${a}, ${b})`);

export function composeParts(bodyF, asHtml = []) {
  const rich = new Set(asHtml);
  return inParts(bodyF, v => part(rich.has(v) ? 'rich' : 'text', v), l => part('html', l)) + PARTS_END;
}

export const composeTo = (toF) => inParts(toF, v => part('value', v), l => part('typed', l));

// The parts -> the formula they were made of, or null when they are not ours. Values the
// author inserts as HTML are added to `asHtml`.
export function readParts(parts, kinds, asHtml = []) {
  const read = (e) => {
    const cond = unwrapCall(e, 'if');
    if (cond !== null) {
      const a = splitArgs(cond);
      const [yes, no] = [a[1], a[2]].map(x => (x === undefined ? null : read(x)));
      return a.length === 3 && yes !== null && no !== null ? `if(${a[0]}, ${yes}, ${no})` : null;
    }
    const inner = unwrapCall(e, 'concat');
    if (inner === null) return null;
    const args = splitArgs(inner);
    const kind = kinds.find(k => OPEN[k] === args[0]);
    if (kind) {
      const x = args.length === 3 && args[2] === CLOSE ? unwrapCall(args[1], 'to_json') : null;
      if (x === null || AUTHORED.includes(kind)) return x;
      const v = splitArgs(unwrapCall(x, 'concat') ?? '');
      if (v.length !== 2 || v[1] !== "''") return null;
      if (kind === 'rich' && !asHtml.includes(v[0])) asHtml.push(v[0]);
      return v[0];
    }
    if (args.length % 2 === 0 || args.some((a, i) => i % 2 && a !== COMMA)) return null;
    const items = args.filter((_, i) => i % 2 === 0).map(read);
    return items.includes(null) ? null : `concat(${items.join(', ')})`;
  };
  return read(parts);
}

// The tail of a stored body -> { body, asHtml }, or null when it is not one of ours.
export function parseParts(tail) {
  if (!tail.endsWith(PARTS_END)) return null;
  const asHtml = [];
  const body = readParts(tail.slice(0, -PARTS_END.length), ['html', 'text', 'rich'], asHtml);
  return body === null ? null : { body, asHtml };
}
