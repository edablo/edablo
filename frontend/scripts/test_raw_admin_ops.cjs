#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_raw_admin_ops.cjs (T1479)
 *
 * The Raw Data page's admin ACTIONS -- create / rename / duplicate a table,
 * clone / snapshot / detach a base, and the poll that watches a clone job --
 * left the 1012-line page for pages/rawData/useRawAdminOps.js.
 *
 * What this guards is not the split. It is the three things a split of this
 * shape breaks WITHOUT failing anything else in the tree:
 *
 *  1. AN ACTION THAT STOPS REFETCHING. Every one of these calls changes what the
 *     sidebar LISTS, and the list does not refresh itself -- each action ends by
 *     calling fetchTables/fetchDbInfo by hand. Drop that call and the request
 *     still succeeds, the toast still says "duplicated", and the user simply does
 *     not see the new table until they reload. No error, anywhere.
 *     (startClone and makeSnapshot are deliberately NOT in this list: the clone
 *     refetches from the poll's 'finished' arm, checked separately below, and a
 *     snapshot changes nothing the panel lists.)
 *
 *  2. THE POLL LEAKING ITS INTERVAL. A cleanup that stops returning clearInterval
 *     leaves a 2 s request loop running against a job that finished, for as long
 *     as the tab lives. Nothing fails; the network tab is the only witness.
 *
 *  3. THE EXTRACTION LEAVING A NAME BEHIND. A module cut out of a component can
 *     keep reading a name that used to come from the surrounding closure. That
 *     survives esbuild, survives the tests, and survives `npx eslint src` run
 *     from frontend/ -- it is only `no-undef` from the repo root that sees it
 *     (KL-749). So the free variables are computed here, mechanically: every
 *     identifier the hook reads must be an import, a parameter, a local, or a
 *     global. Nothing may come from a closure that no longer exists.
 *
 * Also recorded out loud: table ORDER (sort A-Z, drag to reorder) deliberately
 * did NOT travel. It is a view of the list, not a change to what exists, and it
 * writes through a different endpoint with no undo step. That asymmetry reads
 * like an oversight, so this file says it is not one -- and if someone does move
 * it, they will find the assertion that expects it to stay.
 */
const fs   = require('fs');
const path = require('path');
const { destructuredKeys } = require('./lib/freeVars.cjs');
const SRC  = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
// T1606: one reporter, and one rule -- truncate the ENTRY, never the COUNT.
// The copy that stood here cut `extra` at 240 characters, and `extra` is where a
// rule puts its LIST of violations: fourteen findings printed as four and a half,
// with nothing to say the rest existed.
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const HOOK = 'pages/rawData/useRawAdminOps.js';
const PAGE = 'pages/RawDataPage.jsx';
const hook = read(HOOK);
const page = read(PAGE);

// body of a `const <name> = useCallback(async (...) => { ... }, [deps])`, by brace depth
function bodyOf(src, name) {
  const m = new RegExp('const\\s+' + name + '\\s*=').exec(src);
  if (!m) return null;
  const open = src.indexOf('{', src.indexOf('=>', m.index));
  if (open < 0) return null;
  let d = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') d++;
    else if (src[i] === '}' && --d === 0) return src.slice(open, i + 1);
  }
  return null;
}

// ── 1. an action that changes the list refetches the list ────────────────────
for (const fn of ['createTable', 'commitRename', 'duplicateTable', 'detachBase']) {
  const b = bodyOf(hook, fn);
  ok(fn + ' refetches what it changed', !!b && /\bfetch(Tables|DbInfo)\s*\(/.test(b),
     b ? 'no fetchTables/fetchDbInfo call in its body' : 'function not found in ' + HOOK);
}
const pollBody = hook.slice(hook.indexOf('Poll the clone job'));
ok('the clone poll refetches when the job finishes',
   /state === 'finished'[\s\S]{0,400}?fetchDbInfo\s*\(\)[\s\S]{0,200}?fetchTables\s*\(\)/.test(pollBody),
   "the 'finished' arm no longer refreshes bases and tables");

// ── 2. the poll cleans up after itself ───────────────────────────────────────
ok('the clone poll clears its interval on unmount',
   /return\s*\(\)\s*=>\s*\{[^}]*clearInterval\s*\(/.test(pollBody),
   'the effect cleanup no longer calls clearInterval');
ok('...and guards against a resolve landing after unmount',
   /let\s+stop\s*=\s*false/.test(pollBody) && /if\s*\(stop\)\s*return/.test(pollBody),
   'the in-flight guard is gone: a late response can setState on an unmounted page');

// ── 3. the extraction is closed: no name comes from a vanished closure ───────
const espree = require('espree');
const ast = espree.parse(hook, { ecmaVersion: 2022, sourceType: 'module', ecmaFeatures: { jsx: true } });
const bound = new Set();
const declare = (n) => {
  if (!n) return;
  if (n.type === 'Identifier') bound.add(n.name);
  else if (n.type === 'ObjectPattern') n.properties.forEach(p => declare(p.value || p.argument));
  else if (n.type === 'ArrayPattern') n.elements.forEach(declare);
  else if (n.type === 'AssignmentPattern') declare(n.left);
  else if (n.type === 'RestElement') declare(n.argument);
};
const reads = new Set();
(function walk(n, parent) {
  if (!n || typeof n.type !== 'string') return;
  if (n.type === 'ImportDeclaration') n.specifiers.forEach(s => bound.add(s.local.name));
  if (n.type === 'VariableDeclarator') declare(n.id);
  if (n.type === 'FunctionDeclaration' && n.id) bound.add(n.id.name);
  if (/Function(Declaration|Expression)$/.test(n.type) || n.type === 'ArrowFunctionExpression') n.params.forEach(declare);
  if (n.type === 'CatchClause') declare(n.param);
  if (n.type === 'Identifier' && parent) {
    const skip =
      (parent.type === 'MemberExpression' && parent.property === n && !parent.computed) ||
      (parent.type === 'Property' && parent.key === n && !parent.computed) ||
      (parent.type === 'ImportSpecifier' || parent.type === 'ImportDefaultSpecifier');
    if (!skip) reads.add(n.name);
  }
  for (const k of Object.keys(n)) {
    const v = n[k];
    if (Array.isArray(v)) v.forEach(c => walk(c, n));
    else if (v && typeof v.type === 'string') walk(v, n);
  }
})(ast, null);
const GLOBALS = new Set(['console', 'window', 'document', 'setInterval', 'clearInterval',
  'setTimeout', 'clearTimeout', 'JSON', 'Object', 'Array', 'String', 'Number', 'Boolean',
  'Math', 'Date', 'Promise', 'Error', 'undefined', 'fetch', 'URL', 'Set', 'Map']);
const free = [...reads].filter(n => !bound.has(n) && !GLOBALS.has(n)).sort();
ok('every name the hook reads is imported, passed in, or local',
   free.length === 0, 'reads from a closure that no longer exists: ' + free.join(', '));

// ── 4. one declaration site per piece of state ───────────────────────────────
for (const s of ['creating', 'createInBase', 'renamingId', 'menuState', 'dbMenuState', 'cloneJob', 'mutErr']) {
  const decl = new RegExp('const\\s*\\[\\s*' + s + '\\s*,');
  ok('state `' + s + '` is declared in the hook and not re-declared on the page',
     decl.test(hook) && !decl.test(page),
     decl.test(hook) ? 'the page declares it again -- the render would read a different one' : 'not declared in the hook');
}

// ── 5. every action reaches a consumer ──────────────────────────────────────
// T1562 rewrote this check after it went red for the wrong reason. It used to
// require each action to appear in the DESTRUCTURING BLOCK above the call, and
// that is a shape, not the subject: when the page stopped destructuring the four
// actions it only forwarded and started passing the whole `admin` object to
// RawDataOverlays instead, six assertions failed while nothing was broken. A
// guard that describes today's arrangement goes red at the next rearrangement --
// the same lesson as KL-755, from the inside. What actually matters is that
// every action reaches SOMEBODY who can invoke it.
ok('the page calls useRawAdminOps exactly once',
   (page.match(/useRawAdminOps\s*\(/g) || []).length === 1,
   'expected one call site');
// Asked of the AST, not of the text. A `\bdetachBase\b` match would also be
// satisfied by the COMMENT explaining that detachBase was removed -- measured
// here: mangling the only call and dropping it from the destructuring left this
// assertion green, because the name still stood in prose two lines above.
const overlays = read('components/rawData/RawDataOverlays.jsx');
const takenByPage     = new Set(destructuredKeys(page, 'admin'));
const takenByOverlays = new Set(/\badmin=\{admin\}/.test(page) ? destructuredKeys(overlays, 'admin') : []);
for (const fn of ['createTable', 'commitRename', 'duplicateTable', 'startClone', 'makeSnapshot', 'detachBase']) {
  ok(fn + ' reaches a consumer', takenByPage.has(fn) || takenByOverlays.has(fn),
     'taken by neither the page nor the overlays it is handed to -- the action is dead');
}

// ── 6. the deliberate asymmetry: table order stayed on the page ──────────────
ok('table ORDER stayed with the list it reorders',
   /raw\/tables\/order|tableOrder|handleDragEnd|arrayMove/.test(page) && !/arrayMove/.test(hook),
   'reordering moved into the admin hook -- if that is deliberate, move its state too and update this line');

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
