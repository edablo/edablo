// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useLinkedMiniatures.js
// Resolves everything a TABLE linked cell needs to render its links as miniatures.
// Accepts `miniatureConfig` -- an inline config object (cardHeight/photoFieldId/
// photoSide/slot1FieldId/slot2Fields) stored directly in the column config.
// No library fetch; only fields schema + row data fetched remotely. Schema
// cached per linked table; rows cached per id with in-flight dedup.
//
// T992: that per-id cache already stops a row being fetched twice -- measured on a
// fast scroll through the picker, 3171 requested id slots held 3111 DISTINCT ids,
// so there was no re-fetching left to eliminate. What flooded the server was the
// RATE: a virtualised list hands this hook a new ~10-id window on every scroll
// frame, and each window became its own request (309 in one session, PG pool
// pinned 20/20, p95 1.9s). So a window now has to SETTLE before it earns a
// request: rows already cached paint immediately, a superseded window dies with
// its timer, and rows the user merely flew past are never fetched at all.
import { useState, useEffect, useRef } from 'react';
import { getBrFields, getBrRowsByIds } from '../api/baserow';
import { getFieldMeta } from '../api/builder';
import { applyFieldMeta } from '../utils/fieldMeta';   // T981: single field_meta enrichment

const _schemaCache = new Map(); // linkTableId -> Promise<{schemaMap}>
const _rowCache    = new Map(); // `${linkTableId}:${rowId}` -> row (keyed by title)
const _rowInflight = new Map(); // `${linkTableId}:${rowId}` -> Promise (dedup)

// T992: how long a window must survive unchanged before it is worth a request.
// Long enough that a fling costs nothing, short enough that a deliberate stop
// still feels immediate.
const SETTLE_MS = 150;

function _loadSchema(linkTableId) {
  if (_schemaCache.has(linkTableId)) return _schemaCache.get(linkTableId);
  // T264: enrich with field_meta (E18-S9-cards parity) — displayLabel feeds the
  // card slot-label fallback (local > global > title) and the glyph styles make
  // picker cards match the other card views. Fail-open: meta miss -> raw schema.
  const p = Promise.all([
    getBrFields(linkTableId).catch(() => ({ fields: [] })),
    getFieldMeta(linkTableId).catch(() => ({})),
  ]).then(([fRes, fmRes]) => {
    const _fm = fmRes?.fields ?? {};
    const schemaMap = {};
    (fRes?.fields ?? []).forEach((f) => {
      schemaMap[f.id] = applyFieldMeta(f, _fm[f.id] ?? {});   // T981 (T829 S5 cont.): one enrichment allowlist, see utils/fieldMeta.js
    });
    return { schemaMap };
  });
  _schemaCache.set(linkTableId, p);
  return p;
}

function _fetchRows(linkTableId, ids) {
  const missing  = ids.filter((id) => !_rowCache.has(`${linkTableId}:${id}`));
  const toFetch  = missing.filter((id) => !_rowInflight.has(`${linkTableId}:${id}`));
  if (toFetch.length) {
    const pr = getBrRowsByIds(linkTableId, toFetch, '').then((res) => {
      (res?.list ?? []).forEach((r) => {
        const rid = r.Id ?? r.id;
        if (rid != null) _rowCache.set(`${linkTableId}:${rid}`, r);
      });
    }).catch(() => {}).finally(() => {
      toFetch.forEach((id) => _rowInflight.delete(`${linkTableId}:${id}`));
    });
    toFetch.forEach((id) => _rowInflight.set(`${linkTableId}:${id}`, pr));
  }
  const waits = missing.map((id) => _rowInflight.get(`${linkTableId}:${id}`)).filter(Boolean);
  return Promise.all(waits);
}

export default function useLinkedMiniatures(linkTableId, miniatureConfig, ids) {
  const [state, setState] = useState({ def: null, schemaMap: {}, rowsById: {}, ready: false });
  const idKey    = (Array.isArray(ids) ? ids : []).filter((v) => v != null).join(',');
  const configKey = miniatureConfig ? JSON.stringify(miniatureConfig) : 'null';
  // T992: the FIRST window this instance needs goes out immediately -- opening a
  // picker, or a record card with a fixed handful of links, must not wait out the
  // settle delay. Only the windows AFTER it (i.e. scrolling) have to prove they
  // are worth a request.
  const firstFetchDone = useRef(false);

  useEffect(() => {
    let alive = true;
    let timer = null;
    if (!linkTableId) { setState({ def: null, schemaMap: {}, rowsById: {}, ready: false }); return undefined; }
    const idList = idKey ? idKey.split(',') : [];
    _loadSchema(linkTableId).then(({ schemaMap }) => {
      if (!alive) return;
      const def = (miniatureConfig && typeof miniatureConfig === 'object') ? miniatureConfig : {};
      const paint = () => {
        if (!alive) return;
        const rowsById = {};
        idList.forEach((id) => { const r = _rowCache.get(`${linkTableId}:${id}`); if (r) rowsById[id] = r; });
        setState({ def, schemaMap, rowsById, ready: true });
      };
      // Whatever this window already holds in cache renders NOW, so scrolling back
      // over rows fetched earlier never drops to fallback labels waiting on a timer.
      paint();
      const needsFetch = idList.some((id) => !_rowCache.has(`${linkTableId}:${id}`));
      if (!needsFetch) return;
      const run = () => { _fetchRows(linkTableId, idList).then(paint); };
      if (!firstFetchDone.current) { firstFetchDone.current = true; run(); return; }
      timer = setTimeout(run, SETTLE_MS);
    });
    // A window replaced before it settles dies with its timer -- mid-fling windows
    // never reach the server, only the one the user actually stops on.
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, [linkTableId, configKey, idKey]); // eslint-disable-line

  return state;
}
