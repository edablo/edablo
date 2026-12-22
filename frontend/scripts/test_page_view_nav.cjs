#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_page_view_nav.cjs (T1621)
 *
 * The PAGE rail's half of the pair. A data widget on a page assembles its rail
 * from `NAV_DATA_SHARED + NAV_VIEW_ITEMS[editView.type] + NAV_DATA_ACCESS`
 * (WidgetConfigPanel.jsx) -- it never reads `NAV_AVAILABLE`, which is the
 * standalone-widget map. Two lists, one set of renderers, and every drift so far
 * has gone the same way: a chapter the renderer honours that the rail withholds,
 * so the layer works at runtime while its only editor is unreachable.
 *
 * WHY THIS FILE EXISTS. T1576 and T1605 built exactly this guard -- for the
 * LINKED rail (test_linked_view_nav.cjs). The page rail had none, so when T1621
 * found `kanban.sort` missing here it was found BY HAND, at the end of a ticket
 * about the other rail. The machinery is shared (lib/viewNavModel.cjs) rather
 * than copied, so a fix to one rail's check cannot fail to reach the other's.
 *
 * Source assertions, not behaviour: what rots is the agreement between two
 * files, and it rots in silence. The browser proof belongs on the ticket.
 *
 * NOT the same question as its neighbours, and worth saying so because there are
 * three of them: `test_chapter_dispatch.cjs` and `test_sort_chapter.cjs` ask
 * whether an OFFERED chapter reaches an editor that writes the key the renderer
 * reads (the pairing). This one asks whether the chapter is offered AT ALL. A
 * rail can pass every pairing check while withholding the chapter entirely --
 * that is precisely the state kanban was in.
 */
'use strict';
const R  = require('./gate_report.cjs').makeReport();   // T1606: one reporter; it truncates the ENTRY, never the list
const ok = R.ok;
const { read, parseRailMap, viewRenderers, plannedViewTypes, rendererSrc,
        CHAPTER_KEYS, STRUCTURAL, reverseGaps } = require('./lib/viewNavModel.cjs');

const panel     = read('components/WidgetConfigPanel.jsx');
const renderers = viewRenderers();
const RAIL      = parseRailMap(panel, 'const NAV_VIEW_ITEMS');
const planned   = plannedViewTypes();

// A map that could not be READ must never be reported as a rail that offers
// nothing -- that would turn a broken guard into a clean bill of health.
ok('NAV_VIEW_ITEMS parsed', !!RAIL && Object.keys(RAIL).length > 8, RAIL && Object.keys(RAIL).length);
ok('PLANNED_VIEW_TYPES read from viewTypes.js', !!planned && planned.size > 8, planned && [...planned].join(','));
ok('view renderers resolved from viewRenderers.js', Object.keys(renderers).length > 8, Object.keys(renderers).join(','));

// ── 1. offered by the page picker, with no rail of its own ──────────────────
{
  // `?? ['display']` in the keep-the-tab effect is the fallback a missing entry
  // lands on: one chapter, silently, for a view type a designer can pick.
  const missing = [...planned].filter(t => renderers[t] && !RAIL[t]);
  ok('every page view type has its own NAV_VIEW_ITEMS rail', missing.length === 0,
     "these fall through to `?? ['display']` and can be configured in nothing: " + missing.join(', '));
}

// ── 2. every chapter offered corresponds to something the renderer reads ────
{
  let checked = 0;
  const dead = [], composites = [], noRenderer = [];
  for (const [type, chapters] of Object.entries(RAIL)) {
    const src = rendererSrc(type, renderers);
    // A rail entry for a type with no VIEW renderer is not a defect here:
    // `chart` stopped being a view type at T80 S2 and `pivot` is linked-only
    // (T1031 S4), while both remain standalone WIDGETS. Listed, not asserted --
    // the entry is unreachable from a page view, which is a tidiness question
    // for whoever owns those two, not a promise this rail is breaking.
    if (!src) { noRenderer.push(type); continue; }
    const composed = Object.values(renderers).filter(m => m !== renderers[type])
      .filter(m => new RegExp(`import\\s+${m}\\s+from`).test(src));
    if (composed.length) { composites.push(`${type} -> ${composed.join(', ')}`); continue; }
    for (const ch of chapters) {
      if (STRUCTURAL.has(ch)) continue;
      const pats = CHAPTER_KEYS[ch];
      if (!pats) continue;
      checked++;
      if (!pats.some(re => re.test(src))) dead.push(`${type}.${ch} -- ${renderers[type]} reads none of its keys`);
    }
  }
  ok('the renderer-read rule has a subject', checked > 10, checked + ' (type, chapter) pairs had keys to look for');
  if (composites.length) console.log('      composite view(s), honoured through what they mount: ' + composites.join('; '));
  if (noRenderer.length) console.log('      rail entries with no view renderer (standalone widgets): ' + noRenderer.join(', '));
  console.log('      checked ' + checked + ' rail chapter(s) against the renderer that has to honour them');
  ok('every chapter the page rail offers is read by that view\'s renderer', dead.length === 0, dead.join(' | '));
}

// ── 3. the other direction: a renderer that reads a chapter nobody offers ───
{
  const EXEMPT = {
    // ABSENT ON PURPOSE, each with its reason, so a further exemption cannot
    // arrive by silence. Both are the SAME reason and it is not "this view has
    // no order": it is that something else already decides the order, so a sort
    // chapter would be a second, contradicting authority over one sequence.
    'scheduler.sort': 'blocks sit on TIME; a sort chapter would be a second authority over the same order (T1404)',
    'route.sort':     'the route planner decides the order of the stops; a sort would contradict it (T1373 S4)',
  };
  // STILL OWED, on a ticket -- the list may SHRINK, never grow, and an entry
  // that stops being a gap fails the gate too, so it cannot outlive its subject.
  // EMPTY: `pivot.user_filters` was on it (T1630) and turned out not to be a gap
  // -- see the reachability note below, which is what took it off.
  //
  // AN EMPTY LIST IS NOT BLINDNESS, and the difference is not visible from here:
  // a guard that finds nothing and a guard that looks at nothing print the same
  // thing. Checked by MUTATION whenever this rule changes, and the controls are
  // written down so the next reader can repeat them rather than trust this note:
  //   drop 'sort' from NAV_VIEW_ITEMS.kanban   -> "kanban.sort -- Kanban reads it"
  //   drop 'sort' from VIEW_NAV.gallery        -> the linked guard names gallery.sort
  //   add an entry no page picker can produce  -> "the unreachable entries are still
  //                                               exactly the two known ones"
  // All three were run and all three restore green; a change here that cannot be
  // made red by any of them has stopped measuring something.
  const OWED = {};
  // T1630: ask the reverse question only of view types a PAGE can actually
  // produce -- the same set rule 1 uses. Without this the rule reports entries
  // that exist in the map but cannot be reached from any page picker, and it did:
  // `pivot` was reported as missing `user_filters` for a whole ticket, while a
  // page pivot is the standalone WIDGET (NAV_AVAILABLE.pivot, where T1094 put the
  // chapter and where it is read). A gap nobody can reach is not a gap, and
  // carrying it on the OWED list would have made the guard argue for a change
  // that has no surface.
  const pageRail = Object.fromEntries(Object.entries(RAIL).filter(([t]) => planned.has(t)));
  const { unreachable, owedSeen, stale } = reverseGaps({ rail: pageRail, renderers, exempt: EXEMPT, owed: OWED });
  // ...and say WHICH entries were skipped, so an unreachable one cannot quietly
  // become the norm: this list may only shrink by a type becoming reachable.
  const unreached = Object.keys(RAIL).filter(t => !planned.has(t)).sort();
  console.log('      rail entries no page picker can reach (checked by rule 1, skipped by rule 3): ' + (unreached.join(', ') || 'none'));
  // T2092 (2026-10-30): `chart` left this list -- its dead entry was removed from
  // NAV_VIEW_ITEMS (chart is a standalone widget since T80 S2). `pivot` stays on
  // purpose; WidgetConfigPanel says why (a hand-authored config's fallback rail).
  ok('the unreachable entries are still exactly the one known one (pivot)',
     unreached.join(',') === 'pivot',
     unreached.join(',') + ' -- a NEW unreachable entry means either a picker changed or a map grew an entry nothing can use');
  ok('no NEW gap: the page rail hides nothing beyond what is already owed', unreachable.length === 0, unreachable);
  console.log('      ' + owedSeen.size + ' known gap(s) still owed on the page rail');
  ok('every entry on the owed list is still a real gap', stale.length === 0,
     ['these were fixed or the renderer stopped reading them -- delete them from OWED:', ...stale]);
  for (const [k, why] of Object.entries(EXEMPT)) {
    const [type, ch] = k.split('.');
    ok(`exemption still real: ${k} is absent (${why.slice(0, 60)}…)`,
       !!RAIL[type] && !RAIL[type].includes(ch),
       'the chapter is offered now -- delete the exemption instead of keeping a note that contradicts the code');
  }
}

// ── 4. T1621's own pair: kanban.sort must reach the ARRAY editor ────────────
{
  // The chapter is only worth offering if it writes what Kanban reads --
  // `setupSort`, an array. `SiblingSortCfg` writes `sortFieldId`/`sortDir` for
  // the tree and the matrix, which read exactly that; routing kanban there would
  // be T1463's defect with a new subject (a chapter that saves what nobody
  // reads). The dispatch names its sibling arm explicitly, so the check is that
  // kanban is NOT in it and therefore falls through to the generic SortTab.
  const lines = panel.split('\n');
  const i = lines.findIndex(l => /return <SiblingSortCfg/.test(l));
  const cond = i > 0 ? lines[i - 1] : '';
  ok('the sibling sort CONDITION was found', cond.length > 40, cond.length);
  ok('kanban offers the Sort chapter at all', (RAIL.kanban || []).includes('sort'), RAIL.kanban);
  ok('kanban is NOT routed to SiblingSortCfg -- it reads the ARRAY `setupSort`',
     !/'kanban'|"kanban"/.test(cond), cond.slice(0, 200));
  const kb = rendererSrc('kanban', renderers);
  ok('and the Kanban renderer does read `setupSort`', !!kb && /setupSort/.test(kb));
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
