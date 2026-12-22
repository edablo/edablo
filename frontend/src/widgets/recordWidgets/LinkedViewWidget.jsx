// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/LinkedViewWidget.jsx
// Record-bound "Linked records" widget (E1, S7b). SUPERSEDES the S4 list/table
// LinkedWidget for the standalone `linked` palette type: instead of a bespoke
// renderer it now carries its OWN v2 envelope (shared + views[] + viewAccess --
// identical shape to a page data widget) and renders ANY built view type
// through ViewRouter, scoped to the rows linked in the host record's chosen
// link field. The target table is LOCKED to the link field's
// link_row_table_id -- never a free table picker.
//
// MAX REUSE: zero new data path. ViewRouter + VIEW_RENDERERS + the S7a
// scopeRowIds plumbing (getBrTableData &row_ids=, useTableData empty-scope
// short-circuit) do all the work. linkedIds come from the host record's link
// value (live field title, D3, zero extra fetch). Tenant guard + permissions +
// developer filter stay server-side; the user's own filters ride on top.
//
// ViewRouter is loaded via React.lazy ON PURPOSE: a static import would close a
// module cycle (viewRenderers -> RecordDetailView -> RecordLayoutEngine ->
// registry -> LinkedViewWidget -> ViewRouter -> viewRenderers) whose top-level
// VIEW_RENDERERS literal could bake an undefined renderer. The dynamic import
// keeps registry's static graph clear of ViewRouter.
//
// Config (record layout): { fieldId, envelope? }. envelope is the v2 koperta
// (managed by the WCP machinery in a later slice, S7c); absent -> a default
// single table view is seeded, locked to the link target table. The S4
// designer's list/table + visibleFields config is inert here until S7c.
//
// Props (engine-supplied): config, record, schemaMap, recordWidgetId.

import { useMemo, useCallback, useState, useRef, useEffect, useContext } from 'react';
import { ChevronRight, Info } from 'lucide-react';
import Spinner from '../../components/Spinner';
import LinkedRecordPicker from '../../components/LinkedRecordPicker';
import { linkOpAllowed } from '../../utils/linkOps';   // T1242: one reading of allowLink/allowUnlink
import { resolveLinkPickerCard } from '../../utils/linkPickerCard';   // T1259: picker card inherits the widget's card view
import useLinkBatch from '../../hooks/useLinkBatch';
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';
import { ROW_HEIGHT, MARGIN, DEFAULT_TABLE_DISPLAY } from '../../constants';
import { FIELD_LABEL_SIZE } from '../../utils/textSizes';
import { useAuth } from '../../context/AuthContext';
import { resolveAddLinked, canEditByRoles, canSeeByPerms } from '../../utils/roles';   // T1100: canEditByRoles gates link/unlink too; T1241: canSeeByPerms is their per-widget ROLE gate
import IconDisplay from '../../components/IconDisplay';
import ViewRouter from '../ViewRouter';
import useOpenRecord from '../../hooks/useOpenRecord';
import useRecordLayouts from '../../hooks/useRecordLayouts';
import useLookupLinkTarget from '../../hooks/useLookupLinkTarget';
import useEmbeddedViewConfig from '../../hooks/useEmbeddedViewConfig';   // T1272
import { setRecordOpCtx, clearRecordOpCtx } from '../../state/recordOpCtx';   // T1243
import { PageIdContext } from '../../context/PageIdContext';   // T1267
import useEscapeKey from '../../hooks/useEscapeKey';
import { useTranslation } from 'react-i18next';   // T1447
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

const SCHEMA_VERSION = 2;

// T1271: view types that still LOOK LIKE THEMSELVES with zero rows -- a table keeps
// its column headers, a calendar its month grid, a kanban its stacks, a timeline its
// axis -- and therefore render their own empty state instead of the placeholder
// below. Everything else (list / gallery / miniatures) draws nothing at all when
// empty, which is the case the placeholder exists for. A NEW view type belongs here
// only if it is recognisable with no data.
const SELF_FRAMED_VIEWS = new Set(['table', 'calendar', 'kanban', 'timeline']);

// T2396: these views fill the box a page gives them and never report a height, so on a
// record card they were squeezed into the 56 px seed -- a scheduler showed its header and
// no row. They get a readable height here; a Fixed height still caps it.
const UNREPORTED_VIEW_PX = { scheduler: 320, matrix: 320, route: 420 };
function useUnreportedHeight(viewType, viewPxRef, emitHeight) {
  const px = UNREPORTED_VIEW_PX[viewType];
  useEffect(() => {
    if (!px) return;
    viewPxRef.current = px;
    emitHeight();
  }, [px, viewPxRef, emitHeight]);
}

// Effective v2 envelope, with shared.tableId LOCKED to the link target table.
// Mirrors backend normalize_widget's envelope shape so the WCP machinery
// (S7c) reads/writes it without drift.
function lockedEnvelope(config, relatedTableId) {
  const src = config?.envelope && typeof config.envelope === 'object' ? config.envelope : null;
  if (src && Array.isArray(src.views) && src.views.length) {
    return {
      ...src,
      _v: SCHEMA_VERSION,
      shared: { ...(src.shared || {}), databaseId: 'baserow', tableId: relatedTableId },
      // Linked-list "Open record details" defaults OFF here (unlike a page list /
      // gallery / kanban, which default ON). ListView's allowEnlarge default param
      // is true, so an UNSET typeConfig flag would silently open records while the
      // panel toggle reads OFF (LinkedWidgetConfig's list branch has no `def`).
      // Pin it to false when unset so the renderer matches what the panel shows; an
      // explicit true (designer turned it on) is preserved. Only 'list' is touched
      // -- table already defaults false, gallery/kanban stay ON by design.
      views: src.views.map((v) =>
        v && v.type === 'list'
          ? { ...v, typeConfig: { ...(v.typeConfig || {}), allowEnlarge: v.typeConfig?.allowEnlarge ?? false } }
          : v
      ),
    };
  }
  const viewId = 'default';
  return {
    _v: SCHEMA_VERSION,
    type: 'data',
    shared: {
      databaseId: 'baserow',
      tableId: relatedTableId,
      developerFilter: { logicalOperator: 'and', conditions: [] },
      permissions: {},
    },
    views: [{
      viewId, name: 'Linked', type: 'table',
      userFilter: {}, visibleFields: [], sort: [], group: [],
      // T92 S1: Search on by default; other INTERACTION toggles stay OFF.
      // T1202: the DISPLAY keys come from the shared block, so a linked grid is
      // drawn like a page grid instead of falling through to Table/index.jsx's
      // pre-envelope fallbacks (row numbers ON, vertical lines ON, 2-line rows).
      typeConfig: { allowUserSearch: true, ...DEFAULT_TABLE_DISPLAY },
    }],
    viewAccess: { enabledTypes: ['table'], defaultViewId: viewId, allowUserSwitch: false },
  };
}

// Title row. mode 'visible' = readable label; mode 'tooltip' = in LIVE a same-
// height invisible spacer (value stays at identical vertical position), with the
// label exposed via the container's `title` attr for native browser tooltip.
// In the DESIGNER tooltip mode renders as faint italic — a readable hint for the
// designer, identical to how FieldWidget handles isDesigner (parity fix).
// T234: `icon` is the title icon from the view's typeConfig (CommonFields
// titleIcon). It used to reach the screen only through the embedded view's own
// WidgetHeader -- which is exactly the duplicate heading this widget now
// suppresses, so the icon renders here instead. Flex + explicit justify because
// Tailwind preflight makes <svg> a block element (text-align alone would not
// place it).
const _JUSTIFY = { 'text-center': 'justify-center', 'text-right': 'justify-end' };
const Label = ({ title, className = '', tooltip = false, isDesigner = false, sizeCls = 'text-xs', alignCls = 'text-left', icon = null }) => {
  const cls = `${sizeCls} ${alignCls} font-medium mb-1 truncate shrink-0${tooltip ? (isDesigner ? ' text-fg-faint italic' : ' invisible') : ' text-fg-muted'}${className ? ' ' + className : ''}`;
  const hidden = tooltip && !isDesigner ? 'true' : undefined;
  if (!icon) return <p className={cls} aria-hidden={hidden}>{title || '\u00A0'}</p>;
  return (
    <p className={`${cls} flex items-center gap-1.5 ${_JUSTIFY[alignCls] || 'justify-start'}`} aria-hidden={hidden}>
      <IconDisplay iconName={icon} size={14} className="shrink-0 opacity-80" />
      <span className="truncate">{title || '\u00A0'}</span>
    </p>
  );
};

// Live-mode tooltip: clickable ⓘ button that reveals the label in a popover —
// same pattern as WidgetHeader. Used when titleMode='tooltip' && !isDesigner.
const TipLabel = ({ title, className = '' }) => {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  const popRef = useRef(null);
  useEffect(() => {
    if (!open) return;
    const close = e => {
      if (btnRef.current?.contains(e.target) || popRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);
  // T1345: shared escape stack.
  useEscapeKey(() => setOpen(false), open);
  return (
    <div className={`relative shrink-0 mb-1${className ? ' ' + className : ''}`} style={{ zIndex: 30 }}>
      {/* z-30 + stopPropagation: lift the ⓘ button above the WidgetWrapper
          drag-handle overlay (z-20) so it is hoverable/clickable in the record
          designer -- same fix as the attachment action icons in FieldWidget. */}
      <button ref={btnRef}
        onPointerDown={e => e.stopPropagation()}
        onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); setOpen(v => !v); }}
        className="flex items-center justify-center w-4 h-4 rounded-full text-fg-faint hover:text-accent hover:bg-accent-bg transition-colors"
        aria-label={title || 'Field label'}>
        <Info size={14} />
      </button>
      {open && (
        <div ref={popRef} className="absolute left-0 top-5 w-max min-w-[13rem] max-w-overlay break-words bg-popover border border-line shadow-menu rounded-xl p-3 text-left text-xs font-semibold text-fg-2 z-30 leading-relaxed">
          {title}
        </div>
      )}
    </div>
  );
};

// T1260: `nsDraft` -- which config namespace the picker must resolve its
// per-instance filter against. RecordLayoutEngine and RecordLayoutDesigner have
// passed it to EVERY widget renderer since T949, with a comment saying exactly
// why ("the picker has to resolve its per-instance filter against the same
// namespace ... so the two can never disagree"); FieldWidget honoured it and
// this widget did not even declare it, so all THREE of its pickers asked LIVE.
// Invisible until T1258 gave a linked widget a filter of its own to resolve:
// the designer wrote it into the draft, the picker read the published config,
// and a filter reading "Filtered - 1" changed nothing on screen.
export default function LinkedViewWidget({ config = EMPTY_OBJECT, record, schemaMap = {}, recordWidgetId = null, tableId = null, rowId = null, editing = false, onHostFieldSet = null, isDesigner = false, onAutoHeight = null, onPatch = null, nsDraft = 0 }) {
  const { t } = useTranslation('common');   // T1447
  const field = schemaMap?.[config.fieldId] ?? null;
  const { user } = useAuth();
  // T250: depth-stamped dispatcher -- a raw window event would read as a
  // page-level open (sourceDepth 0) and truncate the host record's own modal.
  const openRecord = useOpenRecord();
  // T101-S2 / T2332: the linked "+New record" affordance -- the field's default
  // (allowAddLinked + addRoles), narrowed by this widget's own config.addLinked.
  // One resolver for every picker call site (utils/roles resolveAddLinked).
  const _addNew = resolveAddLinked(field, config.addLinked, user);

  // T134: lookup-of-link source. The host record does NOT link directly to the
  // target table -- the two-hop relation (host --through link--> intermediate
  // --looked-up link--> target) is resolved server-side to (target_table_id,
  // row_ids) for THIS host record. READ-ONLY: you cannot link/unlink through a
  // lookup, so every mutation affordance is suppressed below (canMutateLinks).
  // T1243: publish the HOST table under the id this widget's requests carry, so
  // the server can find it in record_layouts/<host>.json and run the op gates.
  // Same expression as `wid` below -- another key publishes into a dead slot.
  const _opCtxWid = String(recordWidgetId || config.fieldId || 'linked');
  useEffect(() => {
    setRecordOpCtx(_opCtxWid, tableId);
    return () => clearRecordOpCtx(_opCtxWid);
  }, [_opCtxWid, tableId]);

  const isLookupLink = field?.lookup_link === true;
  // T1266: the two-hop resolver moved to useLookupLinkTarget -- it is a fetch, and
  // this file had drifted past the size gate.
  const ll = useLookupLinkTarget({ enabled: isLookupLink, tableId, rowId,
                                   fieldId: config.fieldId, recordWidgetId });

  // Target table: from the link field (direct) or from the resolver (lookup-of-link).
  const relatedTableId = isLookupLink ? ll.tableId : (field?.link_row_table_id ?? null);
  // T1009 S5: as in LinkedWidget -- this open carries no widget setup behind it,
  // so the RELATED table's row-click pin decides whether the chip is a link at
  // all. A lookup-of-link resolves its target table asynchronously, hence the
  // hook sits here rather than beside the field: it has to follow the table the
  // list actually shows.
  const { clickLayoutId: _clickPin, status: _pinStatus } = useRecordLayouts(relatedTableId);
  const _canOpenLinked = !!_clickPin;
  const _looksOpenable = _canOpenLinked || _pinStatus !== 'ready';

  // Link value lives on the host record, keyed by the live field title (D3).
  const linkedIds = useMemo(() => {
    if (!field) return [];
    const v = record?.[field.title];
    return Array.isArray(v) ? v.map((l) => l?.id).filter((x) => x != null) : [];
  }, [field, record]);

  // Scope handed to the embedded scoped view: host-link ids (direct) or the
  // resolver's target row ids (lookup-of-link). Empty -> ViewRouter's empty-scope
  // short-circuit renders an empty table (no fetch), same as an empty direct link.
  const scopeIds = isLookupLink ? ll.rowIds : linkedIds;

  const envelope = useMemo(
    () => {
      if (relatedTableId == null) return null;
      const env = lockedEnvelope(config, relatedTableId);
      // Lookup-of-link is strictly read-only: force every row-mutation flag OFF so a
      // stale/copied config can never expose add/duplicate/delete/import/fill-handle
      // affordances in the embedded grid (T134).
      if (!isLookupLink || !env || !Array.isArray(env.views)) return env;
      return {
        ...env,
        views: env.views.map((v) => ({
          ...v,
          typeConfig: {
            ...(v.typeConfig || {}),
            allowAdd: false, allowCopy: false, allowDelete: false,
            allowExcelImport: false, allowFillHandle: false,
          },
        })),
      };
    },
    [config, relatedTableId, isLookupLink]
  );

  // T1259 S2: the card the LINK PICKER shows. Absent/empty linkMiniatureConfig
  // with a card view present = inherit that view's card -- the picker and the
  // widget list the same table, so making the designer define the card twice
  // only bought two copies that drift. Same resolver the setup panel previews
  // with (utils/linkPickerCard), so preview and runtime cannot disagree.
  const pickerCard = useMemo(
    () => resolveLinkPickerCard(envelope ? { ...config, envelope } : config),
    [config, envelope]
  );

  // T234: RENDER-ONLY copy of the envelope with the embedded view's own heading
  // forced OFF. title / titleMode / headingSize / align live in view.typeConfig,
  // and this widget already paints them in its OWN title row (below) for EVERY
  // view type -- but Table's WidgetHeader reads the very same keys with
  // titleMode defaulting to 'visible', so the heading was drawn twice (and at a
  // different size: the panel's S default is not persisted, so Table fell back
  // to its own text-lg). Calendar has the same 'visible' default. Description is
  // deliberately left alone -- this widget never renders it, so the inner header
  // stays its only home. The STORED envelope is untouched: every config write
  // below (useEmbeddedViewConfig, T1272) uses `envelope`, never this copy, so titleMode
  // 'off' can never be persisted back into the layout.
  const viewEnvelope = useMemo(() => {
    if (!envelope || !Array.isArray(envelope.views)) return envelope;
    return {
      ...envelope,
      views: envelope.views.map((v) => ({ ...v, typeConfig: { ...(v.typeConfig || {}), titleMode: 'off' } })),
    };
  }, [envelope]);

  // Multi vs single link, straight from the live schema (generic, not the legacy map).
  const multi = field ? field.link_row_multiple_relationships !== false : true;

  // Active view -- drives label text/visibility, row operation flags, and (T1271)
  // the shape the widget takes when nothing is linked. Resolved ONCE: typeConfig
  // keeps its identity across renders (it feeds effect dependency arrays below).
  const activeView = useMemo(() => {
    if (!envelope) return null;
    const defId = envelope.viewAccess?.defaultViewId;
    return envelope.views?.find(v => v.viewId === defId) ?? envelope.views?.[0] ?? null;
  }, [envelope]);
  const activeTypeConfig = useMemo(() => activeView?.typeConfig ?? {}, [activeView]);
  const labelText = activeTypeConfig.title || field?.title || '';
  const titleIcon = activeTypeConfig.titleIcon ?? null;
  const titleMode = activeTypeConfig.titleMode ?? 'visible';
  const titleSizeCls  = FIELD_LABEL_SIZE[activeTypeConfig.headingSize] ?? FIELD_LABEL_SIZE.sm;
  const titleAlignCls = ({ left: 'text-left', center: 'text-center', right: 'text-right' })[activeTypeConfig.align ?? 'left'] ?? 'text-left';
  // T1241: the per-operation ROLE gate for these two, the same {visibleTo,
  // ownerOnly} shape every other operation carries. It is applied HERE rather
  // than in ViewRouter.applyOpRoleGates because no renderer ever sees these two
  // keys -- this widget reads them off the active view's typeConfig and turns
  // them into props -- which is the same arrangement StatTile makes for its
  // onClickPerms / statJumpPerms. isDesigner skips the gate (T244 parity: the
  // designer keeps every affordance they are configuring; View-As still previews
  // the gated state, because rolesOf() inside canSeeByPerms is View-As-adjusted
  // and edit mode excludes previewing).
  // Standing, stated rather than implied: this is a PRESENTATION gate, like
  // every operation gate on the record-layout surface. The link WRITE is refused
  // server-side by field_meta.editRoles on the link routes (T1100) -- which is
  // also what canMutateLinks below mirrors -- so a hidden button here is a
  // courtesy, not the boundary.
  const opRoleOk = (perms) => isDesigner || canSeeByPerms(perms, user);
  const linkRoleOk = opRoleOk(activeTypeConfig.allowLinkPerms);
  const unlinkRoleOk = opRoleOk(activeTypeConfig.allowUnlinkPerms);
  // T1242: absence means ALLOWED, through the shared reader -- this widget used
  // to be the only one where an untouched config forbade linking, which made the
  // same link behave one way as a field and the opposite way as a widget.
  const allowUnlink = linkOpAllowed(activeTypeConfig, 'allowUnlink') && unlinkRoleOk;
  const allowLink = linkOpAllowed(activeTypeConfig, 'allowLink') && linkRoleOk;
  // ...and the EDIT-MODE escape below (`editing || allowLink`) is narrowed by the
  // same gate, or the restriction would be theatre: every affordance the toggle
  // hides comes straight back the moment the person presses Edit on the record,
  // which any role allowed to edit it can do. `editing` opens the field; the
  // Link gate says who may use it here.
  const editLink = editing && linkRoleOk;

  // ---- T195 v2: per-parent manual order of the linked rows ---------------
  // The bound list field lives on THIS (host) record; its value is a csv of
  // child row ids in display order. An optimistic override bridges the gap
  // between our PATCH and the host record's live-sync refetch, so the grid
  // reorders instantly; the override clears once the record catches up.
  const moListFieldId = (opRoleOk(activeTypeConfig.manualOrderPerms) && activeTypeConfig.manualOrderEnabled && activeTypeConfig.manualOrderKind === 'list') ? (activeTypeConfig.manualOrderFieldId || null) : null;   // T1751: reordering is a WRITE -- same per-op gate as Link/Unlink above
  const moListTitle = moListFieldId ? (schemaMap?.[moListFieldId]?.title ?? schemaMap?.[moListFieldId]?.name ?? null) : null;
  const [moOverride, setMoOverride] = useState(null);
  useEffect(() => { setMoOverride(null); }, [rowId, moListFieldId]);
  useEffect(() => {
    if (moOverride == null || !moListTitle) return;
    if (String(record?.[moListTitle] ?? '') === String(moOverride)) setMoOverride(null);
  }, [record, moListTitle, moOverride]);
  const manualListValue = moListFieldId ? (moOverride ?? (moListTitle ? (record?.[moListTitle] ?? '') : '')) : null;
  const handleManualListSave = useCallback(async (csv) => {
    if (!moListTitle || tableId == null || rowId == null) return false;
    setMoOverride(csv);
    try { await patchBrRecord(tableId, rowId, { [moListTitle]: csv }); return true; }
    catch (e) { setMoOverride(null); showToast(t('linked.orderFailed'), 'error'); return false; }
  }, [moListTitle, tableId, rowId]);

  // T654: one buffered writer for every link add/remove this widget performs.
  // LinkedRecordPicker calls onSave once per click, so a burst used to mean one
  // /links round-trip per click (the T307 stampede, smaller surface); the batch
  // endpoint takes deltas, so a burst collapses into a single request.
  // T1267: these two were missing, so every link write from this widget travelled
  // with NO widget context -- and a role gate with nothing to resolve is a gate
  // that silently allows. Same id the widget's other writes use; _ctxQS adds the
  // record table from the registry on top.
  const _hostPageId = useContext(PageIdContext);
  const { queueLinks, sendLinks } = useLinkBatch({
    tableId, fieldId: config.fieldId, rowId,
    pageId: _hostPageId, widgetId: _opCtxWid,
  });

  // Current links as { id, label } for the picker (label = the link value).
  const currentLinks = useMemo(() => {
    if (!field) return [];
    const v = record?.[field.title];
    return Array.isArray(v)
      ? v.map((l) => ({ id: l?.id, label: l?.value ?? '' })).filter((x) => x.id != null)
      : [];
  }, [field, record]);

  // Link / unlink the HOST record's link field (E1 S7c-2). Reuses the proven grid
  // pattern (delta batches keyed by field_XXXX + targetId, optimistic + revert)
  // -- same source of truth as LinkedRecordCell, NEVER deletes the target row.
  // row. The host record link value is updated through onHostFieldSet so linkedIds
  // recomputes and ViewRouter's scoped views refetch (S7a). field_XXXX keying is
  // rename-safe (D3); the options endpoint strips the field_ prefix.
  const handleLinkSave = useCallback(async (op) => {
    // onHostFieldSet is OPTIONAL: it only drives the optimistic host-link update.
    // The actual link write needs just the host table/field/row, so we
    // must NOT gate it on onHostFieldSet -- some render paths (e.g. the record
    // designer preview) don't pass it, and gating here is exactly why "Add row"
    // created an orphan that vanished. When onHostFieldSet is absent the display
    // still recovers via the host record's live-sync refetch (same path Duplicate
    // already relies on).
    if (!field || tableId == null || rowId == null) return;
    const title = field.title;
    const cur = Array.isArray(record?.[title]) ? record[title] : [];
    const snap = cur;
    const mk = (id, label) => ({ id, value: label ?? '' });
    let next;
    if      (op.action === 'add')      next = [...cur, mk(op.id, op.label)];
    else if (op.action === 'remove')   next = cur.filter((o) => (o?.id) !== op.id);
    else if (op.action === 'clearAll') next = [];
    else if (op.action === 'replace')  next = [mk(op.new, op.label)];
    else if (op.action === 'addMany')  next = [...cur, ...(op.items ?? []).map((it) => mk(it.id, it.label))];
    else return;
    if (onHostFieldSet) onHostFieldSet(title, next); // optimistic (recovers via host live-sync when absent)
    try {
      // T654: every branch is now ONE request. add/remove ride the debounced
      // buffer (a picker burst becomes a single batch); the one-shot actions
      // flush it first so buffered clicks cannot land after them.
      if      (op.action === 'add')      await queueLinks({ add: [op.id] });
      else if (op.action === 'remove')   await queueLinks({ remove: [op.id] });
      else if (op.action === 'clearAll') await sendLinks({ remove: op.ids ?? [] });
      else if (op.action === 'replace')  await sendLinks({ remove: op.old != null ? [op.old] : [], add: [op.new] });
      // T92 S2: addMany = link a batch of just-created child rows to this parent.
      // This used to be a sequential await per id, so that each idempotent
      // read-modify-write add_link saw the previous one committed; the batch
      // endpoint applies the whole delta server-side in one pass, which removes
      // the lost-update race outright instead of pacing around it.
      else if (op.action === 'addMany')  await sendLinks({ add: (op.items ?? []).map((it) => it && it.id).filter((x) => x != null) });
      // T136 S2b: link writes bypass patchBrRecord, so the S2 commitField
      // registration never sees them -- register the inverse pair on the global
      // stack, only AFTER the server write landed (a failed write reverts in the
      // catch below and must not leave a phantom undo step; queueLinks resolves
      // when the batch it joined lands, so that ordering still holds). Replays
      // re-run the same idempotent endpoint, now as one delta per step.
      // T983: no explicit notifier around the replay -- batchBrLinks announces
      // the touched row from the API layer, so a replay and the original write
      // refresh open surfaces through the exact same path.
      const addSeq    = (ids) => sendLinks({ add: ids });
      const removeSeq = (ids) => sendLinks({ remove: ids });
      let inv = null;
      if      (op.action === 'add')    inv = { label: `Link "${title}"`,   undo: () => removeSeq([op.id]), redo: () => addSeq([op.id]) };
      else if (op.action === 'remove') inv = { label: `Unlink "${title}"`, undo: () => addSeq([op.id]),    redo: () => removeSeq([op.id]) };
      else if (op.action === 'clearAll' && (op.ids ?? []).length) {
        const ids = op.ids.slice();
        inv = { label: `Clear links "${title}"`, undo: () => addSeq(ids), redo: () => removeSeq(ids) };
      } else if (op.action === 'replace') {
        inv = {
          label: `Replace link "${title}"`,
          undo: () => sendLinks({ remove: [op.new], add: op.old != null ? [op.old] : [] }),
          redo: () => sendLinks({ remove: op.old != null ? [op.old] : [], add: [op.new] }),
        };
      } else if (op.action === 'addMany') {
        const ids = (op.items ?? []).map((it) => it && it.id).filter((x) => x != null);
        if (ids.length) inv = { label: ids.length === 1 ? `Link "${title}"` : `Link ${ids.length} rows "${title}"`, undo: () => removeSeq(ids), redo: () => addSeq(ids) };
      }
      if (inv) undoStore.recordAction({ label: inv.label, undo: inv.undo, redo: inv.redo });
    } catch (e) {
      if (onHostFieldSet) onHostFieldSet(title, snap); // revert
      showToast(t('linked.updateFailed'));
    }
  }, [field, tableId, rowId, record, onHostFieldSet, queueLinks, sendLinks]);

  // T92 S2: per-row Unlink. A right-click on a row in the embedded table removes
  // THAT row from this parent record's link field (reuses handleLinkSave's
  // optimistic remove -- never destroys the target row). Wired only when the
  // designer enabled allowUnlink; threaded to the table via ViewRouter ->
  // TableGrid -> RowContextMenu. Replaces the old whole-table picker as the live
  // unlink affordance (the picker is now an edit-mode add/manage tool only).
  const onUnlinkRow = useCallback((rid) => {
    if (rid == null) return;
    handleLinkSave({ action: 'remove', id: rid });
  }, [handleLinkSave]);

  // T92 S2: link-aware Add/Duplicate. When the designer enabled Adding/Duplicating
  // on the embedded table, every row created there (blank add, duplicate, insert
  // above/below) must be attached to THIS parent's link field, else it is an
  // orphan. useRowOps -> TableGrid -> ViewRouter call onRowsCreated([ids]); we map
  // it to a single addMany (one optimistic append + idempotent per-id add_link, so
  // it is safe even when Baserow's duplicate already copied the reverse link).
  const onRowsCreated = useCallback((ids) => {
    if (!Array.isArray(ids) || !ids.length) return;
    // T945: skip ids the parent already holds. Since the create FORM now seeds
    // the child's link field from parentCtx, a row created through it arrives
    // already linked and this call is a no-op we would otherwise pay an
    // optimistic duplicate chip for. The server-side add_link stays idempotent,
    // so a race (reverse link not yet echoed into `record`) is harmless -- the
    // host live-sync reconciles it.
    const title = field?.title;
    const have = new Set((Array.isArray(record?.[title]) ? record[title] : []).map((o) => o?.id));
    const fresh = ids.filter((x) => x != null && !have.has(x));
    if (!fresh.length) return;
    handleLinkSave({ action: 'addMany', items: fresh.map((id) => ({ id })) });
  }, [handleLinkSave, field, record]);
  // Linking needs a bound host record + its link field + the host table/row. The
  // optimistic writer (onHostFieldSet) is NOT required here: the link write only needs
  // table/field/row, and gating the create->link on the writer is exactly why a
  // blank "Add row" became an orphan in render paths that don't pass it (e.g. the
  // record designer preview). Display recovers via the host record's live-sync.
  // T1100: ...and the caller must be allowed to WRITE the link field at all --
  // field_meta.editRoles ("Editable by roles", T112) is the global write gate the
  // server enforces on every row PATCH and, since T1100, on the link routes too.
  // Without this the record offered Link / Unlink to a role whose every attempt
  // the server was about to refuse with 403.
  const canMutateLinks = !isLookupLink && !!field && tableId != null && rowId != null
    && canEditByRoles(field?.editRoles, user);

  // T945: the HOST record, handed to every create form the embedded view opens
  // (calendar day, list/table "Create record"). RecordFormModal seeds a link
  // field pointing back at this table with this row -- the same parentCtx an
  // action button (useActions) and the linked picker already pass. Without it a
  // form opened inside a master-detail showed its "who is this for" field empty
  // and the person had to pick the record they were already standing on. Gated
  // on canMutateLinks: a lookup-of-link embed cannot be written through, and a
  // designer preview has no host row to point at.
  const linkParentCtx = useMemo(
    () => (canMutateLinks ? { tableId, rowId } : null),
    [canMutateLinks, tableId, rowId]
  );

  // T1261 (the maintainer 2026-08-29): ONE empty shape for both cardinalities. Single already
  // drew a dashed placeholder with the link button in its MIDDLE; multi fell through
  // to the embedded view, which printed its generic "No records" and left the only
  // affordance as a small icon in the far corner of the header. Two empty widgets over
  // the same record read as two different controls. Empty now always means: dashed box,
  // button where you are already looking, and NO header icon -- one place to click, not
  // two. Filled is unchanged and stays legitimately different: multi adds the next
  // record through the header icon, single REPLACES through its one card.
  // Emptiness comes from scopeIds, not currentLinks, so a lookup-of-link (whose rows
  // come from a resolver, not from the host's own link field) gets the same shape.
  //
  // T1271 (the maintainer 2026-08-30) narrows that to the views it was actually about: the
  // placeholder answers "there is nothing here", but it must not also erase WHAT is
  // here. An empty TABLE swapped for a dashed box left the person unable to tell the
  // control apart from a card list, or to reach the table's own add-record
  // affordance -- "if it is a table, it has to be a table". So the placeholder now
  // stands in for a MISSING FRAME, not for missing data: SELF_FRAMED_VIEWS (top of
  // file) render their own empty state instead.
  const linkEmpty      = scopeIds.length === 0;
  const linkAddOk      = canMutateLinks && (editLink || allowLink);
  const selfFramed     = SELF_FRAMED_VIEWS.has(activeView?.type);
  const showPlaceholder = linkEmpty && !selfFramed;
  // Where the "link" affordance lives. Filled is untouched (multi: header icon;
  // single: replace through its one card). Empty + placeholder: the button sits in
  // the middle of the box, so no header icon -- one place to click, not two (T1261).
  // Empty + self-framed: that middle button does not exist, so the header icon is
  // the only home left -- and a SINGLE link needs it there too, since the card it
  // would normally replace through has not been created yet.
  const showHeaderLink = linkAddOk && !showPlaceholder && (multi || linkEmpty);

  // ---- Auto-size (T92 S0): bridge the composer height protocol to ViewRouter ----
  // The record-detail composer sizes this widget's grid cell from a self-reported
  // ROW count: RecordLayoutEngine passes ctx.setHeightOverride as onAutoHeight ->
  // InterfaceCanvas heightOverrides (grid-rows, 28px pitch). The embedded view
  // (Table/List/Gallery/Miniatures/Kanban) ALREADY reports its own ideal grid-rows
  // via onHeightChange at the SAME pitch; we just forward that up, ADDING the rows
  // taken by THIS widget's own chrome (the title / picker row + py-1) so the inner
  // view is not squeezed. Without this bridge the ViewRouter container is flex-1
  // inside a ~0px slot -> collapse-to-empty. Auto (autoHeight) grows to content;
  // Fixed (heightCap) is handled inside Table -> it reports a CAPPED row count and
  // scrolls internally, exactly like a page table (zero extra work here).
  const autoHRef      = useRef(onAutoHeight);
  useEffect(() => { autoHRef.current = onAutoHeight; });
  // Size the cell from the SUM of the header px and the embedded view's content px,
  // rounded-lg to grid rows ONCE. Previously the header and the view each rounded-lg UP to
  // a full row independently and were added (viewRows + chromeRows) -> a compact card
  // carried up to ~1 extra empty row (and the same overshoot pushed content past the
  // cap in Fixed -> scrollbar). useHeightCap now hands up its content px (2nd arg); we
  // ceil the combined px once.
  const headerPxRef = useRef(20);   // measured header (title/picker) px
  const viewPxRef   = useRef(56);   // content px the embedded view needs (useHeightCap arg 2)
  const lastRowsRef = useRef(0);
  const capRowsRef  = useRef(Infinity);  // Fixed: max grid rows = the rows the user dragged to; Infinity in Auto
  const emitHeight = useCallback(() => {
    // root py-1 (MARGIN[1]) wraps header+view; the extra +MARGIN[1] compensates the
    // grid margin (R rows render as R*ROW_HEIGHT + (R-1)*MARGIN px).
    const px   = MARGIN[1] + headerPxRef.current + viewPxRef.current;
    const contentRows = Math.ceil((px + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]));
    // Fixed: never render TALLER than the grid step the user actually dragged to
    // (capRowsRef = round(heightCap / pitch)). The content-derived ceil lands a row
    // (or more, once the header is added) ABOVE that step, so on reload the widget
    // jumped one grid step taller than dragged. Clamp to the dragged step; if content
    // is SHORTER than the cap it still shrinks to content (min). Auto = Infinity = grow.
    const rows = Math.max(4, Math.min(contentRows, capRowsRef.current));
    if (rows === lastRowsRef.current) return;  // dedup (canvas dedups too; avoid churn)
    lastRowsRef.current = rows;
    autoHRef.current?.(rows);
  }, []);
  // T1261: the empty placeholder replaces the embedded view, so nothing reports a
  // height any more -- unlinking the last record would otherwise leave the widget at
  // the height its cards needed. Fall back to the placeholder's own min-height.
  // T1271: only when the placeholder is what actually replaced the view; a
  // self-framed view is still mounted when empty and keeps reporting its own height
  // (an empty table is headers + the "No records" row, not 56px).
  useEffect(() => {
    if (!showPlaceholder) return;
    viewPxRef.current = 56;   // min-h-[56px] on the dashed box below
    emitHeight();
  }, [showPlaceholder, emitHeight]);
  useUnreportedHeight(showPlaceholder ? null : activeView?.type, viewPxRef, emitHeight);
  // Mirror the active view's Fixed cap into grid rows and re-emit, so a shorter one takes effect at once.
  useEffect(() => {
    const tc = activeTypeConfig || {};
    capRowsRef.current = (tc.autoHeight === false && tc.heightCap)
      ? Math.max(4, Math.round(tc.heightCap / (ROW_HEIGHT + MARGIN[1])))
      : Infinity;
    emitHeight();
  }, [activeTypeConfig, emitHeight]);
  // Measure the header (title + optional picker) via a callback ref so it wires up
  // on mount of the ViewRouter branch and re-measures when the picker shows/hides.
  const headerRoRef = useRef(null);
  const headerRefCb = useCallback((node) => {
    if (headerRoRef.current) { headerRoRef.current.disconnect(); headerRoRef.current = null; }
    if (!node) return;
    const measure = () => {
      const px = node.offsetHeight;
      if (px !== headerPxRef.current) { headerPxRef.current = px; emitHeight(); }
    };
    const ro = new ResizeObserver(measure);   // T2281: its first entry IS the mount measure -- no forced layout in the commit
    ro.observe(node);
    headerRoRef.current = ro;
  }, [emitHeight]);
  useEffect(() => () => { headerRoRef.current?.disconnect(); }, []);
  const handleViewHeight = useCallback((rows, px) => {
    // px (arg 2 from useHeightCap) is the view's exact content height. Fall back to
    // converting the row count for callers that report only rows (Table/Kanban) so
    // their result stays identical to the previous viewRows+chromeRows path.
    const v = (typeof px === 'number' && Number.isFinite(px))
      ? px
      : (Number.isFinite(rows) ? Math.max(0, rows * (ROW_HEIGHT + MARGIN[1]) - MARGIN[1]) : viewPxRef.current);
    if (v === viewPxRef.current) return;
    viewPxRef.current = v;
    emitHeight();
  }, [emitHeight]);

  // Designer-mode persistence for the embedded view (T1272): the six writers that
  // land ColumnSettingsPopover / column-drag / filter-strip changes back in the
  // stored envelope. `envelope` (computed) is the write base, never config.envelope.
  // Callbacks must be created before the early returns (React rules of hooks).
  const cfgWriters = useEmbeddedViewConfig(envelope, onPatch);

  // No field selected / not found.
  if (!field) {
    return (
      <div className="h-full flex items-center px-2 text-xs text-fg-muted italic">
        {config.fieldId ? (isLookupLink ? t('linked.lookupNotFound') : t('linked.notLinked')) : t('linked.noneSelected')}
      </div>
    );
  }

  // Lookup-of-link: designer preview (no bound record -> nothing to resolve),
  // then loading, then unresolved (wrong field type / no target table).
  if (isLookupLink && !record) {
    return (
      <div className="h-full flex flex-col px-2 py-1 overflow-hidden">
        {titleMode === 'visible' && <Label title={labelText} icon={titleIcon} className="px-2" sizeCls={titleSizeCls} alignCls={titleAlignCls} />}
        {titleMode === 'tooltip' && <TipLabel title={labelText} className="px-2" />}
        <p className="text-2xs text-fg-faint italic">{t('linked.viaLookup')}</p>
      </div>
    );
  }
  if (isLookupLink && ll.loading) {
    return <div className="h-full flex items-center justify-center"><Spinner /></div>;
  }
  if (relatedTableId == null) {
    return (
      <div className="h-full flex items-center px-2 text-xs text-fg-muted italic">
        {isLookupLink ? (ll.err || t('linked.noRelated')) : (config.fieldId ? t('linked.notLinked') : t('linked.noneSelected'))}
      </div>
    );
  }

  // Designer preview (direct link, no bound record).
  if (!record) {
    return (
      <div className="h-full flex flex-col px-2 py-1 overflow-hidden">
        {titleMode === 'visible' && <Label title={labelText} icon={titleIcon} className="px-2" sizeCls={titleSizeCls} alignCls={titleAlignCls} />}
        {titleMode === 'tooltip' && <TipLabel title={labelText} className="px-2" />}
        <p className="text-2xs text-fg-faint italic">Linked records view</p>
      </div>
    );
  }

  // List display mode -- simple chip list, no ViewRouter needed.
  if (config.displayMode === 'list') {
    // Add affordance (link existing + GLOBAL +New when enabled on the field),
    // mirroring the header link icon used by the card/miniature modes. Same gate.
    const addOk = canMutateLinks && (editLink || allowLink);
    return (
      <div className="h-full flex flex-col py-1 overflow-hidden">
        <div className="flex items-center gap-2 shrink-0 px-2">
          <div className="min-w-0 flex-1">
            {titleMode === 'visible' && <Label title={labelText} icon={titleIcon} className="px-2" sizeCls={titleSizeCls} alignCls={titleAlignCls} />}
            {titleMode === 'tooltip' && <TipLabel title={labelText} className="px-2" />}
          </div>
          {addOk && (
            <div className="shrink-0 pr-2">
              <LinkedRecordPicker
                currentLinks={currentLinks}
                field={config.fieldId}
                brTableId={tableId}
                brFieldId={config.fieldId}
                linkTableId={relatedTableId}
                miniatureConfig={pickerCard}
                linkDisplayDefault={config.linkDisplay || 'list'}
                aiSuggest={config.aiSuggest === true}
                recordWidgetId={recordWidgetId}
                draft={nsDraft}
                allowAddLinked={_addNew}
                addLinkedFormId={field?.addLinkedFormId ?? null}
                parentRowId={rowId}
                multi={multi}
                onSave={handleLinkSave}
                rowPx={28}
                triggerMode="button"
                addLabel={multi ? 'Link records' : 'Link a record'}
              />
            </div>
          )}
        </div>
        <ul className="min-h-0 flex-1 overflow-auto space-y-1 py-1 px-2">
          {currentLinks.length === 0
            ? <li><p className="text-xs text-fg-faint italic">No linked records.</p></li>
            : currentLinks.map(l => (
              <li key={l.id}>
                <button type="button" disabled={!_looksOpenable}
                  onClick={() => { if (_canOpenLinked) openRecord({ tableId: relatedTableId, rowId: l.id }); }}
                  className={'w-full flex items-center gap-1.5 px-2 py-1 rounded-lg border border-line bg-surface text-left transition-colors group/lnkrow '
                    + (_looksOpenable ? 'hover:border-accent/60 hover:bg-accent-bg' : 'cursor-default')}>
                  <span className="min-w-0 flex-1 text-xs text-fg truncate">{l.label || 'record ' + l.id}</span>
                  {/* T758: named group -- see LinkedWidget, same shape, same fix. */}
                  {_looksOpenable && <ChevronRight size={14} className="shrink-0 text-fg-faint group-hover/lnkrow:text-accent" />}
                </button>
              </li>
            ))
          }
        </ul>
      </div>
    );
  }

  // The print-registry / ViewRouter key. recordWidgetId (the grid key) MUST be
  // the normal case: the server resolves print states strictly by that key
  // (T304). The fieldId fallback below is a last resort for hosts that fail to
  // thread the prop -- and it is treacherous: one table linked twice means two
  // widgets share a fieldId and overwrite each other's registration (the T743
  // incident: the Designer path lost the prop and every record PDF silently
  // printed the synthesized default view). If a state ever registers under
  // 'field_...' again, fix the HOST, do not add a server-side fieldId lookup.
  const wid = String(recordWidgetId || config.fieldId || 'linked');

  // Multi-link: a compact "link" icon in the title row (right), shown in both
  // live and designer modes -- replaces the old separate toolbar bar AND the
  // designer-only field picker, and stays visible even when the title is hidden
  // (titleMode 'off'/'tooltip'): the icon never depends on the label.
  // Card unlink (MiniatureCard Link2Off / table right-click): multi keeps the
  // allowUnlink gate untouched; single enables it whenever the link is editable.
  // T1241: on a SINGLE link that affordance is a REPLACE, not a detach -- the one
  // card is swapped for another -- so it rides the Link gate (editLink), which is
  // why restricting Unlink alone does not take it away there.
  const cardUnlink = multi ? allowUnlink : (editLink || allowLink || allowUnlink);

  // Multi-link "link records" affordance: a compact icon rendered in the widget's
  // OWN title row (see header below), NOT handed to the inner view as a toolbar
  // slot. Card views (gallery/kanban) turn a non-null toolbarSlot into a separate
  // strip above the cards, and the miniatures view ignores the slot entirely -- so
  // the slot route both produced an unwanted bar in Cards and dropped the icon for
  // miniatures. The title row gives one consistent home, visible even when the
  // label is hidden (titleMode 'off'/'tooltip').
  const headerLinkIcon = showHeaderLink ? (
    <LinkedRecordPicker
      currentLinks={currentLinks}
      field={config.fieldId}
      brTableId={tableId}
      brFieldId={config.fieldId}
      linkTableId={relatedTableId}
      miniatureConfig={pickerCard}
      linkDisplayDefault={config.linkDisplay || 'list'}
      aiSuggest={config.aiSuggest === true}
      recordWidgetId={recordWidgetId}
      draft={nsDraft}
      allowAddLinked={_addNew}
      addLinkedFormId={field?.addLinkedFormId ?? null}
      parentRowId={rowId}
      // T1271: `multi` used to be hardcoded here because the header icon only ever
      // appeared on a multi link. It can now also carry a SINGLE empty self-framed
      // view, where hardcoding it would offer to link several rows into a field that
      // holds one. Same pair the placeholder mount passes.
      multi={multi}
      onSave={handleLinkSave}
      rowPx={28}
      triggerMode="button"
      addLabel={multi ? 'Link records' : 'Link a record'}
    />
  ) : null;

  return (
    <div className="relative h-full flex flex-col py-1 overflow-hidden">
      <div ref={headerRefCb} className="flex items-center gap-2 shrink-0 px-2">
        <div className="min-w-0 flex-1">
          {titleMode === 'visible' && <Label title={labelText} icon={titleIcon} className="px-2" sizeCls={titleSizeCls} alignCls={titleAlignCls} />}
          {titleMode === 'tooltip' && <TipLabel title={labelText} className="px-2" />}
        </div>
        {headerLinkIcon && <div className="shrink-0 pr-2">{headerLinkIcon}</div>}
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">
        {showPlaceholder ? (
          <div className="h-full px-2 py-1">
            <div /* T2334 P4: link button at the RIGHT edge like the link field (T2333); the note stays centred */ className={`h-full min-h-[56px] flex items-center rounded-lg border border-dashed border-line bg-surface/40 ${linkAddOk ? 'justify-end pr-2' : 'justify-center'}`}>
              {linkAddOk ? (
                <LinkedRecordPicker
                  currentLinks={[]}
                  field={config.fieldId}
                  brTableId={tableId}
                  brFieldId={config.fieldId}
                  linkTableId={relatedTableId}
                  miniatureConfig={pickerCard}
                  linkDisplayDefault={config.linkDisplay || 'list'}
                  aiSuggest={config.aiSuggest === true}
                  recordWidgetId={recordWidgetId}
                  draft={nsDraft}
                  allowAddLinked={_addNew}
                  addLinkedFormId={field?.addLinkedFormId ?? null}
                  parentRowId={rowId}
                  multi={multi}
                  onSave={handleLinkSave}
                  rowPx={28}
                  triggerMode="button"
                  addLabel={multi ? 'Link records' : 'Link a record'}
                />
              ) : (
                <span className="text-2xs text-fg-faint italic">{multi ? 'No linked records' : 'No linked record'}</span>
              )}
            </div>
          </div>
        ) : (
          <ViewRouter widget={viewEnvelope} widgetId={wid} isDev={false} scopeRowIds={scopeIds} parentCtx={linkParentCtx} manualListValue={manualListValue} onManualListSave={moListFieldId ? handleManualListSave : undefined} onHeightChange={handleViewHeight} onUnlinkRow={(!isLookupLink && cardUnlink) ? onUnlinkRow : undefined} onRowsCreated={canMutateLinks ? onRowsCreated : undefined}
              onColumnPropChange={onPatch ? cfgWriters.onColumnPropChange : undefined}
              onColVisibilityChange={onPatch ? cfgWriters.onColVisibilityChange : undefined}
              onFieldFormatChange={onPatch ? cfgWriters.onFieldFormatChange : undefined}
              onColWidthsChange={onPatch ? cfgWriters.onColWidthsChange : undefined}
              onColReorder={onPatch ? cfgWriters.onColReorder : undefined}
              onTypeConfigChange={onPatch ? cfgWriters.onTypeConfigChange : undefined}
          />
        )}
      </div>
    </div>
  );
}
