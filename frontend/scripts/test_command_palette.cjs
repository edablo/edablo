#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_command_palette.cjs (T1535 S1)
 *
 * The Ctrl+K palette's decisions, checked without a DOM. Everything that can be
 * got wrong here is a pure function -- what matches, in what order, which groups
 * survive, where an arrow key goes -- so it is answered in utils/commandPalette.js
 * and pinned here. Same extraction trick as test_levels_chain.cjs: the module is
 * dependency-free on purpose, so this file can eval it.
 *
 * The rules worth a gate are the ones a later edit is likely to "simplify":
 *   * RANKING TIERS. A palette that matches a substring anywhere and stops there
 *     is technically correct and practically useless -- "zle" must put "Zlecenia"
 *     above "Rozliczenia zlecen", or the first Enter goes to the wrong page.
 *   * THE POLISH FOLD. NFD covers seven of the eight diacritics and misses l
 *     (U+0142 has no decomposition). Seven-of-eight is exactly the kind of
 *     almost that gets read as "the ranking is broken".
 *   * RECENT IS NOT SORTED while the query is empty: its order IS its content.
 *   * ARROWS WRAP, and an empty list has NO active row (-1, never 0 -- claiming
 *     a selection that does not exist is how Enter opens something at random).
 */
'use strict';
const fs = require('fs');
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'commandPalette.js'), 'utf8');
const M = new Function(src.replace(/export (const|function)/g, '$1') +
  '\nreturn { matchScore, pageItems, recentEntries, pushRecent, buildSections, flatten, moveActive, RECENT_MAX };')();
const eq = (label, got, exp) => ok(label + '  => ' + JSON.stringify(got),
  JSON.stringify(got) === JSON.stringify(exp), 'expected ' + JSON.stringify(exp));

// -- ranking tiers ----------------------------------------------------------
eq('a prefix of the whole label outranks a prefix of a word inside it',
   [M.matchScore('Zlecenia', 'zle'), M.matchScore('Rozliczenia zlecen', 'zle')], [3, 2]);
eq('a match in the middle of a word is the lowest tier', M.matchScore('Rozliczenia', 'liczen'), 1);
eq('no match is null, not 0 (0 is the empty query, which matches everything)',
   [M.matchScore('Klienci', 'zle'), M.matchScore('Klienci', '')], [null, 0]);
eq('an empty label cannot match a real query', M.matchScore('', 'x'), null);

// -- the Polish fold --------------------------------------------------------
eq('NFD-decomposable diacritics fold', [M.matchScore('Zolw', 'zolw'), M.matchScore('Cwiczenia', 'cwi')], [3, 3]);
ok('...and so does l, which NFD does NOT decompose',
   M.matchScore('Łąka', 'laka') === 3,
   'U+0142 survived the strip -- "laka" no longer finds it, and seven of eight folding reads as broken ranking');

// -- pages come from the menu the SERVER already filtered --------------------
const MENU = [{ label: 'Praca', subsections: [
  { id: 'p1', label: 'Zlecenia', url: '/zlecenia' },
  { id: 'p2', label: 'Rozliczenia zlecen' }] },
  { label: 'Puste', subsections: [] }];
eq('a subsection with no url falls back to its id', M.pageItems(MENU).map(p => p.url), ['/zlecenia', '/p2']);
eq('the section label rides along as context (two pages may share a name)',
   M.pageItems(MENU).map(p => p.context), ['Praca', 'Praca']);
ok('nothing is invented: only what the menu carried',
   M.pageItems([]).length === 0 && M.pageItems(null).length === 0,
   'pageItems produced entries from an empty menu -- the role filter is the SERVER\'s and this must not add to it');

// -- sections: order, and empties dropped -----------------------------------
const REC = [{ url: '/r/1', label: 'Zlecenie 42' }, { url: '/r/2', label: 'Klient X' }];
const ACTS = [{ key: 'action:938', kind: 'action', label: 'New record in Zlecenia',
                context: 'Zlecenia', url: '/zlecenia' }];
eq('with no query, RECENT leads (take-me-back is the likely intent)',
   M.buildSections({ menu: MENU, recent: REC, query: '' }).map(s => s.key), ['recent', 'pages']);
eq('once the user types, what they typed leads',
   M.buildSections({ menu: MENU, recent: REC, query: 'zle' }).map(s => s.key), ['pages', 'recent']);
eq('a section with nothing in it is ABSENT, not empty',
   M.buildSections({ menu: MENU, recent: [], query: 'zle' }).map(s => s.key), ['pages']);
eq('a query nothing answers yields no sections at all',
   M.buildSections({ menu: MENU, recent: REC, query: 'qqqq' }).map(s => s.key), []);
eq('RECENT keeps its own order while the query is empty (its order IS its content)',
   M.buildSections({ menu: MENU, recent: REC, query: '' })[0].items.map(i => i.label),
   ['Zlecenie 42', 'Klient X']);

// -- actions: offered only in answer to a question --------------------------
// An action is a WRITE-shaped offer. On an empty query a list of every table you
// may add to says nothing about what you came to do, and sits there inviting a
// write nobody asked for -- so actions appear only once something is typed. This
// is a decision, not an accident, which is why it is pinned.
eq('no query -> no ACTIONS group at all',
   M.buildSections({ menu: MENU, recent: REC, actions: ACTS, query: '' }).map(s => s.key), ['recent', 'pages']);
eq('a query that matches one -> the group appears, after pages',
   M.buildSections({ menu: MENU, recent: [], actions: ACTS, query: 'zle' }).map(s => s.key), ['pages', 'actions']);
eq('a query nothing answers -> still nothing',
   M.buildSections({ menu: [], recent: [], actions: ACTS, query: 'qqqq' }).map(s => s.key), []);
ok('an action row keeps whatever the caller worded it as (this module knows no language)',
   M.buildSections({ menu: [], recent: [], actions: ACTS, query: 'zle' })[0].items[0].label === 'New record in Zlecenia');

// -- the recent list --------------------------------------------------------
eq('a revisit MOVES the entry to the front instead of adding a twin',
   M.pushRecent([{ url: '/a', label: 'A' }, { url: '/b', label: 'B' }], { url: '/b', label: 'B2' }).map(r => r.url),
   ['/b', '/a']);
ok('the list is capped', M.pushRecent(
     Array.from({ length: M.RECENT_MAX + 4 }, (_, i) => ({ url: '/u' + i, label: 'U' + i })),
     { url: '/new', label: 'N' }).length === M.RECENT_MAX);
eq('an entry with no url or no label is refused rather than stored half-formed',
   M.pushRecent([{ url: '/a', label: 'A' }], { url: '/b' }).map(r => r.url), ['/a']);
eq('junk in the stored list is dropped on read, not rendered', M.recentEntries([null, 5, { url: '/a' }, { url: '/b', label: 'B' }]).length, 1);

// -- keyboard ---------------------------------------------------------------
const FLAT = M.flatten(M.buildSections({ menu: MENU, recent: REC, query: '' }));
ok('flatten walks sections in RENDER order, as one sequence', FLAT.length === 4 && FLAT[0].section === 'recent' && FLAT[2].section === 'pages', FLAT.map(f => f.section));
eq('arrows wrap in both directions', [M.moveActive(3, 2, 1), M.moveActive(3, 0, -1)], [0, 2]);
eq('the first Down from nothing selects the FIRST row, the first Up the last', [M.moveActive(3, -1, 1), M.moveActive(3, -1, -1)], [0, 2]);
ok('an empty list has NO active row', M.moveActive(0, 0, 1) === -1,
   'returned an index into a list with nothing in it -- Enter would open whatever happened to be there');

// -- the tiebreak is INJECTED, and production must inject the shared collator --
// The module cannot import it (dependency-free, so this gate can eval it), which
// means the one thing a source check must confirm is that the CALLER passes it.
// Without this, dropping the argument would leave every ranked list silently
// unordered-but-plausible, and no test of the module itself could tell.
{
  const hook = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'globalSearch', 'usePalette.js'), 'utf8');
  ok('usePalette passes the shared collator into buildSections',
     /compare:\s*collatorCompare/.test(hook) && /from '\.\.\/\.\.\/utils\/sortingFns'/.test(hook),
     'the palette ranks labels with no collation -- l-with-stroke and o-with-stroke file after Z');
  const mod = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'commandPalette.js'), 'utf8');
  ok('...and the module itself still imports NOTHING (the gate evals it)',
     !/^\s*import\s/m.test(mod), 'commandPalette.js grew an import -- this gate can no longer read it');
  eq('with no comparator, equal scores keep the menu order (honest "unsorted")',
     M.buildSections({ menu: [{ label: 'S', subsections: [
        { id: 'b', label: 'Beta' }, { id: 'a', label: 'Alfa' }] }], query: '' })[0].items.map(i => i.label),
     ['Beta', 'Alfa']);
  eq('with one, it decides the tie',
     M.buildSections({ menu: [{ label: 'S', subsections: [
        { id: 'b', label: 'Beta' }, { id: 'a', label: 'Alfa' }] }], query: '',
        compare: (x, y) => String(x).localeCompare(String(y)) })[0].items.map(i => i.label),
     ['Alfa', 'Beta']);
}

// -- the keys test_i18n_locales CANNOT see -------------------------------------
// Both `palette.<section>` and `shortcuts.<row>` are built by concatenation, and
// that gate reports such keys as "not checkable from source" -- it counted 14 of
// them. A missing one renders the raw key on screen ("shortcuts.undo") and
// nothing says so, so the two lists are checked HERE, against every locale,
// derived from the code that produces them rather than from a copy.
{
  const LOC = path.join(__dirname, '..', 'src', 'i18n', 'locales');
  const locales = fs.readdirSync(LOC).filter(d => fs.statSync(path.join(LOC, d)).isDirectory());
  ok('the locale set was read from disk', locales.length >= 5, locales.join(','));

  // Section keys: every group buildSections can emit, over inputs that force
  // each one to appear -- not a hand-written list that could drift from it.
  const secKeys = new Set();
  for (const q of ['', 'zle'])
    for (const sec of M.buildSections({ menu: MENU, recent: REC, actions: ACTS, query: q })) secKeys.add(sec.key);
  ok('every section buildSections can emit was collected', secKeys.size >= 2, [...secKeys].join(','));

  // Row ids: read out of ShortcutsModal's own ROWS table.
  const modal = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'ShortcutsModal.jsx'), 'utf8');
  const rowsBlock = (modal.match(/const ROWS = \[[\s\S]*?\n\];/) || [''])[0];
  const rowIds = [...rowsBlock.matchAll(/id:\s*'([a-z]+)'/g)].map(m => m[1]);
  ok('the shortcut rows were read from ShortcutsModal', rowIds.length >= 6, rowIds.join(','));
  const extra = ['title', 'dismiss', 'note', 'mod'];   // used by name, so the i18n gate DOES see these

  // T1535 S3: ROW keys, which are a THIRD kind this gate did not cover. A section
  // key is `palette.<sec.key>`; a row label is written in usePalette.js, some
  // plainly (`t('palette.newRecordIn')`) and some by CONCATENATION
  // (`t('palette.switchTo' + (x ? 'Designer' : 'Live'))`). The second shape is
  // invisible to test_i18n_locales for the same reason the section keys are, and
  // it was invisible HERE too -- so `palette.newRecordIn` has been unguarded
  // since S2. Derived from the hook's source, like the shortcut rows above, not
  // from a list that would drift the day someone adds a row.
  const hook = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'globalSearch', 'usePalette.js'), 'utf8');
  // A PLAIN key ends the argument: the quote is followed by `)` or `,`. Without
  // that anchor the base of a concatenated key ("palette.switchTo") matched too,
  // and the gate then demanded a translation for a key nothing renders.
  const rowKeys = new Set([...hook.matchAll(/t\('palette\.([A-Za-z]+)'\s*[),]/g)].map(m => m[1]));
  // No branch for ASSEMBLED keys, deliberately: a key built by concatenation
  // reaches test_i18n_locales as its base ("palette.switchTo"), which nothing
  // translates, so that gate reports a missing EN entry for a key that never
  // renders. Measured while writing this row. Row labels are therefore written
  // as whole literals, and the anchored match above is all that is needed.
  ok('the palette row keys were read from usePalette.js', rowKeys.size >= 3, [...rowKeys].join(','));

  const missing = [];
  for (const loc of locales) {
    let d = {};
    try { d = JSON.parse(fs.readFileSync(path.join(LOC, loc, 'common.json'), 'utf8')); } catch { d = null; }
    if (!d) { missing.push(loc + ': common.json unreadable'); continue; }
    for (const k of [...secKeys, ...rowKeys]) if (!d.palette || d.palette[k] === undefined) missing.push(loc + ': palette.' + k);
    for (const k of [...rowIds, ...extra]) if (!d.shortcuts || d.shortcuts[k] === undefined) missing.push(loc + ': shortcuts.' + k);
  }
  ok('every COMPUTED palette key exists in every locale', missing.length === 0, missing);
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
