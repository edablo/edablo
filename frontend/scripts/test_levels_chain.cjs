#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_levels_chain.cjs
 * Regression guard for the List "Levels" (tree) chain rules — T17.
 * Run: node frontend/scripts/test_levels_chain.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/utils/levelsChain.js -> levelsActive, pickerLinkFields, parentTableOf,
 *                               prevTableOf, chainAfterLinkChange, canAddLevel,
 *                               childCountOf, nodeHidden
 * Asserts:
 *   - picker: link_row fields only, immediate back-link hidden (anti U-turn),
 *     the saved selection is never filtered out;
 *   - chain edit: changing a level's target table CASCADE-TRUNCATES the tail
 *     (those levels descended from the old table), same target keeps tail+card,
 *     clearing the field truncates too;
 *   - add cap: tail must be resolved, chain.length <= maxDepth - 1;
 *   - child count read off the parent's own link value (title-keyed row), with
 *     null = unknown (gated field / odd shape) -> fail-open;
 *   - hideEmptyBranches suppresses only expandable nodes with a KNOWN 0;
 *   - level label (T1131) = link field title, display label wins, unknown when
 *     the schema is missing the field (badge falls back, caption stays away).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'utils/levelsChain.js'), 'utf8');
const code = src.replace(/export function/g, 'function');
const {
  levelsActive, pickerLinkFields, parentTableOf, prevTableOf,
  chainAfterLinkChange, canAddLevel, childCountOf, nodeHidden, descentFilterActive,
  levelLabelOf, levelLayoutOf,
} = new Function(code + NL +
  'return { levelsActive, pickerLinkFields, parentTableOf, prevTableOf, chainAfterLinkChange, canAddLevel, childCountOf, nodeHidden, descentFilterActive, levelLabelOf, levelLayoutOf };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

// ── fixtures ────────────────────────────────────────────────────────────────
const ROOT = 100;   // Projects
const T_TASKS = 200;
const T_USERS = 300;

// fields of the TASKS table: a link back to Projects, a link to Users, plus noise
const taskFields = [
  { id: 'field_1', title: 'Name', uidt: 'SingleLineText' },
  { id: 'field_2', title: 'Project', uidt: 'LinkToAnotherRecord', link_row_table_id: ROOT },     // back-link
  { id: 'field_3', title: 'Assignees', uidt: 'LinkToAnotherRecord', link_row_table_id: T_USERS },
  { id: 'field_4', title: 'Watchers', uidt: 'LinkToAnotherRecord', link_row_table_id: T_USERS },
  { id: 'field_5', title: 'Broken link', uidt: 'LinkToAnotherRecord', link_row_table_id: null },  // no target -> unusable
];

// ── levelsActive ────────────────────────────────────────────────────────────
eq('levelsActive: null', levelsActive(null), false);
eq('levelsActive: enabled but empty chain', levelsActive({ enabled: true, chain: [] }), false);
eq('levelsActive: disabled with chain', levelsActive({ enabled: false, chain: [{ linkFieldId: 'field_3' }] }), false);
eq('levelsActive: enabled + chain', levelsActive({ enabled: true, chain: [{ linkFieldId: 'field_3' }] }), true);

// ── picker (link fields of the parent table, minus the immediate back-link) ──
eq('picker: drops non-link + targetless fields, keeps both user links',
  pickerLinkFields(taskFields, ROOT, '').map(f => f.id), ['field_3', 'field_4']);
eq('picker: back-link to the table we came from is hidden',
  pickerLinkFields(taskFields, ROOT, '').some(f => f.id === 'field_2'), false);
eq('picker: no prevTable (root step) -> every usable link offered',
  pickerLinkFields(taskFields, null, '').map(f => f.id), ['field_2', 'field_3', 'field_4']);
eq('picker: the SAVED selection is never filtered out (schema drift safety)',
  pickerLinkFields(taskFields, ROOT, 'field_2').map(f => f.id), ['field_2', 'field_3', 'field_4']);
eq('picker: junk input tolerated', pickerLinkFields(null, ROOT, ''), []);

// ── parent / prev table of a chain level ────────────────────────────────────
const chain2 = [
  { linkFieldId: 'field_10', tableId: T_TASKS, card: { slot1FieldId: 'field_1' } },
  { linkFieldId: 'field_3',  tableId: T_USERS, card: {} },
];
eq('parentTableOf: level 0 = root', parentTableOf(chain2, 0, ROOT), ROOT);
eq('parentTableOf: level 1 = previous target', parentTableOf(chain2, 1, ROOT), T_TASKS);
eq('prevTableOf: level 0 = none', prevTableOf(chain2, 0, ROOT), null);
eq('prevTableOf: level 1 = root', prevTableOf(chain2, 1, ROOT), ROOT);
eq('prevTableOf: level 2 = level-0 target', prevTableOf(chain2, 2, ROOT), T_TASKS);

// ── chain edit: cascade-truncate on target change ───────────────────────────
// T1114: a level now also carries `filter` (conditions on its descent target),
// which lives and dies with the card for the same reason -- both are written
// against the target table, so a NEW target invalidates both.
// T1579: and `recordLayoutId`, for the third time the same reason -- a layout
// belongs to ONE table, so a level pointed at a new target must not keep a
// layout built for the old one. Keeping it would open a child record in a
// foreign table's layout, which is the exact mistake the level exists to stop.
const FLT = { logicalOperator: 'and', conditions: [{ type: 'condition', field: 'field_88', operator: 'eq', value: '1' }] };
const chain2f = [
  { linkFieldId: 'field_10', tableId: T_TASKS, card: { slot1FieldId: 'field_1' }, filter: FLT },
  { linkFieldId: 'field_3',  tableId: T_USERS, card: {}, filter: null },
];
eq('chainAfterLinkChange: same target keeps the tail AND the level card',
  chainAfterLinkChange(chain2, 0, 'field_11', T_TASKS),
  [{ linkFieldId: 'field_11', tableId: T_TASKS, card: { slot1FieldId: 'field_1' }, filter: null, recordLayoutId: null },
   { linkFieldId: 'field_3', tableId: T_USERS, card: {} }]);
eq('chainAfterLinkChange: same target KEEPS the level filter',
  chainAfterLinkChange(chain2f, 0, 'field_11', T_TASKS)[0],
  { linkFieldId: 'field_11', tableId: T_TASKS, card: { slot1FieldId: 'field_1' }, filter: FLT, recordLayoutId: null });
eq('chainAfterLinkChange: NEW target DROPS the level filter (compiled vs the old table)',
  chainAfterLinkChange(chain2f, 0, 'field_12', T_USERS),
  [{ linkFieldId: 'field_12', tableId: T_USERS, card: {}, filter: null, recordLayoutId: null }]);
eq('chainAfterLinkChange: NEW target drops the orphaned tail + resets the card',
  chainAfterLinkChange(chain2, 0, 'field_12', T_USERS),
  [{ linkFieldId: 'field_12', tableId: T_USERS, card: {}, filter: null, recordLayoutId: null }]);
eq('chainAfterLinkChange: clearing the field truncates from that level',
  chainAfterLinkChange(chain2, 0, '', null),
  [{ linkFieldId: null, tableId: null, card: {}, filter: null, recordLayoutId: null }]);
eq('chainAfterLinkChange: appending at the tail (empty slot)',
  chainAfterLinkChange([...chain2, { linkFieldId: null, tableId: null, card: {} }], 2, 'field_20', ROOT),
  [chain2[0], chain2[1], { linkFieldId: 'field_20', tableId: ROOT, card: {}, filter: null, recordLayoutId: null }]);

// ── T1579: the record layout of a level, kept and dropped like its card ────
const chain2L = [
  { linkFieldId: 'field_10', tableId: T_TASKS, card: { slot1FieldId: 'field_1' }, recordLayoutId: 'rl_tasks' },
  { linkFieldId: 'field_3',  tableId: T_USERS, card: {}, recordLayoutId: 'rl_users' },
];
eq('chainAfterLinkChange: same target KEEPS the level layout',
  chainAfterLinkChange(chain2L, 0, 'field_11', T_TASKS)[0].recordLayoutId, 'rl_tasks');
eq('chainAfterLinkChange: NEW target DROPS the level layout (a layout belongs to ONE table)',
  chainAfterLinkChange(chain2L, 0, 'field_12', T_USERS)[0].recordLayoutId, null);
eq('chainAfterLinkChange: clearing the field drops the layout too',
  chainAfterLinkChange(chain2L, 0, '', null)[0].recordLayoutId, null);

// ── T1579: WHICH layout opens a node at depth d ─────────────────────────────
// The whole point of the helper: depth 0 is the widget's own table, deeper
// nodes read chain[depth-1] -- the SAME shelf as that level's card and filter,
// so nothing resolves a layout "by tableId" anywhere in the host.
eq('levelLayoutOf: depth 0 is the widget own layout', levelLayoutOf(chain2L, 0, 'rl_root'), 'rl_root');
eq('levelLayoutOf: depth 0 with none picked', levelLayoutOf(chain2L, 0, null), null);
eq('levelLayoutOf: depth 1 reads chain[0]', levelLayoutOf(chain2L, 1, 'rl_root'), 'rl_tasks');
eq('levelLayoutOf: depth 2 reads chain[1]', levelLayoutOf(chain2L, 2, 'rl_root'), 'rl_users');
// The two answers that must NOT be a fallback. Null means "no affordance",
// never "borrow the root's" -- the root layout belongs to the root TABLE.
eq('levelLayoutOf: a level with no layout is NULL, never the root layout',
  levelLayoutOf([{ linkFieldId: 'field_10', tableId: T_TASKS, card: {} }], 1, 'rl_root'), null);
eq('levelLayoutOf: an empty string is not a layout',
  levelLayoutOf([{ recordLayoutId: '' }], 1, 'rl_root'), null);
eq('levelLayoutOf: past the end of the chain is NULL, not the root layout',
  levelLayoutOf(chain2L, 5, 'rl_root'), null);
eq('levelLayoutOf: no chain at all', levelLayoutOf(null, 1, 'rl_root'), null);

// ── T1114: is this level filtered? one answer, three behaviours ─────────────
eq('descentFilterActive: no filter key', descentFilterActive({ linkFieldId: 'field_10' }), false);
eq('descentFilterActive: explicit null', descentFilterActive({ filter: null }), false);
eq('descentFilterActive: empty condition list', descentFilterActive({ filter: { logicalOperator: 'and', conditions: [] } }), false);
eq('descentFilterActive: real conditions', descentFilterActive({ filter: FLT }), true);
eq('descentFilterActive: serialized string form', descentFilterActive({ filter: '{"conditions":[1]}' }), true);
eq('descentFilterActive: blank string is not a filter', descentFilterActive({ filter: '   ' }), false);
eq('descentFilterActive: null descent', descentFilterActive(null), false);

// ── add cap ─────────────────────────────────────────────────────────────────
eq('canAddLevel: first level needs a root table', canAddLevel([], null, 5), false);
eq('canAddLevel: first level with a root table', canAddLevel([], ROOT, 5), true);
eq('canAddLevel: unresolved tail blocks adding',
  canAddLevel([{ linkFieldId: null, tableId: null, card: {} }], ROOT, 5), false);
eq('canAddLevel: resolved tail below the cap', canAddLevel(chain2, ROOT, 5), true);
eq('canAddLevel: cap is maxDepth - 1 levels',
  canAddLevel([chain2[0], chain2[1], chain2[1]], ROOT, 4), false);
eq('canAddLevel: maxDepth 2 -> exactly one level', canAddLevel([chain2[0]], ROOT, 2), false);

// ── child count (no request: the parent's own link value) ───────────────────
const smTasks = {
  field_3: { id: 'field_3', title: 'Assignees' },
  field_9: { id: 'field_9', title: 'Secret' },
};
const taskRow = { Id: 7, Name: 'Do it', Assignees: [{ id: 1, value: 'Ann' }, { id: 2, value: 'Bob' }] };
eq('childCountOf: link array length', childCountOf(taskRow, smTasks, 'field_3'), 2);
eq('childCountOf: empty link value = 0', childCountOf({ Id: 8, Assignees: [] }, smTasks, 'field_3'), 0);
eq('childCountOf: field gated out of the row payload = unknown',
  childCountOf({ Id: 9 }, smTasks, 'field_9'), null);
eq('childCountOf: unknown field id = unknown', childCountOf(taskRow, smTasks, 'field_42'), null);
eq('childCountOf: unexpected (non-array) shape = unknown',
  childCountOf({ Id: 9, Assignees: 'Ann, Bob' }, smTasks, 'field_3'), null);
// T1114: a filtered level reports UNKNOWN. The parent's link cell holds ids and
// labels, never the target's other fields, so it cannot know which children
// pass the conditions -- and unknown is exactly what suppresses the badge and
// keeps hideEmptyBranches off this level.
eq('childCountOf: unfiltered descent still counts',
  childCountOf(taskRow, smTasks, 'field_3', { filter: null }), 2);
eq('childCountOf: FILTERED descent = unknown, never a stale number',
  childCountOf(taskRow, smTasks, 'field_3', { filter: FLT }), null);
eq('childCountOf: filtered descent with zero links is unknown too',
  childCountOf({ Id: 8, Assignees: [] }, smTasks, 'field_3', { filter: FLT }), null);

// ── T1131: the level's NAME, off the same schemaMap the count reads ─────────
eq('levelLabelOf: link field title', levelLabelOf(smTasks, 'field_3'), 'Assignees');
eq('levelLabelOf: T264 display label wins over the raw title',
  levelLabelOf({ field_3: { id: 'field_3', title: 'Assignees', displayLabel: 'Team' } }, 'field_3'), 'Team');
eq('levelLabelOf: schema not loaded yet = unknown', levelLabelOf(null, 'field_3'), null);
eq('levelLabelOf: field gated out of the schema = unknown', levelLabelOf(smTasks, 'field_42'), null);
eq('levelLabelOf: blank title is not a name', levelLabelOf({ field_3: { id: 'field_3', title: '  ' } }, 'field_3'), null);
eq('levelLabelOf: no field id = unknown', levelLabelOf(smTasks, null), null);

// ── hideEmptyBranches ───────────────────────────────────────────────────────
eq('nodeHidden: off -> nothing hidden', nodeHidden(0, true, false), false);
eq('nodeHidden: expandable + known 0 -> hidden', nodeHidden(0, true, true), true);
eq('nodeHidden: expandable with children -> kept', nodeHidden(3, true, true), false);
eq('nodeHidden: LEAF (deepest level) always kept', nodeHidden(0, false, true), false);
eq('nodeHidden: unknown count -> kept (fail-open)', nodeHidden(null, true, true), false);

console.log(NL + (fail === 0 ? 'ALL PASS' : 'FAILURES') + ': ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail === 0 ? 0 : 1);
