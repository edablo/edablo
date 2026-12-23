#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_beta_widgets.cjs
 * T1411: an untested widget is a BETA widget -- badge in the picker, offered and
 * rendered only on the beta channel, released by deleting one line.
 * Run: node frontend/scripts/test_beta_widgets.cjs   (plain node, no framework)
 *
 * These are CONTRACT assertions over the sources, not behaviour: the feature is
 * a flag plus two gates, and what rots is the flag NAME drifting apart from the
 * gates that read it (that is how the T1302 star ended up marking widgets while
 * gating nothing). The behavioural proof is the browser run recorded on T1411.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 160))); };

const reg = read('widgets/registry.js');
const views = read('widgets/viewTypes.js');
const recw = read('widgets/recordWidgets/registry.js');
const picker = read('components/WidgetPickerPanel.jsx');
const canvas = read('components/InterfaceCanvas.jsx');
const rld = read('components/RecordLayoutDesigner.jsx');
// T1509: the THIRD gate. One flag, three surfaces -- the picker refuses to ADD a
// beta type, the tabs bar refuses to OFFER it, and ViewRouter refuses to RENDER it
// and falls back. Only the first two were pinned, and the third is the one a user
// actually sees: it is what stands between 'beta widget on live' and a blank page.
const router = read('widgets/ViewRouter.jsx');
const tabs = read('components/widgetConfig/ViewTabsBar.jsx');
const all = [reg, views, recw, picker, canvas, rld];

// ── the old vocabulary is GONE, everywhere ─────────────────────────────────
ok('no `untested` flag survives anywhere',
   !all.some(s => /\buntested\b/.test(s)),
   all.map((s, i) => (/\buntested\b/.test(s) ? i : '')).join(''));
ok('no UntestedStar component survives', !picker.includes('UntestedStar'));

// ── the widgets the maintainer has not tested carry the flag ────────────────────────
// T1537: 'activity' joins the list -- the stream ships beta until the maintainer has seen
// it on a real page, which is exactly what this flag means.
// T2045 (2026-10-25): 'map' (Route map) released to live by the maintainer's decision.
// T2083 (2026-10-28): 'tree' released to live by the maintainer's decision (northwind BOM tree).
// T2125 (2026-10-31): the last eight released to live by the maintainer's decision -- NO page widget is beta now.
// The mechanism (flag + gates) stays for the next one: adding a beta widget means naming it here.
const EXPECTED = [];
const flagged = (src) => (src.match(/beta:\s*true/g) || []).length;
ok(`${EXPECTED.length} page widgets are marked beta`, flagged(reg) === EXPECTED.length, flagged(reg));
// Counting is not enough on its own: a count matches while the wrong widget carries
// the flag. Name them, so adding a beta widget means editing the list above.
// Scoped to each entry's OWN span rather than a character window: `beta:` sits up
// to 857 chars into an entry, after the inline SVG icon, so a fixed window reports
// four widgets unflagged while they are flagged -- a guard failing for its own
// reason, which is the shape this file already warns about further down.
const entrySpans = (src) => {
  const marks = [...src.matchAll(/\n  (\w+):\s*\{/g)];
  const out = {};
  marks.forEach((m, i) => {
    const end = i + 1 < marks.length ? marks[i + 1].index : src.length;
    out[m[1]] = src.slice(m.index, end);
  });
  return out;
};
const REG_ENTRIES = entrySpans(reg);
for (const t of ['scanner', 'timer', 'calculator', 'wizard', 'scheduler', 'matrix', 'alerts', 'activity'])
  ok(`${t} is released (no beta flag)`, !/beta:\s*true/.test(REG_ENTRIES[t] || 'MISSING'), t);
for (const t of EXPECTED)
  ok(`${t} carries beta:true`, /beta:\s*true/.test(REG_ENTRIES[t] || ''), Object.keys(REG_ENTRIES).length);
ok('timeline view type is released (T2125)', !/timeline[\s\S]{0,120}beta:\s*true/.test(views));
// T1531: this was `flagged(recw) === 1` and it broke the moment a SECOND record
// widget went beta -- a count assertion fails on a correct change and says nothing
// about which widget is flagged, which is the very trap the page-widget check
// three lines up was rewritten to avoid. Named list, same reason: adding a beta
// record widget now means editing this line, on purpose.
// T2556 (2026-12-23): `signature` and `stages` released to live by the maintainer's decision -- none left.
const RECORD_BETA = [];
const RECW_ENTRIES = entrySpans(recw);
for (const t of RECORD_BETA)
  ok(`the ${t} record widget is marked beta`, /beta:\s*true/.test(RECW_ENTRIES[t] || ''), Object.keys(RECW_ENTRIES));
ok('no record widget is marked beta by accident', flagged(recw) === RECORD_BETA.length, flagged(recw));

// ── the PICKER gates on the channel, both lists ────────────────────────────
ok('picker reads the release channel', /useDbHealth/.test(picker) && /channel === 'beta'/.test(picker));
ok('picker defines one offerable rule', /const offerable\s*=/.test(picker));
// T1526: the two lists became ONE alphabetical list built in a single useMemo, so the
// gate is now a guard clause per source rather than a .filter() chain. Scope the checks
// to that block -- a bare /PLANNED_VIEW_TYPES\.filter\(offerable\)/ over the whole file
// now matches the line that names the standalone twins, which gates NOTHING: that is a
// guard passing for the wrong reason, which is worse than a guard that fails.
const itemsBlock = (picker.match(/const items = useMemo\([\s\S]*?\n  \}, \[/) || [''])[0];
ok('the picker builds its list in one place', itemsBlock.length > 200, itemsBlock.length);
ok('view types are gated by offerable', /offerable\(vt\)/.test(itemsBlock));
ok('widget list is gated by offerable', /offerable\(meta\)/.test(itemsBlock));
// T1526: the mark is the beta FLASK now, not the "BETA" pill -- and the star it once
// replaced (T1302) is back in this file meaning something completely different, so
// "beta is not a star" has to be asserted rather than assumed.
// T1441: the mark MOVED out of the picker into components/BetaMark.jsx, because
// the view tabs bar needed the same one and two copies of a glyph drift (T963).
// These assertions follow the component instead of the file it used to live in --
// the contract was always "ONE mark, and it is the flask", not "the picker
// defines it". They now also pin that there is no second definition anywhere.
const mark = read('components/BetaMark.jsx');   // `tabs` (T1509, above) already holds ViewTabsBar
ok('a beta mark exists and carries the hint', /export default function BetaMark/.test(mark) && /BETA_HINT/.test(mark));
ok('the beta mark is the flask', /<FlaskConical/.test(mark), mark.slice(0, 160));
ok('the beta mark is NOT a star', !/<Star/.test(mark), mark.slice(0, 160));
ok('the picker USES the shared mark and does not redefine it',
   /import BetaMark/.test(picker) && !/function BetaMark/.test(picker));
ok('no second BetaMark definition survives anywhere',
   [reg, views, recw, picker, canvas, rld, router, tabs].every((s2) => !/function BetaMark/.test(s2)));

// ── T1441: the DESIGNER is told, on the tab, when a view will not render ───
// T1416 gates the render off the beta channel and falls back to another view --
// correct, and silent: the rail showed "Tree", the canvas drew the Table, the
// config panel edited Tree, and nothing said why. The mark goes on the TAB (where
// the reader is looking) and changes NOTHING about what renders -- rendering the
// beta view for the designer would break Designer parity ("the designer sees what
// the user sees"), which is why the audit asked for a marker and not an exception.
ok('the view tabs bar marks a beta view type', /BetaMark/.test(tabs) && /isBetaViewType/.test(tabs), tabs.slice(0, 80));
ok('...and reads the channel to decide what the mark SAYS', /channel === 'beta'/.test(tabs));
ok('...and names the fallback the user would see instead', /Live shows /.test(tabs));
ok('the tabs bar does NOT change what renders off beta',
   !/isDev/.test(tabs), 'a channel exception here would break Designer parity');
ok('the star in the picker means FAVOURITE', /function StarToggle/.test(picker) && /favourites/i.test(picker));

// ── the CANVAS gates the render, and explains rather than blanks ───────────
ok('canvas reads the release channel', /useDbHealth/.test(canvas) && /onBetaChannel/.test(canvas));
ok('canvas refuses a beta widget off beta', /entry\.beta && !onBetaChannel/.test(canvas));
ok('and says why, instead of rendering nothing', /BetaWidgetNotice/.test(canvas));
ok('the notice names the widget', /label=\{entry\.label\}/.test(canvas));

// ── releasing a widget stays ONE deletion, which is the whole point ────────
// T2556: nothing carries the flag now, so there is no line to pin. What holds instead: the three
// released last are there, whole, and pass the picker's own rule on the live channel.
const { loadModule } = require('./src_module.cjs');
const offeredOnLive = (meta) => !!meta && !!meta.label && !meta.beta;   // `offerable` with onBeta = false
const { WIDGET_PRESETS } = loadModule(path.join(SRC, 'widgets/presets.js'));
const progress = WIDGET_PRESETS.find((p) => p.key === 'progress');
ok('live: the widget picker offers Progress bar, without the flask', offeredOnLive(progress), progress);
ok('no preset is marked beta by accident', WIDGET_PRESETS.every((p) => !p.beta), WIDGET_PRESETS);
for (const [t, label] of [['signature', 'Signature'], ['stages', 'Stages']])
  ok(`live: the + menu of a record card offers ${label}, without the flask`,
     new RegExp(`label: '${label}'`).test(RECW_ENTRIES[t] || '') && !/beta:/.test(RECW_ENTRIES[t]), RECW_ENTRIES[t]);

// ── every beta VIEW TYPE is accounted for, by name ─────────────────────────
// The old assertion was a regex for `timeline ... beta: true`, so the other four
// could have lost their flag and nothing would have said a word. Naming the set
// makes releasing one a deliberate edit HERE as well as in viewTypes -- which is
// the point: releasing to live is a decision, not a diff nobody reads.
const betaTypes = [...views.matchAll(/\{\s*type:\s*'(\w+)'[^}]*beta:\s*true/g)].map(m => m[1]).sort();
// T2045 (2026-10-25): `route` released to live by the maintainer's decision.
// T2083 (2026-10-28): `tree` released to live by the maintainer's decision.
// T2125 (2026-10-31): `timeline`, `scheduler`, `matrix` released to live -- none left.
// T2243 (2026-11-20): `prodtree` (Production tree, linked-only) entered as beta;
// released to live 2026-11-21 on the maintainer's request -- none left again.
const EXPECTED_BETA = [];
ok('the beta view types are exactly the ones we think they are',
   JSON.stringify(betaTypes) === JSON.stringify(EXPECTED_BETA),
   'found: ' + JSON.stringify(betaTypes) + '  expected: ' + JSON.stringify(EXPECTED_BETA)
   + '\n      Released a view type to live? Then this list is out of date too:'
   + '\n      edit EXPECTED_BETA in frontend/scripts/test_beta_widgets.cjs.');

// ── the THIRD gate: ViewRouter does not render a beta view off beta ────────
ok('ViewRouter asks the one question the other two gates ask',
   /isBetaViewType\(/.test(router), 'no isBetaViewType( call in ViewRouter.jsx');
ok('off beta, a beta view is filtered OUT of the visible list',
   /onBetaChannel \? availableViews :/.test(router) && /filter\(\(v\) => !isBetaViewType/.test(router),
   'the visibleViews branch is not in its expected shape');
ok('and an ALREADY-SELECTED beta view falls back instead of blanking',
   /isBetaViewType\(currentView\.type\)/.test(router) && /visibleViews\[0\]/.test(router),
   'the activeView fallback is missing -- a saved beta view would render nothing');

// ── the tabs bar refuses to OFFER a beta type off beta ─────────────────────
ok('the tabs bar reads the channel',
   /useDbHealth/.test(tabs) && /channel === 'beta'/.test(tabs), 'no channel read in ViewTabsBar');
ok('and offers beta types only on beta',
   /onBeta \? types : types\.filter\(\(v\) => !v\.beta\)/.test(tabs),
   'the offered-types filter is not in its expected shape');

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
