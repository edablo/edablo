#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_tree_model.cjs -- T1308 regression guard for widgets/Tree/treeModel.js. */
const fs = require('fs'); const path = require('path'); const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/Tree/treeModel.js'), 'utf8');
const { parentIdsOf, buildTree, flatten, descendantCount, matchingIds, treeCard, rowHasText, shownTitles } = new Function(src.replace(/export function/g, 'function') + NL + 'return { parentIdsOf, buildTree, flatten, descendantCount, matchingIds, treeCard, rowHasText, shownTitles };')();
let pass = 0, fail = 0; const J = x => JSON.stringify(x);
function eq(label, got, exp) { const ok = J(got) === J(exp); ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp))); }
eq('parent ids from link chips', parentIdsOf([{ id: 3, value: 'x' }]), ['3']);
eq('parent ids from bare ids', parentIdsOf([7, 8]), ['7', '8']);
eq('parent ids empty', parentIdsOf(null), []);
const rows = [{ id: 1, n: 'Root A' }, { id: 2, n: 'Child A1', p: [1] }, { id: 3, n: 'Child A2', p: [1] }, { id: 4, n: 'Grand A1a', p: [2] }, { id: 5, n: 'Root B' }, { id: 6, n: 'Orphan (parent filtered out)', p: [99] }, { id: 7, n: 'Loop 1', p: [8] }, { id: 8, n: 'Loop 2', p: [7] }];
const t = buildTree(rows, r => r.id, r => parentIdsOf(r.p));
eq('roots: no parent or parent outside the set', t.roots, ['1', '5', '6']);
eq('children of 1', t.children.get('1'), ['2', '3']);
eq('descendants of 1', descendantCount(t, '1'), 3);
const all = flatten(t, null, r => r.n);
eq('flatten fully open, sorted by name, depths', all.map(x => x.id + ':' + x.depth), ['6:0', '1:0', '2:1', '4:2', '3:1', '5:0']);
eq('counts ride along', all.find(x => x.id === '1').count, 3);
eq('collapsed root shows no children', flatten(t, new Set(), r => r.n).map(x => x.id), ['6', '1', '5']);
eq('partial expansion', flatten(t, new Set(['1']), r => r.n).map(x => x.id), ['6', '1', '2', '3', '5']);
eq('a cycle never appears (loop rows have no root)', all.some(x => x.id === '7' || x.id === '8'), false);
eq('search keeps the hit and its ancestors', [...matchingIds(t, r => /Grand/.test(r.n))].sort(), ['1', '2', '4']);
// T2121: the card title falls back slot1 -> legacy label -> primary field.
const base = { photoFieldId: '', photoSide: 'left', slot1FieldId: '', slot2Fields: [], labelFieldId: '', primaryFieldId: 'field_1' };
eq('no card configured -> null (legacy renderer)', treeCard(base), null);
eq('slot2 only -> title is the PRIMARY field', treeCard({ ...base, slot2Fields: [{ fieldId: 'field_9' }] }).slot1FieldId, 'field_1');
eq('photo only -> title is the primary field', treeCard({ ...base, photoFieldId: 'field_7' }).slot1FieldId, 'field_1');
eq('legacy labelFieldId wins over the primary', treeCard({ ...base, labelFieldId: 'field_4', slot2Fields: [{ fieldId: 'field_9' }] }).slot1FieldId, 'field_4');
eq('an explicit slot1 wins over both', treeCard({ ...base, slot1FieldId: 'field_3', labelFieldId: 'field_4' }).slot1FieldId, 'field_3');
eq('empty slot2 entries are dropped', treeCard({ ...base, slot2Fields: [{ fieldId: '' }, { fieldId: 'field_9' }] }).slot2Fields, [{ fieldId: 'field_9' }]);
// T2494: the search reads every shown field, not the legacy label alone.
const shown = { Inv: 'AT-003', Name: 'Ditch bucket 120 cm', State: null };
eq('search finds a value of a shown field', rowHasText(shown, ' BUCKET ', ['Inv', 'Name', 'State'], v => v), true);
eq('search ignores a field the row does not show', rowHasText(shown, 'bucket', ['Inv', undefined], v => v), false);
eq('an empty search matches nothing', rowHasText(shown, '  ', ['Name'], v => v), false);
eq('shown titles: label, then the card slots', shownTitles({ slot1FieldId: 'f2', slot2Fields: [{ fieldId: 'f3' }, { fieldId: 'gone' }] }, { f2: { title: 'Name' }, f3: { title: 'State' } }, { title: 'Inv' }, null), ['Inv', 'Name', 'State']);
console.log(NL + pass + ' passed, ' + fail + ' failed'); process.exit(fail ? 1 : 0);
