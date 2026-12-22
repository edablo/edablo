#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_interactions_map.cjs (T1477)
 *
 * The Interactions tab stopped being thirteen `if (vt === …)` arms and became a
 * map. Two things have to stay true afterwards, and neither would fail a test on
 * its own:
 *
 * 1. EVERY PERMISSION KEY SURVIVES. The old arms carried 21 `permKey` values, and
 *    the server enforces only six of them (_require_widget_op: allowLink,
 *    allowUnlink, allowAddRow/allowCreateRecord, allowCopy, allowDelete,
 *    allowBulkEdit). A key dropped in the rewrite would not redden anything -- it
 *    would quietly stop appearing in the panel, and the role gate it configures
 *    would stop being configurable while still being READ at runtime. That is a
 *    permission silently frozen at whatever it was, which is the worst shape this
 *    file can fail in.
 *
 * 2. EVERY CHAPTER THE RAIL OFFERS CAN BE RENDERED. `NAV_VIEW_ITEMS` decides
 *    which view types show an "Interactions" chapter; the map decides which ones
 *    it can draw. When they disagree the designer opens an enabled chapter and is
 *    told "Interactions not available for this widget type" -- the T1437 (Colors)
 *    and T1463 (Sort) family, twice fixed and twice re-grown because nothing
 *    compared the two lists. T1477 found `route` in exactly that state: the rail
 *    offered it, no arm matched, and the per-role "Open record from the list"
 *    toggle was unreachable on the view while working on the widget.
 *
 * Source assertions: what rots is the PAIRING between two lists in two files.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

const spec = read('components/widgetConfig/interactions/index.jsx');
const tab  = read('components/widgetConfig/InteractionsTab.jsx');
const panel = read('components/WidgetConfigPanel.jsx');

// ── 1. the 21 keys ────────────────────────────────────────────────────────────
// The inventory taken from the chain before it was replaced. It may not shrink:
// a key that genuinely retires must leave this list in the same commit that
// removes its consumer, which is the conversation this guard exists to force.
const PERM_KEYS = [
  'allowAddRowPerms', 'allowBulkEditPerms', 'allowCopyPerms', 'allowCreateRecordPerms',
  'allowDeletePerms', 'allowEnlargePerms', 'allowExportPerms', 'allowFillHandlePerms',
  'allowImportPerms', 'allowOpenRecordPerms', 'allowPublicLinkPerms', 'allowUserGroupingPerms',
  'allowUserResizeColumnsPerms', 'allowUserRowHeightPerms', 'allowUserSearchPerms',
  'allowUserSortPerms', 'onClickPerms', 'pdfPerms', 'showFooterPerms', 'statJumpPerms',
  'userFilterButtonPerms',
  // T1751: the five the map gained when every operation toggle got a role axis.
  'allowCollapsePerms', 'allowDragEditPerms', 'allowDragPerms', 'allowSortPerms',
];
const both = tab + spec;
const missing = PERM_KEYS.filter(k => !both.includes(k));
ok('all ' + PERM_KEYS.length + ' permission keys still exist across the tab and its map', missing.length === 0, missing.join(', '));

// ...and PER TYPE, which is the assertion that matters. "The key exists somewhere"
// passes while a type quietly loses it -- measured: dropping allowEnlargePerms
// from the `list` entry left the guard green, because `table` still mentions it.
// This inventory was taken from the branch chain the map replaced, by expanding
// the shared row lists each arm referenced by name.
const PERMS_BY_TYPE = {
  calendar:    ['allowAddRowPerms', 'allowCopyPerms', 'allowCreateRecordPerms', 'allowDeletePerms', 'allowDragEditPerms', 'allowOpenRecordPerms'],
  chart:       ['statJumpPerms'],   // T2169: the Progress bar's go-to-page (the maintainer 2026-11-11, "jak w stat tile")
  gallery:     ['allowEnlargePerms'],
  grid:        ['allowAddRowPerms', 'allowBulkEditPerms', 'allowCopyPerms', 'allowCreateRecordPerms', 'allowDeletePerms', 'allowEnlargePerms', 'allowExportPerms', 'allowFillHandlePerms', 'allowImportPerms', 'allowPublicLinkPerms', 'allowUserGroupingPerms', 'allowUserResizeColumnsPerms', 'allowUserRowHeightPerms', 'allowUserSearchPerms', 'allowUserSortPerms', 'pdfPerms', 'showFooterPerms', 'userFilterButtonPerms'],
  image:       [],
  kanban:      ['allowCollapsePerms', 'allowDragPerms', 'allowEnlargePerms', 'allowSortPerms', 'allowUserGroupingPerms', 'allowUserSearchPerms', 'userFilterButtonPerms'],
  list:        ['allowAddRowPerms', 'allowCopyPerms', 'allowCreateRecordPerms', 'allowDeletePerms', 'allowEnlargePerms', 'allowUserGroupingPerms', 'allowUserSearchPerms', 'allowUserSortPerms', 'userFilterButtonPerms'],
  map:         ['allowDragEditPerms', 'allowOpenRecordPerms'],   // T2027: "Reorder stops" per role (the maintainer 2026-10-24)
  matrix:      ['allowOpenRecordPerms'],
  pivot:       ['allowExportPerms', 'pdfPerms'],
  scanner:     ['allowOpenRecordPerms'],
  scheduler:   ['allowOpenRecordPerms'],
  stat:        ['onClickPerms', 'statJumpPerms'],
  table:       ['allowAddRowPerms', 'allowBulkEditPerms', 'allowCopyPerms', 'allowCreateRecordPerms', 'allowDeletePerms', 'allowEnlargePerms', 'allowExportPerms', 'allowFillHandlePerms', 'allowImportPerms', 'allowPublicLinkPerms', 'allowUserGroupingPerms', 'allowUserResizeColumnsPerms', 'allowUserRowHeightPerms', 'allowUserSearchPerms', 'allowUserSortPerms', 'pdfPerms', 'showFooterPerms', 'userFilterButtonPerms'],
  timeline:    ['allowAddRowPerms', 'allowCreateRecordPerms', 'allowDragEditPerms', 'allowOpenRecordPerms'],
  timer:       ['allowOpenRecordPerms'],
  tree:        ['allowOpenRecordPerms', 'allowUserRowHeightPerms', 'allowUserSearchPerms'],
};
// The row lists an entry reaches through ctx, expanded the way its ops() closure
// does. Kept beside the inventory: both describe the same vocabulary, and a list
// that grows a key has to be edited here too or the comparison silently narrows.
const LIST_PERMS = {
  ua: ['allowUserSearchPerms', 'allowUserRowHeightPerms', 'allowUserResizeColumnsPerms', 'allowUserSortPerms',
       'userFilterButtonPerms', 'allowUserGroupingPerms', 'allowFillHandlePerms', 'showFooterPerms',
       'allowImportPerms', 'allowExportPerms', 'pdfPerms'],
  VIEWER_ROWS: ['allowUserSearchPerms', 'allowUserSortPerms', 'userFilterButtonPerms', 'allowUserGroupingPerms'],
  ROW_OPS: ['allowAddRowPerms', 'allowCreateRecordPerms', 'allowCopyPerms', 'allowDeletePerms'],
  BULK_EDIT_OP: ['allowBulkEditPerms'],
  PUBLIC_LINK_OP: ['allowPublicLinkPerms'],
  STAT_OPS: ['onClickPerms', 'statJumpPerms'],
  STAT_JUMP_OP: ['statJumpPerms'],   // T2169: the stat tile's go-to-page row alone (Progress bar)
  treeUserRows: ['allowUserSearchPerms', 'allowUserRowHeightPerms'],
};
const VR_PERMS = { 'VR.search': 'allowUserSearchPerms', 'VR.sort': 'allowUserSortPerms',
                   'VR.filter': 'userFilterButtonPerms', 'VR.group': 'allowUserGroupingPerms' };

// The text of one top-level entry, by brace matching -- a regex cannot find the
// end of an entry that contains objects, arrows and nested arrays.
function entryText(src, name) {
  const re = new RegExp('(?:^|\\n)  ' + name + ':\\s*(\\[|INSTRUMENT_VIEW\\()');
  const m = re.exec(src);
  if (!m) return '';
  let i = m.index + m[0].length - 1, depth = 0;
  const open = m[1] === '[' ? '[' : '(', close = m[1] === '[' ? ']' : ')';
  for (let j = i; j < src.length; j++) {
    if (src[j] === open) depth++;
    else if (src[j] === close) { depth--; if (depth === 0) return src.slice(i, j + 1); }
  }
  return src.slice(i);
}
// An entry may be a FACTORY CALL (the five instrument views share one shape), and
// the call site carries only the words -- the perms live in the factory's body.
function permsOf(name) {
  let text = entryText(spec, name);
  const fac = new RegExp('(?:^|\\n)  ' + name + ':\\s*([A-Z_][A-Z_0-9]*)\\(').exec(spec);
  if (fac) {
    const def = new RegExp('const ' + fac[1] + ' = \\([^)]*\\) => (\\[[\\s\\S]*?\\n\\];)').exec(spec);
    if (def) text = def[1];
  }
  if (!text) {                                   // an alias: `X.name = X.other`
    const al = new RegExp('INTERACTIONS_BY_VIEW\\.' + name + '\\s*=\\s*INTERACTIONS_BY_(?:VIEW|WIDGET)\\.([a-z_]+)').exec(spec);
    if (al) return permsOf(al[1]);
    return null;
  }
  const out = new Set();
  for (const m of text.matchAll(/perms:\s*'([A-Za-z]+)'/g)) out.add(m[1]);
  for (const [list, keys] of Object.entries(LIST_PERMS)) {
    if (new RegExp('ctx\\.' + list + '\\b').test(text)) keys.forEach(k => out.add(k));
  }
  for (const [ref, key] of Object.entries(VR_PERMS)) {
    if (text.includes('ctx.' + ref)) out.add(key);
  }
  // The two arms that take a SLICE of a shared list keep only what they take.
  if (/allowExport'\s*\|\|\s*r\.key === 'pdf'/.test(text)) {
    LIST_PERMS.ua.forEach(k => out.delete(k));
    out.add('allowExportPerms'); out.add('pdfPerms');
  }
  if (/ROW_OPS\.slice\(0, 2\)/.test(text)) { out.delete('allowCopyPerms'); out.delete('allowDeletePerms'); }
  return [...out].sort();
}
let permBad = 0;
for (const [type, expected] of Object.entries(PERMS_BY_TYPE)) {
  const got = permsOf(type);
  const same = got && got.length === expected.length && got.every((k, i) => k === expected[i]);
  if (!same) { permBad++; ok('per-type permissions: ' + type, false, 'expected ' + JSON.stringify(expected) + ' got ' + JSON.stringify(got)); }
}
ok('every type keeps exactly the permission keys its old arm carried', permBad === 0, permBad + ' type(s) differ');

// ── 1b. every operation toggle has a role axis (T1751) ──────────────────
// The map has two shapes that switch an operation on: `openRecord`, which has
// carried a `perms` key since T244, and `toggle`, which had NO role axis at all
// until T1751. Which shape an operation was written in was an accident of who
// added it -- the table's "Open record details" and the kanban's "Open record on
// card click" are the SAME operation read through the SAME allowEnlargePerms at
// runtime, and only the first could ever be narrowed to a role. That is the
// worst way for a permission to be missing: the gate exists, it is read on every
// render, and nothing can set it, so the panel and the runtime look consistent
// while the setting is unreachable.
//
// So: a toggle that names an op key names a perms key, or it is listed here WITH
// ITS REASON. The exemption list is the conversation this guard exists to force;
// it is not a backlog, and a key parked in it has to be defensible in one line.
const TOGGLE_PERMS_EXEMPT = {
  clickToRecords: 'chart drill-down: opens the records the widget\'s own filters already gate',
};
// Scan the CODE, not the prose: the header documents both shapes as
// `{ toggle: {...} }`, and an ellipsis inside a comment is a row with no key.
const specCode = spec.replace(/^\s*\/\/.*$/gm, '');
const toggleBodies = [];
for (const m of specCode.matchAll(/\{\s*toggle:\s*(\{[^{}]*\}|[A-Z_][A-Z_0-9]*)\s*\}/g)) {
  let body = m[1];
  if (!body.startsWith('{')) {                       // a named constant: read its definition
    const def = new RegExp('const ' + body + ' = (\\{[^{}]*\\});').exec(specCode);
    body = def ? def[1] : '';
  }
  toggleBodies.push(body);
}
ok('the toggle scan found the rows it is meant to police', toggleBodies.length >= 8,
   toggleBodies.length + ' toggle row(s) matched');
const gaps = toggleBodies
  .map(b => ({ key: (/key:\s*'([A-Za-z]+)'/.exec(b) || [])[1] || '(no key)', perms: /perms:\s*'/.test(b) }))
  .filter(r => !r.perms && !TOGGLE_PERMS_EXEMPT[r.key])
  .map(r => r.key);
ok('every operation toggle names a perms key (or a written exemption)', gaps.length === 0,
   'no role axis on: ' + gaps.join(', '));
// The other shape must not lose the axis it already has.
const orGaps = [...specCode.matchAll(/openRecord:\s*\{([^{}]*)\}/g)]
  .map(m => m[1]).filter(b => !/perms:\s*'/.test(b));
ok('every openRecord row keeps its perms key', orGaps.length === 0, orGaps.join(' | '));

// T2355: a BY_WIDGET entry wins over the BY_VIEW one of the same name, so it has to
// spread it -- otherwise every row of the view entry silently disappears from the
// panel while the per-type check above stays green (that is how the scanner lost
// its layout picker).
const widgetBlock = (spec.match(/export const INTERACTIONS_BY_WIDGET = \{[\s\S]*?\n\};/) || [''])[0];
const viewNames = new Set([...((spec.match(/export const INTERACTIONS_BY_VIEW = \{[\s\S]*?\n\};/) || [''])[0]).matchAll(/^  ([a-z_]+):/gm)].map((m) => m[1]));
const shadowing = [...widgetBlock.matchAll(/^  ([a-z_]+):/gm)].map((m) => m[1])
  .filter((t) => viewNames.has(t) && !widgetBlock.includes('...INTERACTIONS_BY_VIEW.' + t));
ok('a widget entry never hides the view entry of the same name', widgetBlock && shadowing.length === 0, shadowing.join(', '));

// ── 2. rail offers  <->  map can draw ─────────────────────────────────────────
const navBlock = (panel.match(/NAV_VIEW_ITEMS\s*=\s*\{[\s\S]*?\n\};/) || [''])[0];
const offering = [];
for (const line of navBlock.split('\n')) {
  const m = line.match(/^\s+([a-z_]+)\s*:/);
  if (m && line.includes("'interactions'")) offering.push(m[1]);
}
ok('the rail offers Interactions to somebody', offering.length > 0, navBlock.slice(0, 120));

// Which types the map can draw: literal keys plus the aliases assigned after it.
const mapBlock = (spec.match(/export const INTERACTIONS_BY_VIEW = \{[\s\S]*?\n\};/) || [''])[0];
const drawable = new Set();
for (const m of mapBlock.matchAll(/^  ([a-z_]+):/gm)) drawable.add(m[1]);
for (const m of spec.matchAll(/INTERACTIONS_BY_VIEW\.([a-z_]+)\s*=/g)) drawable.add(m[1]);
const cannot = offering.filter(t => !drawable.has(t));
ok('every view type whose rail offers Interactions has an entry', cannot.length === 0,
   'offered but not drawable: ' + cannot.join(', '));

// The reverse is NOT an error: a standalone widget type (map, scanner, timer,
// image, stat) has an entry without appearing in the per-VIEW rail at all.
ok('the map covers the standalone widget types too',
   ['map', 'scanner', 'timer', 'image'].every(t => drawable.has(t)),
   [...drawable].sort().join(' '));

// ── 3. the lookup cannot be walked off the prototype ──────────────────────────
// viewType is a string out of a saved config, so a bare `map[key]` answers
// `INTERACTIONS_BY_VIEW['constructor']` with something off Object.prototype. The
// old chain compared strings and could not have this hole; the map can, and the
// guard is the price of the map. (Convention shared with T1476's displayCfgFor.)
ok('interactionsFor guards against prototype keys',
   /Object\.prototype\.hasOwnProperty\.call/.test(spec), 'no hasOwnProperty guard');
ok('...and has an explicit default rather than returning undefined',
   /INTERACTIONS_DEFAULT/.test(spec) && /\|\|\s*INTERACTIONS_DEFAULT/.test(spec), 'no explicit default');

// ── 4. the chain is really gone ───────────────────────────────────────────────
const arms = (tab.match(/if\s*\(\s*vt\s*===/g) || []).length;
ok('no view-type branch chain survives in the tab', arms === 0, arms + ' arm(s) left');

console.log('\n=== ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
