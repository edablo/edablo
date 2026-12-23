// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/RawDataPage.jsx — E12 S0–S4: Raw Data browser + schema editor
// Access: browse = owner or the `designer` capability; schema mutations
// ("+ Add field", "+ New table", table menu) = the same bar — available on LIVE
// too (the old DEV-only gate is gone). The per-tenant raw_data_roles /
// schema_edit_roles lists this header used to name went out in T1568; T1151 had
// already moved both gates onto the capability. Gates mirror View-As via
// useRawAccess; the server enforces every /api/raw endpoint on the REAL role.
// T1629 (the maintainer, 2026-09-12): table DELETE now matches the server instead of
// hiding below owner. It sat narrower for three weeks after T1151 admitted the
// designer server-side — safe, but a divergence rather than a rule, and the
// comment defending it had stopped being true. Widened on purpose.
// Left: table list fetched from /api/raw/tables (+ S3 table CRUD: create /
//       rename / delete).
// Right: ViewRouter with a SYNTHETIC v2 envelope spread on the widget ROOT
// (ViewRouter/useWidgetViews read widget.shared / widget.views — NOT
// widget.config). TableWidget refuses to mount TableGrid without a columns
// map, so the page fetches /api/raw/tables/{id}/schema first and derives
// columns/colOrder keyed field_XXXX (D3) from the live schema.
// D2 saved views: GET /api/raw/tables/{id}/saved-views feeds the envelope —
// non-empty saved views REPLACE the synthetic one (each sanitized against the
// live schema: force type 'table', drop dead fields, APPEND new live fields
// visible — a freshly created field must show up immediately on the schema-
// editing page — and re-apply the raw flag set). Empty list -> the synthetic
// 'All records' fallback, unchanged. Owners manage views via ViewTabsBar
// (allowedTypes ['table']) + the RawViewConfig popover (Columns / Filter /
// Grouping / Sort / Colors); every mutation goes through patchRawWidget ->
// optimistic local state + debounced PUT (flushed on table switch / unmount).
// Per-view developer filter lives in view.typeConfig.filters — the raw
// shared.developerFilter stays empty so viewToFlat lets it through.
// PageIdContext "__raw" powers SSE live-refresh (backend accepts any pageId;
// fan-out is per ?tables=). RecordHostStack + RecordFormHost are mounted here
// because this route does not go through InterfacePage — row expand and
// inline record creation need their global event listeners.
// Route: /workspace/databases  /workspace/databases/:tableId/*  (wildcard keeps /r/{tid}/{rid} record
// segments on this page instead of falling through to InterfacePage).

import { ACCENT } from '../constants';
import { collatorCompare } from '../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { canBuild, isRealOwner } from '../utils/roles';   // T2416
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth }                           from '../context/AuthContext';
import useCarryIntoDesigner, { leaveRawData } from '../hooks/useCarryIntoDesigner';   // T1765, T2018
import { apiGet, apiPost } from '../api/client';   // T1479: apiPatch left with the rename
import { Sentry }                            from '../observability/sentry';   // stuck-schema telemetry (2026-07-03)
import { getRecordLayouts, getRecordForms } from '../api/builder';   // T1479: the base clone/detach calls left with useRawAdminOps
import useRawAccess                          from '../hooks/useRawAccess';
import useFieldIssues, { useIssueCounts }    from '../hooks/useFieldIssues';   // T972: the shared tenant health scan
import ViewRouter                            from '../widgets/ViewRouter';
import Spinner                               from '../components/Spinner';
import useEscapeKey                          from '../hooks/useEscapeKey';
import { PageIdContext }                     from '../context/PageIdContext';
import RecordLayoutsPanel                     from '../components/RecordLayoutsPanel';
import { showToast } from '../utils/toast';   // T1479: the loading-toast pair left with the admin actions
import { RAW_PAGE_ID, buildRawWidget, stripDerivedRawFlags, setRawColumnProp } from '../utils/rawDataEnvelope';
import useRecordLayouts                     from '../hooks/useRecordLayouts';
import { CopyId } from '../components/rawData/RawSidebarBits';
import RawDataOverlays                      from '../components/rawData/RawDataOverlays';
import RawTablesSidebar                      from '../components/rawData/RawTablesSidebar';
import RawViewToolbar                        from '../components/rawData/RawViewToolbar';
import useRawAdminOps                       from './rawData/useRawAdminOps';   // T1479: table/base admin actions + the seven states only they touch
import useRawDataOverlays                   from './rawData/useRawDataOverlays';   // T1562: which floating surface is open, and its anchor
import { applyEnvelopePatch }                from '../components/widgetConfig/envelopeMachinery';
import { Database, Workflow, SlidersHorizontal, AlertTriangle, BellRing } from 'lucide-react';
import { arrayMove } from '@dnd-kit/sortable';
import { fieldTypeColor } from '../utils/fieldTypeIcon';
import { modelUidt, modelLabel }             from '../components/FieldDependenciesModal';
import HeaderTintContext                  from '../state/headerTintContext';
import { fieldEditorOpenCount, subscribeFieldEditors } from '../state/schemaSaveStatus';   // T194: defer remount while a field editor is open
import { putSavedViews, noteViewsRev } from '../state/savedViewsRev';   // T2448 p3


// ── Main page ───────────────────────────────────────────────────
// T1745: the three per-table tool buttons (Defaults, Reminders, Dependencies)
// were character-for-character the same button with a different icon and word,
// and adding the third made that a copy too many. Module level, so the page's
// own body does not carry it. `children` is for the one that also shows a badge.
function TableToolButton({ onClick, title, Icon, label, children = null }) {
  return (
    <button onClick={onClick} title={title} style={{ flexShrink: 0 }}
      className="flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1.5 rounded-lg border transition-colors text-fg-2 border-line bg-surface hover:bg-surface-2">
      <Icon size={14} style={{ color: ACCENT }} /> {label}
      {children}
    </button>
  );
}

export default function RawDataPage() {
  const { user }    = useAuth();
  const { tableId } = useParams();
  const navigate    = useNavigate();
  const isOwner = isRealOwner(user), mayBuild = canBuild(user);   // T2416: owner-only = table access + databases; the rest builds
  // Access follows the `designer` capability (T1151), mirrored on the
  // View-As-adjusted role; the server enforces every endpoint on the REAL role.
  // Table delete is kept owner-only in this UI — see the header note.
  const { canBrowse, canEdit, loaded: accessLoaded } = useRawAccess(user);

  const [tables,    setTables]    = useState(null);   // null = loading
  const [error,     setError]     = useState(null);
  const [dbInfo,    setDbInfo]    = useState(null);   // {id, name} tenant database (header label)
  const [dbExpanded, setDbExpanded] = useState(true); // database node expand/collapse (one DB today → open)
  const [collapsedBases, setCollapsedBases] = useState({}); // T38-S4 multi-base: {baseId:true}=collapsed (default expanded)
  // T1562: which floating surface is open, and what it is anchored to -- eleven
  // pairs that used to sit flat here and be passed to RawDataOverlays as
  // twenty-two props. Destructured rather than used through the object so the
  // call sites below are unchanged and eslint still reports an unused one.
  const overlays = useRawDataOverlays();
  const {
    setDepsOpen, setFieldDepsId, setDefaultsOpen, setNotifOpen, setEditFieldId,
    setImportOpen, setShowAddDb, openSection, setOpenSection, setCfgAnchor,
    xrayLegendOpen, setXrayLegendOpen, setXrayAnchor,
    closeSection, closeXrayLegend,
  } = overlays;
  const [search,    setSearch]    = useState('');
  const [schema,    setSchema]    = useState(null);   // {table_id, fields} for activeId
  const [schemaErr, setSchemaErr] = useState(null);
  const [schemaVer, setSchemaVer] = useState(0);       // bumped on edablo:schema-changed -> refetch + remount grid
  const [rightMode,  setRightMode]  = useState('records'); // right panel mode: records | layouts | forms
  const [tabCounts,  setTabCounts]  = useState({ records: null, layouts: null, forms: null });

  // S3 table CRUD state

  // D2 saved views: server truth (un-sanitized envelope) + owner tab selection
  // + view-settings popover. Sanitization happens at widget-build time against
  // the CURRENT schema, so a schemaVer bump re-sanitizes for free.
  const [savedViews, setSavedViews] = useState(null);   // null = loading; {views, viewAccess}
  const [editViewId, setEditViewId] = useState(null);   // owner ViewTabsBar selection
  const [gridSearch,     setGridSearch]     = useState('');     // owner-bar Search: transient grid filter (driven via event, NOT saved)
  const [gridSearchOpen, setGridSearchOpen] = useState(false);
  const [saveErr,    setSaveErr]    = useState(false);  // last PUT failed
  const saveTimerRef   = useRef(null);
  const viewsRevRef = useRef({ tid: null, rev: null }), activeIdRef = useRef(null);   // T2448 p3
  const pendingSaveRef = useRef(null);                  // {tid, envelope} awaiting debounce
  const sectionBtnRefs = useRef({});                    // {sectionId: buttonEl} for programmatic open (raw-arrange filter)

  // Type X-ray — ephemeral header tint by field type (Raw Data only, NEVER
  // saved to the view). xrayMode drives three states:
  //   null   → off (no colours, legend closed)
  //   'all'  → all headers coloured by type
  //   uidt   → only that type coloured, rest neutral grey
  // The legend that explains the tint is a floating surface and lives in
  // useRawDataOverlays (T1562); the tint itself stays here.
  const [xrayMode,       setXrayMode]       = useState(null);   // null | 'all' | uidt
  const [xrayNavIdx,     setXrayNavIdx]     = useState({});     // { [uidt]: number } navigator index per type

  const activeId = tableId ? parseInt(tableId, 10) : null;  activeIdRef.current = activeId;   // T2448 p3: the save callback outlives a render
  // The schema-editing surface ("+ Add field", "+ New table", table menu) is
  // capability-gated — available on LIVE too (the Raw Data area IS the in-panel
  // schema environment; the old DEV-only gate is gone).

  // Access gate (UI only; /api/raw enforces server-side). T1765: a reader who
  // HOLDS `designer` but sits in Live is carried into it, not bounced silently.
  useCarryIntoDesigner({ user, ready: accessLoaded, allowed: canBrowse,
    onDenied: () => leaveRawData(navigate, isOwner) });

  // Fetch table list
  const fetchTables = useCallback(() => {
    apiGet('/api/raw/tables')
      .then(data => setTables(Array.isArray(data) ? data : []))
      .catch(err  => setError(err?.message || 'Failed to load tables'));
  }, []);

  useEffect(() => { fetchTables(); }, [fetchTables]);

  // Fetch the tenant database identity for the left-panel header (E6-ready:
  // one expandable database node above the table list). Fail-safe: a missing
  // name just hides the node label, the table list still renders. T38-S5:
  // extracted to a callback so adding a base can refetch bases[] + max_databases.
  const fetchDbInfo = useCallback(() => {
    apiGet('/api/raw/database')
      .then(d => setDbInfo(d && d.name ? d : null))
      .catch(() => setDbInfo(null));
  }, []);

  // T1479: everything that CHANGES the workspace -- create / rename / duplicate a
  // table, clone / snapshot / detach a base, and the poll that watches a clone job
  // to the end -- lives in useRawAdminOps, together with the seven pieces of state
  // those actions drive. The page around it lists, searches and renders.
  const admin = useRawAdminOps({ tables, activeId, fetchTables, fetchDbInfo, navigate, isOwner });
  const {
    creating, setCreating, createInBase, setCreateInBase,
    renamingId, setRenamingId, setMenuState, setDbMenuState,
    mutErr, setMutErr, createTable, commitRename,
  } = admin;
  useEffect(() => { fetchDbInfo(); }, [fetchDbInfo]);

  // Auto-navigate to first table when none selected
  useEffect(() => {
    if (tables && tables.length > 0 && !activeId) {
      navigate(`/workspace/databases/${tables[0].id}`, { replace: true });
    }
  }, [tables, activeId]); // eslint-disable-line

  // Fetch live field schema for the active table -> columns/colOrder
  useEffect(() => {
    if (!activeId) { setSchema(null); setSchemaErr(null); return; }
    let alive = true;
    let settled = false;
    setSchema(null); setSchemaErr(null);
    apiGet(`/api/raw/tables/${activeId}/schema`)
      .then(d   => { settled = true; if (alive) setSchema(d); })
      .catch(err => { settled = true; if (alive) setSchemaErr(err?.message || 'Failed to load table schema'); });
    // Stuck-schema telemetry (switch-hang triage, 2026-07-03): schema stuck in
    // limbo = the grid never mounts = eternal <Spinner/> with an empty console
    // and no thrown error — invisible to both GlitchTip exceptions and the
    // longtask telemetry. Report if 12s pass without resolve/reject while this
    // effect is still live (user hasn't switched tables).
    const stuckTimer = setTimeout(() => {
      if (!alive || settled) return;
      try {
        Sentry.captureMessage('raw-schema-stuck', {
          level: 'warning',
          extra: { tableId: activeId, path: window.location?.pathname },
        });
      } catch { /* telemetry must never break the app */ }
    }, 12000);
    return () => { alive = false; clearTimeout(stuckTimer); };
  }, [activeId, schemaVer]);

  // T235: ONE tenant-wide health scan feeds BOTH surfaces -- the sidebar status
  // dots (every table at once, so brokenness is visible without opening each
  // table) and the T179 header triangles / Dependencies badge for the ACTIVE
  // table.
  // T972: that scan now lives in hooks/useFieldIssues (shared with every column
  // picker) instead of a private copy here. The copy keyed its refetch on
  // `schemaVer`, which T197 stopped bumping for plain field edits -- so
  // REPAIRING a field left its triangle up until a page reload. The hook
  // refreshes on `edablo:schema-changed` itself, structural or not.
  const fieldIssues   = useFieldIssues(activeId);
  const issuesByTable = useIssueCounts();

  // T179: a broken-field header triangle opens the table Dependencies overview.
  useEffect(() => {
    const onOpen = () => setDepsOpen(true);
    window.addEventListener('edablo:open-table-deps', onOpen);
    return () => window.removeEventListener('edablo:open-table-deps', onOpen);
  }, []);

  // T1149: `?deps=1` opens the same overview on ARRIVAL — the Health Center
  // deep-link. It cannot use the event above: that one only reaches a page
  // already mounted, and the pill is usually clicked from somewhere else
  // entirely (often from Live, which reloads the app on the way here). The
  // param is consumed once and stripped, so a later reload or a shared URL does
  // not reopen a modal the reader never asked for.
  const [searchParams, setSearchParams] = useSearchParams();
  useEffect(() => {
    if (!activeId || searchParams.get('deps') !== '1') return;
    setDepsOpen(true);
    const next = new URLSearchParams(searchParams);
    next.delete('deps');
    setSearchParams(next, { replace: true });
  }, [activeId, searchParams, setSearchParams]);

  // T202: the Columns picker's broken marker opens the PER-FIELD Dependencies
  // detail. Mounted here rather than inside RawViewConfig so it outlives the
  // config popover (which closes on click-away the moment the modal is clicked).
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      if (d.tableId != null && Number(d.tableId) !== activeId) return;
      const fid = Number(String(d.fieldId ?? '').replace(/^field_/, ''));
      if (Number.isFinite(fid) && fid > 0) setFieldDepsId(fid);
    };
    window.addEventListener('edablo:open-field-deps', fn);
    return () => window.removeEventListener('edablo:open-field-deps', fn);
  }, [activeId]);

  // Never carry a per-field modal across a table switch.
  useEffect(() => { setFieldDepsId(null); }, [activeId]);

  // [T818] "Edit field…" fired from the Columns picker. Mounted here for the
  // same reason as the Dependencies modal above — and the open config section
  // closes with it, because the picker's SmartPortal (zIndex 9400) would
  // otherwise sit on top of the editor it just opened.
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      if (d.tableId != null && Number(d.tableId) !== activeId) return;
      const fid = Number(String(d.fieldId ?? '').replace(/^field_/, ''));
      if (!Number.isFinite(fid) || fid <= 0) return;
      closeSection();
      setEditFieldId(fid);
    };
    window.addEventListener('edablo:open-field-editor', fn);
    return () => window.removeEventListener('edablo:open-field-editor', fn);
  }, [activeId]);

  // ── D2: saved views — fetch / debounced save ───────────────
  useEffect(() => {
    if (!activeId) { setSavedViews(null); setEditViewId(null); closeSection(); setGridSearch(''); setGridSearchOpen(false); return; }
    let alive = true;
    setSavedViews(null); setEditViewId(null); closeSection(); setGridSearch(''); setGridSearchOpen(false); setSaveErr(false);
    apiGet(`/api/raw/tables/${activeId}/saved-views`)
      .then(d   => { if (alive) { noteViewsRev(viewsRevRef, activeId, d); setSavedViews(d && Array.isArray(d.views) ? d : { views: [], viewAccess: {} }); } })
      .catch(() => { if (alive) setSavedViews({ views: [], viewAccess: {} }); }); // fail-safe -> synthetic fallback
    return () => { alive = false; };
  }, [activeId]);

  // PUT the pending envelope NOW (timer fire / table switch / unmount).
  const flushViewsSave = useCallback(() => {
    if (saveTimerRef.current) { clearTimeout(saveTimerRef.current); saveTimerRef.current = null; }
    const p = pendingSaveRef.current;
    if (!p) return;
    pendingSaveRef.current = null;
    putSavedViews(viewsRevRef, p.tid, p.envelope, { onOk: () => setSaveErr(false), onFail: (e) => { setSaveErr(true); showToast(e?.message || 'Saving views failed'); },
      onStale: (d) => { if (activeIdRef.current === p.tid) setSavedViews(d); } });
  }, []);

  // Flush the PREVIOUS table's pending edits when switching tables + on unmount
  // (flushViewsSave reads refs, so the stale closure is irrelevant).
  useEffect(() => () => { flushViewsSave(); }, [activeId, flushViewsSave]);

  const scheduleViewsSave = useCallback((tid, envelope) => {
    pendingSaveRef.current = { tid, envelope };
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    saveTimerRef.current = setTimeout(flushViewsSave, 600);
  }, [flushViewsSave]);

  // E12 S1: FieldEditorModal saved/deleted a field — refetch the live schema
  // and remount the grid (the ViewRouter key carries schemaVer) so new /
  // renamed / retyped columns appear immediately.
  // T194: but the modal is a CHILD of the grid, so a remount fired by a
  // BACKGROUND save (T192/T193) while the user is editing ANOTHER field would
  // destroy that open editor. While any editor is open, DEFER the bump (the
  // grid still refreshes data in place via its own loadBrData listener) and
  // flush it once the last editor closes.
  const _pendingSchemaVerRef = useRef(false);
  useEffect(() => {
    const fn = (e) => {
      const tid = e?.detail?.tableId;
      if (tid == null || Number(tid) !== activeId) return;
      // T197: a plain field EDIT refreshes the grid in place (TableGrid's own
      // loadBrData listener rebuilds columns + rows from the fresh schema) — no
      // schemaVer bump, so no remount and no blank-table flash. Only structural
      // changes (create / delete / type conversion) still remount.
      if (e?.detail?.structural === false) return;
      if (fieldEditorOpenCount() > 0) { _pendingSchemaVerRef.current = true; return; }
      setSchemaVer(v => v + 1);
    };
    window.addEventListener('edablo:schema-changed', fn);
    return () => window.removeEventListener('edablo:schema-changed', fn);
  }, [activeId]);

  // T194: flush a deferred remount when the last field editor closes.
  useEffect(() => subscribeFieldEditors(() => {
    if (fieldEditorOpenCount() === 0 && _pendingSchemaVerRef.current) {
      _pendingSchemaVerRef.current = false;
      setSchemaVer(v => v + 1);
    }
  }), []);


  const openMenu = useCallback((table, anchor) => {
    setMutErr(null);
    setMenuState({ table, anchor });
    // T1479: both setters now arrive from useRawAdminOps, so eslint can no longer
    // prove they are the stable useState pair and asks for them by name. They ARE
    // stable -- naming them changes nothing at runtime and keeps the dep array honest.
  }, [setMutErr, setMenuState]);

  // Sort tables A→Z and persist custom order (owner-only, silent on error)
  const handleSortAZ = useCallback(async () => {
    if (!tables || !mayBuild) return;
    const sorted = [...tables].sort((a, b) =>
      collatorCompare(a.name, b.name)
    );
    setTables(sorted);
    try {
      await apiPost('/api/raw/table-order', { order: sorted.map(t => t.id) });
    } catch {
      // non-critical — order is visual-only
    }
  }, [tables, mayBuild]);

  // Drag-to-reorder: sensors + handler (owner-only, no drag when search active)
  const dndEnabled = !!(mayBuild && tables && tables.length > 1 && !search);
  const handleDragEnd = useCallback(async ({ active: a, over }) => {
    if (!over || a.id === over.id || !tables) return;
    const oldIdx = tables.findIndex(t => t.id === a.id);
    const newIdx = tables.findIndex(t => t.id === over.id);
    if (oldIdx < 0 || newIdx < 0) return;
    const next = arrayMove(tables, oldIdx, newIdx);
    setTables(next);
    try {
      await apiPost('/api/raw/table-order', { order: next.map(t => t.id) });
    } catch {
      // non-critical — order is visual-only
    }
  }, [tables]);

  // Filtered table list
  const filteredTables = tables
    ? tables.filter(t => t.name.toLowerCase().includes(search.toLowerCase()))
    : [];

  // T38-S4: a tenant may own several Baserow bases. /api/raw/database returns
  // bases[] (primary first); each table carries base_id (S3). With a single
  // base we keep the existing flat panel untouched ("jak teraz"); multi-base
  // renders one collapsible node per base, tables filtered by base_id.
  const bases = useMemo(() => {
    if (!dbInfo) return [];
    if (Array.isArray(dbInfo.bases) && dbInfo.bases.length) return dbInfo.bases;
    return [{ id: dbInfo.id, name: dbInfo.name }];
  }, [dbInfo]);
  const isMultiBase = bases.length > 1;

  // T38-S5: the operator-set base allowance. The owner "Add database" affordance
  // shows only when the limit (max_databases) leaves a free slot -- so a tenant
  // with limit 2 + 1 base still sees it, even though grouping (isMultiBase) is
  // still off. Defaults to 1 -> hidden, the single-base baseline.
  const maxDatabases = dbInfo?.max_databases ?? 1;
  const canAddDatabase = canEdit && maxDatabases > 1 && bases.length < maxDatabases;



  // T1009 S4: what a ROW CLICK opens here comes from the table's pin (Layouts
  // panel), and nothing else. A raw view pins no layout of its own, so before
  // this the forced allowEnlarge offered an open that resolved to nothing and
  // produced the T927 "No record layout selected" panel on every click. Now the
  // pin carries both halves: no pin -> no affordance at all (silence, because
  // nothing is broken); pin -> the click opens exactly that layout.
  //
  // Shared hook, not a local fetch: the same envelope is already read for the
  // tab counts and by the layouts panel, and they all share one request
  // (api/baserow's promise cache).
  const { clickLayoutId } = useRecordLayouts(activeId);

  // Widget for ViewRouter (envelope on the widget ROOT): saved views
  // sanitized against the live schema, or the synthetic fallback (D2)
  const widget = useMemo(
    () => (activeId && schema?.fields?.length && savedViews !== null
      ? buildRawWidget(activeId, schema.fields, savedViews, clickLayoutId)
      : null),
    [activeId, schema, savedViews, clickLayoutId]
  );

  // D2: single mutation primitive for ViewTabsBar / RawViewConfig — fn maps
  // the CURRENT (sanitized) widget to the next one; {views, viewAccess} land
  // in local state immediately (optimistic) + a debounced PUT. Persisting the
  // sanitized shape is fine: sanitize is stable on its own output.
  const patchRawWidget = useCallback((fn) => {
    if (!widget || typeof fn !== 'function') return;
    const next = fn(widget);
    if (!next || next === widget) return;
    // T1009 S4: the row-click flags are derived from the table's pin, not part
    // of the view -- persisting them would freeze a copy of the pin into every
    // saved view (and hand the T944 index a phantom usage per view).
    const envelope = { views: stripDerivedRawFlags(next.views || []), viewAccess: next.viewAccess || {} };
    setSavedViews(envelope);
    scheduleViewsSave(activeId, envelope);
  }, [widget, activeId, scheduleViewsSave]);

  // "Show in this view" from the column right-click menu — Raw Data's grid has
  // no usePageEditor behind it, so the toggle's onColVisibilityChange must be
  // supplied here. It patches the ACTIVE view's columns map + recomputes
  // visibleFields through patchRawWidget (same persistence path as the Columns
  // picker / saved-views PUT). The primary field is guarded: it can never be
  // hidden in Raw Data (the popover also disables its toggle via rawColMenu).
  const handleColVisibility = useCallback((fid, vis, extra) => {
    const isPrimary = !!schema?.fields?.find(f => f.field_key === fid)?.primary;
    if (isPrimary && !vis) return;   // primary always visible
    patchRawWidget(w => {
      const views = (w.views || []).map(v => {
        if (v.viewId !== editViewId) return v;
        const tc       = v.typeConfig || {};
        const cols     = { ...(tc.columns || {}) };
        cols[fid]      = { ...(cols[fid] || {}), visible: vis };
        // `extra.colOrder` (header "+"): reveal and move in ONE write. Only
        // written when supplied -- persisting a derived order on a plain
        // visibility toggle could reshuffle a view that never had one.
        const colOrder = Array.isArray(extra?.colOrder) ? extra.colOrder
                       : Array.isArray(tc.colOrder) ? tc.colOrder : Object.keys(cols);
        const visibleFields = colOrder.filter(k => cols[k]?.visible !== false);
        return { ...v,
                 typeConfig: { ...tc, columns: cols, ...(Array.isArray(extra?.colOrder) ? { colOrder } : {}) },
                 visibleFields };
      });
      return { ...w, views };
    });
  }, [patchRawWidget, editViewId, schema]);

  // T157: header drag-to-reorder (parity with the Columns picker). HeaderRow's
  // onColReorder hands back the new FULL colOrder (including hidden columns'
  // positions); write it to the ACTIVE view's typeConfig.colOrder + recompute
  // visibleFields -- same persistence path as handleColVisibility / the picker.
  const handleColReorder = useCallback((newOrder) => {
    if (!Array.isArray(newOrder) || newOrder.length === 0) return;
    patchRawWidget(w => {
      const views = (w.views || []).map(v => {
        if (v.viewId !== editViewId) return v;
        const tc            = v.typeConfig || {};
        const cols          = tc.columns || {};
        const visibleFields = newOrder.filter(k => cols[k]?.visible !== false);
        return { ...v, typeConfig: { ...tc, colOrder: newOrder }, visibleFields };
      });
      return { ...w, views };
    });
  }, [patchRawWidget, editViewId]);

  // F12 progress-bar display mode ("Show as: Value / Bar / Bar+value") from the column menu -- Raw Data's grid has no InterfaceCanvas behind it, so the
  // popover's onFieldFormatChange must be supplied here. Writes the mode to the
  // ACTIVE view's typeConfig.fieldFormats[fid] (merge + strip-empty, reset on
  // null) -- same persistence path as handleColVisibility, same shape as
  // InterfaceCanvas.onFieldFormatChange.
  const handleFieldFormat = useCallback((fid, patch) => {
    patchRawWidget(w => {
      const views = (w.views || []).map(v => {
        if (v.viewId !== editViewId) return v;
        const tc   = v.typeConfig || {};
        const fmts = { ...(tc.fieldFormats || {}) };
        if (patch === null) { delete fmts[fid]; }
        else {
          const next = { ...(fmts[fid] || {}), ...patch };
          Object.keys(next).forEach(k => { if (next[k] === '' || next[k] == null) delete next[k]; });
          if (Object.keys(next).length === 0) delete fmts[fid]; else fmts[fid] = next;
        }
        return { ...v, typeConfig: { ...tc, fieldFormats: fmts } };
      });
      return { ...w, views };
    });
  }, [patchRawWidget, editViewId]);

  // Raw Data ARRANGE (Option B): right-click Sort/Group/Filter + header
  // click-to-sort dispatch edablo:raw-arrange instead of touching session state.
  // Here we write them into the ACTIVE view's config (per-view, persistent) via
  // applyEnvelopePatch (setupSort→view.sort, grouping→view.group) / typeConfig
  // (filters), exactly like RawViewConfig's tabs. The grid live-applies the
  // change (TableGrid setupSort/grouping/filters effects) and the owner-bar
  // icons reflect it (badge) so it can be removed there. Filter also opens the
  // Filter section pre-seeded with the clicked field.
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      if (d.tableId != null && Number(d.tableId) !== activeId) return;
      if (!editViewId) return;
      const idxOf = (w) => Math.max(0, (w.views || []).findIndex(v => v.viewId === editViewId));
      if (d.kind === 'sort') {
        const sorting = Array.isArray(d.sorting) ? d.sorting : [];
        patchRawWidget(w => applyEnvelopePatch(w, idxOf(w), { setupSort: sorting }));
      } else if (d.kind === 'group') {
        const fname = schema?.fields?.find(f => f.field_key === d.fieldId)?.name || d.fieldId;
        const group = d.fieldId ? [{ fieldId: d.fieldId, fieldName: fname, defaultCollapsed: false, desc: false }] : [];
        patchRawWidget(w => applyEnvelopePatch(w, idxOf(w), { grouping: group }));
      } else if (d.kind === 'filter') {
        patchRawWidget(w => {
          const nv = [...(w.views || [])];
          const i = idxOf(w);
          const v = nv[i];
          if (!v) return w;
          const tc  = v.typeConfig || {};
          const cur = (tc.filters && Array.isArray(tc.filters.conditions)) ? tc.filters : { logicalOperator: 'and', conditions: [] };
          const cond = { id: `c${Date.now()}${Math.random().toString(36).slice(2, 6)}`, field: d.fieldId, operator: 'contains', value: '' };
          nv[i] = { ...v, typeConfig: { ...tc, filters: { ...cur, conditions: [...cur.conditions, cond] } } };
          return { ...w, views: nv };
        });
        // Open the owner-bar Filter section so the new condition is editable.
        setOpenSection('filter');
        setCfgAnchor(sectionBtnRefs.current['filter'] || null);
      }
    };
    window.addEventListener('edablo:raw-arrange', fn);
    return () => window.removeEventListener('edablo:raw-arrange', fn);
  }, [activeId, editViewId, patchRawWidget, schema, setOpenSection, setCfgAnchor]);   // T1562: the two setters come from useRawDataOverlays now, so eslint asks for them by name; they are the stable useState pair.

  // Changing the primary field moves it to the FIRST column position in every
  // SAVED view of the table — the primary is the record identity and Raw Data
  // pins it to the left. Raw Data renders from the saved colOrder (not PG
  // order), so this must rewrite colOrder + recompute visibleFields via
  // patchRawWidget; the schema-changed refetch then re-sanitizes with the new
  // order. Operates on field_keys (no schema lookup), so it is independent of
  // the schema refetch timing. The synthetic / never-saved view is skipped:
  // the backend PG reorder + the refetch already put the primary first there
  // (rewriting it here would needlessly materialize the synthetic view to disk).
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      if (d.tableId != null && Number(d.tableId) !== activeId) return;
      const fk = d.fieldKey;
      if (!fk) return;
      const hasSaved = Array.isArray(savedViews?.views) && savedViews.views.length > 0;
      if (!hasSaved) return;
      patchRawWidget(w => {
        let changed = false;
        const views = (w.views || []).map(v => {
          const tc    = v.typeConfig || {};
          const order = Array.isArray(tc.colOrder) ? tc.colOrder : [];
          if (!order.includes(fk) || order[0] === fk) return v;   // not here, or already first
          changed = true;
          const colOrder      = [fk, ...order.filter(k => k !== fk)];
          const cols          = tc.columns || {};
          const visibleFields = colOrder.filter(k => cols[k]?.visible !== false);
          return { ...v, typeConfig: { ...tc, colOrder }, visibleFields };
        });
        return changed ? { ...w, views } : w;   // unchanged -> patchRawWidget no-ops (no PUT)
      });
    };
    window.addEventListener('edablo:raw-set-primary', fn);
    return () => window.removeEventListener('edablo:raw-set-primary', fn);
  }, [activeId, savedViews, patchRawWidget]);
  const applyGridSearch = useCallback((q) => {
    setGridSearch(q);
    window.dispatchEvent(new CustomEvent('edablo:grid-search', { detail: { tableId: activeId, q } }));
  }, [activeId]);

  // D2: keep the owner's tab selection valid — seed to the default view on
  // load, repair when the selected view gets deleted (tab highlight and the
  // canvas must always point at the same view).
  useEffect(() => {
    if (!mayBuild || !widget) return;
    if (editViewId && widget.views.some(v => v.viewId === editViewId)) return;
    setEditViewId(widget.viewAccess?.defaultViewId || widget.views[0]?.viewId || null);
  }, [mayBuild, widget, editViewId]);

  // Escape closes the open view-settings section popover (SmartPortal covers
  // click-outside; nested pickers sit higher on the escape stack first).
  useEscapeKey(closeSection, !!openSection);

  // Reset the right-panel mode to Records when the active table changes —
  // Layouts/Forms are per-table, so don't strand the user on another table's mode.
  useEffect(() => { setRightMode('records'); setXrayMode(null); setXrayNavIdx({}); closeXrayLegend(); }, [activeId, closeXrayLegend]);   // T1562: closeXrayLegend is a useCallback with no deps -- stable, named here because it is no longer local.

  // Fetch tab counts (records / layouts / forms) whenever the active table changes.
  // Three parallel requests: row count from aggregate, layouts and forms from their
  // respective JSON envelopes. Also re-runs when the user saves changes in the panel
  // (edablo:record-layouts-changed / edablo:record-forms-changed).
  useEffect(() => {
    if (!activeId) { setTabCounts({ records: null, layouts: null, forms: null }); return; }
    let alive = true;
    setTabCounts({ records: null, layouts: null, forms: null });
    const fetch = () => Promise.all([
      apiPost(`/api/baserow/tables/${activeId}/aggregate`, { filters: '', aggregations: [], includeRowCount: true, pageId: '__raw' }),
      getRecordLayouts(activeId),
      getRecordForms(activeId),
    ]).then(([agg, lay, frm]) => {
      if (!alive) return;
      setTabCounts({
        records: agg?.rowCount ?? null,
        layouts: Array.isArray(lay?.layouts) ? lay.layouts.length : null,
        forms:   Array.isArray(frm?.forms)   ? frm.forms.length   : null,
      });
    }).catch(() => {});
    fetch();
    const onLayouts = (e) => { if (e.detail?.tableId === activeId) fetch(); };
    const onForms   = (e) => { if (e.detail?.tableId === activeId) fetch(); };
    window.addEventListener('edablo:record-layouts-changed', onLayouts);
    window.addEventListener('edablo:record-forms-changed',   onForms);
    return () => {
      alive = false;
      window.removeEventListener('edablo:record-layouts-changed', onLayouts);
      window.removeEventListener('edablo:record-forms-changed',   onForms);
    };
  }, [activeId]);

  const activeTable = tables?.find(t => t.id === activeId) ?? null;

  // Active view's per-view arrange state → badges on the owner-bar Sort /
  // Grouping / Filter icons (Option B reflects right-click + header sort here).
  const _arrangeView = widget?.views?.find(v => v.viewId === editViewId) || widget?.views?.[0] || null;
  const arrangeCounts = {
    sort:     _arrangeView?.sort?.length || 0,
    grouping: _arrangeView?.group?.length || 0,
    filter:   _arrangeView?.typeConfig?.filters?.conditions?.length || 0,
  };

  // Type X-ray data, derived from the live schema via modelUidt so the header
  // tint and the legend key on IDENTICAL uidt values (isolation matches exactly).
  // Buckets list only the types present in the active table (+ counts).
  const xrayUidtByKey = useMemo(() => {
    const m = {};
    for (const f of (schema?.fields || [])) m[f.field_key] = modelUidt(f.type);
    return m;
  }, [schema]);
  const xrayBuckets = useMemo(() => {
    const m = new Map();
    for (const f of (schema?.fields || [])) {
      const uidt = modelUidt(f.type);
      const cur = m.get(uidt);
      if (cur) cur.count++;
      else m.set(uidt, { uidt, label: modelLabel(f.type), count: 1, tint: fieldTypeColor(uidt) });
    }
    return [...m.values()].sort((a, b) => collatorCompare(a.label, b.label));
  }, [schema]);
  // Provider value: null when off (→ HeaderRow no-op). colorFor maps uidt→tint,
  // uidtFor maps a column key→uidt (same modelUidt resolution as the legend).
  // Ordered list of column keys per uidt — for ◀/▶ navigation in the legend.
  const xrayColsByUidt = useMemo(() => {
    const m = {};
    for (const f of (schema?.fields || [])) {
      const u = modelUidt(f.type);
      if (!m[u]) m[u] = [];
      m[u].push(f.field_key);
    }
    return m;
  }, [schema]);

  // Navigate to prev/next column of a given uidt. Wraps around. Fires
  // edablo:scroll-to-column (same event the Columns section uses) so TableGrid
  // scrolls + highlights without any extra wiring.
  const xrayNavigate = useCallback((uidt, dir) => {
    const cols = xrayColsByUidt[uidt] || [];
    if (!cols.length) return;
    setXrayNavIdx(prev => {
      const cur = prev[uidt] ?? 0;
      const next = (cur + dir + cols.length) % cols.length;
      window.dispatchEvent(new CustomEvent('edablo:scroll-to-column', {
        detail: { tableId: activeId, fieldId: cols[next] },
      }));
      return { ...prev, [uidt]: next };
    });
  }, [xrayColsByUidt, activeId]);

  // Provider value: null when off (→ HeaderRow no-op). colorFor maps uidt→tint,
  // uidtFor maps a column key→uidt (same modelUidt resolution as the legend).
  const brokenCount = Object.keys(fieldIssues).length;   // T179: header badge count
  const headerTint = useMemo(() => (
    (xrayMode || brokenCount > 0)
      ? { colorFor: fieldTypeColor, uidtFor: (k) => xrayUidtByKey[k] || '',
          mode: xrayMode || null,
          // T1149 S2: the header marker needs the GRADE, not just the dead names —
          // without it every triangle was red and the warn/error split the scan draws
          // stopped existing the moment it reached the screen.
          brokenFor: (k) => (fieldIssues[k]
            ? { names: fieldIssues[k].brokenOf || [], severity: fieldIssues[k].severity }
            : null) }
      : null
  ), [xrayMode, xrayUidtByKey, fieldIssues, brokenCount]);

  if (!canBrowse) return null;

  return (
    <PageIdContext.Provider value={RAW_PAGE_ID}>
      <div className="flex h-full overflow-hidden">

        <RawTablesSidebar
          tables={tables} error={error} filteredTables={filteredTables}
          search={search} setSearch={setSearch}
          isOwner={isOwner} mayBuild={mayBuild} canEdit={canEdit} activeId={activeId} navigate={navigate}
          issuesByTable={issuesByTable}
          dbInfo={dbInfo} dbExpanded={dbExpanded} setDbExpanded={setDbExpanded}
          bases={bases} isMultiBase={isMultiBase}
          collapsedBases={collapsedBases} setCollapsedBases={setCollapsedBases}
          creating={creating} setCreating={setCreating}
          createInBase={createInBase} setCreateInBase={setCreateInBase}
          createTable={createTable} renamingId={renamingId} setRenamingId={setRenamingId}
          commitRename={commitRename} openMenu={openMenu}
          handleSortAZ={handleSortAZ} handleDragEnd={handleDragEnd} dndEnabled={dndEnabled}
          setMenuState={setMenuState} setMutErr={setMutErr} mutErr={mutErr}
          setDbMenuState={setDbMenuState}
          canAddDatabase={canAddDatabase} maxDatabases={maxDatabases} setShowAddDb={setShowAddDb}
          onTableRestored={fetchTables} onNewFromFile={(appId) => overlays.setFromFileBase({ appId: appId ?? null })}   /* T2440 */
        />

        {/* ── Right panel: TableGrid via ViewRouter ── */}
        <div className="flex-1 overflow-hidden p-3">
          {!activeId ? (
            <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3">
              <Database size={32} style={{ opacity: 0.25 }} />
              <p className="text-sm">Select a table to browse</p>
            </div>
          ) : schemaErr ? (
            <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3">
              <Database size={32} style={{ opacity: 0.25 }} />
              <p className="text-sm text-red-500">{schemaErr}</p>
            </div>
          ) : !schema || savedViews === null ? (
            <div className="flex items-center justify-center h-full"><Spinner /></div>
          ) : !widget ? (
            <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3">
              <Database size={32} style={{ opacity: 0.25 }} />
              <p className="text-sm">{activeTable?.name ?? 'This table'} has no fields</p>
            </div>
          ) : (
            <div className="h-full flex flex-col">
              {/* Table header bar: name + field count + schema actions (schema-edit gate).
                  flex-wrap (T107 S1): below ~1150px the trailing controls used to be
                  clipped by the overflow-hidden pane (unreachable on tablets) — now
                  they wrap to a second line; one-line layout unchanged on desktop. */}
              <div className="flex flex-wrap items-center gap-2 mb-2 flex-shrink-0">
                <span className="font-semibold text-sm text-fg-2 truncate">{activeTable?.name ?? `Table ${activeId}`}</span>
                {/* Metadata strip: DB | Table | fields. Click a number to copy
                    it (CopyId); dbInfo may be null (fail-safe -> Table | fields). */}
                <span className="inline-flex items-center gap-1.5 flex-shrink-0 font-mono text-2xs leading-none text-fg-faint">
                  {dbInfo?.id != null && (<>
                    <CopyId label="DB" value={dbInfo.id} />
                    <span>|</span>
                  </>)}
                  <CopyId label="Table" value={activeId} />
                  <span>|</span>
                  <span>{schema.fields.length} field{schema.fields.length !== 1 ? 's' : ''}</span>
                </span>
                {/* Right-panel mode switch: Records grid vs this table's Layouts / Forms
                    (owner-only — record layouts and forms are owner-managed). */}
                {mayBuild && (
                  <div className="flex items-center gap-0.5 ml-1 p-0.5 rounded-lg bg-surface-2 flex-shrink-0">
                    {[['records', 'Records'], ['layouts', 'Layouts'], ['forms', 'Forms']].map(([m, label]) => (
                      <button key={m} onClick={() => setRightMode(m)}
                        className={'text-xs font-medium px-2.5 py-1 rounded-lg transition-colors ' +
                          (rightMode === m ? 'bg-surface text-accent-strong shadow-sm' : 'text-fg-muted hover:text-fg-2')}>
                        {label}
                        {tabCounts[m] != null && (
                          <span className="ml-1 text-2xs font-normal text-fg-faint">
                            {tabCounts[m]}
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                )}
                <div className="flex-1" />
                {/* T11: per-field default values overview (delegates edits to FieldEditorModal) */}
                <TableToolButton onClick={() => setDefaultsOpen(true)} Icon={SlidersHorizontal}
                  title="Default values for this table's fields" label="Defaults" />
                {/* T1745: due-date reminders for this table. Owner-only server-side
                    (router_notif_rules); it sits beside Defaults because both
                    configure the TABLE rather than the view. */}
                <TableToolButton onClick={() => setNotifOpen(true)} Icon={BellRing}
                  title="Due-date reminders from this table's date fields" label="Reminders" />
                {/* EDEP: table-level dependency overview (browse-gated page;
                    the endpoint enforces on the REAL role) */}
                <TableToolButton onClick={() => setDepsOpen(true)} Icon={Workflow}
                  title="Where this table and its fields are used" label="Dependencies">
                  {brokenCount > 0 && (
                    <span title={`${brokenCount} broken field${brokenCount !== 1 ? 's' : ''}`}
                      className="text-2xs" style={{ display:'inline-flex', alignItems:'center', gap:3, marginLeft:2,
                               background:'#dc2626', color:'#fff' /* edablo-lint-allow-literal (white on danger) */, fontWeight:700,
                               lineHeight:1, padding:'2px 5px', borderRadius:999 }}>
                      <AlertTriangle size={12} /> {brokenCount}
                    </span>
                  )}
                </TableToolButton>
              </div>
              {rightMode !== 'records' ? (
                <div className="flex-1 min-h-0">
                  <RecordLayoutsPanel kind={rightMode} tableId={activeId} tableName={activeTable?.name} />
                </div>
              ) : (<>
              {/* D2: owner view management — tabs (table-only palette) + per-view
                  settings icon strip; extracted to RawViewToolbar (T81 S2). */}
              {mayBuild && (
                <RawViewToolbar
                  widget={widget} editViewId={editViewId} setEditViewId={setEditViewId}
                  patchRawWidget={patchRawWidget}
                  openSection={openSection} setOpenSection={setOpenSection} setCfgAnchor={setCfgAnchor} closeSection={closeSection}
                  sectionBtnRefs={sectionBtnRefs} arrangeCounts={arrangeCounts}
                  xrayLegendOpen={xrayLegendOpen} setXrayLegendOpen={setXrayLegendOpen}
                  xrayMode={xrayMode} setXrayAnchor={setXrayAnchor}
                  gridSearch={gridSearch} gridSearchOpen={gridSearchOpen}
                  setGridSearchOpen={setGridSearchOpen} applyGridSearch={applyGridSearch}
                  setImportOpen={setImportOpen} saveErr={saveErr}
                  tableId={activeId}
                />
              )}
              <div className="flex-1 min-h-0 bg-surface rounded-xl shadow-sm overflow-hidden">
                <HeaderTintContext.Provider value={headerTint}>
                  <ViewRouter
                    key={`raw_${activeId}_v${schemaVer}`}
                    widget={widget}
                    widgetId={`raw_${activeId}`}
                    isDev={mayBuild}
                    editViewId={mayBuild ? editViewId : null}
                    onColVisibilityChange={mayBuild ? handleColVisibility : undefined}
                    onColReorder={mayBuild ? handleColReorder : undefined}
                    onFieldFormatChange={mayBuild ? handleFieldFormat : undefined}
                    onColumnPropChange={mayBuild ? (fid, prop, value) => patchRawWidget(w => setRawColumnProp(w, editViewId, fid, prop, value)) : undefined}   /* T1906: Draw the value as, Label */
                  />
                </HeaderTintContext.Provider>
              </div>
              </>)}
            </div>
          )}
        </div>

      </div>

      {/* T1482 moved every portal, modal and floating host of this page into
          RawDataOverlays, and computed the prop list rather than typing it: the
          free-variable set of the moved JSX, so a forgotten prop was impossible
          rather than unlikely (a forgotten one does not crash -- it quietly
          stops opening a modal).
          T1562 groups that list without giving the property up. `ov` = which
          floating surface is open (useRawDataOverlays); `admin` = the actions
          that change the workspace and the state they drive (useRawAdminOps);
          what stays named is the page's own data and the X-ray tint. 49 -> 20.
          The free-variable computation now lives in test_raw_overlays_props.cjs
          and runs on every push instead of once, at the move. */}
      <RawDataOverlays
        ov={overlays} admin={admin}
        activeId={activeId} activeTable={activeTable} bases={bases}
        editViewId={editViewId} fetchDbInfo={fetchDbInfo} fetchTables={fetchTables}
        isOwner={isOwner} maxDatabases={maxDatabases} navigate={navigate}
        patchRawWidget={patchRawWidget} schema={schema} setSchemaVer={setSchemaVer}
        setXrayMode={setXrayMode} widget={widget} xrayBuckets={xrayBuckets}
        xrayMode={xrayMode} xrayNavIdx={xrayNavIdx} xrayNavigate={xrayNavigate}
      />
    </PageIdContext.Provider>
  );
}
