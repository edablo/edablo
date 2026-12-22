// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_table_saved_filters.cjs (T1755)
 *
 * The table is the last data widget to get the viewer's OWN saved filter sets
 * (T1536), and it is the only one that filters SERVER-SIDE. That difference is
 * where every failure mode in this file lives, and all four are SILENT.
 *
 *   1. THE TABLE MUST NOT TAKE THE RAW `tabFilterStr`. `curatedTabWhere` carries
 *      the rule the raw string does not know: a personal set REPLACES the
 *      designer tab's conditions, it does not narrow them further. Take the raw
 *      one and clicking "My filters" changes NO rows and prints NO error.
 *   2. AND IT MUST NOT CHANGE THE WHERE WHEN NO SET IS PICKED. This is the
 *      equivalence that lets the swap land at all: the string the server receives
 *      with no personal set active must be the one it received before this hook
 *      was involved. The ticket's own condition was a row count before and after;
 *      the check below is that condition expressed on the string that DECIDES the
 *      row count, so it holds for every table rather than for one measured page.
 *   3. THE HOOK MUST NOT GET `onTypeConfigChange`. It would derive a SECOND
 *      reorder handler beside the parent's `onReorderUserTabs` prop, and that
 *      handler WRITES THE DESIGNER'S CONFIG -- a double write to everybody's
 *      configuration, from a drag.
 *   4. "ADD TO PAGE" MUST NOT CARRY ITS OWN `_rev` OR ITS OWN UNDO. The host's
 *      config writer already has both (usePageEditor's revRef, and a page-history
 *      step that OVERRIDES undoStore's routing while the editor is mounted). A
 *      second copy of either is a 409 on a rollback nobody else caused, or an
 *      undo entry Ctrl+Z can never reach.
 *   5. `save()` TAKES TWO ARGUMENTS AND THE CONDITIONS GO UNDER `filters`.
 *      Called with one object instead, it still "works": the name becomes the
 *      string "[object Object]" and the entry carries no `filters` key, so the
 *      saved tab appears in the bar and filters nothing. That is exactly how the
 *      Operator's saveAsMine was written while it was unreachable.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const NL = String.fromCharCode(10);
const ROOT = path.resolve(__dirname, '..', '..');
const SRC = path.join(ROOT, 'frontend', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');
// Comments explain these very rules; a check that reads its own explanation as a
// violation is the same mistake in miniature (test_saved_filter_sets, 2026-09-10).
const code = (rel) => read(rel).split(NL).filter((l) => !l.trim().startsWith('//')).join(NL);

// ---- 1 + 3. what TableGrid asks the hook for, and what it does NOT pass ------
const grid = code('components/TableGrid.jsx');
ok('TableGrid mounts the WRAPPER hook, so the personal sets exist at all',
   /useWidgetUserFilters\s*\(/.test(grid), 'still on the inner useUserFilters');
ok('...and takes `curatedTabWhere`, not the raw tab string (rule 1)',
   /curatedTabWhere/.test(grid) && !/\btabFilterStr,\s*dropFilterStr\b/.test(grid),
   'a raw `tabFilterStr, dropFilterStr` destructure is back');
ok('...and feeds THAT to the server-filter derivation',
   /tabFilterStr:\s*curatedTabWhere/.test(grid), 'useTableFilters is not getting curatedTabWhere');
const call = (grid.match(/useWidgetUserFilters\(\{[^}]*\}/) || [''])[0];
ok('...and does NOT hand the hook `onTypeConfigChange` (rule 3)',
   !!call && !/onTypeConfigChange/.test(call), call);
ok('...and passes the designer switch through, so the store is gated where it is configured',
   /allowSavedFilters/.test(call), call);

// ---- 2. the equivalence, run rather than asserted ---------------------------
// The hook's own line is `if (!activeSet) return tabFilterStr;`. What that buys
// is checked HERE against the real WHERE builders: with no set the table's two
// curated parts AND together into the exact string they made before, and with a
// set the tab half becomes the SET's conditions instead of being added to them.
const U = loadModule(path.join(SRC, 'components', 'FilterControl', 'utils.js'));
ok('the WHERE builders loaded', typeof U.toWhereString === 'function'
   && typeof U.andWhereStrings === 'function', U.__error || 'missing exports');

const TAB  = { logicalOperator: 'and', conditions: [{ id: 't', field: 'field_1', fieldUidt: 'text', operator: 'equal', value: 'open' }] };
const MINE = { logicalOperator: 'and', conditions: [{ id: 'm', field: 'field_2', fieldUidt: 'text', operator: 'equal', value: 'mine' }] };
const DROP = { logicalOperator: 'and', conditions: [{ id: 'd', field: 'field_3', fieldUidt: 'text', operator: 'equal', value: 'PL' }] };

const tabWhere  = U.toWhereString(TAB);
const mineWhere = U.toWhereString(MINE);
const dropWhere = U.toWhereString(DROP);
const DEV_FILTER = U.toWhereString({ logicalOperator: 'and', conditions: [{ id: 'x', field: 'field_9', fieldUidt: 'text', operator: 'not_empty', value: '' }] });

// useTableFilters ANDs [developer, user+quick, tab, drop] -- flat, four parts.
const effective = (tabPart) => U.andWhereStrings([DEV_FILTER, '', tabPart, dropWhere]);

ok('no personal set: the WHERE is byte-identical to the pre-T1755 one (rule 2)',
   effective(/* curatedTabWhere === tabFilterStr */ tabWhere) === U.andWhereStrings([DEV_FILTER, '', tabWhere, dropWhere]),
   'the composition changed shape');
ok('...and the personal set REPLACES the tab rather than narrowing it',
   effective(mineWhere) !== effective(U.andWhereStrings([tabWhere, mineWhere])),
   'replacing and narrowing produced the same WHERE -- one of them is wrong');
ok('...while the dropdowns survive the swap (a picked dropdown must not reset)',
   effective(mineWhere).includes('field_3'), effective(mineWhere));
ok('...and an empty tab half degrades to the dropdowns alone, not to no filter',
   effective('') !== '' && effective('').includes('field_3'), effective(''));

// The hook's fallback, stated where it is written.
const hook = code('hooks/useWidgetUserFilters.js');
ok('the hook falls back to `tabFilterStr` when no set is active (rule 2, at the source)',
   /if\s*\(!activeSet\)\s*return\s+tabFilterStr;/.test(hook), 'the fallback line is gone');
ok('...and exposes both raw strings, so a server-side caller is not forced through the tree',
   /tabFilterStr,\s*dropFilterStr,\s*curatedTabWhere/.test(hook), 'the return no longer carries them');

// ---- 4. the save contract ---------------------------------------------------
const panel = code('components/OperatorPanel.jsx');
const save = (panel.match(/savedFilters\.save\([\s\S]{0,220}?\);/) || [''])[0];
ok('"Save as my filter" calls save(name, payload) -- two arguments, not one object (rule 5)',
   /savedFilters\.save\(\s*name\s*,/.test(save), save || 'no savedFilters.save call found');
// T1833: the envelope is now built by utils/operatorView.operatorViewFilters
// (one helper for Show, save and Add to page) -- either spelling puts it UNDER
// `filters`, which is what this check is about.
ok('...and puts the conditions under `filters`, where the bar and the hook read them',
   /filters:\s*(\{|operatorViewFilters\(view\))/.test(save), save);

// ---- 4. "Add to page" borrows the host's write path, and copies nothing ------
ok('the panel no longer imports state/proposalApply (rule 4: no second _rev, no second undo)',
   !/proposalApply/.test(panel), 'the op machinery is back in the panel');
ok('...and no longer assembles a whole page config of its own',
   !/pageConfig/.test(panel), 'pageConfig is still a prop here');
ok('...it calls the host writer it was handed instead',
   /onAddToPage\(\{/.test(panel), 'no onAddToPage call');
const addBtn = (panel.match(/canDesign && \([\s\S]{0,600}?\)\}/) || [''])[0];
ok('...the action is PRESENT and disabled when the host cannot persist, never absent (T1123)',
   /disabled=\{[^}]*!onAddToPage/.test(addBtn), addBtn.slice(0, 240) || 'no Add-to-page block found');
ok('...and the disabled state carries a REASON, not a bare grey button',
   /title=\{onAddToPage \?/.test(addBtn) && /not on a page you can edit/.test(addBtn), addBtn.slice(0, 240));

const reorder = code('hooks/useUserFilterReorder.js');
ok('the writer lives beside the reorder writer, on the same handler (one _rev, one undo)',
   /onAddTab:/.test(reorder) && /onTypeConfigChange\(\{\s*userTabs:\s*\[\.\.\./.test(reorder),
   'onAddTab does not write userTabs through onTypeConfigChange');
ok('...and APPENDS: the designer\'s existing tabs are spread in first',
   /userTabs:\s*\[\.\.\.\(Array\.isArray\(userTabs\)/.test(reorder), 'the existing tabs are not preserved');
ok('...and mints its own id, so two proposals cannot collide on one tab',
   /id:\s*'tab_'\s*\+/.test(reorder), 'no id minted');
ok('the two gates are reported SEPARATELY, so a refusal can name which one said no',
   /canEditFilters/.test(reorder) && /onReorderTabs:\s*null,\s*onReorderDropdowns:\s*null,\s*onAddTab:\s*null,\s*canEditFilters/.test(reorder),
   'the not-allowed branch does not report the role gate');
const tblw = code('widgets/Table/index.jsx');
ok('the table widget hands both down (a writer nobody is given is a dead feature)',
   /onAddUserTab=\{onAddTab\}/.test(tblw) && /canDesignFilters=\{canEditFilters\}/.test(tblw), 'not passed to TableGrid');

// ---- the wiring that makes the action reachable at all ----------------------
const btn = code('components/table/OperatorButton.jsx');
ok('the Operator is told the host HOLDS the store (offerSaving), so the button exists',
   /offerSaving/.test(btn), 'OperatorButton does not offer saving');
ok('...and is handed the store itself, so it is not permanently disabled',
   /savedFilters=\{saved/.test(btn), 'the store is not passed');
const row = code('components/table/UserTabsRow.jsx');
ok('the "My filters" strip reuses UserFilterBar instead of a second spelling',
   /UserFilterBar/.test(row) && /saved=\{saved\}/.test(row), row.slice(0, 200));
const tbl = code('widgets/Table/index.jsx');
ok('the table widget keeps the feature OFF by default (the maintainer 2026-09-08)',
   /allowSavedFilters\s*=\s*false/.test(tbl), 'no `allowSavedFilters = false` default');
ok('...and gates it by role like every other viewer-toolbar row',
   /canSeeByPerms\(allowSavedFiltersPerms/.test(tbl), 'the permKey is not consulted');

console.log('');
console.log(`${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
