#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_tablegrid_modals_context.cjs
 * T1479: what TableGrid provides is exactly what each child takes.
 * Covers slice 2 (<TableGridModals>, 112 props) and slice 3 (<TableBody>, 95).
 * Run: node frontend/scripts/test_tablegrid_modals_context.cjs   (plain node)
 *
 * 112 props were listed at the call site and again in the signature -- 224
 * lines carrying names across one boundary. Moving them into a context removes
 * the lines and the failure mode with them: a prop you forget to pass is at
 * least visible in a diff, whereas a context key you forget to add is simply
 * `undefined` at the far end, with no error and no lint. React will not tell
 * you, because reading a missing key from a real object is legal.
 *
 * So this compares the two SETS and fails on a difference in EITHER direction:
 * a key nobody consumes is dead weight; a name nobody provides is a bug that
 * shows up as a modal which quietly never opens, or a table body that renders
 * every row without colours, without selection and without an error.
 *
 * The file name still says "modals" because slice 2 came first and a test is
 * referred to by its path in more places than its contents suggest (KL-750).
 * Renaming it would cost more than the inaccuracy does.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

const grid = read('components/TableGrid.jsx');

const { objectLiteralKeys, destructuredKeys } = require('./lib/freeVars.cjs');

// Both sides read by AST, from the code that actually runs -- not by matching
// text, and not from any list a person maintains. `objectLiteralKeys` and
// `destructuredKeys` refuse (null / empty) rather than guess when they cannot
// read the shape, which is why the two assertions below check for CONTENT
// first: a guard that found nothing must not look like a guard that agreed.
// T1479 slice 4: a TABLE of boundaries, not a copy per boundary. The modal layer
// was the first; the toolbar is the second; TableBody and HeaderRow are the same
// shape again. Written as a list, the third one is a row here rather than another
// forty lines that can drift from these -- which is the mistake this whole ticket
// keeps undoing one component at a time.
const BOUNDARIES = [
  { name: 'modal layer', ctx: '_modalsCtx',  hook: 'useTableGridModals',
    consumer: 'components/table/TableGridModals.jsx', component: 'TableGridModals',
    provider: 'TableGridModalsProvider', min: 50 },
  { name: 'toolbar',     ctx: '_toolbarCtx', hook: 'useTableGridToolbar',
    consumer: 'components/table/TableToolbar.jsx',   component: 'TableToolbar',
    provider: 'TableGridToolbarProvider', min: 50 },
  { name: 'body',        ctx: '_bodyCtx',    hook: 'useTableGridBody',
    consumer: 'components/table/TableBody.jsx',      component: 'TableBody',
    provider: 'TableGridBodyProvider',    min: 50 },
  // T1479 slice 5. `min: 30`, not 50: the header row has 44 keys after six dead
  // props came off, and a floor copied from the other rows would fail on correct
  // code. (Caught by the session cutting TableBody before it could.)
  { name: 'header row',  ctx: '_headerCtx',  hook: 'useTableGridHeader',
    consumer: 'components/table/HeaderRow.jsx',      component: 'HeaderRow',
    provider: 'TableGridHeaderProvider',  min: 30 },
];

for (const b of BOUNDARIES) {
  const consumerSrc = read(b.consumer);
  // A file that does not PARSE must fail this guard, not kill it. An exception
  // out of the reader prints a stack trace where the verdict should be, and a
  // reader who sees one learns nothing about the boundary -- the same reason a
  // mutation that crashes proves only that the file is imported.
  let provided = null, consumed = [], parseErr = null;
  try {
    provided = objectLiteralKeys(grid, b.ctx);
    consumed = destructuredKeys(consumerSrc, b.hook);
  } catch (e) { parseErr = e.message; }
  ok(`${b.name}: both sides parse`, parseErr === null, parseErr);
  if (parseErr) continue;

  ok(`${b.name}: the provider object could be read at all (null = spread, or renamed)`,
     Array.isArray(provided), provided);
  ok(`${b.name}: the consumer destructuring could be read at all`, consumed.length > 0, consumed.length);
  ok(`${b.name}: the provider supplies something at all`, (provided || []).length > b.min, provided && provided.length);
  ok(`${b.name}: the consumer takes something at all`, consumed.length > b.min, consumed.length);
  ok(`${b.name}: every name the consumer reads is provided`,
     consumed.every(n => (provided || []).includes(n)), consumed.filter(n => !(provided || []).includes(n)));
  ok(`${b.name}: and nothing is provided that nobody reads`,
     (provided || []).every(n => consumed.includes(n)), (provided || []).filter(n => !consumed.includes(n)));
  ok(`${b.name}: the two sets are the same size`,
     (provided || []).length === consumed.length, (provided && provided.length) + ' vs ' + consumed.length);

  // CONTROL: the comparison must be able to FAIL. If dropping a name from one
  // side still passes, this test is measuring nothing.
  const bent = consumed.filter((_, i) => i > 0);
  ok(`${b.name}: CONTROL: removing one consumed name would be detected`,
     !(provided || []).every(n => bent.includes(n)));

  // The wiring, so the two sets cannot both be empty and "agree".
  ok(`${b.name}: TableGrid renders the consumer without props`,
     new RegExp('<' + b.component + ' />').test(grid), 'call site still passes props?');
  // T1479 (fix): EVERY render site, not the one this file happened to look at.
  // The assertion above asks whether TableGrid CONTAINS `<TableToolbar />`. It
  // does, and it kept saying so while `widgets/ListView/index.jsx` rendered the
  // same component with props -- which threw
  // "useTableGridToolbar() called outside <TableGridToolbarProvider>" on beta and
  // replaced a live widget with an error card. The guard assumed there was one
  // render site and never asked. A consumer with no props must be a consumer
  // with no props EVERYWHERE, and each site must sit inside the provider.
  {
    const sites = [];
    (function walk(dir) {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p2 = path.join(dir, e.name);
        if (e.isDirectory()) { walk(p2); continue; }
        if (!/\.jsx?$/.test(e.name)) continue;
        // COMMENTS OUT FIRST: this file's own header writes `<TableGridModals>`
        // and `<TableBody>` in prose, and reading documentation as code produces
        // findings nobody can fix -- the same correction the i18n gate needed.
        const src = fs.readFileSync(p2, 'utf8')
          .replace(/\/\*[\s\S]*?\*\//g, '')
          .replace(/(^|[^:])\/\/[^\n]*/g, '$1');
        const re = new RegExp('<' + b.component + '(?![A-Za-z0-9_])', 'g');
        for (const m of src.matchAll(re)) {
          const rel = path.relative(SRC, p2).split(path.sep).join('/');
          const bare = /^<[A-Za-z0-9_]+\s*\/>/.test(src.slice(m.index, m.index + 400));
          // ANYWHERE EARLIER IN THE FILE, not within a fixed window: the value
          // object is seventy lines long in ListView, so the provider tag sits
          // 2263 characters above its own child. A window is a guess about
          // formatting; "this file opens the provider before it renders the
          // consumer" is the fact worth checking.
          const wrapped = src.slice(0, m.index).includes('<' + b.provider);
          sites.push({ rel, bare, wrapped });
        }
      }
    })(SRC);
    ok(`${b.name}: at least one render site was found`, sites.length > 0,
       'no <' + b.component + '> anywhere -- this check lost its subject');
    ok(`${b.name}: every render site passes NO props`,
       sites.every(s2 => s2.bare), sites.filter(s2 => !s2.bare).map(s2 => s2.rel + ' still passes props'));
    ok(`${b.name}: every render site sits inside its provider`,
       sites.every(s2 => s2.wrapped), sites.filter(s2 => !s2.wrapped).map(s2 => s2.rel + ' has no <' + b.provider + '> above it'));
  }
  ok(`${b.name}: TableGrid wraps it in the provider`,
     new RegExp('<' + b.provider + ' value=\\{' + b.ctx + '\\}>').test(grid));
  ok(`${b.name}: the consumer takes no props at all now`,
     new RegExp('export default function ' + b.component + '\\(\\)\\s*\\{').test(consumerSrc));
  ok(`${b.name}: the hook throws outside a provider rather than returning undefined`,
     new RegExp("throw new Error\\('" + b.hook + "\\(\\) called outside").test(read('components/table/TableGridContext.jsx')));
}

// The readers themselves must be able to say "I cannot tell" rather than
// "nothing to see" -- a spread in either construct makes the promise unknowable.
ok('CONTROL: a spread in the provider object reports null, not []',
   objectLiteralKeys('const _modalsCtx = { a, ...rest };', '_modalsCtx') === null);
ok('CONTROL: an unrelated hook name yields nothing, not everything',
   destructuredKeys(read('components/table/TableGridModals.jsx'), 'useSomethingElse').length === 0);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);

// Two checks that belong to no single boundary.
//
// The contexts must be genuinely SEPARATE objects. One object read under three
// names would satisfy every assertion above while putting each consumer's
// names in scope inside the others -- and the whole point of the split is that
// a name which is not on this boundary's list fails loudly rather than
// resolving to something a different component happens to provide.
const ctxNames = BOUNDARIES.map(b => String(objectLiteralKeys(grid, b.ctx)));
ok('the boundaries are distinct sets, not one object read N times',
   new Set(ctxNames).size === ctxNames.length, ctxNames.map(n => n.length));

// `renderItems` was passed to TableBody and never read (unreadParams, before
// the migration). Named here so re-adding it as a key with no reader fails,
// and so its deletion is not later mistaken for an accidental drop.
const bodyCtxSrc = grid.slice(grid.indexOf('const _bodyCtx'), grid.indexOf('\n  return ('));
ok('the dead prop renderItems is gone from both sides of the body boundary',
   !/renderItems/.test(read('components/table/TableBody.jsx')) && !/renderItems/.test(bodyCtxSrc));
