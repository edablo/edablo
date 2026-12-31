// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/RecordLayoutEngine.jsx
// Read-mode render engine for the Record-detail layout (E1, S1).
//
// MAX REUSE: same react-grid-layout fork + COLS/ROW_HEIGHT/MARGIN as the page
// canvas (InterfaceCanvas). The grid is STATIC here (drag/resize disabled) --
// this is the read host; the designer (S3) is a separate edit-mode canvas.
//
// Binds a single {tableId, rowId}: fetches the record + field schema ONCE,
// builds schemaMap = { field_XXXX: fieldDef } (same shape as useTableData),
// and threads record + schemaMap into each record-bound widget. Fields resolve
// by field_XXXX from the live schema (D3) -- rename-safe.
//
// Hosts (later slices): RecordLayoutModal (S2) and the record_detail VIEW
// renderer (S6). Both pass a resolved `layout` ({grid, widgets}).

import { useEffect, useMemo, useRef, useState, forwardRef, useImperativeHandle, useCallback } from 'react';
import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';
import { useAuth } from '../../context/AuthContext';
import { rolesOf, permsOf } from '../../utils/roles';
import useSeesPerms from '../../hooks/useSeesPerms';   // T238 role gate + T697 owner's Live view
import { evalNode } from '../../utils/conditionEval';   // T1073: one evaluator, four targets
import { withRecordButtons } from '../../utils/buttonCondition';   // T2001: the button target
import useSectionStatVisibility from '../../hooks/useSectionStatVisibility';   // T1076: the async arm
import { useReportNavSections } from '../../hooks/useSectionNavReport';   // T1928
import { applyFieldMeta } from '../../utils/fieldMeta';
import { getBrFields, getBrRecord, patchBrRecord } from '../../api/baserow';
import { isRowOf, rowSetter } from '../../utils/recordRowScope';   // T701
import { liftVerdicts, refreshVerdicts, rowIsShown } from '../../utils/recordVerdicts';   // T2242
import { getFieldMeta } from '../../api/builder';
import { undoStore } from '../../state/undoStore';
import { getRecordSWR, primeRecord, invalidateRecord } from '../../api/recordCache';
import { useRecordLiveSync } from '../../hooks/useRecordLiveSync';
import Spinner from '../../components/Spinner';
import { RECORD_WIDGET_RENDERERS } from './registry';
import useWidgetGate, { EmptyReportContext } from './useWidgetGate';   // T2169 S4
import { RecordReadContext } from '../../context/RecordReadContext';   // T2405
import InterfaceCanvas from '../../components/InterfaceCanvas';
import SectionedCanvas from '../../components/SectionedCanvas';
import { useSectionCollapse } from '../../hooks/useSectionCollapse';
import SectionNav from '../../components/SectionNav';
import { showToast } from '../../utils/toast';
import { useTranslation } from 'react-i18next';   // T1447
import { isReadDraft } from '../../state/interfaceView';   // T949: picker filter reads the namespace this layout came from
import { holdWhile, recordWriteFailure } from '../../state/kioskMode';   // T1698
import { isDefiniteWriteFailure } from '../../utils/optimisticSave';   // T1698 (c)

/*
 * T1698 -- co sie dzieje, gdy zatwierdzenie pola w detalu rekordu NIE wchodzi.
 * Wolane z `catch` w `commitField`; obsluguje OBIE polowy decyzji opiekuna projektu z
 * 2026-09-14 („OBA -- (b) hold do odpowiedzi serwera ORAZ (c) powierzchnia bledu
 * z ponowieniem"), bo obie mowia o tej samej jednej chwili.
 *
 * ⚠ DLACZEGO POZA KOMPONENTEM: `RecordLayoutEngine` stoi PONAD swoim limitem
 * dlugosci (`check_function_size`: 524 przy cap 507 juz na `origin/dev`, zlamane
 * wczesniejszymi commitami tego samego ticketu), a limit wolno obnizac i nigdy
 * podnosic. Ten blok nie czyta z otoczenia NIC poza tym, co dostaje argumentami,
 * wiec jest wlasnym szwem, a nie linijkami przeniesionymi obok -- czyli spelnia
 * warunek, ktory bramka stawia wprost: „it cannot tell a real seam from lines
 * moved next door".
 *
 * (b) NIEPEWNA PORAZKA NIE JEST PORAZKA. `optimisticSave.js` jest udokumentowanym
 * JEDYNYM ZRODLEM PRAWDY dla „czy zapis NA PEWNO nie wsiadl"; komorka tabeli
 * sluchala go od dawna, ta sciezka nie i cofala wartosc przy KAZDYM wyjatku.
 * Zmierzone: przy przerwanym locie serwer czesto PRZYJAL zapis, a zginela tylko
 * odpowiedz -- wtedy cofniecie przywraca STARA wartosc na ekran, podczas gdy na
 * serwerze stoi NOWA. To jest gorsze niz falszywy komunikat: ekran zaczyna klamac
 * w druga strone, a czlowiek przy kiosku „poprawia" to, co juz jest zapisane.
 * Dlatego niepewne (abort nawigacji, timeout, siec, 5xx) -> zostaw wartosc
 * optymistyczna i MILCZ; wlascicielem komunikatu jest `DbOfflineOverlay`, montowany
 * w `App.jsx` obok pozostalych overlayow.
 * ⚠ Dawniej stalo tu „bo kiosk odmontowuje chrome i gdyby overlay byl jego czescia,
 * ta cisza nie mialaby pokrycia" -- NIEPRAWDA, obalone pomiarem: kiosk zdejmuje topbar
 * i sidebar, a nie `Layout`, czego dowodzi baner `data-kiosk-hold` renderowany w
 * `Layout` i dzialajacy na kiosku.
 *
 * (c) PEWNA porazka (4xx) na kiosku: edytor zamknal sie przy zatwierdzeniu,
 * `setFieldError` gasnie po 4 s, a odswiezenie kasuje ostatni slad -- trzy rzeczy
 * znikaja po kolei i zadna nie zostawia pytania. Wpis w rejestrze `kioskMode`
 * TRZYMA odswiezenie (ten sam rejestr co otwarty edytor, decyzja opiekuna projektu z T1693)
 * i daje PONOWIC. Ponowienie wysyla DOKLADNIE ten sam PATCH, a wartosc wraca na
 * ekran dopiero PO odpowiedzi serwera -- caly ten ticket jest o tym, ze „wyslane"
 * i „przyjete" to dwa rozne zdania. Poza kioskiem `recordWriteFailure` zwraca null
 * i zostaje dotychczasowe zachowanie.
 */
function noteKioskFieldFailure(e, ctx) {
  const { title, prev, value, patchVal, tableId, rowId, pageId, widgetId,
          setRecord, setFieldError, clearFieldError, shown, t } = ctx;
  if (!isDefiniteWriteFailure(e)) return null;
  setRecord(r => (r ? { ...r, [title]: prev } : r));
  const msg = e?.fieldErrors?.[title] ?? e?.message ?? t('recordLayout.saveFailed');
  // T701: a mark on the field would sit on ANOTHER record once this one has left the screen.
  if (shown()) setFieldError(title, msg);
  else showToast(t('recordLayout.saveFailedWith', { reason: `${title}: ${msg}` }));
  recordWriteFailure({
    label: title,
    message: String(msg),
    retry: async () => {
      await patchBrRecord(tableId, rowId, { [title]: patchVal }, pageId, widgetId);
      invalidateRecord(tableId, rowId);
      setRecord(r => (r ? { ...r, [title]: value } : r));
      clearFieldError(title);
    },
  });
  return String(msg);   // T2543: the Stages widget names the refusal itself -- the refused column may not be on the card
}

// Link fields: the picker emits [{id,label}] but Baserow link_row PATCH needs plain
// ids [1,2,3]. The record state keeps the {id,label} shape (FieldValue renders links
// via .label). Forms are unaffected: they keep the shape and map server-side.
const patchShape = (fld, v) => ((fld?.uidt === 'Links' || fld?.uidt === 'LinkToAnotherRecord') && Array.isArray(v)
  ? v.map(x => (x && typeof x === 'object') ? x.id : x).filter(id => id != null) : v);

const RecordLayoutEngine = forwardRef(function RecordLayoutEngine({ tableId, rowId, layout, pageId = null, widgetId = null, onLoaded = null, editing = false, onSaved = null, collapsed: extCollapsed, toggle: extToggle, collapseAll: extCollapseAll, expandAll: extExpandAll, visibleWidgets: extVisibleWidgets, hideSectionNav = false, sectionsCollapsed, onSectionToggle, onNavSections = null }, ref) {
  const { t } = useTranslation('common');   // T1447

  const [record,    setRecord]    = useState(null);
  const [schemaMap, setSchemaMap] = useState({});
  const [secRules, setSecRules] = useState(null);   // T1081: server verdicts, {secId: bool}
  const [loading,   setLoading]   = useState(true);
  // Perf (no-remount switch): the rowId ACTUALLY on screen. On a row switch
  // within the same table the previous {record, schemaMap, dispRowId} snapshot
  // stays rendered (children keep their mounted state) until the next record's
  // data lands, then all three swap in ONE batched commit -- no full spinner,
  // no widget remount. dispRowId (not the rowId prop) is what every child and
  // every write path below binds to, so nothing ever mixes the NEW rowId with
  // the OLD record during the in-flight window.
  const [dispRowId, setDispRowId] = useState(null);
  const dispCtxRef = useRef(null);   // `${tableId}|${pageId}|${widgetId}` of the shown snapshot
  const [draft,     setDraft]     = useState({});
  const [saving,    setSaving]    = useState(false);
  // Optimistic-commit support: recordRef mirrors record (capture prev for revert);
  // fieldErrors keyed by live title, auto-clears after 4s (mirrors table cell-error).
  const recordRef = useRef(record);
  useEffect(() => { recordRef.current = record; });
  const [fieldErrors, setFieldErrors] = useState({});
  const errTimersRef = useRef({});
  const setFieldError = useCallback((title, msg) => {
    setFieldErrors(e => ({ ...e, [title]: msg }));
    clearTimeout(errTimersRef.current[title]);
    errTimersRef.current[title] = setTimeout(() => {
      setFieldErrors(e => { const n = { ...e }; delete n[title]; return n; });
    }, 4000);
  }, []);
  const clearFieldError = useCallback((title) => {
    clearTimeout(errTimersRef.current[title]);
    setFieldErrors(e => { if (!(title in e)) return e; const n = { ...e }; delete n[title]; return n; });
  }, []);
  const { user } = useAuth();
  // RBAC View-As fidelity: the VIEWING role SET (rolesOf -> View-As-adjusted
  // user.roles), NOT the single user.role — the scalar resolves to 'owner'
  // during a T65 opaque-slot preview and leaked owner-only fields into the
  // record detail. Real non-owners are already server-stripped; this mirrors
  // the gate for an owner previewing as a role.
  const userRoles = rolesOf(user);
  const onLoadedRef = useRef(onLoaded);
  useEffect(() => { onLoadedRef.current = onLoaded; });
  useEffect(() => {
    if (!tableId || !rowId) { setLoading(false); return; }
    let alive = true;
    const ctxKey = `${tableId}|${pageId ?? ''}|${widgetId ?? ''}`;
    if (dispCtxRef.current !== null && dispCtxRef.current !== ctxKey) {
      // Table / permission-context switch: the old snapshot's schema is wrong
      // for the new context -- hard reset to the full spinner path.
      setRecord(null); setSchemaMap({}); setDispRowId(null); setSecRules(null);
    }
    setLoading(true);
    // SWR record read (recordCache): a prefetched / recently-seen record paints
    // instantly from cache while a background revalidate converges to server
    // truth. Schema reads are cached at the source (api/baserow.js), so a plain
    // row switch usually costs ONE network roundtrip -- or zero before repaint.
    const { fast, fresh } = getRecordSWR(tableId, rowId, pageId, widgetId);
    const buildAndCommit = (rec0, flds, fmData) => {
        // Clone: rec0 may be the SHARED cache object; the role-strip below
        // deletes keys from the copy shown in the layout, never from the cache.
        const rec = rec0 ? { ...rec0 } : rec0;
        // T1081: the server answers record-arm section rules and ships one
        // boolean per section (`_sectionRules`), because the values some rules
        // read are stripped from this payload by field_meta.roleAccess before it
        // leaves. Lift it out of the record immediately: everything downstream
        // treats a record as a bag of FIELD TITLES, and a key that is not a field
        // has no business travelling with it.
        const secRules = (rec && rec._sectionRules) || null;
        if (rec) delete rec._sectionRules;
        const sm = {};
        // E18-S2: enrich schemaMap with displayLabel / linkReplacementText from field_meta
        // E18-S3 mirror: skip fields role-blocked for the VIEWING role (View-As
        // preview parity; real non-owners are already server-stripped) and drop
        // their values from the record copy shown in the layout.
        const _fmFields = fmData?.fields ?? {};
        (flds?.fields ?? []).forEach(f => {
          const _fm = _fmFields[f.id] ?? {};
          const _ra = _fm.roleAccess;
          // set-overlap, mirroring server permissions.field_role_blocked_cols:
          // blocked when roleAccess is non-empty and none of the viewing roles
          // is listed. owner-only (['owner']) never overlaps a previewed slot.
          if (!userRoles.includes('owner') && Array.isArray(_ra) && _ra.length && !_ra.some(r => userRoles.includes(r))) {
            // View-As preview: the field exists but the previewed role can't see
            // its value. Drop the value from the record copy, but keep a minimal
            // schemaMap stub flagged _restricted so FieldWidget renders an EMPTY,
            // layout-reserving slot (no badge/label/value) -- byte-for-byte what a
            // real restricted role sees (WYSIWYG, decision 2026-07). Real non-owners
            // never reach here: the server strips the field from both /fields and
            // /field-meta, so schemaMap has no entry and `field` is null, which the
            // widget's hidden-field guard renders as the SAME empty slot. A
            // genuinely-missing field (fieldId set, no entry) still shows "Field not
            // found", but only to an owner / the designer, never a restricted viewer.
            if (rec && f.title) delete rec[f.title];
            sm[f.id] = { id: f.id, title: f.title, _restricted: true };
            return;
          }
          sm[f.id] = applyFieldMeta(f, _fm);
          // (displayLabel / linkReplacementText / checkboxStyle / ratingStyle
          //  merged by the shared helper -- kept in parity with RecordLayoutDesigner.)
        });
        setRecord(rec);
        setSecRules(secRules);
        setSchemaMap(sm);
        setDispRowId(rowId);              // batched with the two above -> atomic swap
        dispCtxRef.current = ctxKey;
        onLoadedRef.current?.({ record: rec, schemaMap: sm, rowId });
    };
    Promise.all([
      fast,
      getBrFields(tableId, pageId, widgetId),
      getFieldMeta(tableId).catch(() => ({})),   // E18-S2: fail-open
    ])
      .then(([rec, flds, fmData]) => {
        if (!alive) return;
        buildAndCommit(rec, flds, fmData);
        // Cache hit path: re-commit once the background revalidate lands so the
        // instant paint converges to server truth within one roundtrip.
        if (fresh) fresh.then(rec2 => { if (alive && rec2) buildAndCommit(rec2, flds, fmData); }).catch(() => {});
      })
      .catch(() => { if (alive) { setRecord(null); setSchemaMap({}); setDispRowId(null); setSecRules(null); dispCtxRef.current = null; } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [tableId, rowId, pageId, widgetId]);

  // Live-refresh the host record on external SSE changes, flashing changed fields.
  // Extracted to useRecordLiveSync (T90), shared with the designer. Skipped during
  // an in-flight global Save (busyRef) to avoid racing it; own edits self-suppress
  // because optimistic commits update the record before Baserow echoes the change.
  const busyRef = useRef(false);
  const schemaMapRef = useRef({});
  useEffect(() => { busyRef.current = saving; }, [saving]);
  useEffect(() => { schemaMapRef.current = schemaMap; }, [schemaMap]);
  const { flashed: flashedFields, markOwnPatch } = useRecordLiveSync({
    // Bound to the DISPLAYED row (no-remount switch): SSE refreshes must track
    // what is on screen, not an in-flight target row.
    tableId, rowId: dispRowId, pageId, widgetId,
    recordRef, schemaMapRef, busyRef,
    // Propagate the refreshed record up so the live header (RecordSummaryBar via
    // onLoaded -> loaded.record) refreshes too -- not only on the initial load.
    onRecord: (rec0) => {   // T2242: the refetched row carries fresh condition verdicts -- lift them
      const rec = liftVerdicts(rec0, setSecRules); setRecord(rec);
      if (rec) {
        primeRecord(tableId, dispRowId, pageId, widgetId, rec0);   // SWR cache in sync with SSE (with verdicts, as the server sent it)
        onLoadedRef.current?.({ record: rec, schemaMap: schemaMapRef.current, rowId: dispRowId });
      }
    },
  });

  // Edit-mode draft, keyed by the CURRENT field title (same as the drawer).
  // Resets whenever edit mode turns off or the bound record changes.
  useEffect(() => { setDraft({}); }, [editing, tableId, dispRowId]);
  const handleFieldChange = useCallback((title, v) => setDraft(d => ({ ...d, [title]: v })), []);
  // Immediate host-record field write-through (E1 S7c-2: linked-widget link/unlink).
  // Separate from the deferred edit draft -- the linked widget patches the link
  // relation directly (batchBrLinks, via hooks/useLinkBatch.js) and updates the
  // host record here so linkedIds recomputes and the scoped views refetch (S7a).
  const setRecordField = useCallback((title, v) => { markOwnPatch([title]); setRecord(r => (r ? { ...r, [title]: v } : r)); }, [markOwnPatch]);
  // Per-field commit (E1 owner-pass: click-to-edit, no global Save). PATCH a
  // single field keyed by the live title. OPTIMISTIC: the record updates
  // immediately so the field reflects the change without waiting for the DB
  // roundtrip; on failure we revert to the previous value and surface a
  // per-field save error (auto-clears after 4s).
  const commitField = useCallback(async (title, v) => {
    // T701: this save may belong to a record that has just left the screen (see
    // recordRowScope.js) -- it is still sent, but paints nothing on the next one.
    const shown = () => isRowOf(recordRef.current, dispRowId), mine = shown();
    const setOwnRecord = rowSetter(setRecord, dispRowId);
    const prev = recordRef.current?.[title];
    if (mine) { clearFieldError(title); markOwnPatch([title]); }
    setOwnRecord(r => ({ ...r, [title]: v }));
    const _fld = Object.values(schemaMapRef.current).find(f => f?.title === title);
    const patchVal = patchShape(_fld, v);
    try {
      // dispRowId (not the rowId prop): writes always target the record the user
      // SEES -- during a no-remount switch the prop already points at the next row.
      // T1698 (b): hold do ODPOWIEDZI, nie do wyslania -- patrz `noteKioskFieldFailure`.
      await holdWhile(patchBrRecord(tableId, dispRowId, { [title]: patchVal }, pageId, widgetId), 'recorddetail');
      invalidateRecord(tableId, dispRowId); refreshVerdicts(getBrRecord, { tableId, rowId: dispRowId, pageId, widgetId }, rowIsShown(recordRef), setSecRules);   // SWR drop + T2242 verdicts
      // T136 S2: record-view edits were invisible to the global undo (audit
      // 2026-07-10) -- register the committed change like useTableEditing does.
      // oldVal mirrors the PATCH shape (link_row: plain ids), so undo/redo replay
      // through the exact same endpoint contract as the original write.
      // Not `mine` = the old value is another record's, so there is nothing true to go back to.
      if (mine && JSON.stringify(prev) !== JSON.stringify(v)) {
        undoStore.record([{ tableId, rowId: dispRowId, ft: title, oldVal: patchShape(_fld, prev) ?? null, newVal: patchVal }], `Edit "${title}"`,
          { ctx: { pageId, widgetId } });   // T1578: the sibling call twelve lines down already did this (T1432)
      }
    } catch (e) {   // T1698 (b)+(c) -- cala obsluga porazki stoi w helperze nad komponentem
      return noteKioskFieldFailure(e, { title, prev, value: v, patchVal, tableId, rowId: dispRowId, pageId, widgetId, setRecord: setOwnRecord, setFieldError, clearFieldError, shown, t });
    }
  }, [tableId, dispRowId, pageId, widgetId, clearFieldError, setFieldError, markOwnPatch]);
  useImperativeHandle(ref, () => ({
    hasChanges: () => Object.keys(draft).length > 0,
    isSaving: () => saving,
    async save() {
      const keys = Object.keys(draft);
      if (!keys.length) { onSaved?.(); return true; }
      markOwnPatch(keys);
      setSaving(true);
      // T136 S2: capture pre-save values for the global undo. Draft values keep
      // the display shape (links stay [{id,label}] and map server-side), so
      // oldVal in the same shape replays through the identical endpoint contract.
      const prevRec = recordRef.current ?? {};
      const undoItems = keys
        .filter(k => JSON.stringify(prevRec[k]) !== JSON.stringify(draft[k]))
        .map(k => ({ tableId, rowId: dispRowId, ft: k, oldVal: prevRec[k] ?? null, newVal: draft[k] }));
      try {
        await patchBrRecord(tableId, dispRowId, draft, pageId, widgetId);
        invalidateRecord(tableId, dispRowId); refreshVerdicts(getBrRecord, { tableId, rowId: dispRowId, pageId, widgetId }, rowIsShown(recordRef), setSecRules);   // SWR drop + T2242 verdicts
        // T1432: same origin as the write above (KL-650).
        if (undoItems.length) undoStore.record(undoItems, undoItems.length === 1 ? `Edit "${undoItems[0].ft}"` : `Edit ${undoItems.length} fields`,
          { ctx: { pageId, widgetId } });
        setRecord(r => ({ ...r, ...draft }));
        setDraft({});
        onSaved?.();
        return true;
      } catch (e) {
        if (!e?.isDbError) showToast(t('recordLayout.saveFailedWith', { reason: e?.message ?? t('recordLayout.checkConnection') }));
        return false;
      } finally { setSaving(false); }
    },
    cancel() { setDraft({}); onSaved?.(); },
  }), [draft, saving, tableId, dispRowId, pageId, widgetId, onSaved]);

  const grid    = layout?.grid ?? [];
  const widgets = layout?.widgets ?? {};

  const flatLayout = useMemo(() => grid.map(g => ({
    id: g.i, type: widgets[g.i]?.type ?? '', config: widgets[g.i]?.config ?? {},
    x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
  })), [grid, widgets]);
  const { collapsed: intCollapsed, toggle: intToggle, collapseAll: intCollapseAll, expandAll: intExpandAll, visibleWidgets: intVisibleWidgets } = useSectionCollapse(flatLayout);
  const collapsed      = extCollapsed      !== undefined ? extCollapsed      : intCollapsed;
  const toggle         = extToggle         !== undefined ? extToggle         : intToggle;
  const collapseAll    = extCollapseAll    !== undefined ? extCollapseAll    : intCollapseAll;
  const expandAll      = extExpandAll      !== undefined ? extExpandAll      : intExpandAll;
  const visibleWidgets = extVisibleWidgets !== undefined ? extVisibleWidgets : intVisibleWidgets;
  const sections = useMemo(() =>
    flatLayout.filter(w => w.type === 'section_header').sort((a, b) => a.y - b.y || a.x - b.x),
    [flatLayout]
  );
  const rootRef = useRef(null);
  // Scope to this engine instance's root. A global document query returns the
  // first [data-section-id] in DOM order, which is the wrong record when this
  // engine renders inside a record detail stacked over another one (same layout
  // -> identical section ids).
  const scrollToSection = useCallback((id) => {
    const root = rootRef.current ?? document;
    const el = root.querySelector('[data-section-id="' + id + '"]');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, []);
  // T44 S6c: sections-mode layouts ({sections:[{header, body:{kind:'composer',
  // grid, widgets}}]}) render through the shared SectionedCanvas (same renderWidget
  // machinery as the flat path). Adapt each record section's grid+widgets into the
  // page-section shape SectionedCanvas expects (body.layout[]). Legacy grid/widgets
  // layouts are untouched (isSections=false).
  const isSections = Array.isArray(layout?.sections);
  // T238: section-level visibility. `header.visibleTo` on a record section is the
  // record-side mirror of the page-side F8 cascade in InterfaceCanvas: the section
  // is dropped whole for a viewer whose roles it does not list, and a widget's own
  // `visibleTo` gates it INSIDE a section the viewer can see. Owner sees all --
  // `userRoles` is rolesOf(), i.e. View-As-adjusted, so an owner previewing a role
  // gets the previewed role's view (T65 parity with the field-strip above).
  // PRESENTATION gate only: the layout still arrives from the server in full, so
  // this tidies the view, it does not keep secrets. Per-FIELD secrecy is enforced
  // server-side (field_meta.roleAccess -> /fields + /field-meta stripping).
  const roleAllows = useSeesPerms();
  // T1076: the stat verdicts are computed HERE, above sectionCondition, and the
  // position is load-bearing. A dependency array is evaluated eagerly, during the
  // render that reaches it -- so with `const statVerdicts` declared below, the
  // deps of sectionCondition read it while it was still in its temporal dead zone
  // and the whole record layout died on "Cannot access 'statVerdicts' before
  // initialization" (GlitchTip EDABLO-FRONTEND-1K). Reading it inside the callback
  // body was always fine; only the deps line ran too early. Hook order stays
  // unconditional, so moving the call up is invisible to React.
  const statVerdicts = useSectionStatVisibility(isSections ? (layout.sections ?? []) : [],
    { pageId, hostTable: tableId, hostRow: dispRowId, enabled: !editing });
  // T1073: the second, PERPENDICULAR gate. visibleTo above asks who may see the
  // section; header.visibleWhen asks whether this RECORD has anything to say
  // through it. They multiply and never substitute -- a role that fails visibleTo
  // never sees the section whatever the condition answers -- and this one is
  // decoration only: the row is at the client either way.
  //
  // Three answers, not two. 'collapse' folds the section instead of removing it,
  // because a section that vanishes produces "where did my tab go" while a folded
  // one produces a click.
  //
  // Evaluated against `record`, which moves in lockstep with dispRowId (the
  // no-remount switch keeps the {record, schemaMap, dispRowId} snapshot together),
  // so a section cannot flash the PREVIOUS row's answer during a switch.
  //
  // FAIL-OPEN. evalNode returns null when nothing in the tree is evaluable -- the
  // controller field was deleted, or stripped by field_meta.roleAccess, or the
  // rule carries an operator a newer build wrote and this one cannot run. All
  // three resolve to VISIBLE, because a section that disappears when its
  // controller does looks like a bug and looks like security while being neither.
  //
  // Never applies while `editing`: a section whose condition is false has to stay
  // on the designer canvas or it becomes uneditable. View-As is not editing, so
  // there it hides -- which is the entire point of View-As.
  const sectionCondition = useCallback((sec) => {
    const hdr = sec?.header;
    const vw = hdr?.visibleWhen;
    if (!vw || editing) return 'show';
    const outcome = hdr.visibleWhenMode === 'collapse' ? 'collapse' : 'hide';
    // T1076: the STAT arm answers asynchronously, so its verdict arrives through
    // the map rather than from this row. Absent == show, which is what makes "no
    // answer yet", "no rule" and "rule says yes" indistinguishable here -- all
    // three mean the same thing to a reader, and collapsing them is the point.
    // T1081: 'pending' means the question is out and unanswered -- render
    // nothing, so the section does not appear only to vanish a moment later.
    // The hook releases it after a grace period even without an answer, so a
    // lost request cannot hide content indefinitely.
    if (vw.source === 'stat') {
      const v = statVerdicts[sec.id];
      if (v === 'pending') return 'hide';
      return v === false ? outcome : 'show';
    }
    if (!record) return 'show';
    // T1081: prefer the SERVER's verdict. It was answered on the whole row, so a
    // rule whose controller is hidden from this role by field_meta.roleAccess
    // still gets a real answer -- the client would evaluate it against a hole and
    // return a confident wrong one. The local path stays as the fallback for an
    // older server and for the case where no verdict was produced (deleted
    // controller field), which is fail-open by omission.
    if (secRules && Object.prototype.hasOwnProperty.call(secRules, sec.id)) {
      return secRules[sec.id] ? 'show' : outcome;
    }
    const hit = evalNode(vw, record, schemaMap);
    return (hit === null || hit === undefined || hit) ? 'show' : outcome;
  }, [editing, record, schemaMap, statVerdicts, secRules]);
  // T1141 S2/S3 + T2169 S4: the widget-level gate (visibleWhen, hide-when-empty)
  // lives in useWidgetGate -- same evaluator, same fail-open rules, never while editing.
  const { widgetCondition, reportEmpty } = useWidgetGate({ editing, record, schemaMap, rowId: dispRowId, verdicts: secRules });
  const visibleSections = useMemo(
    () => (isSections
      ? (layout.sections ?? []).filter(sec => roleAllows(sec.header) && sectionCondition(sec) !== 'hide')
      : []),
    [isSections, layout, roleAllows, sectionCondition]);
  const recordSectionsView = useMemo(() => {
    if (!isSections) return null;
    return {
      sections: visibleSections.map(sec => ({
        id: sec.id,
        // T1073 'collapse' outcome: a RENDER-TIME override of defaultCollapsed,
        // the same shape the drag path already uses (collapsedMap is never
        // written), so a section the reader opens by hand stays open.
        header: withRecordButtons(sectionCondition(sec) === 'collapse'   // T2001: button visibleWhen (utils/buttonCondition)
          ? { ...(sec.header ?? {}), defaultCollapsed: true }
          : (sec.header ?? {}), record, schemaMap, editing, secRules),
        body: {
          kind: 'composer',
          layout: (sec.body?.grid ?? [])
            // T1141 S2: role gate AND condition gate, both able to drop the
            // widget on their own. The parent cascade comes free above -- a
            // section removed by roleAllows or sectionCondition takes its
            // widgets with it, because this map only runs over visibleSections.
            .filter(g => roleAllows(permsOf(sec.body?.widgets?.[g.i]))
              && widgetCondition(sec.body?.widgets?.[g.i], g.i))
            .map(g => ({
              id: g.i,
              type: sec.body?.widgets?.[g.i]?.type ?? '',
              config: withRecordButtons(sec.body?.widgets?.[g.i]?.config ?? {}, record, schemaMap, editing, secRules),
              x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
            })),
        },
      })),
    };
  }, [isSections, visibleSections, roleAllows, sectionCondition, widgetCondition, record, schemaMap, editing, secRules]);
  // Top jump-bar chips come from section NAMES now (the section_header widget is
  // absorbed into the section header) -- any section with a non-empty title (S9b
  // rule, parity with pages; header.visible no longer gates nav membership).
  // Built from visibleSections so a role-hidden section leaves no dead chip.
  const recordNavSections = useMemo(() => {
    if (!isSections) return [];
    return visibleSections
      .filter(s => String(s.header?.title ?? '').trim() !== '')
      .map(s => ({ id: s.id, config: { title: s.header.title, titleIcon: s.header.titleIcon } }));
  }, [isSections, visibleSections]);
  useReportNavSections(onNavSections, record, recordNavSections);   // T1928: the host's pinned bar
  const recordRenderWidget = useCallback((widget, ctx) => {
    const Renderer = RECORD_WIDGET_RENDERERS[widget.type];
    if (!Renderer) return <div className="h-full flex items-center justify-center bg-canvas rounded-xl text-xs text-fg-muted">{widget.type} (coming soon)</div>;
    const fTitle = schemaMap?.[widget.config?.fieldId]?.title;
    return (
      <Renderer
        config={widget.config ?? {}}
        record={record}
        schemaMap={schemaMap}
        tableId={tableId}
        rowId={dispRowId}
        pageId={pageId}
        layoutId={layout?.layoutId}
        recordWidgetId={widget.id}
        /* T949: an owner in design / View-As reads the DRAFT layout here
           (getRecordLayouts -> withDraft), so the picker has to resolve its
           per-instance filter against the same namespace. isReadDraft() is
           that very flag, so the two can never disagree. */
        nsDraft={isReadDraft() ? 1 : 0}
        flashed={!!flashedFields[widget.config?.fieldId]}
        lmb={record?._lmb}
        editing={editing}
        draft={draft}
        onFieldChange={handleFieldChange}
        onHostFieldSet={setRecordField}
        onCommitField={commitField}
        allowLinkEdit={true}
        fieldError={fTitle ? fieldErrors[fTitle] : undefined}
        isCollapsed={widget.type === 'section_header' ? ctx.isCollapsed : undefined}
        onToggle={widget.type === 'section_header' ? ctx.onToggle : undefined}
        onAutoHeight={ctx.setHeightOverride} gridH={widget.h ?? null}
      />
    );
  }, [record, schemaMap, tableId, dispRowId, pageId, layout, editing, draft, handleFieldChange, setRecordField, commitField, fieldErrors, flashedFields]);

  if (!tableId || !rowId) {
    return <div className="h-full flex items-center justify-center text-sm text-fg-muted">{t('recordLayout.noRecord')}</div>;
  }

  const isEmpty = isSections ? !visibleSections.length : !grid.length;
  // No-remount switch: the full spinner shows only when there is NO snapshot on
  // screen (first load / table switch). A row switch keeps the previous record
  // rendered, slightly dimmed, until the next one swaps in atomically.
  const switching = loading && record != null && dispRowId != null;

  return (
    <RecordReadContext.Provider value={{ pageId, widgetId } /* T2405 */}><div ref={rootRef} className={`w-full h-full transition-opacity duration-150${switching ? ' opacity-60' : ''}`}>
      {(loading && !switching) ? (
        <Spinner />
      ) : isEmpty ? (
        <div className="h-full flex items-center justify-center text-sm text-fg-muted">{t('recordLayout.empty')}</div>
      ) : isSections ? (
        // T44 S6c: sections-mode read render. SectionedCanvas owns per-section
        // collapse internally, so the jump-bar is rendered here regardless of any
        // host-managed (legacy) collapse state.
        <>
          {!hideSectionNav && recordNavSections.length > 1 && (
            <div className="sticky top-0 z-20 -mx-4 -mt-4 mb-3">
              <SectionNav sections={recordNavSections} collapsedSections={{}} onNavigate={scrollToSection} />
            </div>
          )}
          <EmptyReportContext.Provider value={reportEmpty}><SectionedCanvas
            view={recordSectionsView}
            editMode={false}
            renderWidget={recordRenderWidget}
            bareWidgets
            recordCtx={{ tableId, rowId: dispRowId, record, layoutId: layout?.layoutId }}
            collapsed={sectionsCollapsed ?? null}
            onToggleCollapse={onSectionToggle ?? null}
          /></EmptyReportContext.Provider>
        </>
      ) : (
        <>
          {!hideSectionNav && extCollapsed === undefined && sections.length > 0 && (
            <div className="sticky top-0 z-20 -mx-4 -mt-4 mb-3">
              <SectionNav sections={sections} collapsedSections={collapsed} onNavigate={scrollToSection} onExpand={toggle} onCollapseAll={collapseAll} onExpandAll={expandAll} />
            </div>
          )}
          <InterfaceCanvas
            view={{ layout: flatLayout }}
            editMode={false}
            renderWidget={recordRenderWidget}
            bareWidgets
            collapsed={collapsed}
            onToggle={toggle}
            visibleWidgets={visibleWidgets}
          />
        </>
      )}
    </div></RecordReadContext.Provider>
  );
});

export default RecordLayoutEngine;
