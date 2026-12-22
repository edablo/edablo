#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T1541: the ordering rules for task hierarchy on the timeline.
//
// This is the part that fails QUIETLY. A wrong order still renders bars, a
// dropped subtree still renders bars, and a parent whose span is computed from
// the wrong children still renders a bar -- nothing throws, the widget looks
// healthy, and only someone who knows the data notices. So it is pinned here.
//
// timelineHierarchy.js is NOT dependency-free (it imports treeModel and the
// shared collator), so the levelsChain text trick used by test_tree_model.cjs
// cannot load it alone. Both modules are evaluated together with the collator
// stubbed by the real Intl comparator -- the same collation the widget gets.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let R = { pass: 0, fail: 0 };
const ok = (n, c, d = '') => { if (c) { R.pass++; console.log('PASS  ' + n); } else { R.fail++; console.log('FAIL  ' + n + (d ? '  => ' + d : '')); } };

// T1655: symbols come from the SHARED loader, not from cutting the source here.
// This file used to strip ESM with its own regexes -- it worked, and it was the
// thirty-seventh copy of that logic. src_module.cjs follows the `from` clause
// instead of deleting it, so a module split in two keeps resolving, and one fix
// lands in one place rather than thirty-seven.
//
// `collatorCompare` is deliberately NOT injected: the loader resolves the real
// import, so these assertions now run against the same collation production gets.
// A stub comparator would have been one more thing that is true only in the test.
const { loadModule } = require('./src_module.cjs');
const HIER = path.join(SRC, 'widgets', 'Timeline', 'timelineHierarchy.js');
const box = loadModule(HIER);
ok('the module loaded at all', !box.__error, box.__error || '');

// T1655: a loader that handed back a Proxy would make EVERY assertion below pass,
// including the ones that are supposed to fail. Green after a migration proves the
// module loaded -- not that the harness still watches anything. So probe the shape
// of what came across the boundary before trusting a single result from it.
{
  const prim = (v) => v !== Object(v);
  const k = box.taskKey({ Id: 1 });
  ok('an imported function returns a PRIMITIVE, not a proxy that answers everything',
     prim(k), `taskKey gave ${Object.prototype.toString.call(k)}`);
  ok('and a predicate returns a real boolean',
     typeof box.isOpen(new Set(), 'x', false) === 'boolean', typeof box.isOpen(new Set(), 'x', false));
}
const { orderByHierarchy, isOpen, taskKey, applyBracketSpans } = box;

// A strip that ate too much, or a symbol that moved to a THIRD neighbour this file
// does not read, leaves these undefined -- and an undefined function makes every
// assertion below fail in a way that looks like a product bug. Say so first, in one
// line, naming the cure.
for (const [n, fn] of [['orderByHierarchy', orderByHierarchy], ['isOpen', isOpen],
                       ['taskKey', taskKey], ['applyBracketSpans', applyBracketSpans]]) {
  ok(`the harness resolved ${n}`, typeof fn === 'function',
     'the loader did not resolve it -- check the export name, or report a gap in src_module.cjs rather than working around it here');
}
if (R.fail) {
  // Stop HERE rather than let the assertions below call an undefined function:
  // the cause is already named, and a stack trace after it only buries the one
  // line that says what to do.
  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(1);
}

const D = (s) => new Date(2026, 0, s);
const bar = (id, parent, from, to) => ({ row: { Id: id, P: parent == null ? [] : [{ id: parent }] }, start: D(from), end: D(to) });
//  1 ── 2, 3      (2 and 3 are subtasks of 1)
//  4              (a root with no children)
//  5 ── 6         (6's parent 5 is present)
const BARS = [bar(1, null, 1, 10), bar(2, 1, 2, 4), bar(3, 1, 6, 9), bar(4, null, 3, 5), bar(5, null, 12, 20), bar(6, 5, 13, 14)];
const ids = (list) => list.map((b) => b.row.Id);

// ── no parent field: the old path, untouched ─────────────────────────────────
{
  const out = orderByHierarchy(BARS, null, new Set());
  ok('with no parent field the order is unchanged', JSON.stringify(ids(out)) === JSON.stringify([1, 2, 3, 4, 5, 6]), JSON.stringify(ids(out)));
  ok('...and every bar reads as a flat root', out.every((b) => b.depth === 0 && !b.hasChildren));
}

// ── parents first, children indented under them ──────────────────────────────
{
  const out = orderByHierarchy(BARS, 'P', new Set());
  ok('children follow their parent, not the date order', JSON.stringify(ids(out)) === JSON.stringify([1, 2, 3, 4, 5, 6]), JSON.stringify(ids(out)));
  const byId = new Map(out.map((b) => [b.row.Id, b]));
  ok('a subtask is one level deeper than its parent', byId.get(2).depth === 1 && byId.get(1).depth === 0);
  ok('a parent knows it has children, a leaf does not', byId.get(1).hasChildren === true && byId.get(4).hasChildren === false);
  ok('the parent carries its descendant count', byId.get(1).count === 2, String(byId.get(1).count));
}

// ── collapse ─────────────────────────────────────────────────────────────────
{
  const out = orderByHierarchy(BARS, 'P', new Set([taskKey(1)]));
  ok('collapsing a parent drops its subtree', JSON.stringify(ids(out)) === JSON.stringify([1, 4, 5, 6]), JSON.stringify(ids(out)));
  ok('...and the parent itself stays', ids(out).includes(1));
  ok('...while another parent keeps its children', ids(out).includes(6));
}

// ── "start folded": the Set holds the EXCEPTIONS, not the closed set ─────────
{
  const folded = orderByHierarchy(BARS, 'P', new Set(), { defaultCollapsed: true });
  ok('with "start folded" the subtrees are closed by default', JSON.stringify(ids(folded)) === JSON.stringify([1, 4, 5]), JSON.stringify(ids(folded)));
  const opened = orderByHierarchy(BARS, 'P', new Set([taskKey(1)]), { defaultCollapsed: true });
  ok('...and membership then means OPEN, not closed', JSON.stringify(ids(opened)) === JSON.stringify([1, 2, 3, 4, 5]), JSON.stringify(ids(opened)));
  ok('isOpen agrees with the ordering in both directions',
     isOpen(new Set(), 1, false) === true && isOpen(new Set(), 1, true) === false
     && isOpen(new Set([taskKey(1)]), 1, true) === true && isOpen(new Set([taskKey(1)]), 1, false) === false);
}

// ── bracket mode ─────────────────────────────────────────────────────────────
// Through applyBracketSpans, NOT through the ordering: the span has to be in
// place before the widget turns dates into pixels, and it shipped once as a
// no-op precisely because it ran after. These assertions now exercise the
// function the widget calls at that point.
{
  const out = applyBracketSpans(BARS, 'P');
  const p = out.find((b) => b.row.Id === 1);
  ok('a spanning parent starts at its earliest subtask or its own start',
     p.start.getDate() === 1, String(p.start.getDate()));
  ok('...and ends at its latest subtask, past its own end',
     p.end.getDate() === 10, String(p.end.getDate()));
  const leaf = out.find((b) => b.row.Id === 4);
  ok('a childless row is never re-spanned', leaf.start.getDate() === 3 && leaf.end.getDate() === 5 && !leaf.bracket);
  // A parent ending BEFORE a subtask is the case the mode exists for.
  const late = [bar(10, null, 1, 2), bar(11, 10, 5, 30)];
  const spanned = applyBracketSpans(late, 'P').find((b) => b.row.Id === 10);
  ok('the span reaches a subtask that ends long after the parent', spanned.end.getDate() === 30, String(spanned.end.getDate()));
}

// Ordering must leave the dates ALONE now that spans are a separate step -- if it
// started rewriting them again the widget would paint from pre-geometry values
// and the bug would come back silently.
{
  const ordered = orderByHierarchy(BARS, 'P', new Set());
  const p = ordered.find((b) => b.row.Id === 1);
  ok('ordering leaves the dates untouched (spans are a separate, earlier step)',
     p.start.getDate() === 1 && p.end.getDate() === 10, `${p.start.getDate()}..${p.end.getDate()}`);
}

// ── the rules inherited from treeModel, asserted HERE because the timeline
//    depends on them and a change there would land silently in this widget ────
{
  const orphaned = [bar(7, 99, 1, 2), bar(8, null, 3, 4)];   // parent 99 is filtered out
  const out = orderByHierarchy(orphaned, 'P', new Set());
  ok('a row whose parent is filtered out stays visible as a root',
     ids(out).includes(7) && out.find((b) => b.row.Id === 7).depth === 0,
     'it must not vanish with a parent that is merely out of view');
  const cyc = [bar(20, 21, 1, 2), bar(21, 20, 3, 4)];
  const c = orderByHierarchy(cyc, 'P', new Set());
  ok('a parent cycle terminates instead of hanging', c.length >= 1, JSON.stringify(ids(c)));

  // T1655: the case above does NOT exercise the `path` guard inside walk(). A
  // 20<->21 loop is reachable from NO root, so the walk never enters it and the
  // rows come back only through the orphan sweep. The guard fires exclusively on
  // a cycle that hangs off a REAL root -- measured by mutating it to `if (false)`
  // and watching the suite stay green. Multi-parent is how that shape is built:
  // 31 is a child of root 30 AND of its own descendant 32.
  const rooted = [bar(30, null, 1, 2),
                  { row: { Id: 31, P: [{ id: 30 }, { id: 32 }] }, start: D(3), end: D(4) },
                  bar(32, 31, 5, 6)];
  let r = null; let blew = '';
  try { r = orderByHierarchy(rooted, 'P', new Set()); } catch (e) { blew = String(e && e.message); }
  ok('a cycle hanging off a real root terminates instead of recursing forever',
     !blew && r !== null, blew || 'walk() must not revisit an id already on the path');
  ok('and every row in that shape still reaches the output',
     r && [30, 31, 32].every((id) => ids(r).includes(id)), JSON.stringify(r && ids(r)));
}

// ── the column has to be FETCHED, not only read ──────────────────────────────
// T1541: the hierarchy shipped flat the first time because `parentFieldId` was
// never added to `wantFieldIds`. Everything above still passed -- these tests are
// handed rows, so they cannot see that the widget never ASKED for the parent
// column. On screen the rows simply ignored their parents, in date order, with no
// error anywhere. This is the KL-684 class the file's own comment cites ("ask for
// what the filter reads"), so it is pinned rather than remembered.
{
  const src = fs.readFileSync(path.join(SRC, 'widgets', 'Timeline', 'index.jsx'), 'utf8');
  // Only the RETURNED array, never the dependency array after it: a key deleted
  // from the value but left in the deps would otherwise still be "found", and
  // that is exactly the shape of the bug this guards (measured -- the first
  // version of this check passed its own mutation for that reason).
  const want = (src.match(/const wantFieldIds = useMemo\(\s*\(\)\s*=>\s*\[([\s\S]*?)\]\s*\.filter/) || [])[1] || '';
  // The destructure block, and every name in it -- NOT only the ones carrying a
  // default. Measured: a `\w+FieldId\s*=` pattern found 3 of 7, because
  // startFieldId/endFieldId/groupFieldId/labelFieldId are destructured bare. A
  // check that silently sees half the keys would have passed this very bug.
  const cfgEnd = src.indexOf('} = config');
  const cfgStart = src.lastIndexOf('const {', cfgEnd);
  const cfg = cfgStart >= 0 ? src.slice(cfgStart, cfgEnd) : '';
  const keys = [...new Set(cfg.match(/\b\w+FieldId\b/g) || [])];
  ok('the config keys were found at all', keys.length >= 6, JSON.stringify(keys));
  ok('the requested-columns array was found at all', want.length > 0 && !want.includes('useMemo'), want.slice(0, 60));
  // A field id the widget reads but never fetches renders as undefined: the
  // feature silently does nothing. Add a justified name here only if some key is
  // genuinely not a column (none is today).
  const ALLOW = new Set();
  const missing = keys.filter((k) => !ALLOW.has(k) && !want.includes(k));
  ok('every *FieldId the widget reads is also REQUESTED from the server',
     missing.length === 0,
     'not in wantFieldIds: ' + JSON.stringify(missing) + ' -- the column arrives undefined and the feature quietly does nothing');
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
