// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/tabCounts.js -- T2252: the pure half of the row counts on a data
// widget's filter tabs (the hook that fetches them is hooks/useTabCounts).
//
// What a tab's number MEANS: how many rows the grid would show after a click on
// that tab, with everything else the reader has set left as it is. So each tab
// = its own condition AND every other active layer -- the designer's widget
// filter, the dropdowns, the viewer's own filter / quick filters, and search --
// but NOT the currently active tab or personal set, because a click replaces it.
//
// Search is the one layer the grid applies in the BROWSER (TanStack's global
// filter over the loaded rows). For a count it has to run on the server, so it
// becomes an OR of "contains" over the visible columns. On text it is the same
// match; on a formatted number or date the browser matches the formatted text
// and the server the stored one, so a count under an active search can differ
// from the grid by the rows whose only hit is formatting. Named here, not hidden.
import { toWhereString, andWhereStrings } from '../components/FilterControl/utils';

// Columns a "contains" means nothing on (or the compiler would drop it).
const NO_SEARCH_UIDT = new Set(['Checkbox', 'Password', 'Button', 'JSON', 'Rating']);

export function searchWhere(term, cols) {
  const q = String(term ?? '').trim();
  if (!q || !Array.isArray(cols) || !cols.length) return '';
  const conditions = cols
    .filter((c) => c && c.id && !NO_SEARCH_UIDT.has(c.uidt))
    .map((c) => ({ id: 's_' + c.id, type: 'condition', field: c.id, fieldUidt: c.uidt || '', operator: 'contains', value: q }));
  if (!conditions.length) return '';
  return toWhereString({ logicalOperator: 'or', conditions });
}

// { tabId: WHERE } for every tab on the strip; 'all' (and a tab without a
// condition) is the base alone.
export function tabCountFilters(tabs, base) {
  const out = {};
  (Array.isArray(tabs) ? tabs : []).forEach((t) => {
    if (!t || !t.id) return;
    const own = (t.id !== 'all' && t.filters?.conditions?.length) ? toWhereString(t.filters) : '';
    out[t.id] = andWhereStrings([base, own]);
  });
  if (!('all' in out)) out.all = base || '';
  return out;
}

// The strip a reader sees: each tab with its number (null = still loading, drawn
// as a dash -- NOT undefined, which the strip reads as "counts off" and draws nothing),
// and -- when the designer asked for it -- tabs holding nothing dropped. Never
// the active tab (the reader would lose the tab they are standing on) and never
// 'all' (the way back).
export function decorateTabs(tabs, counts, { show = false, hideEmpty = false, activeTabId = null } = {}) {
  if (!show || !Array.isArray(tabs)) return tabs;
  const list = tabs.map((t) => ({ ...t, count: counts ? (counts[t.id] ?? null) : null }));
  if (!hideEmpty || !counts) return list;
  return list.filter((t) => t.id === 'all' || t.id === activeTabId || t.count !== 0);
}

// Compact number for a tab: 1234 -> "1 234" would widen every tab; above 9999
// it reads "10k".
export function formatTabCount(n) {
  if (n == null) return '–';
  if (n >= 10000) return Math.round(n / 1000) + 'k';
  return String(n);
}

// T2270: when to RECOUNT after an SSE write. The maintainer's condition: the numbers follow
// the data, but the database must not feel it. So:
//   * a burst of events (an import, an n8n backfill) collapses into ONE recount:
//     the first event waits `settleMs`, every event inside that wait or inside
//     `gapMs` after the last recount joins the next one;
//   * at most one recount per `gapMs` per open view;
//   * while the browser tab is hidden nothing is asked -- the event is remembered
//     and answered by ONE recount when the reader comes back (`visible()`).
// Clock and timers are injected so the rule is tested without waiting.
export function createRecountThrottle({
  run, gapMs = 3000, settleMs = 600,
  now = () => Date.now(), setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (t) => clearTimeout(t),
  isHidden = () => false,
} = {}) {
  let last = -Infinity, timer = null, owed = false;
  const fire = () => {
    timer = null;
    if (isHidden()) { owed = true; return; }
    last = now();
    run();
  };
  const poke = () => {
    if (isHidden()) { owed = true; return; }
    if (timer) return;   // already scheduled -- this event rides along
    timer = setTimer(fire, Math.max(settleMs, last + gapMs - now()));
  };
  return {
    poke,
    visible() {   // safe to pass detached (no `this`)
      if (!owed || isHidden()) return;
      owed = false;
      poke();
    },
    cancel() {
      if (timer) clearTimer(timer);
      timer = null;
      owed = false;
    },
  };
}

// For a renderer that already holds EVERY row and filters in the browser (the
// Tree): count locally instead of asking the server -- no request, and the
// number is computed by the very predicate the view draws with. Each tab's tree
// mirrors useWidgetUserFilters.userFilterTree: the tab's conditions AND the
// dropdowns. `hit(row)` is the view's own search test; `evalTree(tree, row)`
// its evaluator (false = out; null/undefined = "cannot tell" = kept, the T1081
// rule the view uses). Counts are HITS, not the ancestors a tree keeps for context.
export function localTabCounts(rows, tabs, { dropdownConditions = [], hit = null, evalTree } = {}) {
  if (!Array.isArray(rows) || typeof evalTree !== 'function') return null;
  const drops = Array.isArray(dropdownConditions) && dropdownConditions.length
    ? [{ type: 'group', logicalOperator: 'and', conditions: dropdownConditions }] : [];
  const out = {};
  const list = Array.isArray(tabs) ? tabs : [];
  const all = list.some((t) => t && t.id === 'all') ? list : [{ id: 'all' }, ...list];
  all.forEach((t) => {
    if (!t || !t.id) return;
    const f = t.id !== 'all' ? t.filters : null;
    const groups = (f && Array.isArray(f.conditions) && f.conditions.length)
      ? [{ type: 'group', logicalOperator: f.logicalOperator || 'and', conditions: f.conditions }, ...drops] : drops;
    const tree = groups.length ? { logicalOperator: 'and', conditions: groups } : null;
    let n = 0;
    for (const r of rows) {
      if (hit && !hit(r)) continue;
      if (tree && evalTree(tree, r) === false) continue;
      n++;
    }
    out[t.id] = n;
  });
  return out;
}
