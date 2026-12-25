// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useTableData.js
// Data layer extracted from TableGrid.jsx (Slice 3b): row data + schema +
// column defs + Baserow fetch/patch + SSE/filter effects.
import { useState, useEffect, useRef } from 'react';
import { writeJSON, writeRaw, tableStateKey } from '../utils/storage';
import { rebaseRowsOntoLive, preserveOwnEdits, changedCellKeys, sameValue, landOwnRow, rowsOfKeys, holdRowsOf } from '../utils/rowSync';
import { useOwnEdits } from './useOwnEdits';   // T2596
import { isWriteOutcomeUncertain } from '../utils/optimisticSave';
import { planRowEvent, runRowEvent } from '../utils/mergeChangedRows';   // T1984: row-level SSE
import { useAuth } from '../context/AuthContext';
import { rolesOf } from '../utils/roles';
import { isDevHost } from '../utils/env';
import { reportStuckLoad } from './stuckLoadReport';   // stuck-load telemetry (2026-07-03)
import { getBrTableData, getBrRow, getBrRowsByIds, getBrFields, patchBrRecord, bulkPatchBrRows, getBrWorkspaceUsers } from '../api/baserow'; import { getFieldMeta } from '../api/builder';
import i18n from 'i18next';
import { watchJob, reportJob } from '../state/jobWatcher';   // T1116 S4
import { useGridReload } from './useGridReload';   // T2028
import { useFlashCells } from './useFlashCells';
import useRowsMinusDeleted from './useRowsMinusDeleted';
import { applyFieldMeta } from '../utils/fieldMeta';   // T829 S5: single field_meta enrichment
import { hasPendingInsert } from '../state/pendingInserts';
import { hasPendingLinkWrite } from '../state/pendingLinkWrites';   // T292: link writes bypass patchCell -- own guard
import { ROWS_STALE_EVENT } from '../state/rowRefresh';
import { ensureFresh as ensureAiProvenance, markHuman as markAiHuman } from '../state/aiProvenance';   // T1175; T1963: fresh on every mount   // T983: rows whose derived fields a link write invalidated
import { DEFAULT_TIMEOUT_MS } from '../api/client';   // silent formula-button (fire URL in background) + T1028 stuck-load threshold
import { computeColumnModel } from '../utils/buildColumns';   // T1479
import { fetchKey, sameRows } from '../utils/sameRows.js';

// T195 S9: stable empty ghost-id list (fresh [] as a state default would hand
// TableGrid a new identity on every mount-path and churn its colHidden memo).
const EMPTY_GHOSTS = [];

// T292: SSE events that land during an in-flight link write are retried rather
// than dropped. 250ms is comfortably past the batchBrLinks response (the
// counter only clears once Baserow has committed).
// T983: bounded by elapsed time, not by attempt count -- see the note on
// sseLinkDeferSinceRef. 60s is far beyond any real write; it exists purely so a
// leaked counter cannot spin a timer for the life of the session.
const SSE_LINK_RETRY_MS = 250;
const SSE_LINK_DEFER_MAX_MS = 60_000;

// T983: a row whose links we just wrote is stale in every field DERIVED from
// them (formula / lookup / rollup / count). Refetch it on its own rather than
// through the SSE replace-refetch: this is our OWN write, so it must not depend
// on an echo arriving, and a single-row merge cannot truncate or reorder the
// loaded set the way a full replace can.
const STALE_ROW_RETRY_MS = 250;
const STALE_ROW_MAX_WAIT_MS = 60_000;

// T1028: how long a dispatched load may stay "columns not ready" before the
// stuck-load marker reports it. Derived from the request timeout, NOT retyped:
// every phase-1 request carries DEFAULT_TIMEOUT_MS, and its abort lands in
// loadBrData's catch -> setColsReady(true). Anything below that ceiling therefore
// fires for loads the app itself is still about to finish or fail cleanly -- which
// is what the original 12s literal did (12s < 15s): both GlitchTip occurrences of
// `raw-load-stuck` (2026-08-12 / 08-14, issue 95) were a blipping client link on a
// clean, idle server. Above the ceiling, "still not ready" can only mean the load
// resolved into nothing, which is the state this signal exists for. The margin
// covers the abort -> catch -> setState -> ref-mirror hop.
const STUCK_AFTER_MS = DEFAULT_TIMEOUT_MS + 6_000;

// T109: split column ids into a PRIORITY phase-1 set (sort/group fields + left viewport)
// and the remaining columns, for progressive loading of wide tables. Narrow tables
// (<= 30 cols) are never phased -> single fetch of everything (unchanged behaviour).
// T1006 (2026-08-12): the column window each table was last looking at. A RETURN
// to a table restores the horizontal scroll position (useScrollZones._hScrollMem)
// but phase 1 used to fetch the leftmost 24 columns regardless -- so coming back
// while parked on the far right meant waiting for a request whose columns were
// off screen, and only THEN for the ones under the cursor. Measured on BOM: ~2s
// on the left edge, ~5s on the right. Same lifetime and same shape as
// _hScrollMem (module memory, dropped on F5) on purpose: if the scroll position
// will not be restored, the user starts at column 0 and the leftmost columns ARE
// the right phase 1.
const _lastColWindow = new Map();

// T1006, 2026-08-12: COLUMN PHASING KILL SWITCH.
// the maintainer, measuring on BOM after three rounds of tuning: opening at the left costs
// 2-3s, but scrolling straight to column 238 means waiting ~30s, because the
// stream delivers batches in COLUMN ORDER and his are in the last one. Phasing
// helps a table you open and leave; it hurts a table you cross. He asked to turn
// it off and measure the honest alternative: ONE request with every column.
//   false = one fetch, all columns (BOM: ~8.5s to first paint, then nothing)
//   true  = T109 phase 1 + streamed remainder
// Flip this single constant to compare. Note what comes back WITH the columns:
// holding every column means a replace-refetch (SSE, patch echo) legitimately
// asks for all of them again -- _loadedColIds has nothing left to narrow. That
// is inherent to holding them, not a regression to chase.
// 2026-08-12: WLACZONE Z POWROTEM po probie z false. Przy false grid BOM nie
// pokazywal NICZEGO ("No records to display"): jeden request po wszystkie 235
// kolumn to 117 MB ladunku (zmierzone w Postgresie), czyli grubo ponad limit
// czasu klienta -- odpowiedz nie dochodzi, a grid dostaje pusto zamiast danych.
// Wniosek wazniejszy niz sama flaga: fazowanie NIE jest tylko optymalizacja, to
// ono trzyma pojedyncze zapytanie pod tym sufitem. Dokladnie po to powstalo T109
// (patrz komentarz o ">15s fetch" przy refetchu filtra nizej).
const PHASE_COLUMNS = true;

// === T1006 S5: phase by COST, not by column count ============================
// The old rule was "more than 30 columns -> split the fetch", which is wrong in
// both directions: a 40-column table with 80 rows was shredded for nothing,
// while a 25-column table with 50k rows was pulled in one lump precisely
// because it looked narrow. What a fetch costs is cells, not columns -- and not
// all cells cost the same: on BOM the 68 lookup columns ate 6.2s of an 8.5s
// request, and the 38 link fields need a scan of their own relation table each.
//
// The estimate comes from the PREVIOUS load of that table (rows actually seen x
// the average column weight of its schema), because the decision is made before
// the first response exists. First load of a table in a session: no profile ->
// the old column rule, which is exactly the conservative choice. The profile is
// module memory, same lifetime as the remembered column window above.
const _COL_WEIGHT = {
  Lookup: 5, Rollup: 5, Count: 5,
  Formula: 5, FormulaNumber: 5, FormulaBoolean: 5, FormulaDate: 5, FormulaButton: 5,
  Links: 5, LinkToAnotherRecord: 5,
  MultiSelect: 3, MultipleCollaborators: 3, Attachment: 2,
};
const FETCH_COST_BUDGET = 300_000;   // ~ what BOM's 25-column phase 1 costs (4351 rows), i.e. the heaviest single fetch worth doing
const _costProfile = new Map();      // tableId -> { rows, perCol }

function _profileTable(tableId, rows, colIds, schemaMap) {
  if (!tableId || !rows || !colIds?.length) return;
  let w = 0;
  for (const id of colIds) w += _COL_WEIGHT[schemaMap?.[id]?.uidt] ?? 1;
  _costProfile.set(String(tableId), { rows, perCol: w / colIds.length });
}

function _fetchCost(tableId, colCount) {
  const p = _costProfile.get(String(tableId));
  if (!p || !p.rows || !colCount) return null;   // never loaded here -> caller keeps the old rule
  return p.rows * colCount * p.perCol;
}

function _splitPhaseCols(allColIds, visibleIds, sortIds, groupIds, phase1Count, cost = null) {
  // T1006 S5: split only when this fetch is actually expensive. `cost` is the
  // estimate from the previous load; null means we have never loaded this table
  // in this session, and then the old column count is the safest guess.
  const _tooBig = cost == null ? (allColIds?.length ?? 0) > 30 : cost > FETCH_COST_BUDGET;
  if (!allColIds || !_tooBig) return { phased: false, phase1: allColIds ?? [], phase2: [] };
  const seen = new Set(); const p1 = [];
  const push = (id) => { if (id && !seen.has(id)) { seen.add(id); p1.push(id); } };
  (sortIds ?? []).forEach(push);                        // sort fields first (client sort correct on paint)
  (groupIds ?? []).forEach(push);                       // group fields
  (visibleIds ?? []).slice(0, phase1Count).forEach(push); // left viewport
  return { phased: true, phase1: p1, phase2: allColIds.filter((id) => !seen.has(id)) };
}

export function useTableData({
  tableId, effectiveFilters, dataColConfigKey, pageId, widgetId,
  widgetColConfigRef, setupSortRef, setupSort = [], lastEvent,
  manualOrderCarrierFieldId = null, manualOrderBound = false,   // T195 S8: kind=field carrier (outside column config) + bound flag
  colorFieldIds = [],  // T276b: colorRules <channel>Field ids (outside column config) -- ride along with the fetch
  fieldTypes, grouping, groupChips = [], hierarchy = null, allowUserGrouping, allowUserSort,   // T2085: hierarchy rides along (parent link)
  fieldTitlesRef, schemaMapRef,
  setFieldTypes, setFieldOptions, setRichTextCols,
  setColLabels, setColLocked, setSorting,
  activeSortRef, scopeRowIds = null, scopeId = null,   // T1255: per-representation id -- MUST match useTableSortGroup's, which BUILDS this key
  isRaw = false,       // E18-S2: raw data mode — display labels suppressed, raw names shown
  allowWindowed = false, // T108 S6: widget opts in (flat table view, full-bleed/Fixed) -> windowed two-phase load like Raw Data
  loadAll = false,     // caller wants EVERY matching row, never the 200 cap (StatTile/chart drill panel = "show all behind this number")
}) {
  const LS_KEY        = tableId ? 'edablo_locks_'     + tableId : null;
  const LS_SOURCE_KEY = tableId ? 'edablo_br_source_' + tableId : null;
  const LS_SORT_KEY   = tableStateKey('edablo_sort_', tableId, scopeId);   // T1255: read-only probe; useTableSortGroup OWNS this key
  // E1 S7a: scopeRowIds = optional list of Baserow row ids restricting EVERY
  // fetch to the host record linked rows (linked widget). Absent (null/undef)
  // = unchanged behavior. Empty array = scoped to nothing -> render empty.
  const _scoped     = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowIdsParam = _scoped ? scopeRowIds.filter((v) => v != null).join(',') : '';
  // isRaw (Raw Data) = full-page virtualized grid -> fetch ALL rows, never cap at 200
  // (grouping/kanban/gallery already fetch all via limit=0; _scoped = linked-widget host subset)
  // T1129: the 200-row cap for flat widgets is retired -- it silently truncated the
  // table (page grew only to the loaded batch in Auto) AND client-side user
  // filters/search/sort operated on the loaded slice only, returning wrong results
  // with no signal. limit=0 everywhere; the limit=0 parse freeze was fixed long ago
  // (gen-guarded + yield, see the T108 note below). Windowed server-side loading for
  // 10k+ tables is T1129 step 2, if ever needed.
  const fetchLimit = 0;
  // T108: Raw Data windowed load — fetch a fast FIRST WINDOW (+ total), paint, then
  // background-fill the rest so first paint isn't gated on the whole row set. Grouped/
  // scoped keep a single full fetch (grouping needs all rows; scoped subset is small).
  const PAGE_SIZE = 200;    // T108: first-window size (small -> fast first paint + shorter window to switch during)
  const CHUNK_SIZE = 1000;  // T108: background-fill chunk (bigger bulk = fewer round-trips + fewer big re-renders; testing vs 500)
  // T109: progressive COLUMN loading (orthogonal to T108's row windowing). Wide tables
  // (BOM 248 cols) blow the 15s fetch timeout when all cols are fetched at once -> paint a
  // priority subset first, background-fill the rest in batches. Sized from S0 measurement:
  // ~24 cols/first paint ~1.3s; ~40-col batches ~1.4-3.5s each (safely under 15s).
  const PHASE1_COLS = 24;   // T109: priority columns fetched for first paint (+ sort/group fields)
  const COL_BATCH   = 40;   // T109: remaining columns fetched per background batch
  // T1006: phase-2 columns are no longer streamed just because they exist -- they
  // T108 S6: widgets opt in via allowWindowed (Table/index.jsx sets it for full-bleed
  // or Fixed-height flat views; Auto is excluded -- no internal scroll there, the
  // widget grows to full content, so filling thousands of rows would balloon the page).
  const _windowed = false;   // T108: windowing REVERTED per the maintainer (2026-07) — background re-sort churn as chunks arrive wasn't worth it; load everything at once (single limit=0 via fetchLimit). Gates OFF ALL windowing incl. S6 widget opt-in + backgroundFill (machinery left inert). Re-enable = restore: (isRaw || allowWindowed) && !((grouping?.length ?? 0) > 0) && !_scoped

  const loadBrDataRef = useRef(null);
  const abortRef = useRef(null);   // T108: AbortController for the current table load (cancel on switch)
  const fetchTimerRef = useRef(null);   // T108: coalesce rapid table switches / stale-config double-fire into ONE load
  const fillingRef = useRef(false); // T108 S6: background-fill in progress -- SSE replace-refetch skips (the fill's local-acc append would clobber it)
  const fillCountRef = useRef(0);   // T1006: column fills can overlap -> fillingRef is their OR, not "whoever finished last"
  // T1006: columns of this load that the phase-2 stream has NOT delivered yet.
  // Read only by _loadedColIds, so a replace-refetch asks for the columns the
  // grid actually holds instead of all 235 -- that was the 8.3s worst case.
  const unloadedColsRef = useRef(new Set());
  const fetchGenRef = useRef(0);
  const editingCellRef = useRef(null);
  const pendingPatchRef = useRef(0);
  // T292: an SSE event that arrives while a link write (batchBrLinks) is in
  // flight is DEFERRED, not dropped -- the timer bumps this tick, the SSE
  // effect re-runs and refetches once the write has settled.
  // T983: the bound is now WALL-CLOCK, not a retry count. The old cap of 15
  // attempts x 250 ms gave the write 3.75 s to finish; a link write on a table
  // whose formulas cascade (235 fields, 4351 rows, 26 lookups in one formula)
  // routinely runs longer, the retries ran out, and the event was dropped for
  // good -- the grid then kept pre-write values until F5. A deferred event must
  // never expire before the window it is waiting on; the ceiling exists only so
  // a leaked counter cannot retry forever.
  const [sseLinkRetryTick, setSseLinkRetryTick] = useState(0);
  const sseLinkRetryTimerRef = useRef(null);
  const sseLinkDeferSinceRef = useRef(0);
  const colForceTzRef  = useRef({});
  const linkedFieldsRef = useRef({});
  const workspaceUsersRef  = useRef(null);
  const dataKeyRef    = useRef({});
  const durationFmtRef  = useRef({});
  const fieldMetaRef  = useRef({});   // E18-S2: field_meta overlay {field_XXXX: {displayLabel?,linkReplacementText?,roleAccess?}}
  // E18-S3 mirror: the VIEWING role SET (View-As-adjusted user.roles) hides
  // globally role-blocked fields client-side. For real non-owners this is a
  // no-op (server already strips config + schema + data + field_meta); it
  // exists so an owner previewing via View-As sees what that role sees. Reads
  // the role LIST (rolesOf), NOT the single user.role — the scalar resolves to
  // 'owner' during a T65 opaque-slot preview, so the gate was skipped and
  // owner-only fields (roleAccess) leaked into the preview.
  const { user: _authUser } = useAuth();
  const viewRolesRef = useRef([]);
  viewRolesRef.current = rolesOf(_authUser);
  // T53: my own Baserow account id — suppress change-flash for my OWN edits
  // across EVERY table widget on my screen. `own` is per-widget (only the
  // widget I edited knows the patch); native last_modified_by (_lmb.id) lets ANY
  // widget recognise "this row's last change was me" and skip the flash.
  const myBrIdRef = useRef(null);
  myBrIdRef.current = _authUser?.baserow_user_id ?? null;

  // T195 S8: kind=field manual-order carrier -- a field OUTSIDE the widget's
  // column config (invisible by design, the manager provisions it and nothing
  // adds it to colOrder). Mirrored into refs so loadBrData / buildColumns
  // (long-lived closures) always see the current binding.
  const manualOrderCarrierRef = useRef(null);
  manualOrderCarrierRef.current = manualOrderCarrierFieldId || null;
  const manualOrderBoundRef = useRef(false);
  manualOrderBoundRef.current = !!manualOrderBound;
  // T276b: colorRules single-select fields (backgroundField / leftBorderField)
  // are the same class as the manual-order carrier -- OUTSIDE the widget's column
  // config, so without riding along their values never arrive and
  // resolveChannelColor colors nothing (a visible Status column colored, a hidden
  // OfferLanguage did not). T1256 retired its private ref: the ride-along set
  // below already carries the same ids, and the one place that read it now reads
  // that set, so a second copy could only drift.
  // T778: group-by fields are the FOURTH member of that same family. The designer
  // may now group by a column HIDDEN in this view (users still cannot -- GroupPanel
  // only ever lists visible columns), so the grouped field can sit outside
  // `visibleIds` and would never be fetched -> buildGroupTree reads undefined ->
  // every row collapses into a single "(empty)" group. Entries carry `fieldId`;
  // the bare-string / `id` shapes are tolerated exactly like activeGrouping does.
  const groupFieldsRef = useRef([]);
  groupFieldsRef.current = (grouping ?? [])
    .map(g => (typeof g === 'string' ? g : (g?.fieldId ?? g?.id)))
    .filter(Boolean);

  // === T783: THE RIDE-ALONG SET — one list, one place to extend ================
  // Fields the grid needs the VALUES of but does not necessarily SHOW as a visible
  // column. Baserow is asked for an explicit field list (`fieldsParam`) so wide
  // tables do not pay for every expensive JOIN, and anything missing from that list
  // simply arrives undefined -- silently, with a different symptom per consumer:
  // a sort that no-ops, a manual order with nothing to order by, rows that lose
  // their color, a group tree where every row falls into "(empty)".
  //
  // Five grew here one at a time (hidden setupSort, T195 S8 manual-order carrier,
  // T276b colorRules, T778 grouping, T1256 subtotal chips), each with its own copy of
  // "my ids" in two-to-three places, and each new one rediscovering that BOTH the
  // fetch list AND the refetch key have to be fed or the value only shows up when
  // some unrelated refetch happens to pull it in ("works sometimes").
  //
  // ADDING A SIXTH CONSUMER = extending the list below. It then automatically gets:
  //   * its value in `fieldsParam` (via `_rideAlong` -> `_sortOnlyIds` in loadBrData)
  //   * a refetch when the binding changes (via `sortOnlyKey`)
  //   * T109 phase-1 priority on wide tables, on first load AND on filter refetch
  // Nothing here makes a column visible: painting is governed by the widget column
  // config (and, for ids outside it, the ghost-column machinery in buildColumns).
  const rideAlongRef = useRef([]);
  rideAlongRef.current = [...new Set([
    ...(setupSort ?? []).map(s => (typeof s === 'string' ? s : s?.id)),
    ...(manualOrderCarrierFieldId ? [manualOrderCarrierFieldId] : []),
    ...(colorFieldIds ?? []), ...(hierarchy?.parentFieldId ? [hierarchy.parentFieldId] : []),   // T2085: the tree's parent link may be HIDDEN
    ...groupFieldsRef.current, ...(groupChips ?? []).map(c => c?.fieldId).filter(Boolean),   // T1256: a subtotal chip reads a column that may be HIDDEN here
  ])].filter(Boolean);

  const [brSourceId,  setBrSourceId]  = useState(null);
  const [brRows,      setBrRows]      = useState(null);
  const [total,       setTotal]       = useState(null);   // T108: full row count for windowed load
  const [brColDefs,   setBrColDefs]   = useState(null);
  // T195 S9: ids of the sort-only GHOST columns built below — the grid must hide
  // them (see the note at the ghost-column build site).
  const [ghostColIds, setGhostColIds] = useState(EMPTY_GHOSTS);
  const [colsReady,     setColsReady]     = useState(false);
  const [pendingFilterRowId, setPendingFilterRowId] = useState(null);
  const pendingFilterRef = useRef(null);
  const brRowsRef = useRef(null);
  const rowNewsRef = useRef(() => false);
  const own = useOwnEdits((keys) => rowNewsRef.current(rowsOfKeys(keys)));   // own-edit keys (rowId:fieldId); T2596: what they held back is read at the end
  const colsReadyRef = useRef(false);      // sync mirror for the stuck-load telemetry timer
  // T1028: WHERE the current load stands, for the stuck-load marker. "Not ready" on
  // its own says nothing about the cause -- a request still in flight, a load that
  // was aborted without bumping the generation (skeleton forever) and a thrown error
  // all look identical from the timer. Written on the load's own path, read only by
  // telemetry: dispatch -> fetch -> render, or aborted / error:<Name>.
  const loadPhaseRef = useRef('idle');
  const loadLegsRef = useRef(null);   // T1351: per-leg outcome of the load's Promise.all
  // T820: the WHERE of the CURRENT render, read by loadBrData instead of its own
  // closure. The main fetch effect dispatches through a 60ms coalescer, so the
  // WHERE captured when that effect RAN can already be stale when the timer
  // fires. On first mount it always is: useActiveUserTab resolves the designer's
  // DEFAULT tab in an effect (T270), i.e. one render after the fetch effect
  // registered -- so the initial load shipped the pre-resolution '' while the tab
  // bar already highlighted the default tab. Symptom: correct tab, unfiltered rows.
  const effectiveFiltersRef = useRef(effectiveFilters);
  effectiveFiltersRef.current = effectiveFilters;   // always-current: updated synchronously in render, not in effect
  // T820: WHERE+scope pair actually SENT by the last data fetch. The filter-change
  // effect below bails while the schema is still loading; without this the bail
  // was permanent (effectiveFilters never changes again), so a filter resolved
  // before colsReady was lost for the whole session. Comparing against what was
  // really sent lets that effect re-run on the colsReady flip and catch up --
  // and stay quiet when nothing drifted, so the first load is not fetched twice.
  const lastFetchedKeyRef = useRef(null);
  const rowsOfRef = useRef(null);   // T2494: table + source the rows on screen belong to
  const { flashed: flashCells, flash: markFlashed } = useFlashCells();
  useEffect(() => { brRowsRef.current = brRows; }, [brRows]);
  useEffect(() => { colsReadyRef.current = colsReady; }, [colsReady]);

  // T108 S6: limit for REPLACE-refetches (SSE / edit-under-filter). Windowed contexts
  // must never cap a replace at fetchLimit -- a widget's 200 cap would TRUNCATE
  // thousands of already-loaded rows, and raw's limit=0 re-parsed the whole table.
  // Refetch the LOADED range instead (offset 0). Non-windowed keeps fetchLimit.
  const _refetchLimit = () => _windowed ? Math.max(brRowsRef.current?.length ?? 0, PAGE_SIZE) : fetchLimit;

  // T1006: the columns this grid actually HOLDS = every field it knows about
  // minus the demand backlog. Every replace-refetch below (patch echo, batch
  // echo, scope flip, SSE) rebuilds WHOLE row objects, so it has to ask for
  // exactly this set: asking for more re-pays for lookups nobody is looking at
  // (the 8.5s this ticket is about), asking for less silently blanks a column
  // the user is looking at right now. With an empty backlog it is the old
  // `Object.keys(dataKeyRef.current)` byte-for-byte.
  const _loadedColIds = () => Object.keys(dataKeyRef.current).filter((id) => !unloadedColsRef.current.has(id));

  // Universal PATCH wrapper — tracks in-flight requests so SSE re-fetch is suppressed while any edit is saving
  const patchCell = (tableId, rowId, payload) => {
    // Suppress SSE flash for own edits: mark row+field keys for 5 s
    const _rkInv = Object.entries(dataKeyRef.current);
    const _humanFids = [];
    for (const _ft of Object.keys(payload)) {
      const _fid = _rkInv.find(([, t]) => t === _ft)?.[0];
      if (_fid) { own.mark(String(rowId) + ':' + _fid); _humanFids.push(_fid); }
    }
    // T1175: the user typed over it, so the "AI computed" marker has to go NOW.
    // The server drops the row on this same write (router_baserow_write
    // ._ai_prov_clear, override-wins); this only keeps the screen from showing a
    // marker for a value the user just typed themselves, until the next reload.
    if (_humanFids.length) markAiHuman(tableId, rowId, _humanFids);
    pendingPatchRef.current++;
    const _land = (fresh) => {   // the row as the server has it after this write
      const { row, news } = landOwnRow(fresh, brRowsRef.current, own, dataKeyRef.current, { alone: pendingPatchRef.current <= 1, myUserId: myBrIdRef.current });
      markFlashed(news); setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === rowId ? row : r) ?? null);
    };
    return patchBrRecord(tableId, rowId, payload, pageId, widgetId)
      .then(() => {
        const colOrder2 = _loadedColIds();
        const fieldsParam2 = colOrder2.length ? ['Id', ...colOrder2].join(',') : '';
        if (effectiveFilters?.length > 0 && (brRowsRef.current ?? []).some(r => (r.Id ?? r.id) === rowId)) {   // T2279: a row not held here is a hierarchy PATH row -- it never "matches", and the Will-be-filtered flag it would set silences all SSE
          // Active server filter: does the edited row still match? T2329: ask about THAT row (row_ids under
          // the same WHERE), not the whole filtered set (8k rows re-read per status change, GlitchTip #115).
          return getBrTableData(tableId, 0, fieldsParam2, effectiveFilters, pageId, widgetId, String(rowId))
            .then(res => {
              const freshRow = (res.list ?? []).find(r => (r.Id ?? r.id) === rowId);
              if (!freshRow) {
                // Row no longer matches filter — show green indicator, apply on outside click
                pendingFilterRef.current = { filteredRows: (brRowsRef.current ?? []).filter(r => (r.Id ?? r.id) !== rowId) };
                setPendingFilterRowId(rowId);
                getBrRow(tableId, rowId, fieldsParam2)
                  .then(r2 => { const fr = r2?.list?.[0]; if (fr) setBrRows(prev => prev?.map(r => (r.Id??r.id)===rowId ? fr : r) ?? null); })
                  .catch(() => {});
              } else {
                // Row still passes filter: update edited row only (single-row, preserves freshDups positioning)
                _land(freshRow);
              }
            })
            .catch(() => {});
        } else {
          return getBrRow(tableId, rowId, fieldsParam2)
            .then(res => { if (res?.list?.[0]) _land(res.list[0]); })
            .catch(() => {});
        }
      })
      .finally(() => {
        pendingPatchRef.current = Math.max(0, pendingPatchRef.current - 1);
      });
  };

  // Batch cell writes (fill-handle / paste): the per-row patchCell loop used to
  // take seconds (sequential PATCH + refetch per row) and an F5 mid-way killed
  // the JS with only the first rows persisted. This sends the WHOLE set as one
  // /rows/bulk-patch request, with the same own-edit bookkeeping as patchCell
  // (SSE-flash suppression per touched cell + the pendingPatch refetch guard),
  // then does ONE scoped /data refetch of just the touched rows so formulas /
  // lookups / lastModified land in panel shape. (The batch echo is REST-shaped
  // -- e.g. singleSelect as {id,value,color} objects, not label strings -- and
  // must NOT be written into brRows.) items = [{id, <fieldTitle>: value, ...}].
  // Refetch is best-effort: on failure the optimistic values stay visible and
  // the SSE pipeline reconciles on the next event.
  // Refetch of just the rows a batch write touched, in panel shape. Best-effort
  // by design: the caller decides what a failure to re-read means.
  const _refetchTouched = (tableId, items) => {
    const colOrder2 = _loadedColIds();
    const fieldsParam2 = colOrder2.length ? ['Id', ...colOrder2].join(',') : '';
    const ids = items.map(it => it.id);
    return getBrRowsByIds(tableId, ids, fieldsParam2)
      .then(res => {
        const fresh = new Map((res?.list ?? []).map(r => [String(r.Id ?? r.id), r]));
        if (fresh.size) setBrRows(prev => prev?.map(r => fresh.get(String(r.Id ?? r.id)) ?? r) ?? null);
      })
      .catch(() => {});
  };

  const bulkPatchCells = (tableId, items) => {
    const _rkInv = Object.entries(dataKeyRef.current);
    for (const it of items) {
      for (const _ft of Object.keys(it)) {
        if (_ft === 'id' || _ft === 'Id') continue;
        const _fid = _rkInv.find(([, t]) => t === _ft)?.[0];
        if (_fid) own.mark(String(it.id) + ':' + _fid);
      }
    }
    pendingPatchRef.current++;
    // T1116 S4: a write touching MORE THAN ONE ROW is accepted, not awaited --
    // the same rule as bulk delete. A single-row edit stays synchronous: T1104
    // measured one cell at ~1s even on a 179-computed-field table, so a job row
    // per keystroke-scale edit would add bookkeeping and a pill flicker without
    // removing any wait a human can feel.
    if (items.length > 1) {
      return bulkPatchBrRows(tableId, items, pageId, widgetId, { mode: 'async' })
        .then(async (accepted) => {
          if (!accepted?.job_id) {           // server without the async path
            return _refetchTouched(tableId, items);
          }
          const job = await watchJob(accepted.job_id, { label: i18n.t('toast.savingCells', { ns: 'table' }) });
          reportJob(job);
          // Reconcile from the server either way. On success this shows the
          // computed columns Baserow recalculated; on failure it shows what
          // actually survived, which is the honest answer when part of a
          // multi-chunk write went through and part did not.
          await _refetchTouched(tableId, items);
          if (!job || job.status !== 'done') {
            const err = new Error(job?.error || 'bulk patch did not complete');
            err.reconciled = true;   // the grid already shows the truth; do not roll back
            err.reported = true;     // T1293: reportJob above already named this outcome
            throw err;
          }
          return undefined;
        })
        .finally(() => {
          pendingPatchRef.current = Math.max(0, pendingPatchRef.current - 1);
        });
    }
    return bulkPatchBrRows(tableId, items, pageId, widgetId)
      .then(() => _refetchTouched(tableId, items))
      .catch(err => {
        // Uncertain outcome: re-read the touched rows so the grid shows what the
        // server actually holds, and flag the error so callers skip their
        // rollback. A second, delayed read covers the common case where Baserow
        // was still committing when we gave up; SSE reconciles anything later.
        if (isWriteOutcomeUncertain(err)) {
          if (err) err.reconciled = true;
          _refetchTouched(tableId, items);
          setTimeout(() => _refetchTouched(tableId, items), 5000);
        }
        throw err;
      })
      .finally(() => {
        pendingPatchRef.current = Math.max(0, pendingPatchRef.current - 1);
      });
  };

  // T1479: the 184 lines that computed this moved to utils/buildColumns.js.
  // What is left here is the APPLYING -- nine setters, four refs and one
  // localStorage write -- in exactly the order they ran before. Nothing inside
  // the computation read those refs back, which is why deferring every write to
  // this wrapper is behaviour-identical rather than merely equivalent-looking.
  const buildColumns = (cfg, schemaMap = {}) => {
    const m = computeColumnModel(cfg, schemaMap, {
      isRaw, authUser: _authUser, allowUserSort, LS_SORT_KEY,
      viewRoles: viewRolesRef.current, fieldMeta: fieldMetaRef.current,
      manualOrderCarrier: manualOrderCarrierRef.current,
      manualOrderBound: manualOrderBoundRef.current,
      rideAlong: rideAlongRef.current, setupSort: setupSortRef.current,
      durationFmtRef, tableId, pageId, widgetId,
    });
    // Same two operations the in-place mutation performed, and only for the ids
    // it touched -- a fresh map here would drop entries outside colOrder.
    Object.assign(colForceTzRef.current, m.forceTzSet);
    m.forceTzUnset.forEach((id) => { delete colForceTzRef.current[id]; });
    setFieldTypes(m.typeMap);
    setFieldOptions(m.optsMap);
    setRichTextCols(m.rtSet);
    fieldTitlesRef.current = m.titlesMap;
    dataKeyRef.current = m.dkMap;
    linkedFieldsRef.current = m.linkedByColId;
    setColLabels(prev => ({ ...prev, ...m.labelsMap }));
    if (m.sortingInit) setSorting(m.sortingInit);
    if (m.cfgLocked) {
      setColLocked(m.cfgLocked);
      if (LS_KEY) { writeJSON(LS_KEY, m.cfgLocked); }
    }
    // Identity-stable: a fresh array on every rebuild would churn TableGrid's
    // colHidden memo (and everything keyed off it) for an unchanged set.
    setGhostColIds(prev => (prev.length === m.ghostIds.length && prev.every((v, i) => v === m.ghostIds[i])) ? prev : m.ghostIds);
    setBrColDefs(m.colDefs);
    setColsReady(true);
  };

  // T108: background-fill remaining rows in CHUNKS (non-blocking; first window already
  // painted). Each chunk appends -> footer "loaded / total" climbs (200 -> 1200 -> ...)
  // AND every JSON.parse stays small so the main thread never blocks for long (a single
  // limit=0 fetch of ~6700 rows froze it on parse = the "hang"). gen-guarded + yield
  // between chunks so a fast table switch / filter change aborts responsively; on
  // failure keep what loaded. Shared by initial load, filter refetch and SSE top-up (S6).
  const backgroundFill = async (srcId, fieldsParam, filters, rowIds, firstRows, tot, gen, signal) => {
    let acc = firstRows;
    fillingRef.current = true;
    try {
      while (acc.length < tot) {
        if (gen !== fetchGenRef.current) return;            // switched / reset -> stop
        const res = await getBrTableData(srcId, CHUNK_SIZE, fieldsParam, filters, pageId, widgetId, rowIds, acc.length, false, signal);
        if (gen !== fetchGenRef.current) return;
        const page = res.list ?? [];
        if (!page.length) break;
        acc = acc.concat(page);                             // compute next OUTSIDE updater (deferred-updater guard)
        // T1292: the head of `acc` is the rows as they looked when this fill
        // STARTED, so committing it verbatim replayed every cell edit made while
        // the fill was in flight. Rebase the already-loaded prefix onto what is on
        // screen now (the newly fetched page is not in `live`, so it passes
        // through untouched) and carry that forward, so the next chunk builds on
        // the truth too.
        acc = rebaseRowsOntoLive(acc, brRowsRef.current);
        setBrRows(acc);                                     // sync commit (transition reverted 2026-07-03)
        if (page.length < CHUNK_SIZE) break;
        await new Promise(r => setTimeout(r, 0));            // yield so a switch/click registers between chunks
      }
    } catch (_e) { if (_e?.name !== 'AbortError' && gen === fetchGenRef.current) setTotal(acc.length); /* real failure: stop spinner, keep what loaded */ }
    finally { fillingRef.current = false; }
  };

  // T109: background-fill remaining COLUMNS for wide tables (orthogonal to T108's row
  // backgroundFill). Phase-1 already painted a priority column subset across all rows;
  // here we fetch the rest of the columns in batches (COL_BATCH) and MERGE them into the
  // existing rows BY ID. The merged array is computed SYNCHRONOUSLY from brRowsRef
  // (deferred-updater guard — never build `next` inside a setState updater). gen-guarded +
  // yields between batches so a table switch / filter change aborts responsively. Never
  // clobbers a cell the user just edited (own, keyed rowId:field_XXXX). Row order
  // is stable across batches (same ORDER BY "order"), so merge-by-Id can't cross wires.
  const backgroundColFill = async (srcId, phase2Ids, filters, rowIds, gen, signal) => {
    if (!phase2Ids?.length) return;
    fillCountRef.current += 1;
    fillingRef.current = true;
    // T1178: fetched values WAIT HERE between flushes. The merge is O(rows x
    // ACCUMULATED width) -- it rebuilds every row object, and that object gets
    // wider with every batch -- so what the main thread pays for is the number of
    // MERGES, not the size of a batch. Measured on BOM (860: 234 fields, 4351
    // rows) before this change: 6 batches -> 6 full rebuilds -> 1456 ms inside the
    // merge plus 763 ms of GC from 6 x 4351 discarded objects, longest single task
    // 1541 ms, 4285 ms of blocked thread in total. Buffering the payloads and
    // flushing TWICE pays that cost twice instead of six times. The buffer holds
    // references to values that already exist in the parsed payload (~one pointer
    // per cell), so it costs pointers, not a second copy of the data.
    let pendById = new Map();   // rowId -> { title: value } collected since the last flush
    let pendCols = [];          // [field_XXXX, title] collected since the last flush
    let pendHeld = [];          // column ids to mark HELD -- only once their values are really in the rows

    // Returns false when the fill was superseded mid-merge (caller must stop).
    const flush = async () => {
      if (!pendCols.length) return true;
      const cols = pendCols, byId = pendById, held = pendHeld;
      pendCols = []; pendById = new Map(); pendHeld = [];
      // Merge helper -- pure, reusable for the chunked pass and the conflict re-pass.
      const _mergeRow = (row) => {
        const add = byId.get(row.Id ?? row.id);
        if (!add) return row;
        const rid = row.Id ?? row.id;
        const merged = { ...row };
        for (const [fid, title] of cols) {
          const k = String(rid) + ':' + fid;
          if (own.has(k)) { if (title in add && !sameValue(add[title], row[title])) own.hold(k); continue; }  // don't clobber a just-edited cell
          if (title in add) merged[title] = add[title];
        }
        return merged;
      };
      // Switch-hang fix (2026-07-03): the merge used to build ALL rows in one
      // synchronous pass — 4298 rows x up-to-248 accumulated props per batch was a
      // 150-400ms uninterruptible block, and with several batches back-to-back the
      // main thread had no gap for a table-switch click to land. Build `next` in
      // slices with a yield between them so no single task exceeds ~50ms.
      const cur = brRowsRef.current ?? [];
      let next = new Array(cur.length);
      const STEP = 800;
      for (let s2 = 0; s2 < cur.length; s2 += STEP) {
        if (gen !== fetchGenRef.current) return false;          // switched mid-merge -> stop
        const end2 = Math.min(s2 + STEP, cur.length);
        for (let j = s2; j < end2; j++) next[j] = _mergeRow(cur[j]);
        if (end2 < cur.length) await new Promise((r) => setTimeout(r, 0));
      }
      if (gen !== fetchGenRef.current) return false;
      // Rare race: a concurrent writer (cell edit updater) replaced brRows while we
      // were yielding mid-merge — our snapshot `cur` is stale and committing `next`
      // would drop that write. Re-merge ONCE synchronously against the fresh rows
      // (payload already parsed, byId ready — bounded one-off cost).
      if (brRowsRef.current !== cur) next = (brRowsRef.current ?? []).map(_mergeRow);
      brRowsRef.current = next;                                 // sync ref BEFORE setState (deferred-updater guard)
      setBrRows(next);   // sync commit (transition reverted 2026-07-03 — see first-paint note; chunked merge above stays)
      // T1006: these columns are now HELD -- replace-refetches may ask for them.
      // Marked at FLUSH, not at fetch: until the values are in the rows, a
      // replace-refetch that skipped them would paint the column empty.
      for (const id of held) unloadedColsRef.current.delete(id);
      return true;
    };

    try {
      const batches = [];
      for (let i = 0; i < phase2Ids.length; i += COL_BATCH) batches.push(phase2Ids.slice(i, i + COL_BATCH));
      for (let b = 0; b < batches.length; b++) {
        if (gen !== fetchGenRef.current) return;                 // switched / reset -> stop
        const batch = batches[b];
        const res = await getBrTableData(srcId, fetchLimit, ['Id', ...batch].join(','), filters, pageId, widgetId, rowIds, 0, false, signal);
        if (gen !== fetchGenRef.current) return;
        const list = res.list ?? [];
        if (!list.length) continue;
        const dk = dataKeyRef.current;
        const cols = batch.map((fid) => [fid, dk[fid]]).filter(([, t]) => t);  // [field_XXXX, rowKey/title]
        if (!cols.length) continue;
        for (const r of list) {
          const rid = r.Id ?? r.id;
          let slot = pendById.get(rid);
          if (!slot) { slot = {}; pendById.set(rid, slot); }
          for (const [, title] of cols) if (title in r) slot[title] = r[title];
        }
        pendCols.push(...cols);
        pendHeld.push(...batch);
        // Flush on the FIRST batch — columns appearing quickly is the whole point of
        // progressive fill — and on the LAST. Everything between rides in the buffer:
        // on a wide table the batches arrive seconds apart, so coalescing BY TIME
        // would never merge them; only coalescing by count does.
        if (b === 0 || b === batches.length - 1) {
          if (!(await flush())) return;
        }
        await new Promise((r) => setTimeout(r, 0));              // yield so a switch/click registers between batches
      }
      await flush();   // last batch returned empty / was skipped: commit what is buffered
    } catch (_e) { /* AbortError or real failure: keep whatever columns loaded */ }
    finally { fillCountRef.current = Math.max(0, fillCountRef.current - 1); fillingRef.current = fillCountRef.current > 0; }
  };

  // === T1006: demand-driven phase 2 ===========================================
  // Column fetches are CHAINED, not fired in parallel: a fast horizontal scroll
  // would otherwise stack several multi-second queries against one connection
  // pool (T1002's ceiling) for windows the user has already left behind.
  //
  // But a chain alone made the wait WORSE on a fast scroll (the maintainer, 2026-08-12:
  // "szybko scrolluje i dlugo czekam"): five windows flown past meant the batch
  // for the window he actually STOPPED on sat behind four he no longer cared
  // about. So a queued demand carries the epoch it was born in, and a fill from
  // an older epoch never starts -- its columns go back to the backlog, where the
  // idle backfill picks them up. Only the one request already in flight can
  // still be in front of you, never a queue of them.
  // T1006: key for the remembered column window -- per widget AND per table, so
  // two widgets on one page showing the same table do not overwrite each other.
  const _colWindowKey = () => `${pageId ?? ''}:${widgetId ?? ''}:${tableId ?? ''}`;

  // T1006: what phase 1 should aim at. The remembered window first (that is where
  // the user will be looking the moment the grid paints), then the leftmost
  // columns to fill the rest of the budget -- same request either way, so the
  // left edge rides along for free. Ids that no longer exist in the config are
  // dropped: a remembered window must never resurrect a deleted column.
  const _phase1Focus = (allColIds, visibleIds) => {
    const remembered = (_lastColWindow.get(_colWindowKey()) ?? []).filter((id) => allColIds.includes(id));
    return remembered.length ? [...remembered, ...visibleIds] : visibleIds;
  };

  // Public: "these columns are on screen". Pure MEMORY now -- it records the
  // window so the next load of this table can aim phase 1 at it. It no longer
  // triggers a fetch: see the note on _startColFill for why demand-driven
  // loading was reverted.
  const ensureColumns = (ids) => {
    if (!Array.isArray(ids) || !ids.length) return;
    _lastColWindow.set(_colWindowKey(), ids);
  };

  // === T1006 REVERTED to the T109 stream (2026-08-12) =========================
  // Demand-driven phase 2 was measurably cheaper on the server and clearly worse
  // to use. The maintainer, after three attempts to tune it: parked on the last columns a
  // return cost ~9s against ~2s on the first ones, and loading at the left then
  // scrolling hard to the right meant ~30s before the right-hand columns filled
  // in -- worse than anything before the ticket.
  //
  // The flaw was structural, not a constant to tune. Column fetches share ONE
  // serial chain (they must: parallel multi-second queries on one connection
  // pool is T1002's ceiling). Whatever is interactive therefore waits behind
  // whatever is bulk, and every guard added to fix that -- settle window, epoch
  // supersede, yield-between-batches -- only moved the queueing around, because
  // the interactive path and the bulk path were competing for the same single
  // lane. The eager stream has no such competition: it starts once, it finishes,
  // and by the time the user scrolls the columns are simply there.
  //
  // KEPT from this ticket, because both were wins independent of the demand
  // machinery: replace-refetches ask for the columns actually HELD instead of
  // all 235 (that was the 8.3s worst case, fired on every SSE event), phase 1
  // aims at the remembered window, the phasing threshold is a cost estimate
  // rather than a column count, and link metadata is one query instead of 38.
  const _startColFill = (srcId, ids, filters, rowIds, gen, signal) => {
    unloadedColsRef.current = new Set(ids ?? []);
    if (!ids?.length) return;
    backgroundColFill(srcId, ids, filters, rowIds, gen, signal);
  };

  const loadBrData = async (srcId, cfg, gen, signal) => {
    if (gen !== undefined && gen !== fetchGenRef.current) return;
    // T205: a refresh fired WITHOUT a generation (schema-changed listener in
    // TableGrid, post-import reload) used to leave `gen` undefined all the way
    // into backgroundColFill, whose every batch is guarded by
    // `gen !== fetchGenRef.current` (no undefined check) -> the T109 phase-2
    // column stream aborted on its first iteration. On a wide table (>30 cols)
    // only the ~24 priority columns kept data and every other column rendered
    // BLANK. Invisible until T197 stopped remounting on field edits (the remount
    // always passed a real gen). Claim a fresh generation instead: it supersedes
    // any in-flight load (correct — this refetch replaces it) and lets our own
    // phase-2 fill pass the guard.
    if (gen === undefined) gen = ++fetchGenRef.current;
    loadBrDataRef.current = (s, c) => loadBrData(s, c);
    const _t0 = performance.now();
    if (isDevHost()) console.log('[TableGrid] loadBrData', srcId);
    setBrSourceId(srcId);
    if (LS_SOURCE_KEY) { writeRaw(LS_SOURCE_KEY, srcId); }
    try {
      // Build visible-fields list to avoid Baserow fetching ALL columns with expensive JOINs
      const colOrder = cfg.colOrder ?? Object.keys(cfg.columns ?? {});
      const visibleIds = colOrder.filter(id => cfg.columns?.[id]?.visible !== false);
      // T783: the ride-along set (hidden setupSort + T195 S8 manual-order carrier +
      // T276b colorRules + T778 grouping) is computed ONCE at the top of the hook.
      // Extend it there, not here -- this call site and sortOnlyKey below must never
      // drift apart again.
      const _rideAlong = rideAlongRef.current;
      const _sortOnlyIds = _rideAlong.filter(id => !visibleIds.includes(id));
      // A widget WITHOUT a column config (list / master-detail via ListView,
      // widgetColConfigRef=null) has an EMPTY visibleIds but still needs EVERY
      // field -- card title + slot fields + photo, all resolved from schemaMap
      // (buildColumns already falls back to Object.keys(schemaMap) here). Deriving
      // fieldsParam from visibleIds+sortOnly then collapses to just "Id,<sortField>"
      // the moment a default sort exists -> Baserow returns only those two columns,
      // blanking every other card field + the thumbnail (fine with NO sort ONLY
      // because _allColIds is then empty -> fieldsParam '' -> fetch all fields).
      // Fall back to all-fields (fieldsParam '') whenever there is no column config.
      const _allColIds = visibleIds.length ? [...visibleIds, ..._sortOnlyIds] : [];
      // T109: progressive column loading for wide tables (see _splitPhaseCols). Priority
      // phase-1 (sort/group + left viewport) across ALL rows -> fast paint; the rest streamed
      // in batches (backgroundColFill). Replaces T108 _wideRowCap. Scoped/windowed = single fetch.
      const _canPhase = PHASE_COLUMNS && !_scopeEmpty && !_scoped && !_windowed;
      const { phased: _phased, phase1: _phase1, phase2: _phase2 } = _canPhase
        // T778: was `g?.id` -- grouping entries carry `fieldId` (GroupingTab writes
        // it, buildGroupTree reads it), so this mapped to a list of `undefined` and
        // group fields never actually got phase-1 priority on wide tables.
        ? _splitPhaseCols(_allColIds, _phase1Focus(_allColIds, visibleIds), _rideAlong, groupFieldsRef.current, PHASE1_COLS, _fetchCost(tableId, _allColIds.length))
        : { phased: false, phase1: _allColIds, phase2: [] };
      const fieldsParam = _phase1.length ? ['Id', ..._phase1].join(',') : '';
      if (isDevHost()) console.log(`[TableGrid] cols: ${_allColIds.length}${_phased ? ' phased ' + _phase1.length + '+' + _phase2.length : ''}, fieldsParam: ${fieldsParam ? 'yes' : 'none (all)'}`);

      // T820: read the WHERE off the ref, NOT this closure -- see effectiveFiltersRef.
      // Snapshotted ONCE here so the first window, the background row fill and the
      // phase-2 column stream of THIS load all speak about the same filter.
      const _where = effectiveFiltersRef.current;
      lastFetchedKeyRef.current = fetchKey(_where, rowIdsParam);
      loadPhaseRef.current = 'fetch';   // T1028
      // T1351: `phase:'fetch'` says the await never returned, NOT which of the three
      // legs was missing -- Promise.all is silent about the ones that did land, and
      // establishing it for the 2026-09-02 event took one server-log window per leg.
      const _legs = loadLegsRef.current = { data: 'pending', fields: 'pending', fmeta: 'pending' };
      const _leg = (n, p) => p.then((v) => { _legs[n] = 'ok'; return v; },
                                    (e) => { _legs[n] = 'err:' + ((e && e.name) || 'unknown'); throw e; });
      const [dataRes, fieldsRes, fmRes] = await Promise.all([
        _leg('data', _scopeEmpty ? Promise.resolve({ list: [] }) : getBrTableData(srcId, _windowed ? PAGE_SIZE : fetchLimit, fieldsParam, _where, pageId, widgetId, rowIdsParam, 0, _windowed, signal)),
        _leg('fields', getBrFields(srcId, pageId, widgetId)),
        _leg('fmeta', getFieldMeta(srcId).catch(() => ({}))),   // E18-S2: fail-open — never block render
      ]);
      if (gen !== undefined && gen !== fetchGenRef.current) return;
      loadPhaseRef.current = 'render';   // T1028: served; everything past here is local work
      const _firstRows = dataRes.list ?? [];
      if (isDevHost()) console.log(`[TableGrid] data+schema: ${(performance.now()-_t0).toFixed(0)}ms — ${_firstRows.length} rows${_windowed ? ' (window)' : ''}`);
      brRowsRef.current = _firstRows;   // T109: sync ref so backgroundColFill's first batch merges into this base
      // REVERTED 2026-07-03 (was startTransition, commit a9c36d84): wrapping the
      // first-paint commit in a transition introduced a TOTAL main-thread freeze
      // (keyboard dead, no timers, no telemetry possible) when the user clicked
      // ANYTHING while the load was in flight — deterministic repro: open BOM,
      // click the mode pill ~1.3s in. React restarts an interrupted transition
      // render from scratch; with this tree that interplay livelocked. Commits
      // stay SYNCHRONOUS — the 100-300ms block per commit is the safe trade.
      setBrRows(_firstRows);
      setTotal(_windowed && typeof dataRes.total === 'number' ? dataRes.total : _firstRows.length);
      const schemaMap = {};
      (fieldsRes?.fields ?? []).forEach(f => { schemaMap[f.id] = f; });
      // E18-S2: enrich schemaMap entries with global display properties from field_meta
      const _fmFields = fmRes?.fields ?? {};
      for (const fid of Object.keys(_fmFields)) {
        if (!schemaMap[fid]) continue;
        const _fm = _fmFields[fid];
        // T829 S5: ONE enrichment allowlist for every surface. This block was a
        // hand-copied twin of utils/fieldMeta.applyFieldMeta (record detail, forms,
        // designer) and silently missed each new key -- field_meta.location shipped
        // working in the record detail and dead in the grid for exactly that reason.
        // Per-surface suppression stays with the consumers: Raw Data drops
        // displayLabel when it BUILDS the labels (see labelsMap / !isRaw), not here.
        schemaMap[fid] = applyFieldMeta(schemaMap[fid], _fm);
      }
      fieldMetaRef.current = _fmFields;
      schemaMapRef.current = schemaMap;
      buildColumns(cfg, schemaMap);   // sync (transition reverted 2026-07-03, see first-paint note above)
      if (isDevHost()) console.log(`[TableGrid] ready: ${(performance.now()-_t0).toFixed(0)}ms total`);
      if (_windowed && typeof dataRes.total === 'number' && _firstRows.length < dataRes.total) {
        backgroundFill(srcId, fieldsParam, _where, rowIdsParam, _firstRows, dataRes.total, gen, signal);
      }
      // T109: first paint done with priority columns -> the rest waits in the
      // T1006 backlog until something on screen asks for it (ensureColumns).
      _startColFill(srcId, _phase2, _where, rowIdsParam, gen, signal);
      // T1006 S5: remember what this table actually costs, so the NEXT load can
      // decide by cells instead of by column count. Rows from what was served,
      // weights from the schema just built -- both are only knowable now.
      _profileTable(tableId, _windowed && typeof dataRes.total === 'number' ? dataRes.total : _firstRows.length,
                    Object.keys(dataKeyRef.current), schemaMap);
    } catch (e) {
      // T1028: record the outcome BEFORE the AbortError early-return. That branch
      // leaves colsReady false on purpose (a superseded load must not paint), so it
      // is the one shape the stuck marker cannot tell apart from a hang on its own.
      loadPhaseRef.current = e?.name === 'AbortError' ? 'aborted' : 'error:' + (e?.name || 'unknown');
      if (e?.name === 'AbortError') return;
      console.error('[TableGrid] source fetch error', e);
      setColsReady(true);
    }
  };

  const { reloadBrData, moveRowNative } = useGridReload({ tableId, widgetColConfigRef, loadBrData, pendingPatchRef, pageId, widgetId });   // T2028

  // Ride-along fields that are NOT visible need their value pulled into fieldsParam
  // (and, for sort fields, a ghost column) — both are built inside loadBrData /
  // buildColumns, which only run on the fetch effect below. That effect's key is
  // widgetColConfig-derived and deliberately excludes setupSort / grouping, so
  // pointing any of them at a hidden field would apply the setting but never fetch
  // the value: a sort that silently no-ops, a group tree of one "(empty)" bucket,
  // rows with no color. Hence this second key, over the HIDDEN part of the same
  // ride-along list — so the fetch list and the refetch trigger cannot drift.
  // Direction toggles, collapse toggles and bindings on already-visible fields
  // leave it unchanged: no refetch, no blank flash.
  const _cfgForSort = widgetColConfigRef.current ?? {};
  const _visForSort = (_cfgForSort.colOrder ?? Object.keys(_cfgForSort.columns ?? {}))
    .filter(id => _cfgForSort.columns?.[id]?.visible !== false);
  const sortOnlyKey = JSON.stringify(
    rideAlongRef.current.filter(id => !_visForSort.includes(id)).slice().sort()
  );

  // Fetch/refetch when tableId, widgetColConfig, or the hidden-sort-field set changes.
  // T108: abort in-flight load immediately + COALESCE. A table switch fires tableId then
  // dataColConfigKey (two renders -> two loads, one with stale fields), and fast A->B->C would
  // fire a full load per table -> pile-up = "hang". Abort + reset to skeleton now, then dispatch
  // ONE load after a short quiet window -> only the table you land on loads (no stale-config
  // fetch, no pile-up on rapid switching).
  useEffect(() => {
    if (!tableId) return;
    if (abortRef.current) abortRef.current.abort();
    if (fetchTimerRef.current) clearTimeout(fetchTimerRef.current);
    // Reset stale state before loading new table
    if (!sameRows(rowsOfRef, [tableId, widgetColConfigRef.current?.sourceTableId], lastFetchedKeyRef.current, fetchKey(effectiveFiltersRef.current, rowIdsParam))) { setBrRows(null); setTotal(null); }   // T108
    setBrColDefs(null); setColsReady(false);
    setFieldTypes({}); setFieldOptions({});
    fetchTimerRef.current = setTimeout(() => {
      abortRef.current = new AbortController();
      const _sig = abortRef.current.signal;
      const gen = ++fetchGenRef.current;
      // Column config = widget config embedded in page config (single source of truth).
      const cfg = widgetColConfigRef.current ?? null;
      loadPhaseRef.current = 'dispatch';   // T1028
      const _dispatchAt = Date.now();      // T1028: wall clock — a throttled timer is not elapsed time
      if (cfg?.sourceTableId) loadBrData(cfg.sourceTableId, cfg, gen, _sig);
      else loadBrData(tableId, cfg ?? {}, gen, _sig);
      // Stuck-load marker: if STUCK_AFTER_MS after this dispatch the SAME gen is still
      // current (user didn't switch away) and columns never became ready, report the
      // state remotely. Error paths set colsReady(true) -> no fire. Why the threshold
      // and what the payload is for: see hooks/stuckLoadReport.js.
      setTimeout(() => {
        if (gen !== fetchGenRef.current || colsReadyRef.current) return;
        reportStuckLoad(() => ({
          tableId,
          rows_landed: brRowsRef.current ? brRowsRef.current.length : null,
          phase: loadPhaseRef.current,
          legs: loadLegsRef.current ? { ...loadLegsRef.current } : null,   // T1351: which leg never came back
          elapsed_ms: Date.now() - _dispatchAt,
          stuck_after_ms: STUCK_AFTER_MS,
        }));
      }, STUCK_AFTER_MS);
    }, 60);
    return () => { if (fetchTimerRef.current) clearTimeout(fetchTimerRef.current); };
  }, [tableId, dataColConfigKey, sortOnlyKey]); // eslint-disable-line

  // T108/T109: kill ORPHAN background loops on UNMOUNT. Raw Data unmounts the whole
  // grid between table switches (RawDataPage gates the grid behind `!schema` -> Spinner
  // while the new table's schema loads), so the in-instance abort + gen machinery in
  // the fetch effect above NEVER fires for a switch: the dead instance's
  // backgroundFill / backgroundColFill keep looping inside their closure — their own
  // fetchGenRef is never bumped again, their AbortController is never aborted — and
  // hammer the server with multi-MB col-batch fetches of a table nobody is viewing.
  // Measured (2026-07-03, BOM<->Faktury rapid switch): 2 orphan col-fills kept issuing
  // 40-col x 4298-row batches for 20s+ after the switch, saturating the backend so
  // every LIVE load slowed 2-4x (phase-1 1.4s -> 3.5s) and the client kept parsing +
  // merging discarded multi-MB responses = the perceived page hang / 15-20s loads.
  // Gen bump stops a loop at its next check even when no fetch is in flight (mid-merge
  // / mid-yield); abort rejects the in-flight request immediately. The coalescer timer
  // is already cleared by the fetch effect's own cleanup, so no new load can dispatch
  // from a dead instance either.
  useEffect(() => () => {
    fetchGenRef.current++;
    if (abortRef.current) abortRef.current.abort();
  }, []);

  // T92 S2 / E1 S7a: react to a SCOPE change (scopeRowIds / linkedIds). The main
  // fetch effect above keys on tableId+config only and the SSE effect keys on
  // lastEvent, so a pure scope change -- e.g. a child row was just linked to /
  // unlinked from the host record -- would otherwise never refetch. Worse, an SSE
  // refetch that raced ahead with the OLD scope would drop a freshly-linked row
  // permanently (nothing brought it back). Refetch DATA ONLY here (no schema
  // reload, no blank flash). The ref guard skips the initial render (the main
  // effect already loaded that scope) and waits until brSourceId (schema) exists.
  // T1175: one fetch per table for the "AI computed" markers. Here rather than
  // in the cell, because the endpoint answers for the WHOLE table in one call --
  // asking per cell would be 4351 requests on BOM. Cheap, cached in the store,
  // and failure is silent: a missing marker is cosmetic, never a broken grid.
  useEffect(() => {
    if (brSourceId) ensureAiProvenance(brSourceId);
  }, [brSourceId]);

  const _rowIdsParamRef = useRef(rowIdsParam);
  useEffect(() => {
    if (!_scoped) { _rowIdsParamRef.current = rowIdsParam; return; }
    if (_rowIdsParamRef.current === rowIdsParam) return; // unchanged (incl. first run)
    if (!brSourceId) return;                              // schema not loaded yet; retry when set
    _rowIdsParamRef.current = rowIdsParam;
    // T108 S6: a scope flip mid-load cancels the stale fetch (parse of a large
    // discarded response blocks the main thread). Scoped is never windowed, so
    // there is no background-fill to protect here; the abort also DEDUPES the
    // pre-existing double fetch on scope change (this effect + the filter effect
    // below both fire on rowIdsParam -- the later, identical fetch wins).
    if (abortRef.current) abortRef.current.abort();
    abortRef.current = new AbortController();
    const _sig = abortRef.current.signal;
    const colOrder2 = _loadedColIds();
    const fieldsParam2 = colOrder2.length ? ['Id', ...colOrder2].join(',') : '';
    (_scopeEmpty ? Promise.resolve({ list: [] }) : getBrTableData(brSourceId, fetchLimit, fieldsParam2, effectiveFilters, pageId, widgetId, rowIdsParam, 0, false, _sig))
      .then(res => { const _l = res.list ?? []; setBrRows(_l); setTotal(_l.length); })
      .catch(() => {});
  }, [rowIdsParam, brSourceId]); // eslint-disable-line

  // SSE: re-fetch data when Baserow fires a change event for our table
  // T2596: one reader for the event and for the end of an own-edit protection; false = not now, nothing was read.
  const rowNews = (ev) => {
    if (!brSourceId) return false;
    if (editingCellRef.current) return false; // skip re-fetch while a cell overlay is open
    if (pendingPatchRef.current > 0) return false; // skip re-fetch while checkbox PATCHes are in-flight
    if (pendingFilterRef.current) return false; // don't override pending filter indicator state
    if (hasPendingInsert()) return false; // skip re-fetch while optimistic row is in-flight (avoid wiping tmp row)
    if (fillingRef.current) return false; // T108 S6: background-fill running -- its local-acc append would clobber this replace-refetch; the fill is fetching fresh chunks anyway
    // T292: a link write is in flight; this event predates it or is its own echo,
    // so refetching NOW returns pre-write truth and blanks the optimistic chip
    // (appears -> disappears -> appears). Link edits use batchBrLinks, never
    // patchCell, so pendingPatchRef never covered them. DEFER, don't drop: the
    // write resolves after Baserow committed, so the retry sees the new value.
    if (hasPendingLinkWrite()) {
      if (!sseLinkDeferSinceRef.current) sseLinkDeferSinceRef.current = Date.now();
      if (Date.now() - sseLinkDeferSinceRef.current < SSE_LINK_DEFER_MAX_MS) {
        clearTimeout(sseLinkRetryTimerRef.current);
        sseLinkRetryTimerRef.current = setTimeout(() => setSseLinkRetryTick(t => t + 1), SSE_LINK_RETRY_MS);
      }
      return false;
    }
    sseLinkDeferSinceRef.current = 0;
    // Re-fetch only data rows (not schema) — cheap
    const colOrder2 = _loadedColIds();
    const fieldsParam2 = colOrder2.length ? ['Id', ...colOrder2].join(',') : '';
    // T53 flash + T1292: commit the server's rows MINUS the cells this client just
    // wrote and still waits on (this read may predate that write). Both paths below.
    const _commit = (newRows) => { const prev = brRowsRef.current; const _flash = changedCellKeys(newRows, prev, dataKeyRef.current,
      { myUserId: myBrIdRef.current, ownPatchedKeys: own }); if (_flash.length) markFlashed(_flash);
      setBrRows(preserveOwnEdits(newRows, prev, own, dataKeyRef.current, own.hold)); };
    // T1984: the event names its rows -> read + merge only those (utils/mergeChangedRows.js), not the whole table (T1981 OOM).
    const _plan = planRowEvent(ev, brRowsRef.current, _scoped ? scopeRowIds : null);
    if (_plan) { runRowEvent(_plan, () => brRowsRef.current, (ids) => getBrTableData(brSourceId, 0, fieldsParam2, effectiveFilters, pageId, widgetId, ids, 0, false,
      abortRef.current?.signal), (m) => { _commit(m); if (!_windowed) setTotal(m.length); }); return true; }
    // T108 S6: windowed -> refetch the LOADED range (limit=loadedCount, offset 0)
    // + count, instead of fetchLimit (raw's limit=0 re-parsed the whole table on
    // every SSE change; a widget's 200 cap would TRUNCATE thousands of loaded rows).
    (_scopeEmpty ? Promise.resolve({ list: [] }) : getBrTableData(brSourceId, _refetchLimit(), fieldsParam2, effectiveFilters, pageId, widgetId, rowIdsParam, 0, _windowed, abortRef.current?.signal))
      .then(res => {
        const newRows = res.list ?? []; _commit(newRows);
        if (_windowed && typeof res.total === 'number') {
          setTotal(res.total);
          // Top-up: a row created BEYOND the loaded range (new rows sort last) would
          // otherwise stay invisible and leave the footer spinner stuck at N/N+1.
          if (newRows.length < res.total) backgroundFill(brSourceId, fieldsParam2, effectiveFilters, rowIdsParam, newRows, res.total, fetchGenRef.current, abortRef.current?.signal);
        } else if (!_windowed) {
          setTotal(newRows.length);   // T108 S6: keep total honest after an SSE replace (row add/delete)
        }
      })
      .catch(() => {});
    return true;
  };
  useEffect(() => { rowNewsRef.current = rowNews; });
  useEffect(() => {
    if (!lastEvent || !tableId || String(lastEvent.table) !== String(tableId)) return;
    if (!rowNews(lastEvent)) holdRowsOf(lastEvent, own);   // T2596: skipped news of a cell I just wrote
  }, [lastEvent, sseLinkRetryTick]); // eslint-disable-line

  // T292: drop the deferred-refetch timer on unmount.
  // T1006: and the column-demand settle timer -- it fires 150ms after the last
  // scroll, so unmounting mid-gesture would otherwise leave it running.
  useEffect(() => () => { clearTimeout(sseLinkRetryTimerRef.current); }, []);

  // T983: rows announced as stale by a link write (state/rowRefresh, emitted in
  // the API layer for every /links endpoint). The write already changed the
  // chips optimistically at the call site; what is missing is everything
  // DERIVED from those links -- formulas, lookups, rollups, counts -- which the
  // call site cannot know about. patchCell has always closed this gap by
  // refetching the whole row after a PATCH; link writes go a different way and
  // had no equivalent, so a formula over a link_row field kept its pre-write
  // value until an SSE echo happened to land, or until F5 when it did not.
  //
  // Deliberately a per-row merge, not loadBrData(): a full reload of a widget's
  // scope would fight the fill/window logic and repaint the whole grid for one
  // changed row.
  const staleRowsRef = useRef(new Set());
  const staleTimerRef = useRef(null);
  const staleSinceRef = useRef(0);
  const [staleTick, setStaleTick] = useState(0);

  useEffect(() => {
    const _tid = brSourceId ?? tableId;
    if (_tid == null) return undefined;
    const onStale = (e) => {
      const rows = e?.detail?.rows || [];
      let hit = false;
      for (const r of rows) {
        if (!r || r.rowId == null) continue;
        if (String(r.tableId) !== String(_tid)) continue;
        staleRowsRef.current.add(String(r.rowId));
        hit = true;
      }
      if (hit) { staleSinceRef.current = staleSinceRef.current || Date.now(); setStaleTick(t => t + 1); }
    };
    window.addEventListener(ROWS_STALE_EVENT, onStale);
    return () => window.removeEventListener(ROWS_STALE_EVENT, onStale);
  }, [brSourceId, tableId]);

  useEffect(() => {
    if (!staleTick || !brSourceId) return undefined;
    if (!staleRowsRef.current.size) return undefined;
    const run = () => {
      // Same guards the SSE replace-refetch honours, for the same reasons: a
      // picker still open means clicks are still being buffered (a refetch now
      // would repaint the cell without them), and an in-flight PATCH or
      // optimistic insert owns the row for the moment. Wait it out -- unlike an
      // SSE echo there is nothing to lose by being late, the server value is
      // already committed.
      if (editingCellRef.current || pendingPatchRef.current > 0 || hasPendingLinkWrite() || hasPendingInsert()) {
        if (Date.now() - staleSinceRef.current < STALE_ROW_MAX_WAIT_MS) {
          staleTimerRef.current = setTimeout(run, STALE_ROW_RETRY_MS);
        } else {
          staleRowsRef.current.clear();
          staleSinceRef.current = 0;
        }
        return;
      }
      const loaded = new Set((brRowsRef.current ?? []).map(r => String(r.Id ?? r.id)));
      const ids = [...staleRowsRef.current].filter(id => loaded.has(id));
      staleRowsRef.current.clear();
      staleSinceRef.current = 0;
      if (!ids.length) return;
      const colOrder2 = _loadedColIds();
      const fieldsParam2 = colOrder2.length ? ['Id', ...colOrder2].join(',') : '';
      // ONE request for the whole set (same shape as bulkPatchCells' refetch) --
      // a `replace` announces two rows and an undo replay can announce several.
      getBrRowsByIds(brSourceId, ids, fieldsParam2)
        .then((res) => {
          const fresh = new Map((res?.list ?? []).map(r => [String(r.Id ?? r.id), r]));
          if (fresh.size) setBrRows(prev => prev?.map(r => fresh.get(String(r.Id ?? r.id)) ?? r) ?? null);
        })
        .catch(() => {});
    };
    clearTimeout(staleTimerRef.current);
    staleTimerRef.current = setTimeout(run, 0);
    return () => clearTimeout(staleTimerRef.current);
  }, [staleTick, brSourceId]);

  // T798: hiding a row deleted by an action button is now ONE hook shared with
  // the widgets that fetch their own rows (Calendar, Kanban, Gallery, Timeline,
  // Miniatures). It filters at read time, so brRows state, the SSE merge and
  // brRowsRef keep seeing the untouched list -- and a failed write needs no
  // snapshot to restore, the id is simply unmarked. Replaces T775b's local
  // snapshot-and-reappend copy, which only ever covered this hook's consumers.
  const visibleBrRows = useRowsMinusDeleted(brSourceId ?? tableId, brRows);

  // Pending filter row: apply filter when user clicks outside the highlighted row
  useEffect(() => {
    if (!pendingFilterRowId) return;
    const handler = (e) => {
      const rowEl = document.querySelector('[data-row-id="' + pendingFilterRowId + '"]');
      if (rowEl?.contains(e.target)) return;
      if (pendingFilterRef.current) { setBrRows(pendingFilterRef.current.filteredRows); pendingFilterRef.current = null; }
      setPendingFilterRowId(null);
    };
    document.addEventListener('mousedown', handler, true);
    return () => document.removeEventListener('mousedown', handler, true);
  }, [pendingFilterRowId]);


  // Prefetch workspace users when collaborators fields are present
  useEffect(() => {
    if (Object.values(fieldTypes).includes('collaborators') && !workspaceUsersRef.current) {
      getBrWorkspaceUsers().then(r => { workspaceUsersRef.current = r?.users ?? []; }).catch(() => {});
    }
  }, [fieldTypes]);

  // Re-fetch data when filter (filters) changes — no schema reload, no skeleton flash
  useEffect(() => {
    // T820: brSourceId/colsReady are GUARDS, so they belong in the deps. Without
    // them the bail below was terminal: a filter that resolved before the schema
    // landed (useActiveUserTab picking the designer's DEFAULT tab one render after
    // mount) never came back, because effectiveFilters does not change a second
    // time. With them the effect re-runs on the colsReady flip and catches up.
    if (!brSourceId || !colsReady) return;
    // T820: ...which means this now also fires right after the initial load, with
    // the SAME filter it already fetched. Compare against what was actually SENT
    // (loadBrData stamps it) and stand down when nothing drifted -- otherwise every
    // first paint would pay for a second, identical fetch. Deliberately NOT stamped
    // by the scope-change effect above: leaving its key stale keeps the pre-existing
    // double fetch on a scope flip (deduped there by abort) exactly as it was.
    if (lastFetchedKeyRef.current === fetchKey(effectiveFilters, rowIdsParam)) return;
    // T108 S6: two-phase on filter change too. The old single fetch at fetchLimit
    // re-parsed the WHOLE table (raw: limit=0) on every filter tweak = the same
    // main-thread hang the initial load was cured of. Windowed -> fast first
    // window (+count) then shared backgroundFill; non-windowed unchanged. The
    // abort (not just the gen bump) also cancels the PREVIOUS filter's in-flight
    // first-window fetch and background-fill, so rapid filter changes never stack
    // large stale parses.
    const gen = ++fetchGenRef.current;
    if (abortRef.current) abortRef.current.abort();
    abortRef.current = new AbortController();
    const _sig = abortRef.current.signal;
    const _cfg2 = widgetColConfigRef.current ?? {};
    const _order2 = _cfg2.colOrder ?? Object.keys(_cfg2.columns ?? {});
    const _visible2 = _order2.filter(id => _cfg2.columns?.[id]?.visible !== false);
    const colOrder2 = Object.keys(dataKeyRef.current);
    // T109: phase the wide-table filter refetch too (else a broad filter re-hits the >15s fetch).
    const _canPhase2 = PHASE_COLUMNS && !_scopeEmpty && !_scoped && !_windowed;
    const { phase1: _p1f, phase2: _p2f } = _canPhase2
      // T783: was a hand-rolled setupSort + carrier list here, MISSING the T276b
      // colorRules fields -- so row colors had phase-1 priority on first load but
      // dropped to phase 2 after every filter change. One ride-along list, both
      // call sites. (T778 fixed the group ids in the next argument: they were read
      // as `g?.id`, i.e. always undefined.)
      ? _splitPhaseCols(colOrder2, _phase1Focus(colOrder2, _visible2), rideAlongRef.current, groupFieldsRef.current, PHASE1_COLS, _fetchCost(tableId, colOrder2.length))
      : { phase1: colOrder2, phase2: [] };
    const fieldsParam2 = _p1f.length ? ['Id', ..._p1f].join(',') : '';
    const _limit = _windowed ? PAGE_SIZE : fetchLimit;
    lastFetchedKeyRef.current = fetchKey(effectiveFilters, rowIdsParam);
    (_scopeEmpty ? Promise.resolve({ list: [] }) : getBrTableData(brSourceId, _limit, fieldsParam2, effectiveFilters, pageId, widgetId, rowIdsParam, 0, _windowed, _sig))
      .then(res => {
        if (gen !== fetchGenRef.current) return;
        const first = res.list ?? [];
        setBrRows(first);
        brRowsRef.current = first;   // T109: base for backgroundColFill merge
        // Also fixes a stale-total footer bug: a filter shrinking the row set kept
        // the old total -> loaded < total -> footer spinner stuck forever.
        setTotal(_windowed && typeof res.total === 'number' ? res.total : first.length);
        if (_windowed && typeof res.total === 'number' && first.length < res.total) {
          backgroundFill(brSourceId, fieldsParam2, effectiveFilters, rowIdsParam, first, res.total, gen, _sig);
        }
        _startColFill(brSourceId, _p2f, effectiveFilters, rowIdsParam, gen, _sig);   // T109: stream the remaining columns
      })
      .catch(() => {});
  }, [effectiveFilters, rowIdsParam, brSourceId, colsReady]); // eslint-disable-line

  // Rebuild column defs when widgetColConfig changes (user toggled visibility) — no re-fetch
  useEffect(() => {
    if (!widgetColConfigRef.current) return;
    const sm = schemaMapRef.current;
    if (!Object.keys(sm).length) return;
    buildColumns(widgetColConfigRef.current, sm);
  }, [dataColConfigKey]); // eslint-disable-line

  // T264 fix: customLabel is DISPLAY_ONLY — deliberately stripped from
  // dataColConfigKey so committing a per-view label never triggers the
  // refetch+blank-flash. Side effect: neither the load effect nor the
  // buildColumns effect above re-runs on a label edit, so colLabels kept
  // showing the old (global) header text until a full reload. This cheap
  // effect re-derives ONLY the header labels from the always-current config
  // whenever any customLabel actually changes — instant update from BOTH edit
  // surfaces (header right-click popover and the WCP columns gear). Raw Data
  // untouched (truth mode). Chain per column: local customLabel > global
  // displayLabel > key dropped (getLabel then falls back to the field title).
  const _labelsKey = JSON.stringify(
    Object.entries(widgetColConfigRef.current?.columns ?? {})
      .map(([id, c]) => [id, String(c?.customLabel ?? '')])
      .filter(([, v]) => v !== '')
      .sort()
  );
  useEffect(() => {
    const cfg = widgetColConfigRef.current;
    if (!cfg || isRaw) return;
    const sm = schemaMapRef.current ?? {};
    setColLabels(prev => {
      const next = { ...prev };
      Object.keys(cfg.columns ?? {}).forEach((id) => {
        if (!/^field_\d+$/.test(id)) return;
        const _cl = String(cfg.columns[id]?.customLabel ?? '').trim();
        const v = _cl || sm[id]?.displayLabel;
        if (v) next[id] = v;
        else delete next[id];
      });
      return next;
    });
  }, [_labelsKey]); // eslint-disable-line

  // Reset Baserow state when source is cleared (used to prevent stale data bleeding into static view)
  const clearBrState = () => {
    setBrRows(null); setBrColDefs(null); setBrSourceId('');
    setFieldTypes({}); setFieldOptions({});
  };

  return {
    brSourceId, brRows: visibleBrRows, setBrRows, total, brColDefs, colsReady,
    ghostColIds,   // T195 S9: sort-only columns the grid must not paint
    colForceTzRef, linkedFieldsRef, workspaceUsersRef, dataKeyRef, durationFmtRef,
    fieldMetaRef,    // E18-S2: field_meta overlay (displayLabel, linkReplacementText per field_XXXX)
    loadBrDataRef, fetchGenRef, editingCellRef, pendingPatchRef,
    patchCell, bulkPatchCells, moveRowNative, loadBrData, reloadBrData, clearBrState,
    ensureColumns,   // T1006: records the on-screen column window for the next load's phase 1
    pendingFilterRowId, flashCells,
  };
}
