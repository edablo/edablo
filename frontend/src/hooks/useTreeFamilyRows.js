// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useTreeFamilyRows.js -- T2274: the ancestors a viewer filter dropped.
//
// A user tab / dropdown / filter-button condition is a SERVER WHERE (useTableFilters),
// so in a table drawn as a hierarchy (T2085) a finished assembly drops out and its
// still-open children were drawn as ROOTS -- B03 on northwind showed 20 of them. The maintainer
// 2026-11-23, variant A: keep the family. This hook fetches what the WHERE dropped:
// the loaded rows' parents that are not loaded, and theirs, up to the roots, in ONE
// request (GET /ancestors climbs server-side). The rows come back marked PATH_KEY and
// are appended to the grid's data; useTableHierarchy draws them muted and never counts
// them as hits.
//
// Base WHERE = the developer filter only: a developer filter still cuts the tree on
// the server exactly as before -- only the viewer's layer follows the family rule.
// Scope (an embedded linked grid) applies to the ancestors too.
//
// Cost: nothing at all without a viewer layer. With one, a request only when a
// parent is missing that has not been asked for under this WHERE; the answer is
// cached per WHERE, so a background refresh or an SSE patch does not refetch.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getBrTableAncestors, getBrRowsByIds } from '../api/baserow';
import { parentIdsOf } from '../widgets/Tree/treeModel';
import { PATH_KEY } from './useTableHierarchy';
import { EMPTY_LIST } from '../utils/stableEmpty';

const rid = (r) => String(r?.Id ?? r?.id);

// PURE (test_table_hierarchy.cjs): the parent ids `rows` point at but do not contain.
export function missingParentIds(rows, parentKey) {
  const have = new Set(rows.map(rid));
  const out = new Set();
  for (const r of rows) {
    const p = parentIdsOf(r?.[parentKey])[0];
    if (p != null && !have.has(p)) out.add(p);
  }
  return [...out];
}

// PURE: the loaded rows + the fetched ancestors that are not loaded (a row that
// became a hit since -- SSE, refresh -- wins over its stale path copy).
// T2277: also deduped WITHIN pathRows -- several answers of /ancestors share their upper chain.
export function mergeFamilyRows(rows, pathRows) {
  if (!pathRows?.length) return rows;
  const have = new Set(rows.map(rid));
  const extra = [];
  for (const r of pathRows) {
    const k = rid(r);
    if (have.has(k)) continue;
    have.add(k);
    extra.push(r);
  }
  return extra.length ? rows.concat(extra) : rows;
}

// PURE (T2277): append an /ancestors answer to the path rows already held, each Id once.
// Every page of the grid asks again and the server climbs to the roots EVERY time, so
// shared ancestors (a project root, "1.6") come back with each answer; concatenated they
// became duplicate TanStack row ids / React keys (toggle and open-record hit the wrong row).
export function appendPathRows(held, got) {
  const have = new Set(held.map(rid));
  const add = [];
  for (const r of got) {
    const k = rid(r);
    if (have.has(k)) continue;
    have.add(k);
    add.push(r);
  }
  return add.length ? held.concat(add) : held;
}

// PURE (T2279): the path rows after a row-level change. `fresh` rows replace the held
// copy of the same Id (re-marked PATH_KEY); `deleted` ids drop out. Same array when
// nothing it holds was named, so an unrelated event re-renders nothing.
export function refreshPathRows(pathRows, fresh, deleted = []) {
  const got = new Map((fresh || []).map(r => [rid(r), r]));
  const gone = new Set((deleted || []).map(String));
  let changed = false;
  const out = [];
  for (const r of pathRows) {
    const k = rid(r);
    if (gone.has(k)) { changed = true; continue; }
    if (got.has(k)) { out.push({ ...got.get(k), [PATH_KEY]: true }); changed = true; } else out.push(r);
  }
  return changed ? out : pathRows;
}

// PURE (T2279): an optimistic row UPDATER (the `prev => prev.map(...)` the cell-edit
// hooks give setBrRows) applied to the path rows too -- only when it maps one-to-one
// (an updater that adds or drops rows is about the grid's own rows, not the path).
export function applyUpdaterToPath(pathRows, updater) {
  if (typeof updater !== 'function' || !pathRows?.length) return pathRows;
  const next = updater(pathRows);
  if (!Array.isArray(next) || next === pathRows || next.length !== pathRows.length) return pathRows;
  return next.map((r, i) => (r === pathRows[i] || r?.[PATH_KEY] ? r : { ...r, [PATH_KEY]: true }));
}

const EMPTY_ROWS = Object.freeze([]);   // STABLE: a fresh [] re-arms the TanStack livelock (TableGrid, 2026-07-03)

// -> { data: the grid's rows (+ path rows), treeDraws: the hierarchy draws (no
// grouping wins over it), exportBase: the WHERE the export reads ancestors under,
// or null when no viewer layer / search is active (then nothing is a path row). }
export default function useTreeFamilyRows({
  hierarchy, activeGrouping, colsReady, tableId, rows, dataKeyRef, fieldTitlesRef,
  baseWhere = '', layers = EMPTY_LIST, search = '', scopeRowIds = null, pageId, widgetId, lastEvent = null, setRows = null,
}) {
  const parentFieldId = hierarchy?.parentFieldId || null;
  const treeDraws = !!parentFieldId && !(activeGrouping && activeGrouping.length);
  const parentKey = parentFieldId ? (dataKeyRef?.current?.[parentFieldId] ?? fieldTitlesRef?.current?.[parentFieldId] ?? null) : null;
  const viewerWhere = layers.filter(Boolean).join('\u0000');
  const rowIdsParam = Array.isArray(scopeRowIds) ? scopeRowIds.filter(v => v != null).join(',') : '';
  const exportBase = (treeDraws && (viewerWhere || search)) ? (baseWhere || '') : null;
  const active = !!(treeDraws && colsReady && tableId && parentKey && rows && viewerWhere);
  const cacheKey = active ? [tableId, parentFieldId, baseWhere || '', viewerWhere, rowIdsParam].join('\u0000') : '';
  const [state, setState] = useState({ key: '', rows: EMPTY_LIST });
  const askedRef = useRef({ key: '', ids: new Set() });
  const heldRef = useRef({ key: '', ids: new Set() });   // T2277: path-row ids already received under this key

  const missing = useMemo(() => (active ? missingParentIds(rows, parentKey) : EMPTY_LIST), [active, rows, parentKey]);

  useEffect(() => {
    if (!active) return undefined;
    if (askedRef.current.key !== cacheKey) askedRef.current = { key: cacheKey, ids: new Set() };
    const asked = askedRef.current.ids;
    if (heldRef.current.key !== cacheKey) heldRef.current = { key: cacheKey, ids: new Set() };
    const held = heldRef.current.ids;
    // T2277: a path row already held brings its whole chain with it (the server climbs to the
    // roots), so asking for it again can only return rows we have. Cost, not correctness.
    const want = missing.filter(id => !asked.has(id) && !held.has(id));
    if (!want.length) return undefined;
    want.forEach(id => asked.add(id));
    // No abort on re-run: a new `rows` identity with the same gaps must not cancel
    // the answer it is waiting for. A stale answer is dropped by the key check.
    const t0 = (typeof performance !== 'undefined') ? performance.now() : 0;
    getBrTableAncestors(tableId, want, parentFieldId, baseWhere || '', pageId, widgetId, rowIdsParam)
      .then(res => {
        const got = (res?.list || []).map(r => ({ ...r, [PATH_KEY]: true }));
        if (typeof window !== 'undefined') window.__edabloTreeFamily = { ms: Math.round(((typeof performance !== 'undefined') ? performance.now() : 0) - t0), asked: want.length, got: got.length };   // T2274: the probe reads the cost
        if (heldRef.current.key === cacheKey) got.forEach(r => heldRef.current.ids.add(rid(r)));
        setState(prev => (prev.key === cacheKey ? { key: cacheKey, rows: appendPathRows(prev.rows, got) } : { key: cacheKey, rows: got }));
      })
      .catch(err => {
        want.forEach(id => asked.delete(id));
        console.warn('[T2274] ancestors fetch failed -- hits drawn without their path', err);
      });
    return undefined;
  }, [active, cacheKey, missing]); // eslint-disable-line react-hooks/exhaustive-deps

  // T2279: a path row is a REAL record the user may edit (the maintainer: stays editable), but it
  // is not in the grid's rows, so neither the optimistic patch nor the SSE merge reaches
  // it. (1) patchPathRows mirrors an optimistic updater onto the held copies; (2) a row
  // event that names a held path row re-reads it. A row that now MATCHES arrives as a hit
  // through the grid's own event merge and wins over this copy (mergeFamilyRows).
  const stateRef = useRef(state);
  stateRef.current = state;
  const patchPathRows = useCallback((updater) => {   // optimistic updater -> held path copies
    setState(prev => {
      const next = applyUpdaterToPath(prev.rows, updater);
      return next === prev.rows ? prev : { key: prev.key, rows: next };
    });
  }, []);
  useEffect(() => {
    if (!active || !lastEvent || String(lastEvent.table) !== String(tableId)) return undefined;
    const cur = stateRef.current;
    if (cur.key !== cacheKey || !cur.rows.length) return undefined;
    const held = new Set(cur.rows.map(rid));
    const ids = (lastEvent.changed || []).map(String).filter(id => held.has(id));
    const deleted = (lastEvent.deleted || []).map(String).filter(id => held.has(id));
    if (!ids.length && !deleted.length) return undefined;
    if (!ids.length) { setState(prev => (prev.key === cacheKey ? { key: cacheKey, rows: refreshPathRows(prev.rows, [], deleted) } : prev)); return undefined; }
    getBrRowsByIds(tableId, ids)
      .then(res => setState(prev => (prev.key === cacheKey ? { key: cacheKey, rows: refreshPathRows(prev.rows, res?.list || [], deleted) } : prev)))
      .catch(err => console.warn('[T2279] path row refresh failed', err));
    return undefined;
  }, [lastEvent]); // eslint-disable-line react-hooks/exhaustive-deps

  const data = useMemo(() => {
    if (!active || state.key !== cacheKey) return rows ?? EMPTY_ROWS;
    return mergeFamilyRows(rows, state.rows);
  }, [active, cacheKey, state, rows]);
  // setRows = the grid's setBrRows that ALSO patches the held path rows (an edit in a path row must show at once).
  const setRowsFam = useCallback((u) => { setRows?.(u); if (typeof u === 'function') patchPathRows(u); }, [setRows, patchPathRows]);
  return { data, treeDraws, exportBase, setRows: setRowsFam };
}
