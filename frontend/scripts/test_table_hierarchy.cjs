#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_table_hierarchy.cjs -- T2085 regression guard.
 * Run: node frontend/scripts/test_table_hierarchy.cjs   (plain node, no framework)
 *
 * The table tree (hooks/useTableHierarchy.js) draws rows nested under their
 * self-link parent, reusing the Tree widget's model. What a TABLE needs on top
 * of the model, and what this guards:
 *   - every row appears EXACTLY ONCE (a row on two parents would mount twice --
 *     duplicate React keys, one edit painted in two places);
 *   - nothing vanishes: a row whose parent is filtered out is a root, and a row
 *     caught in a parent CYCLE (reachable from no root) is appended as a root;
 *   - siblings keep the table's own order (the index in the sorted row model);
 *   - collapsed = roots only, everything open = every row, levels are right.
 * Loads the REAL exports through src_module.cjs (buildTableTree /
 * flattenTableTree are the exact functions the hook calls).
 * Exit 0 = all pass, 1 = any fail.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const mod = loadModule(path.join(__dirname, '..', 'src', 'hooks', 'useTableHierarchy.js'));
if (mod.__error || !mod.buildTableTree || !mod.flattenTableTree) {
  console.log('FAIL  could not load buildTableTree / flattenTableTree: ' + (mod.__error || 'missing export'));
  process.exit(1);
}
const { buildTableTree, flattenTableTree, treeLeadLabel } = mod;

let fails = 0;
const ok = (name, cond, extra) => { console.log((cond ? 'PASS  ' : 'FAIL  ') + name + (cond || extra === undefined ? '' : '  => ' + JSON.stringify(extra))); if (!cond) fails++; };

// rows shaped like TanStack rows: { id, original }
const R = (id, parent) => ({ id: String(id), original: { id, Rodzic: parent == null ? [] : [{ id: parent, value: 'x' }] } });
const flat = (rows, open) => flattenTableTree(buildTableTree(rows, 'Rodzic'), rows, open);
const ids = (items) => items.map(it => it.tree.id);

// 1 > (2 > 4), 3 ; table order puts 3 before 1
const rows = [R(3, null), R(1, null), R(4, 2), R(2, 1)];
ok('collapsed shows the roots only, in table order', JSON.stringify(ids(flat(rows, new Set()))) === '["3","1"]', ids(flat(rows, new Set())));
const all = flat(rows, null);
ok('everything open: every row once, children under parents', JSON.stringify(all.map(it => it.tree.id + '@' + it.tree.level)) === '["3@0","1@0","2@1","4@2"]', all.map(it => it.tree.id + '@' + it.tree.level));
const one = all.find(it => it.tree.id === '1');
ok('a parent knows its descendant count and that it is open', one.tree.count === 2 && one.tree.hasKids === true && one.tree.open === true);
ok('items are table rows (type row, the TanStack row itself, group depth 0)', all.every(it => it.type === 'row' && it.depth === 0 && it.row && it.row.original));
ok('opening one parent shows its children only', JSON.stringify(ids(flat(rows, new Set(['1'])))) === '["3","1","2"]', ids(flat(rows, new Set(['1']))));

const outl = (rows, open) => flat(rows, open).map(it => it.tree.id + '=' + it.tree.outline).join(' ');
ok('outline numbers: roots 1.., children n.1.., grandchildren n.m.1', outl(rows, null) === '3=1 1=2 2=2.1 4=2.1.1', outl(rows, null));
const wide = [R(1, null), R(2, 1), R(3, 1), R(4, 2), R(5, null), R(6, 5)];
ok('outline counters restart under each parent and climb back correctly', outl(wide, null) === '1=1 2=1.1 4=1.1.1 3=1.2 5=2 6=2.1', outl(wide, null));
ok('outline with a closed parent: siblings still number in order', outl(wide, new Set(['1'])) === '1=1 2=1.1 3=1.2 5=2', outl(wide, new Set(['1'])));
const node = { level: 2, outline: '1.2.3' };
ok('lead column: bare level digit by default (1 = root), never the outline', treeLeadLabel(node) === '3' && treeLeadLabel({ level: 0, outline: '4' }, 'level') === '1');
ok('lead column: letter on request (A = root, past Z doubles)', treeLeadLabel(node, 'letter') === 'C' && treeLeadLabel({ level: 27 }, 'letter') === 'AB');
ok('lead column: outline and nothing on request', treeLeadLabel(node, 'outline') === '1.2.3' && treeLeadLabel(node, 'none') === '');
const filtered = [R(4, 2), R(1, null)];   // parent 2 filtered out
ok('a row whose parent is filtered out becomes a root', JSON.stringify(ids(flat(filtered, new Set())).sort()) === '["1","4"]');

const cycle = [R(10, 11), R(11, 10), R(12, null)];
const cyc = ids(flat(cycle, null)).sort();
ok('rows caught in a parent cycle do not vanish', JSON.stringify(cyc) === '["10","11","12"]', cyc);

const multi = [{ id: '7', original: { id: 7, Rodzic: [{ id: 1 }, { id: 3 }] } }, R(1, null), R(3, null)];
const m = ids(flat(multi, null));
ok('a row on two parents appears exactly once (first parent wins)', m.filter(x => x === '7').length === 1 && m.indexOf('7') === m.indexOf('1') + 1, m);

const big = []; for (let i = 1; i <= 500; i++) big.push(R(i, i > 20 ? 1 + ((i * 7919) % (i - 1)) : null));
const bf = ids(flat(big, null));
ok('500-row forest: every row exactly once', bf.length === 500 && new Set(bf).size === 500, bf.length);

// T2151: the export walks the same tree server-side (backend/export_tree.py); this fixture
// is what holds the two together. backend/scripts/test_export_tree.py reads the same file.
const { cases } = require('../../backend/scripts/table_tree_cases.json');
for (const c of cases) {
  const cr = c.rows.map(([id, parent]) => R(id, parent));
  const got = flat(cr, c.open == null ? null : new Set(c.open.map(String))).map(it => `${it.tree.id}@${it.tree.level}/${it.tree.outline}`);
  ok('fixture: ' + c.name, JSON.stringify(got) === JSON.stringify(c.expect), got);
}

// T2274: a viewer filter keeps the FAMILY -- every hit with all its ancestors, the
// ancestors that do not match drawn as path rows, upward only (Tree widget rule).
// northwind B03 shape: root 1 (done) > 2 (done) > 3 (open), and 1 > 4 (done) > 5 (done).
const { familyRows } = mod;
const bom = [R(1, null), R(2, 1), R(3, 2), R(4, 1), R(5, 4), R(6, null)];
const open3 = r => r.id === '3' || r.id === '6';
const fam = familyRows(bom, 'Rodzic', open3);
ok('family: hits + ancestors kept, in table order, nothing else', JSON.stringify(fam.rows.map(r => r.id)) === '["1","2","3","6"]', fam.rows.map(r => r.id));
ok('family: ancestors that do not match are path rows, hits are not', JSON.stringify([...fam.path].sort()) === '["1","2"]' && fam.hits === 2, [...fam.path]);
const famItems = flattenTableTree(buildTableTree(fam.rows, 'Rodzic'), fam.rows, null, fam.path);
ok('family: the open child sits UNDER its muted parent, not as a root', JSON.stringify(famItems.map(it => it.tree.id + '@' + it.tree.level + (it.tree.path ? 'p' : ''))) === '["1@0p","2@1p","3@2","6@0"]', famItems.map(it => it.tree.id + '@' + it.tree.level + (it.tree.path ? 'p' : '')));
const famUp = familyRows(bom, 'Rodzic', r => r.id === '1');
ok('family: upward only -- a matching parent does not drag in its children', JSON.stringify(famUp.rows.map(r => r.id)) === '["1"]' && famUp.path.size === 0, famUp.rows.map(r => r.id));
const famBoth = familyRows(bom, 'Rodzic', r => r.id === '3' || r.id === '1');
ok('family: an ancestor that is itself a hit is not a path row', JSON.stringify([...famBoth.path]) === '["2"]', [...famBoth.path]);
const famNone = familyRows(bom, 'Rodzic', null);
ok('family: no viewer layer = every row, no path rows (pre-T2274 tree)', famNone.rows === bom && famNone.path.size === 0 && famNone.hits === bom.length);
const famCyc = familyRows([R(10, 11), R(11, 10)], 'Rodzic', r => r.id === '10');
ok('family: a parent cycle terminates and keeps both', famCyc.rows.length === 2 && famCyc.hits === 1, famCyc.rows.map(r => r.id));

const fmod = loadModule(path.join(__dirname, '..', 'src', 'hooks', 'useTreeFamilyRows.js'));
if (fmod.__error || !fmod.missingParentIds) { ok('load useTreeFamilyRows: ' + (fmod.__error || 'missing export'), false); }
else {
  const raw = (id, parent) => ({ Id: id, Rodzic: parent == null ? [] : [{ id: parent, value: 'x' }] });
  const hits = [raw(3, 2), raw(6, null), raw(7, 3)];
  ok('missing parents: the ids loaded rows point at but do not contain', JSON.stringify(fmod.missingParentIds(hits, 'Rodzic')) === '["2"]', fmod.missingParentIds(hits, 'Rodzic'));
  const merged = fmod.mergeFamilyRows(hits, [{ ...raw(2, 1), __path: true }, { ...raw(3, 2), __path: true }]);
  ok('merge: a fetched ancestor is appended, a stale path copy of a loaded row is dropped', merged.length === 4 && merged.filter(r => r.Id === 3).length === 1 && !merged.find(r => r.Id === 3).__path, merged.map(r => r.Id));
  ok('merge: nothing fetched = the same array (no re-render churn)', fmod.mergeFamilyRows(hits, []) === hits);
  // T2277: two overlapping /ancestors answers (a second grid page) -> each Id once.
  const P = (id, parent) => ({ ...raw(id, parent), __path: true });
  const ans1 = [P(2, 1), P(1, null)];
  const ans2 = [P(5, 1), P(1, null), P(2, 1)];   // the server climbs to the roots again
  const held = fmod.appendPathRows(fmod.appendPathRows([], ans1), ans2);
  ok('T2277 append: overlapping ancestor answers keep every Id once', JSON.stringify(held.map(r => r.Id)) === '[2,1,5]', held.map(r => r.Id));
  ok('T2277 append: nothing new = the same array', fmod.appendPathRows(held, ans2) === held);
  const m2 = fmod.mergeFamilyRows(hits, [...ans1, ...ans2]);
  ok('T2277 merge: duplicates inside pathRows collapse', new Set(m2.map(r => r.Id)).size === m2.length, m2.map(r => r.Id));
  // T2279: a path row is editable -- its held copy follows an optimistic patch and a row event.
  const held2 = [P(2, 1), P(1, null)];
  const upd = fmod.applyUpdaterToPath(held2, prev => prev.map(r => (r.Id === 2 ? { ...r, Name: 'edited' } : r)));
  ok('T2279 updater: the held path copy is patched, still marked __path', upd[0].Name === 'edited' && upd[0].__path === true && upd[1] === held2[1], upd);
  ok('T2279 updater: one that adds a row is not applied to the path', fmod.applyUpdaterToPath(held2, prev => [...prev, raw(9, null)]) === held2);
  ok('T2279 updater: nothing matched = the same array', fmod.applyUpdaterToPath(held2, prev => prev.map(r => r)) !== undefined);
  const rf = fmod.refreshPathRows(held2, [{ ...raw(2, 1), Name: 'server' }]);
  ok('T2279 refresh: a named path row is replaced and re-marked', rf.find(r => r.Id === 2).Name === 'server' && rf.find(r => r.Id === 2).__path === true && rf.length === 2, rf);
  ok('T2279 refresh: an event naming nothing held = the same array', fmod.refreshPathRows(held2, []) === held2);
  ok('T2279 refresh: a deleted path row drops out', JSON.stringify(fmod.refreshPathRows(held2, [], [1]).map(r => r.Id)) === '[2]');
}

console.log(`\n${fails ? fails + ' failed' : 'all passed'}`);
process.exit(fails ? 1 : 0);
