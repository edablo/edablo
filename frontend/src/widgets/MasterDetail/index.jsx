// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/MasterDetail/index.jsx
// E7 S3 -- "Master detail" FULL-BLEED page widget: left = a `list` view of
// records (cards, toolbar, grouping -- the E7 S0-S2 ListView renderer via
// ViewRouter), right = the clicked record rendered INLINE (RecordDetailPane,
// the same RecordLayoutEngine hosting as RecordDetailView -- no modal, nothing
// greyed out). Clicking a card swaps the right pane; clicking a linked record
// INSIDE the right pane still opens the normal record modal stack on top
// (edablo:open-record -> RecordHostStack), untouched.
//
// URL contract (spec 1.2): the previewed record lives in the QUERY STRING as
// ?rec={tableId}-{rowId} appended to the page path -- orthogonal to the
// /r/{tid}/{rid} modal-stack segments (RecordHostStack now preserves the
// search on every navigation). Deep-linkable; selection changes use
// navigate(..., { replace: true }) so Back/Forward stay clean.
//
// Selection rules (spec 1.11): cold load without ?rec= -> auto-select the
// FIRST record of the current (filtered/sorted) list; empty list -> the right
// pane shows "No records to display"; a selected record excluded by a later
// search/filter STAYS in the right pane (URL = source of truth) -- selection
// is cleared ONLY when the selected record is DELETED (onRowsDeleted from the
// list), after which auto-first / empty-state apply again.
//
// T961: the widget ALSO mounts EMBEDDED in a composer section (fullBleed prop
// from InterfaceCanvas, default false). Embedded mode keeps the spec 1.11
// selection rules but holds the selection in LOCAL state instead of ?rec= --
// the query param is a page-level singleton, and two embedded instances on
// different tables would tug-of-war it through auto-first (each parses null,
// selects its own first row, rewrites the param, loops forever on replace
// navigations). Deep-linking stays a full-page privilege. The viewport
// page-fit effect runs when full-bleed OR when the list view's autoHeight
// (HeightModeControl in the list Display cfg, default Auto) is on -- Auto in a
// section means "fill the remaining viewport", the record_detail precedent.
// Embedded Fixed reports null so the user's grid h owns the cell; a height
// drag in InterfaceCanvas flips autoHeight to false in the same gesture.
//
// The widget holds its OWN v2 envelope in config.envelope (LinkedViewWidget
// pattern, but with a FREE table picker -- seeded by MasterDetailConfig in the
// WCP; pageconfig_schema.normalize_widget ignores non-data widget types so the
// envelope rides through as opaque JSON). ViewRouter is imported via
// React.lazy ON PURPOSE -- a static import would close the known module cycle
// (registry -> MasterDetail -> ViewRouter -> viewRenderers -> ...) that can
// bake an undefined renderer (white page, runtime-only). Same as
// LinkedViewWidget.jsx.

import { useState, useEffect, useMemo, useRef, useCallback, useContext } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { parseStack, buildPath } from '../../utils/recordStackPath';
import { Columns2, ChevronLeft } from 'lucide-react';
import useNarrowViewport from '../../hooks/useNarrowViewport';   // T711: one pane at a time on phones
import { isSinglePane } from './singlePane';   // T1346
import { ROW_HEIGHT, MARGIN } from '../../constants.js';
import { PageIdContext } from '../../context/PageIdContext';
import RecordDetailPane from '../../components/RecordDetailPane';
import { prefetchRecord } from '../../api/recordCache';
import usePrintState from '../../hooks/usePrintState';   // T297: master owns this cell's print identity
import ViewRouter from '../ViewRouter';
import { useTranslation } from 'react-i18next';   // T1447


export default function MasterDetailWidget({ config = {}, widgetId = null, actionWidgetId = null, onHeightChange = null, fullBleed = false }) {
  const { t } = useTranslation('common');   // T1447
  const wId = actionWidgetId || widgetId;
  const pageId = useContext(PageIdContext);
  const location = useLocation();
  const navigate = useNavigate();

  // Effective v2 envelope from config.envelope (seeded by MasterDetailConfig).
  // No/empty envelope -> unconfigured placeholder.
  const envelope = useMemo(() => {
    const src = config?.envelope;
    if (!src || typeof src !== 'object' || !Array.isArray(src.views) || !src.views.length) return null;
    return { ...src, _v: 2, type: 'data', shared: { ...(src.shared || {}), databaseId: 'baserow' } };
  }, [config?.envelope]);
  const tableId = envelope?.shared?.tableId ?? null;
  const listWidth = Number(config?.listWidth) > 0 ? Number(config.listWidth) : 360;
  // T711: below `md` the two panes cannot share 390 px (measured 2026-09-02 on
  // Panel Pracownika: the detail got ~200 px and record titles broke per
  // character). Render ONE pane: the list until a row is picked, then the
  // record with a Back row. This is render LOGIC, hence the hook, not `md:`.
  const narrowViewport = useNarrowViewport();
  const rootRef = useRef(null);   // T1346: declared here -- the width observer below reads it (it used to sit lower, next to the fit effect)
  // T1346: the pane WIDTH decides (an iPad in portrait is above md and still
  // left the record ~220 px); the viewport rule stays as the floor.
  const [rootW, setRootW] = useState(0);
  useEffect(() => {
    const el = rootRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => { const w = entries[0]?.contentRect?.width; if (w != null) setRootW(Math.round(w)); });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const narrow = isSinglePane(narrowViewport, rootW);
  // T961 (verify feedback): the list Display cfg mounts HeightModeControl
  // (defaultAuto), which writes autoHeight onto the envelope's SINGLE list view
  // (index 0 -- MasterDetailConfig's applyEnvelopePatch(env, 0) contract). In a
  // page list that key drives useHeightCap; inside MD the list runs the
  // fullBleed path, so the WIDGET consumes it instead: embedded + Auto fills
  // the remaining viewport (same fit() as the page variant, matching the
  // record_detail precedent "Auto fills the viewport"), embedded + Fixed lets
  // the saved grid h own the cell. Mirror HeightModeControl's default exactly.
  const listTc = envelope?.views?.[0]?.typeConfig ?? {};
  const autoH = listTc.autoHeight ?? (listTc.widgetSize === 'XL' || listTc.maxHeight === 'XL' || true);

  // ── URL = source of truth for the selection (?rec={tableId}-{rowId}) ──────
  const locPathRef = useRef(location.pathname);
  locPathRef.current = location.pathname;
  const locSearchRef = useRef(location.search);
  locSearchRef.current = location.search;

  // T1940: embedded keeps its OWN key (rec_<widget>), so two instances never
  // tug-of-war one param (the T961 loop), and only a user click writes it.
  const recKey = fullBleed ? 'rec' : (wId ? 'rec_' + wId : null);
  const parsedRec = useMemo(() => {
    if (!recKey) return null;
    const m = /^(\d+)-(\d+)$/.exec(new URLSearchParams(location.search).get(recKey) || '');
    if (!m) return null;
    if (tableId == null || String(m[1]) !== String(tableId)) return null;
    return { tableId: m[1], rowId: m[2] };
  }, [recKey, location.search, tableId]);
  // T961: embedded selection lives in component state; full-bleed stays on the
  // URL. Both modes flow through the same selectedRowId / setRec pair, so the
  // auto-first, delete-clear and prefetch logic below is mode-blind.
  const [localRec, setLocalRec] = useState(null);
  const selectedRowId = fullBleed ? (parsedRec?.rowId ?? null) : (localRec ?? parsedRec?.rowId ?? null);

  // T297: the PRINT identity of this cell is the SELECTED RECORD through its
  // record layout -- the list half is navigation chrome, so a page PDF prints
  // the record, not the row list. The inner ListView registers its own list
  // state under the same wId first; this registration runs later (parent
  // effects follow children) and printRegistry keeps the LAST one, so the
  // master deliberately overrides it.
  usePrintState(wId, () => {
    if (tableId == null) return null;
    return {
      kind: 'view', viewType: 'master_detail', tableId,
      selectedRowId: selectedRowId != null ? Number(selectedRowId) : null,
      recordLayoutId: config?.recordLayoutId ?? null,
    };
  });

  const setRec = useCallback((rowId, auto = false) => {   // T1940: auto = the pre-selection, never a user's move
    if (!fullBleed) {
      setLocalRec(rowId != null ? String(rowId) : null);
      if (auto) return;   // T1940: local only -- no URL write, no closing a pasted link's cards
      // T1201 S3: the selection is local here, but the record STACK never is --
      // it lives in the page pathname either way, so a tile click has to drop it
      // in this branch too. Missed on the first pass because the ticket described
      // the full-bleed path and both master-detail pages in the sandbox are the
      // other kind: the fix went out covering the case nobody could reach.
      const { basePath: bp } = parseStack(locPathRef.current);
      const esp = new URLSearchParams(locSearchRef.current);
      if (recKey && rowId != null) esp.set(recKey, String(tableId) + '-' + String(rowId)); else if (recKey) esp.delete(recKey);
      const es = esp.toString();
      navigate({ pathname: bp, search: es ? '?' + es : '' }, { replace: true });
      return;
    }
    const sp = new URLSearchParams(locSearchRef.current);
    if (rowId == null) sp.delete('rec');
    else sp.set('rec', String(tableId) + '-' + String(rowId));
    const s = sp.toString();
    // T1201 S3: picking another tile also CLOSES any record windows opened from
    // the previous one -- they describe an element that is no longer on screen.
    // The stack lives in the pathname (`/r/<table>/<row>` repeated), so dropping
    // it means rebuilding the path without those segments; changing `?rec=` alone
    // left the windows standing, which is the bug. `replace` as before: choosing a
    // tile is not a history step, and the tower it closes belonged to another one.
    // Granica reguly (the maintainer): master-detail only -- under a plain TABLE a click
    // swaps the record inside the open window (T250) and must keep doing that.
    const { basePath } = parseStack(locPathRef.current);
    navigate({ pathname: auto ? locPathRef.current : buildPath(basePath, []), search: s ? '?' + s : '' }, { replace: true });
  }, [fullBleed, navigate, tableId, recKey]);

  // Visible (sorted+filtered) row ids reported by the list -- drives auto-first.
  const [visIds, setVisIds] = useState([]);
  const handleVisibleRows = useCallback((ids) => setVisIds(Array.isArray(ids) ? ids : []), []);

  // Auto-select the first record when nothing is selected (spec 1.11a). A
  // selection excluded by a filter is NOT cleared (1.11c) -- only a delete of
  // the selected record clears it (onRowsDeleted below), re-arming this rule.
  useEffect(() => {
    if (narrow) return;   // T711: on a phone the list IS the first screen; nothing pre-opens
    if (tableId == null || selectedRowId != null || !visIds.length) return;
    setRec(visIds[0], true);
  }, [tableId, selectedRowId, visIds, setRec, narrow]);

  const handleSelect = useCallback((row) => {
    const rid = row?.Id ?? row?.id;
    if (rid != null) setRec(rid);
  }, [setRec]);

  // Perf (Airtable-feel switching): warm the record SWR cache (api/recordCache)
  // for the selection's immediate NEIGHBOURS (next + prev), so a click on an
  // adjacent card paints instantly from cache while it revalidates. Deferred
  // 400ms so the SELECTED record's own fetch always wins the connection, and
  // limited to 2 rows on purpose: the record endpoint is heavy (Baserow REST +
  // PG per call), so a wider greedy prefetch burst can itself trip the backend.
  // prefetchRecord is silent (never raises the offline overlay) and no-ops per
  // id once warm, so re-runs on selection change cost nothing for warm ids.
  useEffect(() => {
    if (tableId == null || selectedRowId == null || !visIds.length) return;
    const t = setTimeout(() => {
      const idx = visIds.findIndex((id) => String(id) === String(selectedRowId));
      if (idx < 0) return;
      if (visIds[idx + 1] != null) prefetchRecord(tableId, visIds[idx + 1], pageId, wId);
      if (visIds[idx - 1] != null) prefetchRecord(tableId, visIds[idx - 1], pageId, wId);
    }, 400);
    return () => clearTimeout(t);
  }, [tableId, visIds, selectedRowId, pageId, wId]);

  const handleRowsDeleted = useCallback((ids) => {
    if (selectedRowId == null) return;
    if ((ids || []).some((id) => String(id) === String(selectedRowId))) setRec(null);
  }, [selectedRowId, setRec]);

  // ── Fill the page height (no page scroll): report rows via onHeightChange ─
  // Measured once + on window resize; scroller.scrollTop is added back so a
  // scrolled page never inflates the result (loop-proof).
  const onHCRef = useRef(onHeightChange);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);
  useEffect(() => {
    if (!fullBleed && !autoH) {
      // T961: embedded Fixed -- the saved grid h owns the cell. Null the
      // override so a stale Auto report cannot shadow it (the layout memo in
      // InterfaceCanvas falls back via `heightOverrides[id] ?? w.h`).
      const cb = onHCRef.current;
      if (cb) cb(null);
      return;
    }
    const fit = () => {
      const cb = onHCRef.current; const el = rootRef.current;
      if (!cb || !el) return;
      const scroller = el.closest('.overflow-y-auto');
      const top = el.getBoundingClientRect().top + (scroller ? scroller.scrollTop : 0);
      const avail = window.innerHeight - top - 24; // scroller p-4 bottom + buffer
      const rows = Math.max(24, Math.floor((avail + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1])));
      cb(rows);
    };
    fit();
    window.addEventListener('resize', fit);
    return () => window.removeEventListener('resize', fit);
  }, [fullBleed, autoH]);

  return (
    <div ref={rootRef} className="h-full flex overflow-hidden bg-surface rounded-xl">
      {tableId == null ? (
        <div className="flex-1 flex flex-col items-center justify-center gap-1.5 text-fg-faint">
          <Columns2 size={32} strokeWidth={1.5} />
          <p className="text-sm">{t('masterDetail.setupEmpty')}</p>
        </div>
      ) : (
        <>
          {/* T961: min/max clamp so a narrow embedded cell never starves the
              detail pane -- harmless in the page variant (55% of a viewport
              comfortably exceeds the 360px default). */}
          <div className={narrow ? (selectedRowId != null ? 'hidden' : 'h-full w-full') : 'shrink-0 h-full border-r border-line'}
               style={narrow ? undefined : { width: listWidth, minWidth: 200, maxWidth: '55%' }}>
            <ViewRouter
                widget={envelope}
                widgetId={wId}
                isDev={false}
                // The left list must fill its column and scroll INSIDE it
                // (useHeightCap fullBleed path), not grow to content height and
                // push the outer scroll -- true for the page variant (T160) and
                // for an embedded grid cell (T961) alike, so this stays
                // unconditionally fullBleed.
                fullBleed
                selectedRowId={selectedRowId}
                onRecordSelect={handleSelect}
                onVisibleRowsChange={handleVisibleRows}
                onRowsDeleted={handleRowsDeleted}
            />
          </div>
          {/* Always a flex column: the pane sits in a flex-1/min-h-0 child, which only
              gets a height from a flex parent -- on desktop the plain block wrapper
              rendered the record layout at 0 px (the maintainer, 2026-09-02 19:40). */}
          <div className={narrow ? (selectedRowId == null ? 'hidden' : 'flex-1 min-w-0 h-full flex flex-col') : 'flex-1 min-w-0 h-full flex flex-col'}>
            {narrow && selectedRowId != null && (
              <button type="button" onClick={() => setRec(null)}
                className="shrink-0 flex items-center gap-1 h-11 px-3 text-sm text-fg-2 border-b border-line hover:bg-surface-2">
                <ChevronLeft size={16} /> Back to list
              </button>
            )}
            <div className="flex-1 min-h-0">
              <RecordDetailPane
                tableId={tableId}
                rowId={selectedRowId}
                pageId={pageId}
                widgetId={wId}
                recordLayoutId={config?.recordLayoutId ?? null}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
}
