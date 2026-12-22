#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_linked_view_nav.cjs (T1576)
 *
 * A linked widget's rail is `VIEW_NAV[viewType] || ['display']`. The `||` is the
 * whole problem: a view type the picker OFFERS but the map does not know gets a
 * rail with one chapter, silently. Tree, Scheduler, Matrix and Route map had
 * been offered since T1373 and configurable in a record since never -- no
 * colours, no user filters, no interactions, while all three worked at runtime.
 * Nothing failed; the rail simply had one tab and looked deliberate.
 *
 * TWO DIRECTIONS, because the ticket asks for both and because only the pair
 * says anything:
 *
 *  1. OFFERED WITHOUT A RAIL. Every view type the linked picker can produce must
 *     have its own VIEW_NAV entry. The `|| ['display']` fallback must never be
 *     the answer for a type a designer can actually choose -- that is the defect
 *     itself, not a safety net.
 *
 *  2. A CHAPTER THAT CHANGES NOTHING. A chapter in the rail must correspond to
 *     something the view's RENDERER reads. Copying NAV_AVAILABLE across would
 *     have been the T1463 class written by hand: a tab that opens, saves, and is
 *     never read, because a page widget owns its data source and a linked view
 *     takes it from the host's link. So each config chapter names the keys it
 *     writes, and the renderer -- resolved from viewRenderers.js, not from a
 *     list here -- has to mention them.
 *
 * T1621: the machinery this file grew -- parsing a rail map, resolving renderers,
 * reading the whole widget, and rule 2's reverse direction -- moved to
 * lib/viewNavModel.cjs, because there are TWO rails over the same renderers and
 * the page one had no guard at all (test_page_view_nav.cjs is its half). The
 * rules below are unchanged; only their tools are now shared, so a fix to one
 * rail's check cannot fail to reach the other's.
 *
 * The absences are checked too, in the only way an absence can be: a chapter a
 * renderer clearly reads while the rail does not offer it is reported. That is
 * how `sort` stays honest -- the tree sorts siblings and the matrix orders cards
 * in a cell, so both have it; the scheduler puts blocks on TIME and the route
 * map hands ordering to the planner, so for those two a sort chapter would be a
 * second authority over the same sequence and is absent ON PURPOSE. Those two
 * exemptions are named below with their reason, so that a THIRD one cannot be
 * added by silence.
 */
'use strict';
const R = require('./gate_report.cjs').makeReport();   // T1606: one reporter; it truncates the ENTRY, never the list
const ok = R.ok;

const { read, parseRailMap, viewRenderers, offeredViewTypes, rendererSrc,
        CHAPTER_KEYS, STRUCTURAL, reverseGaps } = require('./lib/viewNavModel.cjs');

// ── the registries, read ───────────────────────────────────────────────
const lnk = read('components/widgetConfig/LinkedWidgetConfig.jsx');
const renderers = viewRenderers();
const VIEW_NAV = parseRailMap(lnk, 'const VIEW_NAV');
ok('VIEW_NAV parsed', VIEW_NAV && Object.keys(VIEW_NAV).length > 8, VIEW_NAV && Object.keys(VIEW_NAV).length);

// every type the linked picker can produce: VIEW_TYPES + LINKED_EXTRA_VIEW_TYPES
const offered = offeredViewTypes();
ok('the offered view types were read from viewTypes.js', offered.size > 8, [...offered].join(','));
ok('view renderers resolved from viewRenderers.js', Object.keys(renderers).length > 8, Object.keys(renderers).join(','));

const srcOf = (type) => rendererSrc(type, renderers);

// ── 1. offered without a rail ───────────────────────────────────────────────
{
  // record_detail and miniatures are not offered by the linked picker's own list
  // -- they are page/record constructs. Only types the picker lists count.
  const missing = [...offered].filter(t => renderers[t] && !VIEW_NAV[t]);
  ok('every offered view type has its own VIEW_NAV rail', missing.length === 0,
     "these fall through to `|| ['display']` and can be configured in nothing: " + missing.join(', '));
}

// ── 2. every chapter offered corresponds to something the renderer reads ────
{
  let checked = 0;
  const dead = [], composites = [];
  for (const [type, chapters] of Object.entries(VIEW_NAV)) {
    const src = srcOf(type);
    if (!src) continue;
    // A COMPOSITE honours its chapters through the view it mounts, not itself:
    // LinkedMasterDetail renders a ListView as its left rail, and the sort,
    // colours and user filters address THAT list. Detected structurally -- it
    // imports another entry of the renderer registry -- so a future composite is
    // covered without being named here.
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
  console.log('      checked ' + checked + ' rail chapter(s) against the renderer that has to honour them');
  ok('every chapter a linked rail offers is read by that view\'s renderer',
     dead.length === 0, dead.join(' | '));
}

// ── 3. the other direction: a renderer that reads a chapter nobody offers ───
{
  const EXEMPT = {
    // ABSENT ON PURPOSE, each with its reason, so a third exemption cannot arrive
    // by silence.
    'scheduler.sort': 'blocks sit on TIME; a sort chapter would be a second authority over the same order (T1404)',
    'route.sort':     'the route planner decides the order of the stops; a sort would contradict it (T1373 S4)',
  };
  // STILL OWED, not accepted -- the list may SHRINK, never grow, and an entry
  // that stops being a gap fails the gate too, so it cannot outlive its subject.
  // EMPTY since T1605 closed all six it was opened with. Five were parity gaps
  // (four `user_filters` plus the gallery's `sort`): the renderer reads the keys
  // and the page rail already offered the chapter, so adding them here was a
  // measurement. The sixth, `kanban.sort`, was a DECISION and was taken -- a
  // kanban column's CARD order has no rival authority the way the scheduler's
  // blocks have time, because COLUMN order is `columnOrder` (T86), a different
  // axis. T1621 then carried that same decision to the page rail.
  const OWED = {};
  const { unreachable, owedSeen, stale } = reverseGaps({ rail: VIEW_NAV, renderers, exempt: EXEMPT, owed: OWED });
  ok('no NEW gap: the linked rail hides nothing the renderer honours', unreachable.length === 0, unreachable);
  console.log('      ' + owedSeen.size + ' known gap(s) still owed on the linked rail');
  ok('every entry on the owed list is still a real gap', stale.length === 0,
     ['these were fixed or the renderer stopped reading them -- delete them from OWED:', ...stale]);
  for (const [k, why] of Object.entries(EXEMPT)) {
    const [type, ch] = k.split('.');
    ok(`exemption still real: ${k} is absent (${why.slice(0, 60)}…)`,
       !!VIEW_NAV[type] && !VIEW_NAV[type].includes(ch),
       'the chapter is offered now -- delete the exemption instead of keeping a note that contradicts the code');
  }
}

// ── 3b. the two chapters honoured centrally, checked centrally ──────────────
// T1751: the KEY LIST moved to utils/roles -- one function with two callers now
// (ViewRouter for a view, InterfaceCanvas for a standalone widget), so the probe
// follows it. The intent is unchanged and is the half worth stating: this chapter
// must be honoured CENTRALLY, never re-implemented per renderer.
ok('ViewRouter is what honours `interactions` for every view type',
   /applyOpRoleGates\(/.test(read('widgets/ViewRouter.jsx'))
   && /allowOpenRecord|openRecord/.test(read('utils/roles.js')),
   'the shared open-record path is gone from the central gate -- interactions is now per renderer and the table above needs the entry back');

// ── 4. the Display chapter falls through to the SHARED map, not to the table ─
ok('the linked Display chapter ends in displayCfgFor, not a hard-coded table',
   /displayCfgFor\(\s*\{\s*isData:\s*true/.test(lnk),
   'the chain fell back to TableDisplayCfg again -- a new view type would get a table config for its own fields');

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
