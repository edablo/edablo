#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_chapter_dispatch.cjs (T1599)
 *
 * ONE CLASS, not four cases. A config rail OFFERS a chapter for a type, and the
 * chapter's editor has no arm for that type -- so the designer opens an enabled
 * tab, sets something, the save succeeds, and the renderer never reads it. The
 * control looks alive and gates ZERO (KL-066). Nothing fails anywhere.
 *
 * It has now been found and fixed FOUR times, each with its own test:
 *   T1437  colors        -- scheduler, matrix, the map view
 *   T1463  sort          -- matrix (editor wrote setupSort[], renderer read
 *                          sortFieldId/sortDir)
 *   T1477  interactions  -- the route map: the rail offered it, no arm caught it,
 *                          because the dispatcher tested 'map' and the VIEW type
 *                          is called 'route'
 *   T1446  buttons       -- same family, closed by adding the chapter
 * Four tests, each pinning its own pair. None of them pins the CLASS, so the
 * fifth chapter or the fifth view type passes exactly as the four did -- and
 * gets reported as a new finding, because nothing shows it is a family.
 * A list describes a STATE; a property describes a RULE (T1484).
 *
 * SO THIS FILE WRITES NO PAIRS. It derives both sides:
 *
 *   OFFERED  -- from the three registries that actually build the rails:
 *               NAV_AVAILABLE      (widget type -> chapters, standalone widgets)
 *               NAV_VIEW_ITEMS     (view type   -> chapters, a data widget's rail)
 *               VIEW_NAV           (view type   -> chapters, the linked panel)
 *               plus the shared tiers a data rail always adds.
 *   HANDLED  -- from the dispatcher itself: the per-chapter branches in
 *               WidgetConfigPanel.sectionContent, and the type gates inside the
 *               chapter component each branch falls through to.
 *
 * AND IT ONLY DEMANDS A PAIRING WHERE ONE IS OWED. A chapter editor that ends in
 * a REFUSAL ("Colors not available for this widget type") must name every type
 * its rail offers. An editor that ends in a real control is type-agnostic and
 * owes nothing -- demanding coverage from it would be noise, which is how a gate
 * gets switched off.
 *
 * ⚠ THE NAME TRAP, measured (2026-09-07) and sharper than "two names for one
 * thing": `route` and `map` are not aliases. `map` is a standalone WIDGET type
 * (like `chart`); `route` is a VIEW type inside the `data` widget. They overlap
 * conceptually and neither is the other. A guard that compared strings across
 * the two registries without knowing which namespace each key lives in would
 * report a false violation in BOTH directions at once. So the two sides are
 * kept apart here and only ever compared within one namespace, and the
 * dispatcher's gates are read as the MERGED namespace the panel actually keys on
 * (`editView?.type ?? widgetType`), which is the third space and the one every
 * one of the four bugs was really about.
 */
'use strict';
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const R = require('./gate_report.cjs').makeReport();   // T1606: one reporter; it truncates the ENTRY, never the list
const ok = R.ok;

// ── parsing helpers ─────────────────────────────────────────────────────────
// The body of `function NAME(...)`. The first `{` after the name is the
// DESTRUCTURING PATTERN, not the body -- walking to it was this file's own first
// bug and it reported every gated editor as type-agnostic.
function fnBody(src, name) {
  const m = new RegExp('function\\s+' + name + '\\s*\\(').exec(src);
  if (!m) return null;
  let i = src.indexOf('(', m.index), d = 0;
  for (; i < src.length; i++) { if (src[i] === '(') d++; else if (src[i] === ')' && --d === 0) { i++; break; } }
  const open = src.indexOf('{', i);
  d = 0;
  for (let j = open; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) return src.slice(open, j + 1); }
  return null;
}
// `NAME = { a: [...], b: [...] }` -> { a: [...], b: [...] }
function listMap(src, name) {
  const i = src.indexOf(name);
  if (i < 0) return null;
  const open = src.indexOf('{', i);
  let d = 0, end = -1;
  for (let j = open; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) { end = j; break; } }
  if (end < 0) return null;
  const out = {};
  for (const m of src.slice(open, end).matchAll(/^\s{2,}([a-z_]+)\s*:\s*\[([^\]]*)\]/gm))
    out[m[1]] = [...m[2].matchAll(/'([a-z_]+)'/g)].map(x => x[1]);
  return out;
}
// the top-level keys of the object literal that starts at `anchor`
function listKeys(src, anchor) {
  const i = src.indexOf(anchor);
  if (i < 0) return [];
  const open = src.indexOf('{', i + anchor.length - 1);
  let d = 0, end = -1;
  for (let j = open; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) { end = j; break; } }
  return end < 0 ? [] : [...src.slice(open, end).matchAll(/^\s{2}([a-zA-Z_]+)\s*:/gm)].map(m => m[1]);
}
const arrayConst = (src, name) => {
  const m = new RegExp(name + '\\s*=\\s*\\[([^\\]]*)\\]').exec(src);
  return m ? [...m[1].matchAll(/'([a-z_]+)'/g)].map(x => x[1]) : [];
};
// every type literal a fragment compares a type variable against
function typeGates(frag) {
  const s = new Set([...frag.matchAll(/(?:widgetType|viewType|editView\?\.type|vt)\s*[=!]==\s*['"]([a-z_]+)['"]/g)].map(m => m[1]));
  for (const m of frag.matchAll(/\[([^\]]*)\]\.includes\((?:widgetType|viewType|editView\?\.type|vt)\)/g))
    for (const y of m[1].matchAll(/'([a-z_]+)'/g)) s.add(y[1]);
  return s;
}

// ── the OFFER side: three registries, read, never typed ─────────────────────
const wcp = read('components/WidgetConfigPanel.jsx');
const nav = read('components/widgetConfig/navConfig.jsx');
const lnk = read('components/widgetConfig/LinkedWidgetConfig.jsx');

const NAV_AVAILABLE  = listMap(nav, 'export const NAV_AVAILABLE');
const NAV_VIEW_ITEMS = listMap(wcp, 'const NAV_VIEW_ITEMS');
const VIEW_NAV       = listMap(lnk, 'const VIEW_NAV');
const SHARED = [...arrayConst(wcp, 'NAV_DATA_SHARED'), ...arrayConst(wcp, 'NAV_DATA_ACCESS')];

ok('NAV_AVAILABLE parsed (widget types)',  NAV_AVAILABLE  && Object.keys(NAV_AVAILABLE).length  > 5, NAV_AVAILABLE && Object.keys(NAV_AVAILABLE).length);
ok('NAV_VIEW_ITEMS parsed (view types)',   NAV_VIEW_ITEMS && Object.keys(NAV_VIEW_ITEMS).length > 5, NAV_VIEW_ITEMS && Object.keys(NAV_VIEW_ITEMS).length);
ok('VIEW_NAV parsed (linked view types)',  VIEW_NAV       && Object.keys(VIEW_NAV).length       > 5, VIEW_NAV && Object.keys(VIEW_NAV).length);
ok('the shared data tiers parsed',         SHARED.length > 3, SHARED.join(','));

// TWO offer maps, kept apart, because they are two namespaces. Merging them is
// the mistake T1477 made from the other side.
//   byWidget: chapter -> widget types whose standalone rail offers it
//   byView:   chapter -> view types whose rail offers it
const byWidget = {}, byView = {};
const add = (into, type, chapters) => { for (const ch of chapters) (into[ch] ||= new Set()).add(type); };
for (const [t, ch] of Object.entries(NAV_AVAILABLE  || {})) add(byWidget, t, ch);
for (const [t, ch] of Object.entries(NAV_VIEW_ITEMS || {})) add(byView, t, [...ch, ...SHARED]);
for (const [t, ch] of Object.entries(VIEW_NAV       || {})) add(byView, t, ch);
const count = (m) => Object.values(m).reduce((n, s) => n + s.size, 0);
const pairCount = count(byWidget) + count(byView);
ok('the offer side yields pairs to check', pairCount > 100,
   count(byWidget) + ' widget-type pairs + ' + count(byView) + ' view-type pairs');

// ⚠ THE FACT THAT DECIDES WHICH MAP APPLIES, and the one a string comparison
// cannot see: WidgetConfigPanel does `if (widgetType === 'data') widgetType =
// 'table'`. So an editor handed `widgetType` sees 'table' for EVERY data widget,
// whatever view is active -- which is why `colors` has worked on a calendar view
// since forever while ColorsTab has never heard of 'calendar'. An editor handed
// `viewType` sees the view type instead. Reading which prop a branch passes is
// therefore not a detail; it is the whole question, and it is derivable.
const DATA_WIDGET_KEY = /widgetType\s*===\s*'data'\)\s*widgetType\s*=\s*'table'/.test(wcp) ? 'table' : null;
ok("a data widget's rail keys on 'table' for widgetType-gated editors",
   DATA_WIDGET_KEY === 'table',
   'the data -> table normalisation is gone; every rule below about widgetType now needs re-deriving');

// ── the HANDLED side: the dispatcher and the editors it falls through to ────
const sect = wcp.slice(wcp.indexOf('function sectionContent(id)'), wcp.indexOf('// T1064: NO bgClass'));
ok('sectionContent found', sect.length > 500, sect.length);

// component -> file, from the panel's own imports
const imports = {};
for (const m of wcp.matchAll(/^import\s+(?:\{([^}]+)\}|([A-Za-z][\w]*))\s+from\s+'([^']+)';/gm)) {
  if (!m[3].startsWith('.')) continue;
  const names = m[2] ? [m[2]] : m[1].split(',').map(s => s.trim().split(' as ').pop().trim());
  for (const n of names) imports[n] = m[3];
}
const fileOf = (comp) => {
  const spec = imports[comp];
  if (!spec) return null;
  const base = path.normalize(path.join(SRC, 'components', spec));
  for (const ext of ['.jsx', '.js', '/index.jsx', '/index.js'])
    if (fs.existsSync(base + ext)) return base + ext;
  return fs.existsSync(base) ? base : null;
};

// chapter -> { gates, fallback, keys }  -- `keys` is which type prop the
// fallback editor is handed, and it decides which offer map applies.
const dispatch = {};
for (const ln of sect.split('\n')) {
  const m = /^\s*if\s*\(\s*id\s*===\s*["']([a-z_]+)["'](.*)$/.exec(ln);
  if (!m) continue;
  const rest = m[2];
  const d = (dispatch[m[1]] ||= { gates: new Set(), fallback: null, keys: new Set() });
  const g = typeGates(rest);
  if (g.size) { for (const t of g) d.gates.add(t); continue; }
  const comp = (/return\s*<([A-Za-z][\w]*)/.exec(rest) || [])[1];
  if (!comp) continue;
  d.fallback = comp;
  if (/\bwidgetType=\{/.test(rest)) d.keys.add('widget');
  if (/\bviewType=\{/.test(rest))   d.keys.add('view');
}
ok('the dispatcher yields a branch per chapter', Object.keys(dispatch).length > 10, Object.keys(dispatch).join(','));

// ── hosts with their OWN dispatcher (T1951) ──────────────────────────────────
// WidgetConfigPanel hands the whole master_detail panel to MasterDetailConfig,
// whose sectionContent calls the shared editors with a LITERAL widgetType
// (`<ColorsTab ... widgetType="table" />`). So master_detail reaches those
// editors as that literal, never as 'master_detail' -- the same shape as the
// data -> table normalisation above, only declared per chapter in another file.
// Derived from the source, not listed: a branch that drops the literal falls
// back to the widget's own type and the rule below fails it, as it should.
const HOST_STAND_IN = {};
const MD_ROUTED = /widgetType\s*===\s*['"]master_detail['"]\s*\)\s*return\s*<MasterDetailConfig\b/.test(wcp);
ok('WidgetConfigPanel routes master_detail to MasterDetailConfig', MD_ROUTED,
   'the route moved -- master_detail chapters now need the main dispatcher rule, re-derive this block');
if (MD_ROUTED) {
  const md = read('components/widgetConfig/MasterDetailConfig.jsx');
  const mdSect = md.slice(md.indexOf('function sectionContent(id)'));
  const lits = {};
  for (const ln of mdSect.split('\n')) {
    const m = /^\s*if\s*\(\s*id\s*===\s*["']([a-z_]+)["']\s*\)\s*return\s*<[A-Za-z][\w]*[^>]*\bwidgetType=["']([a-z_]+)["']/.exec(ln);
    if (m) lits[m[1]] = m[2];
  }
  HOST_STAND_IN.master_detail = lits;
}

// ── the rule, applied only where a pairing is owed ──────────────────────────
const REFUSAL = /not available|not supported|no data source for this widget type/i;
let checkedChapters = 0, checkedPairs = 0;
const violations = [];
for (const chapter of new Set([...Object.keys(byWidget), ...Object.keys(byView)])) {
  const d = dispatch[chapter];
  if (!d) continue;                        // no branch of its own (see the next block)
  if (!d.fallback) continue;               // an inline block, not a named editor
  const f = fileOf(d.fallback);
  if (!f) continue;
  const body = fnBody(fs.readFileSync(f, 'utf8'), d.fallback);
  if (!body) continue;
  // Does the editor REFUSE what it does not recognise, or does it end in a real
  // control? Only a refusal owes coverage.
  const tail = body.slice(-400);
  if (!REFUSAL.test(tail)) continue;
  checkedChapters++;
  const handled = new Set([...d.gates, ...typeGates(body)]);
  // Which namespace does THIS editor read? The props the branch passes it say so.
  const sets = [];
  if (d.keys.has('widget')) sets.push(['widget type', byWidget[chapter], DATA_WIDGET_KEY]);
  if (d.keys.has('view'))   sets.push(['view type',   byView[chapter],   null]);
  if (!sets.length) sets.push(['widget type', byWidget[chapter], DATA_WIDGET_KEY]);
  for (const [ns, offer, standIn] of sets) {
    for (const t of (offer || [])) {
      checkedPairs++;
      const seenAs = (ns === 'widget type' && HOST_STAND_IN[t]?.[chapter]) || t;   // T1951
      if (!handled.has(seenAs)) violations.push(`${chapter} offered to ${ns} '${t}'` + (seenAs !== t ? ` (reaches it as '${seenAs}')` : '') + ` -- ${d.fallback} refuses it`);
    }
    // A data widget's rail reaches a widgetType-gated editor as `table`; if any
    // view type is offered this chapter at all, that one key must be handled.
    if (standIn && (byView[chapter] || new Set()).size && !handled.has(standIn)) {
      checkedPairs++;
      violations.push(`${chapter} is offered on data-widget views, which reach ${d.fallback} as '${standIn}' -- and it refuses that`);
    }
  }
}
ok('at least one chapter editor refuses unknown types (so this rule has a subject)',
   checkedChapters > 0, 'no refusing editor found -- the rule checked nothing, which is not the same as passing');
console.log(`      checked ${checkedPairs} (type, chapter) pair(s) across ${checkedChapters} refusing editor(s); ` +
            `${pairCount} pairs offered in total`);
ok('every chapter a rail offers has an arm in the editor that renders it',
   violations.length === 0, violations.join(' | '));

// ── RULE 2: a per-type dispatch MAP must be total ───────────────────────────
// The refusal rule above catches T1437's shape (an editor that says no). It does
// NOT catch T1477's: there the dispatch was a MAP keyed by type, the route view
// simply was not a key, and the lookup returned `undefined` -- no refusal, no
// error, an empty chapter. A map is total only if it has an explicit default, or
// if it lists every type that can reach it. Both maps in the tree carry a
// default today; this pins that, because losing it is silent.
{
  const dir = path.join(SRC, 'components', 'widgetConfig');
  const files = [];
  (function walk(d) { for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p2 = path.join(d, e.name);
    if (e.isDirectory()) walk(p2); else if (/\.jsx?$/.test(e.name)) files.push(p2);
  } })(dir);
  const allViewTypes   = new Set(Object.keys(NAV_VIEW_ITEMS || {}).concat(Object.keys(VIEW_NAV || {})));
  const allWidgetTypes = new Set(Object.keys(NAV_AVAILABLE || {}));
  let maps = 0;
  const gaps = [];
  for (const f of files) {
    const src = fs.readFileSync(f, 'utf8');
    for (const m of src.matchAll(/export const ([A-Z_]+)_BY_(VIEW|WIDGET)\s*=\s*\{/g)) {
      maps++;
      const prefix = m[1], kind = m[2];
      const hasDefault = new RegExp('export const ' + prefix + '_DEFAULT\\b').test(src);
      if (hasDefault) continue;
      const keys = new Set([...listKeys(src, m[0])]);
      const want = kind === 'VIEW' ? allViewTypes : allWidgetTypes;
      const missing = [...want].filter(t => !keys.has(t));
      if (missing.length) gaps.push(prefix + '_BY_' + kind + ' in ' + path.relative(SRC, f) +
        ' has no ' + prefix + '_DEFAULT and does not list: ' + missing.join(', '));
    }
  }
  ok('per-type dispatch maps were found (so this rule has a subject)', maps > 0,
     'no *_BY_VIEW / *_BY_WIDGET map under widgetConfig -- the rule checked nothing');
  console.log('      ' + maps + ' per-type dispatch map(s) examined');
  ok('every per-type dispatch map is total (an explicit default, or every type listed)',
     gaps.length === 0, gaps.join(' | '));
}

// T2091 (the maintainer 2026-10-29): master_detail must not offer `visible_when`. The rail
// listed it while MasterDetailConfig renders nothing for that id -- a chapter that
// opened onto an empty pane. Brought back only with a real editor (own ticket).
ok('master_detail does not offer the visible_when chapter (T2091)',
   NAV_AVAILABLE && Array.isArray(NAV_AVAILABLE.master_detail) && !NAV_AVAILABLE.master_detail.includes('visible_when'),
   NAV_AVAILABLE && NAV_AVAILABLE.master_detail);

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
