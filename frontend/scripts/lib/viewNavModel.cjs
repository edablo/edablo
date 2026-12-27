// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * lib/viewNavModel.cjs (T1621)
 *
 * The two questions a config RAIL has to answer, asked of the registries rather
 * than of a list somebody maintains:
 *   parseRailMap()  -- which chapters does this rail offer per view type?
 *   rendererSrc()   -- what does the view that has to honour them actually read?
 *   reverseGaps()   -- which chapter does a renderer read that its rail withholds?
 *
 * WHY THIS IS A SHARED FILE and not a helper inside one guard. There are TWO
 * rails over the same view types and the same renderers -- `VIEW_NAV` in
 * LinkedWidgetConfig (a view inside a record) and `NAV_VIEW_ITEMS` in
 * WidgetConfigPanel (a view on a page) -- and they have now drifted apart three
 * times in the same direction: T1094 (pivot), T1576 (four types with a
 * one-chapter rail), T1605 (six chapters the renderer honoured and the linked
 * rail did not offer). T1576 built the machinery for the LINKED rail only, so
 * when T1621 found `kanban.sort` missing on the PAGE rail it was found BY HAND,
 * which is exactly the state the guard existed to end. A second copy of this
 * logic would have gone stale on the first change; one copy answers for both.
 *
 * It reads SOURCE, not a running app: what rots here is the agreement between
 * two files, and it rots in silence. Browser proof belongs on the ticket.
 *
 * It is deliberately NOT a parser. The rail maps are hand-written object
 * literals of single-line arrays, and the regexes below assume exactly that; a
 * map rewritten as a computed value returns EMPTY, which every caller must
 * treat as a refusal ("the map could not be read"), never as "the rail offers
 * nothing". `parseRailMap` returns null rather than {} for a name it cannot
 * find, so that distinction survives the call.
 */
'use strict';
const fs   = require('fs');
const path = require('path');

const SRC  = path.join(__dirname, '..', '..', 'src');
const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');

/**
 * The object literal `const <name> = { ... }` as {viewType: [chapterId]}.
 * Returns null when the declaration is not there (a refusal, not an empty rail).
 */
function parseRailMap(src, declName) {
  const i = src.indexOf(declName);
  if (i < 0) return null;
  const open = src.indexOf('{', i);
  let depth = 0, end = -1;
  for (let j = open; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}' && --depth === 0) { end = j; break; }
  }
  if (end < 0) return null;
  const out = {};
  for (const m of src.slice(open, end).matchAll(/^\s{2,}([a-z_]+)\s*:\s*\[([^\]]*)\]/gm))
    out[m[1]] = [...m[2].matchAll(/'([a-z_]+)'/g)].map((x) => x[1]);
  return out;
}

/** view type -> renderer module name, from viewRenderers.js itself. */
function viewRenderers() {
  const vr = read('widgets/viewRenderers.js');
  const out = {};
  for (const m of vr.matchAll(/^\s{2}([a-z_]+):\s*(?:(?:lazyWithReload|lazyPart)\(\(\)\s*=>\s*import\('\.\/([A-Za-z]+)'\)|([A-Za-z]+),)/gm))
    out[m[1]] = m[2] || m[3];
  return out;
}

/** Every view type any picker can produce (both lists in viewTypes.js). */
function offeredViewTypes() {
  return new Set([...read('widgets/viewTypes.js').matchAll(/\{\s*type:\s*'([a-z_]+)'/g)].map((m) => m[1]));
}

/**
 * The types a PAGE picker can produce -- PLANNED_VIEW_TYPES only. The other
 * list, LINKED_EXTRA_VIEW_TYPES, is linked-only ON PURPOSE (master_detail and
 * pivot are standalone WIDGETS on a page, T962/T1031 S4), so a page-rail guard
 * that used the union would demand rails for two types no page picker offers.
 */
function plannedViewTypes() {
  const src = read('widgets/viewTypes.js');
  const i = src.indexOf('PLANNED_VIEW_TYPES = [');
  if (i < 0) return null;
  const end = src.indexOf('\n];', i);
  if (end < 0) return null;
  return new Set([...src.slice(i, end).matchAll(/\{\s*type:\s*'([a-z_]+)'/g)].map((m) => m[1]));
}

/**
 * The WHOLE widget's source, not just its index. A view's config keys are
 * routinely read one file down (Table delegates row ops to TableGrid, the tree
 * keeps its model in treeModel.js), and scoping to index.jsx reported six
 * renderers as reading nothing -- a guard failing for the wrong reason, which is
 * worse than a gap because it teaches you to ignore it.
 */
function rendererSrc(type, renderers) {
  const mod = renderers[type];
  if (!mod) return null;
  const dir = path.join(SRC, 'widgets', mod);
  if (fs.existsSync(dir) && fs.statSync(dir).isDirectory()) {
    let out = '';
    (function walk(d) {
      for (const e of fs.readdirSync(d, { withFileTypes: true })) {
        const p = path.join(d, e.name);
        if (e.isDirectory()) walk(p);
        else if (/\.jsx?$/.test(e.name)) out += fs.readFileSync(p, 'utf8');
      }
    })(dir);
    return out;
  }
  for (const rel of [`widgets/${mod}.jsx`, `widgets/${mod}.js`])
    if (fs.existsSync(path.join(SRC, rel))) return read(rel);
  return null;
}

// What a chapter WRITES, and therefore what a renderer must read. The one
// hand-written table here, and it is about CHAPTERS, not about types -- so it
// does not age when a view type is added, which is the whole point.
const CHAPTER_KEYS = {
  colors:       [/colorRules/],
  user_filters: [/userTabs|allTab|defaultTabId/],
  // T2169: the chart orders CATEGORIES, not rows -- its Sort chapter writes x.sort /
  // x.order (ChartSortCfg), read in Chart/index.jsx as `(x && x.sort)`.
  sort:         [/sortFieldId|sortDir|setupSort/, /\(x && x\.sort\)/],
};

// Chapters that configure the PANEL rather than a renderer key: no runtime
// footprint to look for, so they are exempt by nature, not by exception.
// `interactions` and `grouping` are here for a measured reason, not by taste:
// both are honoured by machinery SHARED by every view (ViewRouter opens the
// record; the table's grouping lives under components/table/), so looking for
// their keys inside a widget directory reported Table, Pivot and
// LinkedMasterDetail as reading nothing.
const STRUCTURAL = new Set(['display', 'view_display', 'columns', 'levels', 'metrics', 'grouping', 'interactions']);

/**
 * Direction 2, shared by both rails: a chapter the RENDERER clearly reads while
 * the rail does not offer it.
 *
 * `exempt` = absent on purpose, each with its reason, so a further exemption
 * cannot arrive by silence. `owed` = known and tracked on a ticket; the list may
 * SHRINK, never grow, and an entry that stops being a gap is reported as stale
 * so the list cannot outlive its subject.
 *
 * Returns {unreachable, owedSeen, stale} -- the caller decides which of the
 * three it asserts on, because a guard's wording belongs with its own rail.
 */
function reverseGaps({ rail, renderers, exempt = {}, owed = {} }) {
  const unreachable = [], owedSeen = new Set();
  for (const [type, mod] of Object.entries(renderers)) {
    const chapters = rail[type];
    if (!chapters) continue;                 // direction 1's subject, not this one
    const src = rendererSrc(type, renderers);
    if (!src) continue;
    for (const [ch, pats] of Object.entries(CHAPTER_KEYS)) {
      if (chapters.includes(ch)) continue;
      if (exempt[`${type}.${ch}`]) continue;
      if (owed[`${type}.${ch}`]) { owedSeen.add(`${type}.${ch}`); continue; }
      // Only a CLEAR read counts here: a loose /\bsort\b/ would flag half the
      // tree, so the reverse direction uses the specific keys only.
      const strict = pats.filter((re) => !/\\b(sort|group)\\b/.test(re.source));
      if (strict.some((re) => re.test(src)))
        unreachable.push(`${type}.${ch} -- ${mod} reads it, the rail does not offer it`);
    }
  }
  const stale = Object.keys(owed).filter((k) => !owedSeen.has(k));
  return { unreachable, owedSeen, stale };
}

module.exports = { SRC, read, parseRailMap, viewRenderers, offeredViewTypes, plannedViewTypes, rendererSrc, CHAPTER_KEYS, STRUCTURAL, reverseGaps };
