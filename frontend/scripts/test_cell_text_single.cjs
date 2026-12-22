// SPDX-License-Identifier: AGPL-3.0-or-later
// test_cell_text_single.cjs — T1567
//
// One plain-text projection of a cell, and it is utils/cellText.js. The maintainer, asked
// which of three families to fix, answered with the rule instead: "niech
// formatuje sie jak w widokach table komorka" — a cell in a widget reads the way
// the same cell reads in a table view.
//
// The shape this guards against is not a typo, it is a habit: six widgets each
// grew a private `cellText` (all six identical), T1474 merged them into a second
// NAMED export to keep that refactor behaviour-neutral, and T1567 removed it.
// Nothing stops a seventh copy from appearing in the next widget — except this.
//
// What a returning copy costs, measured on 1057 real sandbox cells: 100 labels
// read differently from the table in the same row — a checkbox as "true" instead
// of "Yes", a Location as raw JSON instead of its address, an attachment as its
// storage hash instead of "t1180.txt, t1180.png".
//
// Run: node frontend/scripts/test_cell_text_single.cjs
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const HOME = path.join(SRC, 'utils', 'cellText.js');
// The seven that carried the private copy. Named, so dropping one from the list
// is a visible edit rather than a silent narrowing of what this test covers.
const CONSUMERS = [
  'hooks/useLinkedLanes.js',
  'widgets/Tree/index.jsx', 'widgets/Matrix/index.jsx', 'widgets/Scheduler/index.jsx',
  'widgets/Timer/index.jsx', 'widgets/Scanner/index.jsx', 'widgets/RouteMap/index.jsx',
];

let pass = 0;
const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

function walk(dir, out = []) {
  for (const n of fs.readdirSync(dir)) {
    const p = path.join(dir, n);
    if (fs.statSync(p).isDirectory()) { if (n !== 'node_modules') walk(p, out); }
    else if (n.endsWith('.js') || n.endsWith('.jsx')) out.push(p);
  }
  return out;
}
const rel = (f) => path.relative(SRC, f).split(path.sep).join('/');
const files = walk(SRC);
ok(files.length > 100, `walked the source tree (found ${files.length} modules)`);

// ── 1. the home file offers exactly ONE projection
const home = fs.readFileSync(HOME, 'utf8');
const exported = [...home.matchAll(/^export (?:function|const) (\w+)/gm)].map((m) => m[1]);
ok(exported.length === 1 && exported[0] === 'cellText',
   `utils/cellText.js exports exactly one projection — found: ${exported.join(', ') || '(none)'}`);
ok(!/widgetCellText/.test(home.replace(/^\/\/.*$/gm, '')),
   'widgetCellText is gone from the code (mentions survive only in the comment that records why)');

// ── 2. every consumer takes the shared one, under its own name
for (const f of CONSUMERS) {
  const p = path.join(SRC, f);
  if (!fs.existsSync(p)) { fails.push(`${f} exists`); continue; }
  pass++;
  const src = fs.readFileSync(p, 'utf8');
  ok(/import \{ cellText \} from '[^']*utils\/cellText'/.test(src) || /import cellText from '[^']*utils\/cellText'/.test(src),
     `${f} imports the shared cellText`);
  ok(!/widgetCellText/.test(src), `${f} does not import a second projection`);
}

// ── 3. nobody grows a private one back. A local copy is recognised by its
// SHAPE, not its name -- renaming it to `label` or `flatten` would dodge a name
// check. The shape all six copies had: a self-recursive function that flattens
// an ARRAY through itself, flattens an OBJECT through itself, and falls back to
// String(). Two self-calls, both branches present.
//
// Honest about its reach: this catches the copy that comes back the way the six
// came, not every conceivable re-derivation (a for-loop version would pass).
// Assertion 2 is what covers the seven known consumers; this one covers the
// eighth widget nobody has written yet.
// Bodies are brace-MATCHED, not a fixed window. A 420-character slice spills
// past the function and swallows its CALL SITES: Kanban's one-line `push`
// helper then read as recursive (the bare `push(...)` calls just below it) and
// was reported as a private cell projection. Third time today a slice measured
// a different world than the one it claimed.
// `at` is the END of the declaration, and the brace must follow it immediately:
// a one-expression arrow (`const fm = (v) => String(...)`) has no body of its
// own, and searching onward for the next `{` handed back the NEXT function's
// body instead -- GraphView's `fm` was reported carrying `nodeMeta`'s insides.
function bodyOf(src, at) {
  const open = src.indexOf('{', at);
  if (open < 0 || !/^\s*$/.test(src.slice(at, open))) return '';
  let depth = 0;
  for (let i = open; i < src.length && i < open + 4000; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}' && --depth === 0) return src.slice(open, i + 1);
  }
  return '';
}

const offenders = [];
for (const f of files) {
  if (rel(f) === 'utils/cellText.js') continue;
  const src = fs.readFileSync(f, 'utf8');
  for (const m of src.matchAll(/(?:function (\w+)\s*\(\s*(\w+)\s*\)|const (\w+)\s*=\s*\(?\s*(\w+)\s*\)?\s*=>)/g)) {
    const name = m[1] || m[3];
    if (!name) continue;
    const body = bodyOf(src, m.index + m[0].length);
    if (!body) continue;
    // Count self-MENTIONS, not self-calls. The six copies recursed twice but
    // called themselves once: the array branch passes the function by NAME
    // (`v.map(widgetCellText)`), which is a reference, not a call. A threshold of
    // two CALLS let a faithful copy through -- caught by the control that plants
    // one, which is the only reason this line is right.
    // `(?<![.\w])` so a method (ids.push) never reads as recursion.
    const mentions = (body.match(new RegExp(`(?<![.\\w])${name}\\b`, 'g')) || []).length;
    const selfCalls = (body.match(new RegExp(`(?<![.\\w])${name}\\(`, 'g')) || []).length;
    if (mentions >= 2 && selfCalls >= 1
        && /Array\.isArray\(/.test(body)
        && /typeof \w+ === 'object'/.test(body)
        && /String\(/.test(body)) {
      offenders.push(`${rel(f)}: ${name}()`);
    }
  }
}
ok(offenders.length === 0,
   'no module grows its own recursive cell projection' + (offenders.length ? ` -- found: ${offenders.join(', ')}` : ''));

// ── 4. the rule the projection has to satisfy, as three literal expectations.
// These are the three families that differed from the table, so they are what
// "formats like a table cell" means concretely; a future edit that drops one
// silently re-opens the defect this ticket closed.
ok(/typeof v === 'boolean'/.test(home) && /'Yes' : 'No'/.test(home), 'a checkbox reads Yes/No, as the table shows it');
ok(/locationText\(/.test(home), 'a Location cell reads as its address, not as raw JSON');
ok(/visible_name/.test(home), 'an attachment reads as its file name, not its storage hash');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
