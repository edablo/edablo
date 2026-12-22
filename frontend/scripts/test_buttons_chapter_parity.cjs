// SPDX-License-Identifier: AGPL-3.0-or-later
// test_buttons_chapter_parity.cjs — T1446
//
// ONE OF FOUR, AND THE FAMILY HAS A GATE NOW: this file pins its own pair; the
// CLASS (a rail offering a chapter the editor cannot render) is checked by
// frontend/scripts/test_chapter_dispatch.cjs, which derives both sides from the
// registries instead of naming pairs. Kept rather than absorbed because it also
// checks the RENDERER side, which the class gate does not look at (T1599).
//
// A widget that offers the Buttons chapter must also RENDER the strip, and a
// widget that renders it must offer the chapter. Either half alone is a defect
// with a name in this repo: a chapter with no renderer is T1439's "control that
// saves into the void", a renderer with no chapter is a feature nobody can
// reach.
//
// The four instruments here (scheduler, matrix, map, timer) had neither, and
// nothing recorded whether that was a decision or an oversight -- scanner,
// calculator and alerts carry an explicit "decision: NO" line, so the pattern
// existed and these four were simply missing from it. The maintainer decided on
// 2026-09-06 that all four get the strip.
//
// The rule this pins is the PAIRING, not the list: adding a fifth widget to
// NAV_AVAILABLE without the three lines of glue turns it red.
//
// Run: node frontend/scripts/test_buttons_chapter_parity.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const nav = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'navConfig.jsx'), 'utf8');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// Which widget TYPE maps to which renderer file. Only the types that have one:
// section_header and text are chrome, not row-listing widgets.
const RENDERER = {
  table: 'widgets/Table/index.jsx', tree: 'widgets/Tree/index.jsx',
  scheduler: 'widgets/Scheduler/index.jsx', matrix: 'widgets/Matrix/index.jsx',
  map: 'widgets/RouteMap/index.jsx', timer: 'widgets/Timer/index.jsx',
  master_detail: null,   // composes other widgets; the strip belongs to the ones inside
};

// ── 1. read NAV_AVAILABLE out of the source, per type
const rows = {};
for (const m of nav.matchAll(/^\s{2}(\w+):\s*\[([^\]]*)\]/gm)) {
  rows[m[1]] = m[2].split(',').map((x) => x.trim().replace(/^'|'$/g, ''));
}
ok(Object.keys(rows).length > 8, `NAV_AVAILABLE parsed (${Object.keys(rows).length} widget types)`);

// ── 2. The maintainer's decision, as four literal expectations
for (const t of ['scheduler', 'matrix', 'map', 'timer']) {
  ok(rows[t] && rows[t].includes('buttons'), `${t} offers the Buttons chapter (the maintainer, 2026-09-06)`);
}

// ── 3. THE pairing: chapter <-> renderer, in both directions
for (const [type, file] of Object.entries(RENDERER)) {
  if (!file) continue;
  const p = path.join(SRC, file);
  if (!fs.existsSync(p)) { fails.push(`${file} exists`); continue; }
  pass++;
  const src = fs.readFileSync(p, 'utf8');
  const offers = !!(rows[type] && rows[type].includes('buttons'));
  const renders = /<WidgetActionButtons/.test(src);
  ok(offers === renders,
     `${type}: chapter offered=${offers}, strip rendered=${renders} -- ` +
     (offers ? 'a chapter that saves into nothing (T1439 class)' : 'a strip nobody can configure'));
  if (!renders) continue;
  // the three lines of glue, each of which silently disables the strip if missing
  ok(/import WidgetActionButtons, \{ widgetActionButtons \}/.test(src), `${type} imports both the component and the filter`);
  // KL-698 bites only where the default reaches a dependency array: a fresh []
  // every render restarts the effect that reads it. So the assertion asks the
  // question that matters instead of demanding one spelling everywhere --
  // widgets/Table/index.jsx has carried `buttons = []` since T1388 and never put
  // it in a deps array, so it is not a defect and pretending otherwise would
  // make this gate cry wolf on its first run.
  const inDeps = new RegExp('\\[[^\\]]*\\bbuttons\\b[^\\]]*\\]').test(src.replace(/buttons = (?:EMPTY_LIST|\[\])/g, ''));
  ok(/buttons = EMPTY_LIST/.test(src) || !inDeps,
     `${type}: buttons default is stable, or never reaches a dependency array (KL-698)`);
  ok(/const actionButtons = widgetActionButtons\(buttons\)/.test(src), `${type} filters through widgetActionButtons (record-only kinds dropped)`);
  // the gate that hides it: rendering only when hasHeader is true would swallow
  // the strip on a widget with no title -- which is most of them on a dense page
  ok(/\(hasHeader \|\| actionButtons\.length > 0/.test(src) || /actionButtons\.length > 0 \|\|/.test(src),
     `${type} shows the strip even with no title`);
}

// ── 4. the three that deliberately have NO buttons keep saying so. This is the
// line that stopped the next audit from re-filing them, so it is worth pinning.
// The note has to be about BUTTONS and it has to be on THIS widget's entry.
// First draft asked only whether the word "decision" appeared within 400
// characters -- and passed on a control that deleted the note entirely, because
// the NEXT widget's note was inside the window. It also would have passed today
// on all three: every existing note there is about user_filters or data
// chapters, and not one of them mentions buttons. The looser assertion said
// "documented" about a silence.
for (const t of ['scanner', 'calculator', 'alerts', 'wizard']) {
  ok(rows[t] && !rows[t].includes('buttons'), `${t} still has no Buttons chapter`);
  const at = nav.indexOf(`\n  ${t}:`);
  const nextEntry = nav.slice(at + 3).search(/\n  \w+: *\[/);
  const entry = nav.slice(at, nextEntry > 0 ? at + 3 + nextEntry : at + 1200);
  ok(/T1446/.test(entry) && /buttons/i.test(entry),
     `${t}'s own entry says something about buttons (found: ${/T1446/.test(entry) ? 'note, but not about buttons' : 'no note at all'})`);
}

// ── 5. the id a press sends (T2494): the chapter stores `buttonId`, and the selection bar
// sent `b.id`, so a button made in the setup was refused with "buttonId is required".
{
  const tab = fs.readFileSync(path.join(SRC, 'components/widgetConfig/ButtonsTab.jsx'), 'utf8');
  const bar = fs.readFileSync(path.join(SRC, 'components/table/SelectionActions.jsx'), 'utf8');
  const key = (bar.match(/const buttonKey = (\(b\) => [^;\n]+);/) || [])[1];
  ok(/buttonId: 'btn_'/.test(tab), 'the chapter names a new button in `buttonId`');
  ok(!!key && (0, eval)(key)({ buttonId: 'btn_1' }) === 'btn_1' && (0, eval)(key)({ id: 'old' }) === 'old', 'the selection bar reads `buttonId`, then the older `id`');
  ok(/buttonId: buttonKey\(b\)/.test(bar) && !/\bb\.id\b(?!;)/.test(bar), 'the selection bar sends that id and uses `b.id` nowhere else');
}

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
