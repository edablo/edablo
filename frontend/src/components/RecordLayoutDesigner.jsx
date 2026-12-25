// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordLayoutDesigner.jsx
// E1 S3c -- edit-mode canvas for a single record-detail layout.
//
// Launched from RecordLayoutsManager (Design button). Edits ONE layout's
// grid + widgets and hands the result back via onApply(layoutId,{grid,widgets}).
// The Manager merges it into its working copy and persists on its own Save --
// the designer NEVER writes to the API (single source of persistence).
//
// MAX REUSE: same react-grid-layout fork + COLS/ROW_HEIGHT/MARGIN as the page
// canvas and the read engine; the record-widget registry for the palette +
// renderers; PanelPrimitives (F/FS/Seg) for the lean per-widget config.
// Field refs are field_XXXX (D3 rename-safe). Desktop only, lucide-only icons.

import { useState, useEffect, useMemo, useRef, useCallback, forwardRef, useImperativeHandle } from 'react';
import { readRaw, readJSON } from '../utils/storage';   // T1479: writeJSON left with the multi-select clipboard write
import { useContainerWidth } from 'react-grid-layout';
import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';
import { X } from 'lucide-react';
import { visibleWhenFieldIds } from '../utils/formVisibility';
import { describeDesignerWidget } from '../utils/designerWidgetModel';   // T1479 slice 5: the decisions, apart from the drawing
import DesignerWidgetBadges from './DesignerWidgetBadges';                // T1479 slice 5: the three corner markers
import InterfaceCanvas from './InterfaceCanvas';
import SectionedCanvas from './SectionedCanvas';
import MultiSelectToolbar from './MultiSelectToolbar';
import { useSectionCollapse, useV3SectionCollapse } from '../hooks/useSectionCollapse';
import { scrollSectionIntoView } from '../utils/scrollSectionIntoView';
import SectionNav from './SectionNav';
import RecordFieldPicker from './RecordFieldPicker';
import { getBrFields, getBrTableData, getBrRecord, patchBrRecord } from '../api/baserow'; import { getFieldMeta } from '../api/builder';
import FieldEditorModal from './FieldEditorModal';
import { fieldTypeIcon, FieldTypeIcon } from '../utils/fieldTypeIcon';
import FormActionBar from './FormActionBar';
import { applyFieldMeta } from '../utils/fieldMeta';
import { isRowOf, rowSetter } from '../utils/recordRowScope';   // T701
import { useRecordLiveSync } from '../hooks/useRecordLiveSync';
import useConfigIntegrity from '../hooks/useConfigIntegrity';
import { showToast } from '../utils/toast';
import {
  REC_NAV_AVAILABLE, SPECIAL_WIDGET_TYPES, HEADER_WIDGET_TYPES, offerFieldInForm,
  RECORD_CLIP, defaultConfig, genId, gridSig,
} from './recordDesigner/constants';
import { recNavAvailable } from './recordDesigner/navAvailability';
import useDesignerHistory from './recordDesigner/useDesignerHistory';
import useMultiSelect from './recordDesigner/useMultiSelect';   // T1479 action (5)
import useDesignerCommit from './recordDesigner/useDesignerCommit';   // T1479 seam 4: WHEN a design is saved
import { buildDesignPayload } from '../utils/designPayload';         // T1479 seam 4: WHAT is saved
import useFormatClipboard from './recordDesigner/useFormatClipboard';   // T1479 action (5)
import { undoStore } from '../state/undoStore';
import { CardSectionsContext, cardSectionOptions } from '../context/CardSectionsContext';   // T2196 #3
import { GuardedWidgetInspector, GuardedSectionInspector } from './GuardedRecordInspectors';   // T1433: the boundary comes with them
import { useDesignerLoaders } from './recordDesigner/useDesignerLoaders';   // T1179 S5
import { useSectionOps } from './recordDesigner/useSectionOps';   // T1179 S5
import {
  RECORD_WIDGET_TYPES,
  RECORD_WIDGET_RENDERERS,
} from '../widgets/recordWidgets/registry';
import startPointerDrag from '../utils/pointerDrag';
import { isReadDraft } from '../state/interfaceView';   // T949: picker filter reads the namespace this layout came from
import { ViewState } from '../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import ViewTabs from './ViewTabs';
import useViewOps, { useCanvasSections } from './recordDesigner/useViewOps';   // T684
import { viewsOf } from '../utils/recordViews';
import { useLayoutGuides } from '../state/layoutGuides';   // T2305

const RecordLayoutDesigner = forwardRef(function RecordLayoutDesigner({ tableId, tableName = null, layout, onApply, onClose, embedded = false, zIndex = 80, rowId = null, autoSave = false, onRecordLoaded = null, pageId = null, widgetId = null, isForm = false, hideClose = false, initialSectionId = null }, ref) {
  const { containerRef } = useContainerWidth();
  // T309: the setup panels (WidgetInspector / SectionInspector) portal
  // themselves to <body> via the shared SetupWindow shell -- one frame handles
  // float / dock-left / dock-right, per-user geometry, and viewport anchoring,
  // so the old embedded-vs-portal split here is gone.

  // T44 S6d: "sections mode" is per-layout, detected ONCE at mount (layout.sections
  // present). In sections mode the body lives in `sections` (a vertical stack of
  // composer sections); `widgets` stays a SINGLE flat id->config map SHARED across
  // every section (widget ids are globally unique) so the whole config-editing
  // surface (patchConfig / "Show as" / LinkedDisplayBar / TabsConfig) is reused
  // UNCHANGED -- only grid placement is section-scoped. `grid` is unused in sections
  // mode. Serialization (serializeSections, utils/designPayload.js) splits the flat
  // map back per section.
  const isSectionsRef = useRef(Array.isArray(layout?.sections));
  const isSections = isSectionsRef.current;
  const [grid,    setGrid]    = useState(() => (layout?.grid ? JSON.parse(JSON.stringify(layout.grid)) : []));
  // T908: a `linked` widget renders through LinkedViewWidget, which lists the rows
  // already related to a HOST record and gates every mutation on rowId != null
  // (canMutateLinks). A create form has no host row, so such a widget shows
  // "No records" with dead Link/Unlink and no way back to a working control. The
  // only route into that state was the Views bar (LinkedDisplayBar converts
  // field -> linked); it is hidden on forms now, and a design saved that way before
  // the fix is normalized back to `field` (= List) here, on load. The envelope rides
  // along untouched, so the per-view settings survive if the same design is ever
  // used as a record LAYOUT, where views do work.
  const _formSafeWidgets = (w) => {
    if (!isForm) return w;
    const out = {};
    Object.entries(w).forEach(([id, x]) => {
      out[id] = x?.type === 'linked'
        ? { ...x, type: 'field', config: { ...(x.config ?? {}), displayMode: undefined } }
        : x;
    });
    return out;
  };
  const [widgets, setWidgets] = useState(() => {
    if (Array.isArray(layout?.sections)) {
      const w = {};
      layout.sections.forEach(sec => Object.assign(w, JSON.parse(JSON.stringify(sec.body?.widgets ?? {}))));
      return _formSafeWidgets(w);
    }
    return _formSafeWidgets(layout?.widgets ? JSON.parse(JSON.stringify(layout.widgets)) : {});
  });
  const [sections, setSections] = useState(() => {
    if (!Array.isArray(layout?.sections)) return [];
    return layout.sections.map(sec => ({
      id: sec.id || ('sec_' + Math.random().toString(16).slice(2, 10)), ...(sec.viewId ? { viewId: sec.viewId } : {}),
      header: { visible: false, title: '', frameStyle: 'none', bgColor: 'none', buttons: [], print: true, ...(sec.header ?? {}) },
      body: { kind: 'composer', grid: Array.isArray(sec.body?.grid) ? JSON.parse(JSON.stringify(sec.body.grid)) : [] },
    }));
  });
  const sectionsRef = useRef(sections);
  useEffect(() => { sectionsRef.current = sections; }, [sections]);
  const [views, setViews] = useState(() => (isForm ? [] : viewsOf(layout)));   // T684: tabs; [] = none
  const viewsRef = useRef(views);
  useEffect(() => { viewsRef.current = views; }, [views]);
  const cardSectionOpts = useMemo(() => cardSectionOptions(sections, isForm, views), [sections, isForm, views]);   // T2196 #3
  const [setupSectionId,    setSetupSectionId]    = useState(null);   // section-header editor target (sections mode)
  const [pickerTarget,      setPickerTarget]      = useState(null);   // {sectionId, atY} | null
  const [fields,  setFields]  = useState([]);
  const [schemaMap, setSchemaMap] = useState({});
  const [sampleRecord, setSampleRecord] = useState(null);
  const [fieldEditor, setFieldEditor] = useState(null);   // numeric Baserow field id — global "Edit field…" (FieldEditorModal), parity with the table
  // T734: "Create field" from a picker. `fieldEditor` (numeric id | null) cannot
  // express CREATE mode, and the create needs one thing an edit does not: memory
  // of WHERE the "+" was clicked, so the new column lands there as a widget
  // instead of at the bottom. Hence a separate slot carrying that target.
  const [fieldCreate,  setFieldCreate]  = useState(null);   // {kind:'canvas'|'section'|'header', atY, sectionId} | null
  const [pendingPlace, setPendingPlace] = useState(null);   // {key, target} — placement waiting for the new field to reach recordRegistry
  const [headerGrid,    setHeaderGrid]    = useState(layout?.headerGrid    ?? []);
  const [headerWidgets, setHeaderWidgets] = useState(layout?.headerWidgets ?? {});
  const [headerPickerY, setHeaderPickerY] = useState(null);
  // T900 (forms only): label of the form's submit button, edited inline in the
  // preview bar at the bottom. Empty = the FormActionBar default ("Create").
  const [submitLabel, setSubmitLabel] = useState(layout?.submitLabel ?? '');
  // T1071 (forms only): the field a submit MATCHES on instead of always
  // inserting. Empty = the pre-T1071 behaviour. Kept next to submitLabel
  // because both describe what the form DOES on submit.
  const [upsertKey, setUpsertKey] = useState(layout?.upsertKeyFieldId ?? '');
  const [alsoSet, setAlsoSet] = useState(layout?.alsoSet ?? null);   // T2602
  const headerGridRef    = useRef(headerGrid);
  const headerWidgetsRef = useRef(headerWidgets);
  useEffect(() => { headerGridRef.current    = headerGrid;    }, [headerGrid]);
  useEffect(() => { headerWidgetsRef.current = headerWidgets; }, [headerWidgets]);
  const [selectedId, setSelectedId] = useState(null);
  // T152: field ids of every field widget currently on the FORM -- the candidate
  // controller list for the "Visible when" builder (conditions may only
  // reference fields present in the form; `widgets` is the flat map shared
  // across sections, so this covers both modes).
  const formFieldIds = useMemo(() => (
    isForm
      ? Object.values(widgets ?? {})
          .filter(w => w?.type === 'field' && w.config?.fieldId)
          .map(w => w.config.fieldId)
      : []
  ), [isForm, widgets]);
  // T1071: only fields the SERVER can match on may be offered as a key -- the
  // same restriction validate._UNIQUE_MODELS enforces (select / link / date /
  // boolean / file / collaborator are excluded, because "equal" is not a
  // single-column string comparison for them). Offering more here would build a
  // config the submit path then silently ignores.
  const UPSERT_KEY_UIDT = new Set(['SingleLineText', 'LongText', 'Number', 'Email', 'URL', 'PhoneNumber']);
  const upsertKeyOptions = useMemo(() => (
    isForm
      ? formFieldIds
          .map(id => schemaMap[id])
          .filter(f => f && UPSERT_KEY_UIDT.has(f.uidt))
          .map(f => ({ value: f.id, label: f.title }))
      : []
  ), [isForm, formFieldIds, schemaMap]);   // eslint-disable-line react-hooks/exhaustive-deps
  const [touched, setTouched] = useState(false);
  const [pickerY, setPickerY] = useState(null);
  const [setupId, setSetupId] = useState(null);
  const [justCopied, setJustCopied] = useState(null);   // widget id flashed as "Copied" after copy-to-clipboard
  // T18 multi-select (record-detail parity with the page canvas). Ctrl/Cmd+click
  // toggles a field widget into a single-scope multi-selection {scope, ids:Set};
  // scope is 'header' | 'flat' | <sectionId>. A click in a different scope resets
  // the selection there. Drives the floating MultiSelectToolbar + group operations.
  // T309: setup-panel geometry (mode / size / position) is a per-user
  // preference owned by SetupWindow (localStorage key setupWin:recordDesigner);
  // it is no longer read from or written to the shared layout JSON
  // (layout.setupW on old layouts is simply ignored).
  // Form drawer width (right-pinned). Context-dependent default: forms open
  // narrower (50vw), layouts keep 75vw. Persisted per form/layout in layout.formW (an explicit
  // prior resize wins over the default) and clamped to the viewport on load. Only
  // used in the non-embedded designer (embedded record-detail editor is `display:contents`).
  const [formW, setFormW] = useState(() => {
    const saved = Number(layout?.formW);
    const px = saved > 0 ? saved : Math.round(window.innerWidth * (isForm ? 0.50 : 0.75));
    return Math.max(640, Math.min(px, Math.round(window.innerWidth * 0.95)));
  });
  const showBorders = useLayoutGuides();   // T2305: a form designer opened after the switch sees it (tester #48)
  const [setupSection, setSetupSection] = useState('display');
  const [setupNavCollapsed, setSetupNavCollapsed] = useState(() => readRaw('recNavCollapsed') === 'true');
  const [secTab, setSecTab] = useState('display');   // active tab in the section-settings panel (Display | Buttons)
  const [linkedEditViewId, setLinkedEditViewId] = useState(null);
  // Selecting a different widget KEEPS the open settings section when the new
  // widget also has it (configure Filter tabs on one linked widget, click the
  // next one, land on Filter tabs again); only a section the new widget lacks
  // falls back to Display. T823: this is what the effect always said it did --
  // a second [setupId] effect below reset the section to 'display'
  // unconditionally, and effects run in declaration order, so that one won and
  // this branch never executed. Availability comes from recNavAvailable so a
  // kept section can never be one the rail greys out (a linked widget's real
  // list depends on its active view, not on the REC_NAV_AVAILABLE superset);
  // linkedEditViewId is reset here, hence the null -- the new widget's first view.
  // T1080: schemaMap goes in too. It is what tells recNavAvailable whether a
  // `field` widget holds a link and therefore offers Views; without it this
  // effect would answer differently from the rail that renders beside it, and a
  // kept 'views' section would be silently knocked back to Display -- the exact
  // two-answers-to-one-question bug T823 collapsed into this function.
  useEffect(() => {
    if (!setupId) return;
    const av = recNavAvailable(widgets[setupId] ?? headerWidgets[setupId], null, schemaMap, isForm);
    setSetupSection(prev => av.includes(prev) ? prev : (av.includes('display') ? 'display' : (av[0] ?? 'display')));
    setLinkedEditViewId(null);
  }, [setupId]); // eslint-disable-line react-hooks/exhaustive-deps

  const gridRef = useRef(grid);
  useEffect(() => { gridRef.current = grid; }, [grid]);
  const widgetsRef = useRef(widgets);
  useEffect(() => { widgetsRef.current = widgets; }, [widgets]);

  // T81 S7: undo/redo relocated to recordDesigner/useDesignerHistory (F11 +
  // T78 mini-history). The hook owns the stacks, the Ctrl+Z/Y window-capture
  // handler and the undoStore override registration; the designer consumes
  // only `snapshot` (called before every mutating action).
  const { snapshot } = useDesignerHistory({
    gridRef, widgetsRef, headerGridRef, headerWidgetsRef, sectionsRef, viewsRef,
    setGrid, setWidgets, setHeaderGrid, setHeaderWidgets, setSections, setViews, setTouched,
  });

  useEffect(() => {
    let alive = true;
    // Enrich the live schema with field_meta (checkbox/rating glyph styles,
    // display labels) so the preview renders glyphs/labels exactly like the live
    // record + the table. fail-open: a field_meta error must not blank the schema.
    Promise.all([getBrFields(tableId), getFieldMeta(tableId).catch(() => ({}))])
      .then(([r, fmData]) => { if (!alive) return; const fl = r?.fields ?? []; setFields(fl); const fm = fmData?.fields ?? {}; const sm = {}; fl.forEach(f => { sm[f.id] = applyFieldMeta(f, fm[f.id] ?? {}); }); setSchemaMap(sm); })
      .catch(() => { if (alive) { setFields([]); setSchemaMap({}); } });
    // Live-data preview: bound to the record (rowId) when hosted in a modal,
    // else the first row. Read-only -- canvas tiles are pointer-events-none.
    // A FORM has no row -- its preview is driven by the form-default seed effect
    // below (configured defaults), not by an arbitrary first row, so skip here.
    if (!isForm) {
      const recP = rowId
        ? getBrRecord(tableId, rowId)
        : getBrTableData(tableId, 1).then(r => { const rows = r?.list ?? r?.rows ?? (Array.isArray(r) ? r : []); return rows[0] ?? null; });
      recP.then(rec => { if (alive) setSampleRecord(rec ?? null); })
          .catch(() => { if (alive) setSampleRecord(null); });
    }
    return () => { alive = false; };
  }, [tableId, rowId, isForm]);

  // Global "Edit field…" (parity with the table's column menu): open the shared
  // FieldEditorModal on the field a widget references, so its schema (rename /
  // type / options / format) can be edited WITHOUT leaving the designer for Raw
  // Data. Being in the designer already implies the `designer` capability
  // (== canEditSchema); field delete stays owner-only inside FieldEditorModal.
  const onEditFieldWidget = useCallback((fid) => {
    const n = parseInt(String(fid).split('_')[1], 10);
    if (!isNaN(n)) setFieldEditor(n);
  }, []);
  // T1179 S5: schema + sample record + form defaults -- one concern, one file.
  const {
    formDefaultRecord,
    reloadFields,
  } = useDesignerLoaders({
    isForm,
    tableId,
    fields,
    grid,
    headerPickerY,
    headerWidgets,
    pickerTarget,
    pickerY,
    schemaMap,
    setFields,
    setSampleRecord,
    setSchemaMap,
    widgets,
  });

  // Live preview flash: same change-cue as the read engine (shared via
  // useRecordLiveSync, T90), so dev (designer) behaves like live. Refetch the
  // previewed record on external SSE changes and flash changed fields; own
  // optimistic edits self-suppress.
  const recordRef = useRef(null);
  const schemaMapRef2 = useRef({});
  useEffect(() => { recordRef.current = sampleRecord; }, [sampleRecord]);
  useEffect(() => { schemaMapRef2.current = schemaMap; }, [schemaMap]);
  const { flashed: flashedFields, markOwnPatch } = useRecordLiveSync({
    tableId, rowId, pageId, widgetId,
    recordRef, schemaMapRef: schemaMapRef2,
    onRecord: (rec) => setSampleRecord(rec),
  });

  // T92 S2: optimistic host-link writer for embedded linked widgets in the
  // designer (parity with RecordLayoutEngine.setRecordField). Lets "Add row" /
  // "Link record" update the previewed record's link field immediately so the new
  // row enters scope without waiting for the SSE round-trip; the live-sync above
  // reconciles with the server value.
  const hostFieldSet = useCallback((title, v) => { markOwnPatch([title]); setSampleRecord(r => (r ? { ...r, [title]: v } : r)); }, [markOwnPatch]);

  useEffect(() => {
    if (onRecordLoaded && sampleRecord && Object.keys(schemaMap).length) {
      onRecordLoaded({ record: sampleRecord, schemaMap });
    }
  }, [sampleRecord, schemaMap, onRecordLoaded]);

  // The design payload is a pure function of designer state (utils/designPayload.js);
  // this callback decides only WHEN that snapshot is taken. The dependency list stays
  // HERE, next to the state it names -- the same eleven the old inline builder read
  // through serializeSections/stampLastKnown, so `buildDesign` changes identity on
  // exactly the same edits as before and the autosave effect fires no more and no
  // less often than it did.
  const buildDesign = useCallback(() => buildDesignPayload({
    isSections, sections, widgets, grid, headerGrid, headerWidgets, formW,
    isForm, submitLabel, upsertKey, alsoSet, schemaMap, views,
  }), [isSections, sections, widgets, grid, headerGrid, headerWidgets, formW,
       isForm, submitLabel, upsertKey, alsoSet, schemaMap, views]);

  // Autosave debounce, unmount flush and Escape live in the hook; it never looks
  // at what a design contains.
  const { tryClose } = useDesignerCommit({
    buildDesign, onApply, onClose, layout, autoSave, embedded, touched, tableId,
  });
  // T823: no setSetupSection here -- the section a widget switch lands on is
  // decided by the keep-if-available effect above (this one used to overrule it).
  useEffect(() => { if (setupId) setSetupSectionId(null); }, [setupId]);
  // Same rule for the section-settings panel: every section offers the same tabs,
  // so switching sections keeps the open one.
  useEffect(() => {
    const av = REC_NAV_AVAILABLE.section ?? ['display'];
    setSecTab(prev => av.includes(prev) ? prev : 'display');
  }, [setupSectionId]);

  // Forms create a single record, so a field column can appear at most once.
  // Collect the field ids already placed anywhere on the form (every section
  // body + the header) so the picker can drop them. Record-detail layouts are
  // free to repeat a field -- the isForm gate keeps that behaviour intact.
  const placedFieldIds = useMemo(() => {
    const s = new Set();
    const collect = (m) => Object.values(m || {}).forEach(w => {
      if (w?.type === 'field' && w.config?.fieldId) s.add(w.config.fieldId);
    });
    collect(widgets);
    collect(headerWidgets);
    return s;
  }, [widgets, headerWidgets]);

  // T68 S5: config referential integrity for record-layout FIELD widgets. Each
  // field widget references a field by field_XXXX; if that field was deleted from
  // the table the widget dangles silently (FieldWidget renders "Field not found").
  // Route those refs through the SAME resolver as filters / sort / view-type refs
  // (validate_field_refs, role 'record_field' -> C1 only: a field widget renders
  // any field type, so there is no operator / domain to validate). Designer-only
  // (this component IS the designer). The dead set drives a subtle amber marker on
  // the widget in the canvas + a tombstone in its setup panel (WidgetInspector).
  const integrityRefs = useMemo(() => {
    const tok = (v) => { if (v == null || v === '') return null; const s = String(v); return s.startsWith('field_') ? s : 'field_' + s; };
    const out = [];
    const collect = (m) => Object.entries(m || {}).forEach(([id, w]) => {
      if (w?.type !== 'field') return;
      const f = tok(w.config?.fieldId);
      if (f) out.push({ source: 'field:' + id, refId: id, field: f, role: 'record_field', lastKnownLabel: w.config?.title || w.config?.label || w.config?.lastKnownTitle || null });
    });
    collect(widgets);
    collect(headerWidgets);
    return out;
  }, [widgets, headerWidgets]);
  const { issues: integrityIssues } = useConfigIntegrity({ tableId, refs: integrityRefs, enabled: true });
  const deadWidgetIds = useMemo(() => new Set((integrityIssues || []).map(i => i.refId)), [integrityIssues]);
  // T179 S3b: elements whose visibility rule points at a DELETED field -- their own
  // field is fine, so deadWidgetIds misses them. Marker only. Table-wide twin =
  // Dependencies, which always saw every type. T1265: ANY widget, not just `field`.
  // The rule is FAIL-OPEN, so a dead controller does not hide the widget, it
  // silently stops meaning anything -- and after T1263 an eye sits there saying
  // otherwise. Reasoning in full: ticket T1265.
  const brokenVisWidgetIds = useMemo(() => {
    const live = new Set(Object.keys(schemaMap || {}));
    if (!live.size) return new Set();   // schema not loaded yet -> never false-flag
    const bad = new Set();
    // T947: the rule is a TREE now (nested groups, `field` instead of `fieldId`),
    // and rules saved before it are still flat -- visibleWhenFieldIds reads both
    // and descends, so a controller deleted inside a group is still reported.
    const scan = (m) => Object.entries(m || {}).forEach(([id, w]) => {
      const vw = w?.config?.visibleWhen || null;
      const refs = vw ? visibleWhenFieldIds(vw) : [];
      if (refs.some(fid => fid && !live.has(fid))) bad.add(id);
    });
    scan(widgets);
    scan(headerWidgets);
    return bad;
  }, [widgets, headerWidgets, schemaMap]);

  // Picker registry = the table's fields (pick a column) + the special record widgets.
  const recordRegistry = useMemo(() => {
    const reg = {};
    fields.forEach(f => {
      if (isForm && !offerFieldInForm(f.uidt)) return;     // forms create a record -> only settable, non-linked fields
      if (isForm && placedFieldIds.has(f.id)) return;        // forms: each field addable at most once (already on the form)
      reg['f:' + f.id] = { label: f.title, description: f.uidt, icon: fieldTypeIcon(f.uidt, f.base_uidt), defaultSize: { w: 12, h: 4 } };
    });
    SPECIAL_WIDGET_TYPES.forEach(t => {
      if (isForm && (t === 'history' || t === 'comments' || t === 'stat' || t === 'stages' || t === 'tabs')) return;   // none of these when creating a record (T36; stat, stages and tabs need a saved row, T1032 / T2355 / T2385)
      const meta = RECORD_WIDGET_TYPES[t];
      if (meta) reg[t] = { label: meta.label, description: meta.description, icon: meta.icon, defaultSize: meta.defaultSize, beta: !!meta.beta };   // T1411: the BETA marker travels with the card
    });
    return reg;
  }, [fields, isForm, placedFieldIds]);

  // Add at a specific gap Y (from an InsertZone). key 'f:<id>' = a field column,
  // otherwise a special record widget type. Shifts widgets below down.
  const addAtY = (key, atY) => {
    const meta = recordRegistry[key]; if (!meta) return;
    snapshot('discrete', key.startsWith('f:') ? 'Add field' : 'Add widget');
    const isField = key.startsWith('f:');
    const type = isField ? 'field' : key;
    const sz = meta.defaultSize ?? { w: 12, h: 2 };
    const id = genId();
    // An empty config.title means "inherit the live field name": FieldWidget's
    // label chain is config.title > config.label > field_meta displayLabel >
    // field.title, so leaving it unset makes the widget follow a rename of the
    // source column everywhere, exactly like a table column header does. Baking
    // the name in here froze it at insert time. (The drop path below never baked
    // it -- the two creation paths now agree.)
    const cfg = isField ? { fieldId: key.slice(2), size: 'default', titleMode: 'visible', descriptionMode: 'off' } : defaultConfig(type);
    const y = atY != null ? atY : grid.reduce((m, x) => Math.max(m, (x.y ?? 0) + (x.h ?? 2)), 0);
    setGrid(g => {
      const shifted = atY != null ? g.map(x => ((x.y ?? 0) >= atY ? { ...x, y: (x.y ?? 0) + sz.h } : x)) : g;
      return [...shifted, { i: id, x: 0, y, w: sz.w, h: sz.h }];
    });
    setWidgets(w => ({ ...w, [id]: { type, config: cfg } }));
    setSelectedId(id);
    setSetupId(id);
    setPickerY(null);
    setTouched(true);
  };

  const widgetIsHeader = useMemo(() => {
    const m = {};
    headerGrid.forEach(g => { m[g.i] = true; });
    return m;
  }, [headerGrid]);
  // T678 bugfix: resolve deterministically by placement (widgetIsHeader), not
  // "widgets first" -- the old ?? order masked orphan duplicates that the
  // header-unaware setWidgets writers ("Show as" / LinkedDisplayBar) used to
  // create for header widgets, so the inspector edited a ghost copy while the
  // header kept rendering the real headerWidgets entry.
  const setupWidget = setupId ? ((widgetIsHeader[setupId] ? headerWidgets[setupId] : widgets[setupId]) ?? null) : null;
  // gear icon: force-open the inspector on this widget (un-collapse).
  // Clear the multi-selection on a plain (non-ctrl) select UNLESS the clicked widget
  // is itself part of it -- that case is a right-click targeting the selection (e.g.
  // "Paste format" onto all of it), which must keep the selection intact.
  // T900: a FORM has no row -- its designer preview is a throwaway draft, so an
  // edit lands in `sampleRecord` and nowhere else (no PATCH, no undo step). The
  // record-bound commitField below returns early on a null rowId, which is why
  // the form preview needs its own commit rather than a branch inside it.
  const formPreviewCommit = useCallback((title, v) => {
    setSampleRecord(r => ({ ...(r ?? {}), [title]: v }));
  }, []);

  const commitField = useCallback(async (title, v) => {
    if (!rowId || !isRowOf(recordRef.current, rowId)) return;   // T701: the next record is still loading -- this value was read off the previous one
    const prev = recordRef.current?.[title], setOwn = rowSetter(setSampleRecord, rowId);
    markOwnPatch([title]);
    // Optimistic update BEFORE the PATCH (mirrors RecordLayoutEngine.commitField):
    // instant feedback (esp. checkbox toggles) AND it moves the live-sync diff
    // baseline to the new value before Baserow echoes back, so the change-flash
    // does not fire for your own edit. Rolled back on failure below.
    setOwn(r => ({ ...r, [title]: v }));
    // Convert link_row [{id,label}] → [id] before PATCH (Baserow expects plain ints).
    // Same conversion as RecordLayoutEngine.commitField. Keep v for setSampleRecord
    // so chips continue to render with labels after save.
    let patchVal = v;
    const _fld = Object.values(schemaMapRef2.current).find(f => f?.title === title);
    if (_fld && (_fld.uidt === 'Links' || _fld.uidt === 'LinkToAnotherRecord') && Array.isArray(v)) {
      patchVal = v.map(x => (x && typeof x === 'object') ? x.id : x).filter(id => id != null);
    }
    try {
      await patchBrRecord(tableId, rowId, { [title]: patchVal });
      // T136 S2: sample-record edits hit REAL data -- register on the global
      // undo like any record-view edit. While the designer is open its layout
      // override owns Ctrl+Z (T78 precedence); the data step becomes reachable
      // the moment the designer closes.
      let prevPatch = prev;
      if (_fld && (_fld.uidt === 'Links' || _fld.uidt === 'LinkToAnotherRecord') && Array.isArray(prev)) {
        prevPatch = prev.map(x => (x && typeof x === 'object') ? x.id : x).filter(id => id != null);
      }
      if (JSON.stringify(prev) !== JSON.stringify(v)) {
        undoStore.record([{ tableId, rowId, ft: title, oldVal: prevPatch ?? null, newVal: patchVal }], `Edit "${title}"`, { ctx: { pageId, widgetId } });   // T1578: both props of this component, so the origin was in reach all along
      }
    } catch (e) {
      setOwn(r => ({ ...r, [title]: prev }));
      if (!e?.isDbError) showToast('Save failed: ' + (e?.message ?? 'check connection'));
    }
  }, [tableId, rowId, markOwnPatch]);
  // Card left-edge resize. LAYOUT drawer: right edge pinned, so width =
  // innerWidth - cursorX (max vw*0.92). FORM centered modal: grows
  // symmetrically about the viewport center, so width = innerWidth - 2*cursorX
  // (max vw*0.94). T309: the setup panel is per-user SetupWindow geometry
  // (floating or docked either side) at a higher z, so the card no longer
  // reserves space for it -- plain viewport caps only.
  const startFormResize = (e) => {
    e.preventDefault();
    const minW = Math.max(640, Math.round(window.innerWidth * 0.35));
    const rightEdge = e.currentTarget.parentElement?.getBoundingClientRect().right ?? window.innerWidth;   // T2185: a right dock moves the edge. T857: pointer events (finger too)
    startPointerDrag(e, { onMove: (ev) => {
      const w = isForm ? (window.innerWidth - 2 * ev.clientX) : (rightEdge - ev.clientX);
      const maxW = isForm
        ? Math.round(window.innerWidth * 0.94)
        : Math.round(window.innerWidth * 0.92);
      setFormW(Math.max(minW, Math.min(w, maxW)));
    } });
  };

  // Duplicate a widget: clone config, place copy alongside (header) or below (body).
  const duplicateWidget = (id, opts = {}) => {
    if (!opts.skipSnapshot) snapshot('discrete', 'Duplicate');
    const nid = genId();
    if (widgetIsHeader[id]) {
      const srcW = headerWidgets[id]; const srcG = headerGrid.find(x => x.i === id);
      if (!srcW || !srcG) return;
      setHeaderGrid(g => [...g, { i: nid, x: (srcG.x + srcG.w) % 24, y: srcG.y, w: srcG.w, h: srcG.h }]);
      setHeaderWidgets(w => ({ ...w, [nid]: { type: srcW.type, config: { ...(srcW.config ?? {}) } } }));
    } else if (isSections) {
      const srcW = widgets[id];
      if (!srcW) return;
      setSections(s => s.map(sec => {
        const srcG = (sec.body?.grid ?? []).find(g => g.i === id);
        if (!srcG) return sec;
        const atY = (srcG.y ?? 0) + (srcG.h ?? 2);
        const shifted = sec.body.grid.map(g => ((g.y ?? 0) >= atY ? { ...g, y: (g.y ?? 0) + (srcG.h ?? 2) } : g));
        return { ...sec, body: { ...sec.body, grid: [...shifted, { i: nid, x: srcG.x ?? 0, y: atY, w: srcG.w ?? 12, h: srcG.h ?? 2 }] } };
      }));
      setWidgets(w => ({ ...w, [nid]: { type: srcW.type, config: { ...(srcW.config ?? {}) } } }));
    } else {
      const srcW = widgets[id]; const srcG = grid.find(x => x.i === id);
      if (!srcW || !srcG) return;
      const atY = (srcG.y ?? 0) + (srcG.h ?? 2);
      setGrid(g => {
        const shifted = g.map(x => ((x.y ?? 0) >= atY ? { ...x, y: (x.y ?? 0) + (srcG.h ?? 2) } : x));
        return [...shifted, { i: nid, x: srcG.x ?? 0, y: atY, w: srcG.w ?? 12, h: srcG.h ?? 2 }];
      });
      setWidgets(w => ({ ...w, [nid]: { type: srcW.type, config: { ...(srcW.config ?? {}) } } }));
    }
    setSelectedId(nid); setSetupId(prev => (prev ? nid : prev));   // T1251: an OPEN panel follows the copy -- it WRITES via patchConfig(setupId), so leaving it behind edits the source
    setTouched(true);
  };

  const removeWidget = (id, opts = {}) => {
    if (!opts.skipSnapshot) snapshot('discrete', 'Remove');
    if (widgetIsHeader[id]) {
      setHeaderGrid(g => g.filter(x => x.i !== id));
      setHeaderWidgets(w => { const n = { ...w }; delete n[id]; return n; });
    } else if (isSections) {
      setSections(s => s.map(sec => (sec.body?.grid ?? []).some(g => g.i === id)
        ? { ...sec, body: { ...sec.body, grid: sec.body.grid.filter(g => g.i !== id) } } : sec));
      setWidgets(w => { const n = { ...w }; delete n[id]; return n; });
    } else {
      setGrid(g => g.filter(x => x.i !== id));
      setWidgets(w => { const n = { ...w }; delete n[id]; return n; });
    }
    setSelectedId(s => (s === id ? null : s));
    setTouched(true);
  };

  const patchConfig = (id, partial) => {
    snapshot('config', 'Edit settings');
    if (widgetIsHeader[id]) {
      setHeaderWidgets(w => ({ ...w, [id]: { ...w[id], config: { ...(w[id]?.config ?? {}), ...partial } } }));
    } else {
      setWidgets(w => ({ ...w, [id]: { ...w[id], config: { ...(w[id]?.config ?? {}), ...partial } } }));
    }
    setTouched(true);
  };

  // T678 bugfix: header-aware single-widget updater for the config-surface
  // writers that used to call setWidgets directly (WidgetInspector "Show as",
  // LinkedDisplayBar). For a HEADER widget those writes spread-cloned an
  // undefined `widgets` entry into an orphan duplicate (or threw on a fresh
  // one), splitting the widget the inspector edited from the one the header
  // rendered -- per-view field picks looked lost and the header stayed on the
  // old display. Mirrors patchConfig's widgetIsHeader branch, but hands the
  // caller the WHOLE widget (type swaps and envelope rewrites need more than a
  // shallow config merge).
  const updateWidget = useCallback((id, fn) => {
    if (widgetIsHeader[id]) setHeaderWidgets(ws => ({ ...ws, [id]: fn(ws[id]) }));
    else setWidgets(ws => ({ ...ws, [id]: fn(ws[id]) }));
  }, [widgetIsHeader]);

  // T18 (format clipboard) — record-detail parity with the page canvas. Copy a
  // field widget's *formatting* (presentation keys, never the fieldId/label/text)
  // and paste it onto another same-type widget. Universal presentation always
  // pastes; field-type-specific format (number/select/attachment) only when the
  // target field's type matches the source's. One source -> one target.
  const _widgetById = (id) => (widgetIsHeader[id] ? headerWidgets[id] : widgets[id]) || null;
  // T18 (size-on-paste-format): read/write a widget's grid box by id across the
  // three geometry stores -- header (headerGrid), sections-mode (per-section
  // body.grid), or flat (grid). Mirrors the duplicate/remove three-way branch.
  // Keyed by `i`; config lives in a SEPARATE atom (widgets) so resize never
  // collides with patchConfig.
  const _geomById = (id) => {
    if (widgetIsHeader[id]) return headerGridRef.current.find(g => g.i === id) || null;
    if (isSections) {
      for (const sec of sectionsRef.current) {
        const g = (sec.body?.grid ?? []).find(x => x.i === id);
        if (g) return g;
      }
      return null;
    }
    return gridRef.current.find(g => g.i === id) || null;
  };
  const _resizeById = (id, w, h) => {
    if (widgetIsHeader[id]) {
      setHeaderGrid(g => g.map(x => x.i === id ? { ...x, w, h } : x));
    } else if (isSections) {
      setSections(s => s.map(sec => (sec.body?.grid ?? []).some(x => x.i === id)
        ? { ...sec, body: { ...sec.body, grid: sec.body.grid.map(x => x.i === id ? { ...x, w, h } : x) } } : sec));
    } else {
      setGrid(g => g.map(x => x.i === id ? { ...x, w, h } : x));
    }
    setTouched(true);
  };

  // T1479 action (5): the multi-selection and its four batch operations live in
  // useMultiSelect -- the state included, because its only readers are here and in
  // the render.
  // The two functions BELOW this call used to sit above it. They read `multiSel`
  // from inside their own bodies, so the reads happen at click time and were safe
  // -- but check_use_before_define counts them, and it is right to: a read above
  // its own declaration is safe until somebody moves it into a dependency array,
  // which is exactly how the Timeline rendered nothing for a day (a63362ca).
  // Moving the two readers costs nothing and keeps the file readable in order.
  const {
    multiSel, clearMultiSel, toggleMultiSelect, multiSelItems,
    handleMultiDuplicate, handleMultiDelete, handleMultiCopyToClipboard,
  } = useMultiSelect({
    widgetIsHeader, isSections, sectionsRef, selectedId, setSelectedId, setSetupId,
    schemaMap, snapshot, duplicateWidget, removeWidget, _widgetById, _geomById,
  });
  const viewOps = useViewOps({ sections, sectionsRef, setSections, views, viewsRef, setViews, widgets, setWidgets, snapshot, setTouched,
    clearSelection: () => { setSelectedId(null); setSetupId(null); setSetupSectionId(null); clearMultiSel(); } });   // T684
  const { viewSections, showSection } = viewOps;

  // T1479 action (5), second seam: the FORMAT clipboard. It takes `multiSel`
  // because the two clipboards meet at exactly one point -- a paste onto a widget
  // inside a 2+ selection applies to the whole selection.
  const { fmtClip, handleCopyFormat, handlePasteFormat } = useFormatClipboard({
    schemaMap, snapshot, patchConfig, multiSel, _widgetById, _geomById, _resizeById,
  });

  const openSetup = (id) => { setSelectedId(id); setSetupId(id); if (!multiSel.ids.has(id)) clearMultiSel(); };

  // Normalise a clipboard entry into a list of widget specs (multi or legacy single).
  const _clipWidgets = (clip) => (Array.isArray(clip?.widgets) && clip.widgets.length)
    ? clip.widgets
    : (clip?.type ? [{ type: clip.type, config: clip.config ?? {}, w: clip.w ?? 12, h: clip.h ?? 2 }] : []);

  // T1179 S5: the verbs that reshape sections live in useSectionOps -- the only
  // place `sections` is written, and the only place setTouched must be remembered.
  const {
    addSection,
    addToSection,
    copyWidget,
    createSectionFromWidget,
    createSectionFromWidgets,
    moveSection,
    moveWidgetBetweenSections,
    moveWidgetsBetweenSections,
    pasteFlat,
    pasteToHeader,
    pasteToSection,
    patchSectionHeader,
    removeSection,
    reorderSection,
    saveSectionLayout,
  } = useSectionOps({
    _clipWidgets,
    addAtY,
    fields,
    grid,
    headerGrid,
    headerWidgets,
    recordRegistry,
    scope: viewOps.scope,
    sections,
    sectionsRef,
    setGrid,
    setHeaderGrid,
    setHeaderPickerY,
    setHeaderWidgets,
    setJustCopied,
    setPickerTarget,
    setPickerY,
    setSections,
    setSelectedId,
    setSetupId,
    setSetupSectionId,
    setTouched,
    setWidgets,
    snapshot,
    widgets,
  });
  const { sectionNavItems, sectionsView } = useCanvasSections(viewSections, widgets);
  const editingSec = setupSectionId ? sections.find(s => s.id === setupSectionId) : null;

  const fieldOpts = useMemo(
    () => [{ value: '', label: '- select field -' }, ...fields.map(f => ({ value: f.id, label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))],
    [fields]
  );

  const linkFieldOpts = useMemo(
    () => [{ value: '', label: '- select linked field -' }, ...fields.filter(f => f.uidt === 'LinkToAnotherRecord' || f.link_row_table_id != null || f.lookup_link === true).map(f => ({ value: f.id, label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))],
    [fields]
  );

  // Add a widget to the always-visible header canvas: any table field, plus the
  // special types on the header allow-list (T898 -- HEADER_WIDGET_TYPES, today
  // just `text`). Everything downstream is already type-generic: the designer
  // canvas and RecordSummaryBar both render through RECORD_WIDGET_RENDERERS, and
  // the inspector resolves the widget via widgetIsHeader regardless of type.
  const addAtHeaderY = (key) => {
    const isField = key.startsWith('f:');
    if (!isField && !HEADER_WIDGET_TYPES.includes(key)) return;
    const meta = recordRegistry[key]; if (!meta) return;
    snapshot('discrete', isField ? 'Add header field' : 'Add header widget');
    const type = isField ? 'field' : key;
    const hid = 'h_' + Math.random().toString(16).slice(2, 10);
    const sz  = meta.defaultSize ?? { w: 6, h: 2 };
    const cfg = isField
      ? { fieldId: key.slice(2), size: 'default', titleMode: 'visible', descriptionMode: 'off' }
      : defaultConfig(type);
    const usedRight = headerGrid.reduce((m, g) => Math.max(m, (g.x ?? 0) + (g.w ?? 6)), 0);
    const x = usedRight + sz.w <= 24 ? usedRight : 0;
    const y = usedRight + sz.w <= 24 ? 0
      : headerGrid.reduce((m, g) => Math.max(m, (g.y ?? 0) + (g.h ?? 2)), 0);
    setHeaderGrid(g => [...g, { i: hid, x, y, w: sz.w, h: sz.h }]);
    setHeaderWidgets(w => ({ ...w, [hid]: { type, config: cfg } }));
    setSelectedId(hid);
    setSetupId(hid);
    setHeaderPickerY(null);
    setTouched(true);
  };

  // T734: place a field created from a picker at the "+" it was opened from.
  // This CANNOT run inside the modal's onSaved: recordRegistry is derived from
  // `fields` state, which only updates once reloadFields() has resolved, and all
  // three add* helpers bail on an unknown key -- placing straight from onSaved
  // would silently drop the widget. So the placement waits here until the new
  // key actually exists in the registry, then fires once.
  useEffect(() => {
    if (!pendingPlace) return;
    const { key, target } = pendingPlace;
    if (recordRegistry[key]) {
      setPendingPlace(null);
      if (target?.kind === 'section')     addToSection(target.sectionId, key, target.atY);
      else if (target?.kind === 'header') addAtHeaderY(key);
      else                                addAtY(key, target?.atY);
      return;
    }
    // Arrived in the schema but the registry rejected it: a FORM only offers
    // settable, non-linked types, so a formula/rollup created there has nowhere
    // to land. Drop the placement rather than leave it pending forever.
    if (fields.some(f => ('f:' + f.id) === key)) setPendingPlace(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingPlace, recordRegistry, fields]);

  const headerFlatLayout = useMemo(() => headerGrid.map(g => ({
    id: g.i, type: headerWidgets[g.i]?.type ?? '', config: headerWidgets[g.i]?.config ?? {},
    x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 6, h: g.h ?? 2,
  })), [headerGrid, headerWidgets]);

  const flatLayout = useMemo(() => grid.map(g => ({
    id: g.i, type: widgets[g.i]?.type ?? '', config: widgets[g.i]?.config ?? {},
    x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
  })), [grid, widgets]);
  const { collapsed, toggle, expand, collapseAll, expandAll, visibleWidgets } = useSectionCollapse(flatLayout);
  const flatSections = useMemo(() => flatLayout.filter(w => w.type === 'section_header'), [flatLayout]);
  // v3 sections collapse (CONTROLLED) so the section nav's collapse-all /
  // expand-all / per-section chevron drive SectionedCanvas. The flat
  // useSectionCollapse above only covers legacy section_header-widget layouts
  // (isSections=false); for v3 sections-mode it never matched any section_header
  // widget, so the nav buttons were dead (handlers undefined + SectionedCanvas
  // ran its own uncontrolled state).
  const { collapsed: v3Collapsed, toggle: v3Toggle, expand: v3Expand, collapseAll: v3CollapseAll, expandAll: v3ExpandAll } = useV3SectionCollapse(viewSections);
  // Scope to the designer's own scroll container (containerRef, l.51) so the
  // lookup never resolves to a section in a different record instance rendered
  // elsewhere in the document.
  const scrollToSection = useCallback((id) => {
    // T248: SectionNav fires onExpand synchronously before onNavigate — the
    // collapse map still shows the pre-click state here. Defer the scroll past
    // the expand render (250ms when it was collapsed) or the header can't reach
    // the top of a still-collapsed (too short) page. Mirrors RecordDetailBody.
    const wasCollapsed = !!(isSections ? v3Collapsed[id] : collapsed[id]);
    setTimeout(() => {
      if (containerRef.current) scrollSectionIntoView(containerRef.current, id, { behavior: 'smooth' });
    }, wasCollapsed ? 250 : 80);
  }, [isSections, v3Collapsed, collapsed]);

  // T248: "open at section" deep-link, designer parity — the owner testing in
  // dev mode gets the embedded designer instead of the read engine, and without
  // this the Interactions section pick silently did nothing for them. T944
  // widened it beyond `embedded`: the MODAL designer opened from a where-used
  // row passes initialSectionId too (the section holding the pin), so both
  // variants honour it. Once per mount, after the sample record lands (content
  // heights settled): expand the target section (idempotent) and scroll it to
  // the top. Fail-open when the section no longer exists in the layout.
  const initialSectionDoneRef = useRef(false);
  useEffect(() => {
    if (initialSectionDoneRef.current || !initialSectionId) return;
    if (rowId != null && !sampleRecord) return;   // wait for the record render
    initialSectionDoneRef.current = true;
    const ok = isSections
      ? sections.some(s => s?.id === initialSectionId)
      : flatSections.some(w => w.id === initialSectionId);
    if (!ok) return;
    showSection(initialSectionId);   // T684: its tab first
    (isSections ? v3Expand : expand)(initialSectionId);
    // One-shot, deliberately NOT cleaned up: effect re-runs (sampleRecord is a
    // fresh object after revalidate) would cancel the pending scroll otherwise.
    // Instant align + settle window (see utils/scrollSectionIntoView) — async
    // content above the target kept shifting a single measured scrollIntoView.
    setTimeout(() => {
      if (containerRef.current) scrollSectionIntoView(containerRef.current, initialSectionId, { behavior: 'auto', settleMs: 2500 });
    }, 100);
  }, [initialSectionId, embedded, rowId, sampleRecord, isSections, sections, flatSections, v3Expand, expand]);
  const designerRenderWidget = useCallback((widget, ctx, opts = {}) => {
    const Renderer = RECORD_WIDGET_RENDERERS[widget.type];
    // T1479 slice 5: eleven booleans used to be derived here, inline, right above
    // the JSX that read them -- the part carrying the RULES (which types take the
    // pointer, which count as attachment-like, which show a conditional marker)
    // and the part nothing could test, because reaching it meant mounting a
    // designer with a record, a schema and thirteen closure values. It is a pure
    // function now; this callback only draws.
    const w = describeDesignerWidget(widget, schemaMap, { isForm });
    const { widgetCfg, editableField, isLinked, isStat, isHistory } = w;
    const select = () => { setSelectedId(widget.id); setSetupId(widget.id); };
    return (
      <div
        onClick={w.selectsOnClick ? select : undefined}
        onMouseDown={isLinked ? select : undefined}
        className={"relative h-full min-h-0 overflow-hidden " + (w.interactive ? '' : 'pointer-events-none')}>
        <DesignerWidgetBadges
          dead={deadWidgetIds.has(widget.id)}
          brokenVis={brokenVisWidgetIds.has(widget.id)}
          isConditional={w.isConditional}
          conditionalOn={w.conditionalOn} ownerHidden={w.ownerHidden}
          isForm={isForm}
          lastKnownTitle={widget.config?.title || widget.config?.lastKnownTitle || null} />
        {Renderer
          ? <Renderer config={widgetCfg} record={w.showsRecord ? sampleRecord : null} schemaMap={schemaMap} flashed={!!flashedFields[widget.config?.fieldId]} lmb={sampleRecord?._lmb} tableId={tableId} rowId={(editableField || isHistory || isLinked || isStat) ? rowId : null} onHostFieldSet={isLinked ? hostFieldSet : undefined} pageId={widget.type === 'history' ? pageId : undefined} editing={isForm} onCommitField={editableField ? (isForm ? formPreviewCommit : commitField) : undefined} onActivate={editableField ? () => { setSelectedId(widget.id); setSetupId(widget.id); } : undefined} allowLinkEdit={editableField}
              // T743: the grid key travels here too, in parity with
              // RecordLayoutEngine. Without it LinkedViewWidget fell back to
              // config.fieldId as its print-registry key -- three widgets of
              // layout 859 share field_8628, so in the Designer they overwrote
              // one another under a key the server never looks up (it resolves
              // states strictly by the grid key, T304). Every Designer-side PDF
              // therefore missed the live state and silently printed the
              // synthesized default view, ignoring the user's tab/filters.
              recordWidgetId={widget.id}
              /* T948/T949: the designer canvas renders a live picker for any
                 field it lets you edit (forms always, record layouts when the
                 field is Editable), so it needs the same per-instance filter
                 context the runtime sends. RecordLayoutsPanel shims a form in as
                 layout.layoutId, so on a form that id IS the formId; a record
                 layout resolves by widget id alone (unique per layout since
                 T936). nsDraft mirrors isReadDraft() -- the same flag withDraft()
                 used to LOAD this layout, so the filter comes from the namespace
                 shown on screen. */
              formId={isForm ? (layout?.layoutId ?? null) : null}
              nsDraft={isReadDraft() ? 1 : 0}
              isCollapsed={widget.type === 'section_header' ? ctx.isCollapsed : undefined}
              onToggle={widget.type === 'section_header' ? ctx.onToggle : undefined}
              onAutoHeight={ctx.setHeightOverride} isDesigner noScroll={opts.noScroll ?? false}
              onPatch={isLinked ? (p) => patchConfig(widget.id, p) : undefined} />
          : <ViewState>{widget.type}</ViewState>}
      </div>
    );
  }, [sampleRecord, schemaMap, tableId, rowId, pageId, commitField, flashedFields, hostFieldSet, deadWidgetIds, brokenVisWidgetIds, isForm, layout?.layoutId, formPreviewCommit]);

  const headerDesignerRenderWidget = useCallback((widget, ctx) =>
    designerRenderWidget(widget, ctx, { noScroll: true }),
  [designerRenderWidget]);

  // Embedded in the record drawer: the drawer header drives Save/Cancel.
  useImperativeHandle(ref, () => ({
    save: () => { onApply?.(layout.layoutId, buildDesign()); onClose(); },
    cancel: () => tryClose(),
    getDesign: () => buildDesign(),
  }), [buildDesign, layout, onApply, onClose, tryClose]);

  return (
    <div
      className={embedded
        ? "absolute inset-0 flex flex-col"
        : isForm
          ? "fixed inset-0 flex items-center justify-center p-6"
          : "fixed left-0 bottom-0 top-[var(--topbar-h)] flex justify-end"}
      style={embedded ? undefined : { zIndex, pointerEvents: 'none', ...(isForm ? null : { right: 'var(--setup-dock-right, 0px)' }) /* T2185: drawer ends where a right-docked setup window begins */ }}>
      {/* Non-embedded designer forks by context. LAYOUT (!isForm): right-side
          drawer pinned to the right edge, full height below the 52px topbar.
          FORM (isForm): centered floating modal card (rounded-lg, 88vh) in the middle
          of the screen — matching how the form looks to end users at runtime.
          Both keep pointerEvents:none on the wrapper (page + screen-left setup
          panel stay click-through / visible, no dim) and a transform on the card
          so inner position:fixed pickers anchor to the card. The setup panel
          itself is portaled to <body>, so it always docks to the SCREEN left edge
          regardless of where the card sits. `display:contents` leaves the embedded
          record-detail path structurally identical. */}
      <div
        className={embedded
          ? "contents"
          : isForm
            ? "relative flex flex-col bg-popover shadow-modal overflow-hidden rounded-2xl"
            : "relative flex flex-col bg-popover shadow-modal overflow-hidden h-full"}
        style={embedded ? undefined : (isForm
          ? { width: formW, minWidth: 640, maxWidth: 'var(--overlay-max-w)', height: '88vh', transform: 'translateZ(0)', pointerEvents: 'auto' }
          : { width: formW, minWidth: 640, transform: 'translateZ(0)', pointerEvents: 'auto' })}>

      {!embedded && <div onPointerDown={startFormResize} title="Resize" className="edablo-drag-surface absolute top-0 left-0 w-1.5 h-full cursor-col-resize hover:bg-accent-tint/40 z-20" />}
      {!embedded && (
      <div className="flex items-center gap-2 px-5 py-3 border-b border-line bg-surface shrink-0">
        <h2 className="text-sm font-semibold text-fg flex-1 truncate">
          Design layout{layout?.name ? ' - ' + layout.name : ''}{tableName ? '  (' + tableName + ')' : ''}
        </h2>
        <span className="text-2xs text-fg-faint italic mr-1">Autosaved · Publish to go live for users</span>
        <button onClick={tryClose} aria-label="Close" className="p-1.5 rounded-lg hover:bg-surface-2 text-fg-muted"><X size={16} /></button>
      </div>
      )}

      <div className="shrink-0 bg-popover border-b border-line relative flex items-stretch gap-2 pr-2 overflow-hidden" style={headerFlatLayout.length === 0 ? { height: 30 } : undefined}>
        <div className="flex-1 min-w-0 relative">
          {headerFlatLayout.length === 0 && (
            <span className="absolute top-1/2 -translate-y-1/2 left-4 text-2xs uppercase tracking-widest text-fg-faint z-10 pointer-events-none select-none print:hidden">Header — click + to add a field or widget</span>
          )}
          <InterfaceCanvas
            view={{ layout: headerFlatLayout }}
            editMode
            renderWidget={headerDesignerRenderWidget}
            bareWidgets
            bottomPad={0}
            topPad={12}
            showBorders={showBorders}
            selectedId={selectedId}
            onSelect={openSetup}
            multiSelectedIds={multiSel.scope === 'header' ? multiSel.ids : null}
            onCtrlSelect={(wid) => toggleMultiSelect('header', wid)}
            onCopyWidget={(wid) => copyWidget(wid)}
            onInsertWidget={(y) => setHeaderPickerY(y)}
            onUpdateWidgetConfig={(wid, cfg) => patchConfig(wid, cfg)}
            onConfigureWidget={openSetup}
            onDuplicateWidget={duplicateWidget}
            onRemoveWidget={removeWidget}
            onEditFieldWidget={onEditFieldWidget}
            onCopyFormat={handleCopyFormat}
            onPasteFormat={handlePasteFormat}
            formatClipboardType={fmtClip?.widgetType ?? null}
            onLayoutSave={(flat) => {
              const next = flat.map(w => ({ i: w.id, x: w.x, y: w.y, w: w.w, h: w.h }));
              // T136 S3: undo step for plain header drag/resize (gridSig guard vs no-op echoes).
              if (gridSig(next) !== gridSig(headerGridRef.current ?? [])) snapshot('discrete', 'Move/resize');
              setHeaderGrid(next); setTouched(true);
            }}
          />
        </div>
        {embedded && !hideClose && (
          <button onClick={onClose} aria-label="Close"
            className="shrink-0 self-start mt-0.5 p-1 rounded-lg hover:bg-surface-2 text-fg-muted">
            <X size={16} />
          </button>
        )}
      </div>
      {isSections && !isForm && <div className="shrink-0"><ViewTabs {...viewOps.tabProps} /></div>}
      {(isSections ? sectionNavItems.length > 1 : flatSections.length > 0) && (
        <div className="shrink-0">
          {isSections
            ? <SectionNav sections={sectionNavItems} collapsedSections={v3Collapsed} onNavigate={scrollToSection} onExpand={v3Toggle} onCollapseAll={v3CollapseAll} onExpandAll={v3ExpandAll} onReorder={reorderSection} />
            : <SectionNav sections={flatSections} collapsedSections={collapsed} onNavigate={scrollToSection} onExpand={toggle} onCollapseAll={collapseAll} onExpandAll={expandAll} />}
        </div>
      )}
      <div className="flex-1 flex min-h-0">
        <div ref={containerRef} className="flex-1 min-w-0 overflow-y-auto p-5"
          onMouseDown={e => { if (e.target === e.currentTarget) { setSelectedId(null); setSetupSectionId(null); clearMultiSel(); } }}>
          {isSections ? (
            <SectionedCanvas
              view={sectionsView}
              editMode
              renderWidget={designerRenderWidget}
              bareWidgets
              recordCtx={{ tableId, rowId, record: sampleRecord, layoutId: layout?.layoutId, draft: true }}
              collapsed={v3Collapsed}
              onToggleCollapse={v3Toggle}
              showBorders={showBorders}
              selectedSectionId={setupSectionId}
              selectedWidgetId={selectedId}
              multiSelIds={multiSel.ids}
              multiSelSectionId={(multiSel.scope !== 'header' && multiSel.scope !== 'flat') ? multiSel.scope : null}
              onToggleMultiSelect={(secId, wid) => toggleMultiSelect(secId, wid)}
              onSelectSection={(id) => { setSetupSectionId(id); setSetupId(null); setSelectedId(null); clearMultiSel(); }}
              onSectionLayoutSave={saveSectionLayout}
              onUpdateWidgetConfig={(secId, wid, cfg) => patchConfig(wid, cfg)}
              onConfigureWidget={(secId, wid) => openSetup(wid)}
              onSelectWidget={(secId, wid) => openSetup(wid)}
              onRemoveWidget={(secId, wid) => removeWidget(wid)}
              onDuplicateWidget={(secId, wid) => duplicateWidget(wid)}
              onCopyFormat={(secId, wid) => handleCopyFormat(wid)}
              onPasteFormat={(secId, wid) => handlePasteFormat(wid)}
              formatClipboardType={fmtClip?.widgetType ?? null}
              onEditFieldWidget={onEditFieldWidget}
              onCopyWidget={(secId, wid) => copyWidget(wid)}
              onInsertWidget={(secId, atY) => setPickerTarget({ sectionId: secId, atY })}
              onAddSection={addSection}
              onMoveSection={moveSection}
              onReorderSections={reorderSection}
              onMoveWidgetToSection={moveWidgetBetweenSections}
              onCreateSectionFromWidget={createSectionFromWidget}
              onMoveWidgetsToSection={(from, wids, to, at, anchorId) => { moveWidgetsBetweenSections(from, wids, to, at, anchorId); clearMultiSel(); }}
              onCreateSectionFromWidgets={(from, wids, atIndex) => { createSectionFromWidgets(from, wids, atIndex); clearMultiSel(); }}
            />
          ) : (
            <InterfaceCanvas
              view={{ layout: flatLayout }}
              editMode
              renderWidget={designerRenderWidget}
              bareWidgets
              showBorders={showBorders}
              selectedId={selectedId}
              onSelect={openSetup}
              multiSelectedIds={multiSel.scope === 'flat' ? multiSel.ids : null}
              onCtrlSelect={(wid) => toggleMultiSelect('flat', wid)}
              collapsed={collapsed}
              onToggle={toggle}
              visibleWidgets={visibleWidgets}
              onLayoutSave={(flat) => {
                const next = flat.map(w => ({ i: w.id, x: w.x, y: w.y, w: w.w, h: w.h }));
                // T136 S3: undo step for plain flat-body drag/resize (gridSig guard vs no-op echoes).
                if (gridSig(next) !== gridSig(gridRef.current ?? [])) snapshot('discrete', 'Move/resize');
                setGrid(next); setTouched(true);
              }}
              onUpdateWidgetConfig={(wid, cfg) => patchConfig(wid, cfg)}
              onConfigureWidget={openSetup}
              onDuplicateWidget={duplicateWidget}
              onRemoveWidget={removeWidget}
              onEditFieldWidget={onEditFieldWidget}
              onCopyFormat={handleCopyFormat}
              onPasteFormat={handlePasteFormat}
              formatClipboardType={fmtClip?.widgetType ?? null}
              onCopyWidget={(wid) => copyWidget(wid)}
              onInsertWidget={setPickerY}
            />
          )}
        </div>
      </div>

      {/* T900: forms end with the footer the end user sees -- submit + Clear
          form. In the designer nothing is created: the submit button is where
          its own label is renamed, and Clear resets the preview draft back to
          the form's resolved defaults. */}
      {isForm && (
        <FormActionBar
          preview
          submitLabel={submitLabel}
          onSubmitLabelChange={(v) => { setSubmitLabel(v); setTouched(true); }}
          upsertKeyFieldId={upsertKey}
          onUpsertKeyChange={(v) => { setUpsertKey(v); setTouched(true); }}
          upsertKeyOptions={upsertKeyOptions}
          alsoSet={alsoSet} tableId={tableId} onAlsoSetChange={(v) => { setAlsoSet(v); setTouched(true); }}
          onClear={() => setSampleRecord(formDefaultRecord || {})}
        />
      )}

      {setupWidget && (
        <CardSectionsContext.Provider value={cardSectionOpts}>
        <GuardedWidgetInspector
          setupWidget={setupWidget} setupId={setupId} zIndex={zIndex + 1}
          setupNavCollapsed={setupNavCollapsed} setSetupNavCollapsed={setSetupNavCollapsed}
          setupSection={setupSection} setSetupSection={setSetupSection}
          justCopied={justCopied} copyWidget={copyWidget}
          removeWidget={removeWidget} setSetupId={setSetupId}
          patchConfig={patchConfig} schemaMap={schemaMap}
          fieldOpts={fieldOpts} linkFieldOpts={linkFieldOpts}
          linkedEditViewId={linkedEditViewId} setLinkedEditViewId={setLinkedEditViewId}
          snapshot={snapshot} updateWidget={updateWidget} setTouched={setTouched}
          isForm={isForm} tableId={tableId} tableName={tableName} formFieldIds={formFieldIds} sampleRecord={sampleRecord}
        />
        </CardSectionsContext.Provider>
      )}
      {editingSec && !setupId && (
        <GuardedSectionInspector
          editingSec={editingSec} setupSectionId={setupSectionId} tableId={tableId} rowId={rowId}
          schemaMap={schemaMap} isRecord={!isForm}
          zIndex={zIndex + 1}
          setupNavCollapsed={setupNavCollapsed} setSetupNavCollapsed={setSetupNavCollapsed}
          secTab={secTab} setSecTab={setSecTab}
          sectionsCount={viewSections.length} viewPicker={viewOps.picker}
          patchSectionHeader={patchSectionHeader} removeSection={removeSection}
          setSetupSectionId={setSetupSectionId}
        />
      )}
      {multiSel.ids.size > 0 && (
        <MultiSelectToolbar
          items={multiSelItems}
          onDuplicate={handleMultiDuplicate}
          onDelete={handleMultiDelete}
          onDeselect={clearMultiSel}
          onCopyToClipboard={handleMultiCopyToClipboard}
        />
      )}
      {pickerY !== null && (() => {
        const clip = readJSON(RECORD_CLIP, null);
        const clipLabel = (clip?.widgets?.length > 1)
          ? (clip.widgets.length + ' widgets')
          : (clip
          ? (clip.type === 'field'
              ? (clip.config?.title || schemaMap?.[clip.config?.fieldId]?.title || 'field')
              : (RECORD_WIDGET_TYPES[clip.type]?.label || clip.type))
          : null);
        return (
          <RecordFieldPicker embedded={embedded} entries={recordRegistry}
            onPick={(key) => addAtY(key, pickerY)}
            onPaste={clip ? () => pasteFlat() : undefined}
            pasteLabel={clipLabel ? ('Paste: ' + clipLabel) : 'Paste widget'}
            onCreateField={() => { setFieldCreate({ kind: 'canvas', atY: pickerY }); setPickerY(null); }}
            onClose={() => setPickerY(null)} />
        );
      })()}
      {pickerTarget !== null && (() => {
        const clip = readJSON(RECORD_CLIP, null);
        const clipLabel = (clip?.widgets?.length > 1)
          ? (clip.widgets.length + ' widgets')
          : (clip
          ? (clip.type === 'field'
              ? (clip.config?.title || schemaMap?.[clip.config?.fieldId]?.title || 'field')
              : (RECORD_WIDGET_TYPES[clip.type]?.label || clip.type))
          : null);
        return (
          <RecordFieldPicker embedded={embedded}
            entries={Object.fromEntries(Object.entries(recordRegistry).filter(([k]) => k !== 'section_header'))}
            onPick={(key) => addToSection(pickerTarget.sectionId, key, pickerTarget.atY)}
            onPaste={clip ? () => pasteToSection(pickerTarget.sectionId) : undefined}
            pasteLabel={clipLabel ? ('Paste: ' + clipLabel) : 'Paste widget'}
            onCreateField={() => { setFieldCreate({ kind: 'section', sectionId: pickerTarget.sectionId, atY: pickerTarget.atY }); setPickerTarget(null); }}
            onClose={() => setPickerTarget(null)} />
        );
      })()}
      {headerPickerY !== null && (() => {
        const clip = readJSON(RECORD_CLIP, null);
        // Header takes fields + HEADER_WIDGET_TYPES -> the clipboard is filtered
        // by the SAME predicate as pasteToHeader, so the row never offers a paste
        // that would silently drop everything.
        const _hitems = _clipWidgets(clip).filter(it => it.type === 'field' || HEADER_WIDGET_TYPES.includes(it.type));
        const canPaste = _hitems.length > 0;
        const clipLabel = _hitems.length > 1
          ? (_hitems.length + ' widgets')
          : (canPaste
              ? (_hitems[0].type === 'field'
                  ? (_hitems[0].config?.title || schemaMap?.[_hitems[0].config?.fieldId]?.title || 'field')
                  : (RECORD_WIDGET_TYPES[_hitems[0].type]?.label || _hitems[0].type))
              : null);
        return (
          <RecordFieldPicker embedded={embedded}
            entries={Object.fromEntries(Object.entries(recordRegistry).filter(([k]) => k.startsWith('f:') || HEADER_WIDGET_TYPES.includes(k)))}
            onPick={(key) => addAtHeaderY(key)}
            onPaste={canPaste ? () => pasteToHeader() : undefined}
            pasteLabel={clipLabel ? ('Paste: ' + clipLabel) : 'Paste widget'}
            onCreateField={() => { setFieldCreate({ kind: 'header' }); setHeaderPickerY(null); }}
            onClose={() => setHeaderPickerY(null)}
          />
        );
      })()}
      {fieldEditor != null && (
        <FieldEditorModal
          tableId={tableId}
          fieldId={fieldEditor}
          onClose={() => setFieldEditor(null)}
          onSaved={async () => { await reloadFields(); setFieldEditor(null); }}
        />
      )}
      {/* T734: same shared editor in CREATE mode (fieldId=null), opened from a
          picker. onSaved hands back the raw Baserow create response, whose `id`
          is NUMERIC -- the panel shape is field_XXXX (see onEditFieldWidget,
          which converts the other way). Cancel leaves fieldCreate cleared and
          pendingPlace untouched, so nothing lands in the layout. */}
      {fieldCreate != null && (
        <FieldEditorModal
          tableId={tableId}
          fieldId={null}
          onClose={() => setFieldCreate(null)}
          onSaved={async (res) => {
            const target = fieldCreate;
            setFieldCreate(null);
            await reloadFields();
            if (res?.id != null) setPendingPlace({ key: 'f:field_' + res.id, target });
          }}
        />
      )}
      </div>
    </div>
  );
});

export default RecordLayoutDesigner;
