// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_saved_filter_sets.cjs (T1536)
 *
 * Personal saved filter sets, guarded on the four properties that would break
 * SILENTLY -- none of them shows up as an error, and three of them look like
 * working software right up until they cost somebody real data or privacy.
 *
 *   1. THE DESIGNER GATE EXISTS AND IS OFF BY DEFAULT. The maintainer's condition, in his
 *      words: "wolalbym zeby to byla decyzja designera czy pozwala na zapis
 *      wlasnych filtrow przy tej tabeli". A default of `true` anywhere turns one
 *      widget's configuration into twenty people's scratch space, and nothing
 *      errors.
 *   2. THE SETS LIVE ON THE ACCOUNT, NOT IN localStorage. The ticket says
 *      "backend, nie LS -- ma przezyc zmiane telefonu na laptop", and localStorage
 *      is the easy shortcut that passes every test on one machine.
 *   3. PERSONAL ENTRIES ARE NEVER MERGED INTO `userTabs`. That array is the
 *      DESIGNER'S config and `onReorderUserTabs` writes it back -- one personal
 *      tab mixed in would be saved into everybody's configuration the first time
 *      a designer dragged a tab. The damage is silent and shared.
 *   4. A SET'S CONDITION FIELDS ARE REQUESTED. These widgets narrow their columns
 *      (T1378); a condition on a column the payload never carried evaluates as
 *      empty and blanks the view with no error at all (T1381 / KL-684).
 *
 * Plus: every widget that renders the bar adopts the feature. A half-adopted
 * toggle is worse than an absent one -- the designer switches it on, and it works
 * in three widgets out of six with nothing saying which.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');
// Comments explain these very rules; a check that reads its own explanation as a
// violation is the same mistake in miniature (it cost three runs on 2026-09-10).
const code = (rel) => read(rel).split(NL).filter((l) => !l.trim().startsWith('//')).join(NL);

// ---- 1. the designer gate ---------------------------------------------------
const inter = code('components/widgetConfig/InteractionsTab.jsx');
ok('the designer gate exists as a row of the EXISTING viewer-toolbar table',
   /savedSets\s*:\s*\{\s*key:'allowSavedFilters'/.test(inter), 'VR entry missing');
ok('...and carries a permKey, so the designer gets the per-role level for free',
   /permKey:'allowSavedFiltersPerms'/.test(inter));
ok('...and is actually rendered (in VIEWER_ROWS, not merely defined)',
   /VIEWER_ROWS\s*=\s*\[[^\]]*VR\.savedSets/.test(inter), inter.match(/VIEWER_ROWS\s*=\s*\[[^\]]*\]/)?.[0]);

// T2541: the Table view builds its own list (`ua`), and the row was missing from it.
ok('...and is in the list of the Table view too',
   /const ua = \[[^\]]*?VR\.savedSets,/.test(inter), 'VR.savedSets is not in `ua`');
ok('...but not offered in a drill list, which has no widget id to keep sets under',
   /ctx\.isDrill && r\.key === 'allowSavedFilters'/.test(code('components/widgetConfig/interactions/index.jsx')));

const WIDGETS = ['Scheduler', 'Matrix', 'Tree', 'Timer', 'RouteMap', 'Timeline'];
for (const w of WIDGETS) {
  const s = code(`widgets/${w}/index.jsx`);
  ok(`${w}: the feature is OFF by default`,
     /allowSavedFilters\s*=\s*false/.test(s), 'no `allowSavedFilters = false` default');
  ok(`${w}: the bar is told about the sets, so the toggle is not half-adopted`,
     /saved=\{saved\}/.test(s) && /\bsaved\b[^=]*\}\s*=\s*useWidgetUserFilters/.test(s.replace(/\n/g, ' ')),
     'the widget must take `saved` from the hook and pass it to the bar');
}

// ---- 2. on the account, not on the machine ---------------------------------
const hook = code('hooks/useSavedFilterSets.js');
ok('the sets are read and written through the per-user prefs store',
   /getUiPrefs\(/.test(hook) && /setUiPref\(/.test(hook));
ok('...and NOT through localStorage / sessionStorage, which would not follow the '
   + 'account to another device',
   !/localStorage|sessionStorage/.test(hook), hook.match(/.*(local|session)Storage.*/)?.[0]);
ok('one key per widget, so saving in one widget cannot rewrite another widget’s sets',
   /KEY_PREFIX\s*\+\s*String\(widgetKey/.test(hook));
ok('a personal tab id is namespaced, so it can never collide with a designer tab '
   + 'id or with the synthetic ‘all’',
   /MINE_PREFIX\s*=\s*'my:'/.test(hook));

// ---- 3. the designer's array is never touched ------------------------------
const uf = code('hooks/useWidgetUserFilters.js');
ok('personal sets are exposed as their OWN list (myTabs), not appended to userTabs',
   /const myTabs = useMemo\(/.test(uf) && !/userTabs\s*,\s*\.\.\.myTabs|\.\.\.myTabs\s*,\s*\.\.\.\(userTabs/.test(uf));
const bar = code('components/UserFilterBar.jsx');
ok('the bar renders the personal group WITHOUT a reorder handler -- the designer’s '
   + 'writer must never receive a personal entry',
   /tabs=\{myTabs\}/.test(bar) && !/tabs=\{myTabs\}[\s\S]{0,200}onReorder=/.test(bar));

// ---- 4. a set's fields are requested ---------------------------------------
ok('a saved set’s condition fields are walked into the requested column list',
   /for \(const s of \(savedSets\.sets \|\| \[\]\)\) conditionFieldIds/.test(uf),
   'saved sets are not in userFilterFieldIds -- their conditions would evaluate empty');

// ---- 5. the bar opens for a widget whose only filters are personal ----------
const wbar = code('components/WidgetUserFilterBar.jsx');
ok('the hook assembles `saved` itself, so a widget adds one name and not three '
   + 'lines -- three of the six sit within three lines of their function-size cap',
   /saved:\s*allowSavedFilters/.test(uf));
ok('the bar opens when the ONLY user filters are the viewer’s own',
   /\|\|\s*!!saved;/.test(wbar), 'switching the feature on would change nothing visible');

console.log('');
console.log(`${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
