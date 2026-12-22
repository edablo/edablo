// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useTabCounts.js -- T2252: row counts on a data widget's filter tabs.
//
// Opt-in (typeConfig.showTabCounts, default OFF) and NON-BLOCKING by design --
// the maintainer's condition was that a page must not open slower. Nothing is asked until
// the grid has its rows (`ready`), so the table and the current tab load exactly
// as before; until the answer lands every tab shows a dash. All tabs travel in
// ONE request (api getTabCounts); the server caches per reader for ~45 s, so a
// tab click -- which changes no other layer -- is answered from that cache.
//
// What goes into each tab's WHERE lives in utils/tabCounts (pure, tested).
//
// T2270: the numbers follow the data. The grid hands over the SSE `lastEvent` it
// already receives (no new connection); an event for this table schedules a
// recount through createRecountThrottle (a burst = one request, at most one per
// 3 s, nothing while the browser tab is hidden). The server keys its cache on
// the table's write generation, so that recount gets fresh numbers while tab
// clicks without a write still come from the cache. During a recount the old
// numbers stay on screen -- only a changed QUESTION (filter, search) shows dashes.
import { useEffect, useMemo, useRef, useState } from 'react';
import { getTabCounts } from '../api/baserow';
import { tabCountFilters, searchWhere, localTabCounts, createRecountThrottle } from '../utils/tabCounts';
import { andWhereStrings } from '../components/FilterControl/utils';

const DEBOUNCE_MS = 400;   // typing in search must not fire a batch per keystroke

export default function useTabCounts({
  enabled = false, ready = false, tableId = null, pageId = null, widgetId = null,
  tabs = null, scopeRowIds = null,
  // Every layer the grid ANDs EXCEPT the tab (the designer's filter, the
  // viewer's own filter, the dropdowns), plus the browser-side search term and
  // the columns it runs over -- see utils/tabCounts for why search is translated.
  layers = [], search = '', searchCols = null,
  lastEvent = null,   // T2270: the grid's SSE event (usePageSSE), null = none yet
}) {
  const base = andWhereStrings([...(layers || []), searchWhere(search, searchCols)]);
  const [got, setGot] = useState(null);   // { key, counts } -- a number answers ONE question
  const filters = useMemo(
    () => (enabled && Array.isArray(tabs) && tabs.length ? tabCountFilters(tabs, base) : null),
    [enabled, tabs, base],
  );
  const key = filters ? JSON.stringify([tableId, pageId, widgetId, filters, scopeRowIds]) : '';
  const genRef = useRef(0);

  // T2270: SSE -> a throttled recount (`tick` re-runs the fetch below).
  const [tick, setTick] = useState(0);
  const throttleRef = useRef(null);
  if (!throttleRef.current) {
    throttleRef.current = createRecountThrottle({
      run: () => setTick((n) => n + 1),
      isHidden: () => typeof document !== 'undefined' && document.visibilityState === 'hidden',
    });
  }
  useEffect(() => {
    const th = throttleRef.current;
    const onVis = () => th.visible();
    document.addEventListener('visibilitychange', onVis);
    return () => { document.removeEventListener('visibilitychange', onVis); th.cancel(); };
  }, []);
  useEffect(() => {
    if (!lastEvent || !key || !ready || !tableId) return;
    if (String(lastEvent.table) !== String(tableId)) return;   // ids arrive as number or string
    if (lastEvent.type && lastEvent.type !== 'refresh') return;   // named events (fill jobs ...) change no rows
    throttleRef.current.poke();
  }, [lastEvent]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!key || !ready || !tableId) return undefined;
    const gen = ++genRef.current;
    const t = setTimeout(() => {
      getTabCounts(tableId, filters, { pageId, widgetId, scopeRowIds })
        .then((c) => { if (gen === genRef.current) setGot({ key, counts: c }); })
        // A failed count is not worth a toast: the tabs keep working, only the
        // number is missing -- and a dash says exactly that.
        .catch(() => { if (gen === genRef.current) setGot(null); });
    }, DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [key, ready, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  // An answer to an older question (search changed, a dropdown moved) is not
  // shown under the new one: the tabs go back to dashes until it arrives.
  return enabled && got && got.key === key ? got.counts : null;
}

// The Tree's variant: it already holds every row and filters them in the
// browser, so it counts there too -- no request, and with the very predicate
// the view draws with (`hit` = its search test, `evalTree` = its evaluator).
// Reads showTabCounts / userTabsEnabled off the view config itself so the
// widget hands over one object rather than threading two more switches.
export function useLocalTabCounts({ config = {}, rows = null, tabs = null, dropdownConditions = null, hit = null, evalTree }) {
  const on = !!config.showTabCounts && config.userTabsEnabled !== false && Array.isArray(tabs) && tabs.length > 0;
  const condKey = JSON.stringify(dropdownConditions || []);
  return useMemo(
    () => (on && rows ? localTabCounts(rows, tabs, { dropdownConditions, hit, evalTree }) : null),
    // evalTree is rebuilt every render by its caller; what it closes over
    // (schema, leaf rule) changes only with the rows it is applied to.
    [on, rows, tabs, condKey, hit], // eslint-disable-line react-hooks/exhaustive-deps
  );
}
