// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_settings_tab_address.cjs (T1775)
 *
 * A shortcut that points at a screen which is not there fails SILENTLY, and this
 * one failed in the worst possible place: the modal that had just REFUSED to
 * delete a table offered exactly one way forward, and it opened an empty settings
 * dialog -- no tab selected, no content, no error, nothing in the console. The
 * person reads it as a hung UI, not as a dead address.
 *
 * Two properties, and the second is the one that matters longer:
 *
 *   1. THE SHORTCUT GOES WHERE THE SCREEN ACTUALLY IS. Snapshots live at
 *      /workspace/snapshots (config/systemSections.js and the route in App.jsx).
 *      They were never a tab of SettingsModal.
 *   2. AN UNKNOWN TAB NAME CANNOT BLANK THE MODAL. `edablo:open-settings` carries a
 *      free-form string that nobody validates, and the modal renders explicit
 *      `tab === ...` branches -- so ANY future typo or renamed tab reproduces
 *      exactly this bug. Landing on the first tab is wrong in a way the user can
 *      see and recover from; landing nowhere is not.
 */
const fs = require('fs');
const path = require('path');

const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');
const code = (rel) => read(rel).split(NL).filter((l) => !l.trim().startsWith('//')).join(NL);

// ---- 1. the address ---------------------------------------------------------
const del = code('components/TableDeleteModal.jsx');
const shortcut = (del.match(/const openSnapshots[\s\S]{0,260}?\};/) || [''])[0];
ok('the snapshot shortcut still exists (the refusal must offer a way forward)',
   shortcut.length > 0, 'openSnapshots is gone');
ok('...and navigates to the Snapshots SCREEN, not to a settings tab',
   /\/workspace\/snapshots/.test(shortcut), shortcut);
ok('...and no longer asks SettingsModal for a tab it does not have',
   !/edablo:open-settings/.test(del), shortcut);

// The address must be the one the nav itself uses -- two spellings of a route is
// how this breaks again the day somebody moves the page.
const sections = read('config/systemSections.js');
ok('and that path is the one systemSections publishes for Snapshots',
   /id:\s*'sys_snapshots'[\s\S]{0,160}?url:\s*'\/workspace\/snapshots'/.test(sections),
   'systemSections no longer says /workspace/snapshots');
const app = read('App.jsx');
ok('...and a route actually answers there',
   /path="\/workspace\/snapshots"/.test(app), 'no such route in App.jsx');

// ---- 2. the ratchet ---------------------------------------------------------
const set = code('components/SettingsModal.jsx');
const init = (set.match(/const \[tab, setTab\] = useState\([\s\S]{0,180}?\);/) || [''])[0];
ok('an unknown initialTab falls back to a REAL tab instead of rendering nothing',
   /ALL_TABS\.some\(/.test(init), init || 'the tab initialiser could not be read');
ok('...and the fallback is the first tab, which is what the nav highlights',
   /ALL_TABS\[0\]\.id/.test(init), init);

// CONTROL: the branches this protects are still the explicit kind that can miss.
// If someone makes the content a lookup table, this ratchet stops being needed --
// and this check is where they will be told so.
const branches = (set.match(/tab === '/g) || []).length;
ok('CONTROL: the content is still rendered by explicit tab === branches',
   branches >= 3, 'branches found: ' + branches);
ok('...and every ALL_TABS id has one, so no LISTED tab renders blank either',
   ['account', 'language', 'about'].every((id) => set.includes("tab === '" + id + "'")),
   'a listed tab has no branch');

console.log('');
console.log(`${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
