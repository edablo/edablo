// SPDX-License-Identifier: AGPL-3.0-or-later
// components/InterfaceCanvas.jsx
import { LayoutGrid } from 'lucide-react';
import { useMemo, useRef, useEffect, useState, useCallback, useContext } from 'react';
import GridLayout, { verticalCompactor, useContainerWidth } from 'react-grid-layout';
import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';
import { getWidget } from '../widgets/registry';
import { useDbHealth } from '../context/DbHealthContext';   // T1411: a beta widget renders only on the beta channel
import BetaWidgetNotice from './BetaWidgetNotice';
import WidgetWrapper from './WidgetWrapper';
import WidgetFrame, { FRAMED_BY_CANVAS } from './WidgetFrame';
import { CanvasDepthContext } from '../context/CanvasDepthContext';
import { DrawNearContext } from '../context/DrawNearContext';
import DrawNear from './DrawNear';
import InsertZone from './InsertZone';
import insertZoneShift from '../utils/insertZoneShift';
import { COLS, ROW_HEIGHT, MARGIN } from '../constants.js';
import useNarrowViewport from '../hooks/useNarrowViewport';
import useLayoutLock from '../hooks/useLayoutLock';
import { activeViewIndex } from '../hooks/useWidgetViews';   // T780: same active-view answer the renderer gets
import { stackLayout } from '../utils/stackLayout';
import useCanvasResize from './useCanvasResize';
import { _t61ResetKeys, _shownViewType, _fromPortal, STYLES } from './canvasHelpers';
import { useAuth } from '../context/AuthContext';
import useSeesPerms from '../hooks/useSeesPerms';   // T697
import OwnerHiddenBadge from './OwnerHiddenBadge';
import { permsOf, applyOpRoleGates } from '../utils/roles';   // T1751: a registry widget never passes ViewRouter, so its op role gates are applied here
// sidebarColorLight removed -- section framing is now CSS in SectionedCanvas (T44 S7)
import { floorReporter } from './heightFloor';   // T1588
import { toWhereString } from './FilterControl/utils';
import { sectionFiltersForTable } from '../utils/sectionLinkFilters';   // T2168
import SectionFilterGap from './SectionFilterGap';   // T2168
import NoTableAccess from './NoTableAccess';   // T2561

const PT = 8; // default topPad (px above first row in edit mode)

// T697: is "hide from owner" set on this widget (and not overruled by ownerOnly)?
// Marked here for PAGE widgets; a record canvas marks its own (DesignerWidgetBadges).
const _ownerHidden = (w) => !!permsOf(w).hideForOwner && !permsOf(w).ownerOnly;

export default function InterfaceCanvas({
  view, editMode = false,
  collapsed: collapsedProp, onToggle, visibleWidgets: visibleWidgetsProp,
  onLayoutSave, onConfigureWidget, onDuplicateWidget, onRemoveWidget, onCopyWidget = null, onSwitchToSections = null, onEditFieldWidget = null, onInsertWidget, onUpdateWidgetConfig, onUpdateWidgetViewTypeConfig,
  editViewId = null,
  selectedId = null, onSelect, multiSelectedIds = null, onCtrlSelect, onCopyFormat, onPasteFormat, formatClipboardType = null,
  showBorders = false,
  renderWidget = null, bareWidgets = false,
  bottomPad = 60, topPad = PT,
  // T1142: the section's curated filter layer, reported by the section HEADER
  // (which owns the state) and handed down by SectionedCanvas as
  // {header, result}. The v2 pair (sectionFilterValues / onSectionFilterChange)
  // is gone: it addressed section_header WIDGETS inside a flat page layout, a
  // shape v3 forbids outright, and no caller had passed it since the S8 cutover.
  sectionFilter = null,
  fullBleed = false,
  designer = null,    // T978: raw Designer flag; null = fall back to editMode
  sidePad = 0,
  crossDrag = null,   // T50: per-section cross-drag contract from SectionedCanvas ({onStart,onStop}) — null = feature off
}) {
  // T1411: which BUILD is serving (/api/health PANEL_ENV), not a user choice.
  const _chan = (useDbHealth() ?? {}).channel;   // T1434: null until /api/health answers -- "unknown" is NOT "not beta"
  const onBetaChannel = _chan === 'beta';
  const { containerRef, width } = useContainerWidth();
  // T978: whether Designer chrome may appear is a MODE question, not a
  // layout-shape one. SectionedCanvas deliberately hands full-bleed sections
  // editMode=false (RGL drag/resize must stay dead there), so the right-click
  // config menu needs a switch of its own -- but the old one was the fullBleed
  // prop itself, i.e. it answered with the SHAPE of the section and was
  // therefore just as true in Live and View-As (the maintainer, Panel Pracownika). The
  // raw Designer flag now arrives in `designer`; hosts that never pass it
  // (RecordLayoutEngine, RecordFormModal -- both read-only) fall back to
  // editMode and so get no menu at all.
  const designerChrome = (designer ?? editMode) && fullBleed;
  // T39 S2 stack mode: below `md` in LIVE mode the 24-col grid renders as a
  // single full-width column (see renderLayout below). Designer never stacks
  // (editMode wins), so drag/resize/save paths always see the real layout.
  const narrowViewport = useNarrowViewport();
  const stackMode = narrowViewport && !editMode;
  const gridConfig   = useMemo(() => ({ cols: COLS, rowHeight: ROW_HEIGHT, margin: MARGIN, containerPadding: [sidePad, 0] }), [sidePad]);
  // T959: a canvas can be nested inside another canvas (a record-detail widget
  // renders a record layout, which is a canvas). Both levels drag from the same
  // '.drag-handle', so a field handle inside matched the OUTER grid too and
  // moved the whole tile. Cancel drags that start inside the NEXT depth -- see
  // context/CanvasDepthContext for why depth+1 alone covers any nesting.
  const canvasDepth = useContext(CanvasDepthContext);
  const drawNear = useContext(DrawNearContext);   // T2647: public demos only
  // T998 S2: `!layoutLocked` is the whole lock on this side. It sits on the two
  // configs rather than on editMode so everything else about the Designer --
  // selection, the config panel, the right-click menu, widget outlines -- keeps
  // working; only moving and resizing stop. S4: read from the hook, not a prop,
  // so every host of this canvas gets it (record card, designers, page).
  const layoutLocked = useLayoutLock();
  // T2178: `[data-toolbar]` joins the handle. A data widget has no top drag strip
  // (it would cover its toolbar) and relied on TableToolbar marking itself
  // .drag-handle -- but Calendar and Gallery draw their OWN toolbar, so in the
  // Designer they could not be moved at all. Every view toolbar already carries
  // data-toolbar; its buttons/inputs stay clickable through `cancel`.
  const dragConfig   = useMemo(() => ({ enabled: editMode && !layoutLocked, handle: '.drag-handle, [data-toolbar]', cancel: `button, input, select, a, [data-canvas-depth="${canvasDepth + 1}"]` }), [editMode, layoutLocked, canvasDepth]);
  const resizeConfig = useMemo(() => ({ enabled: editMode && !layoutLocked }), [editMode, layoutLocked]);
  const gridRef  = useRef(null);
  const itemRefs = useRef({});
  const [heightOverrides, setHeightOverrides] = useState({});
  const [dragMulti, setDragMulti] = useState(null); // T18: id of the widget being group-dragged (drives the dim-hint on the rest of the selection)
  // T50: bumped after a CANCELLED cross-section drop. The fork deep-compares the
  // layout prop (fastEquals.deepEqual vs prevPropsLayoutRef), so a mere reference
  // bump would NOT re-sync — the nonce rides on every item (_rn) to make the
  // prop value-different, forcing synchronizeLayoutWithChildren back to the
  // stored positions (the dragged tile snaps home).
  const [revertNonce, setRevertNonce] = useState(0);
  // T50 leak-guard: teardown + source revert of a cross-section drag normally
  // run only from the RGL onDragStop below. If that stop is ever missed (the
  // dragged tile re-renders/unmounts mid-gesture, the pointer is released
  // off-window, or a touch-initiated drag whose react-draggable listens on
  // touchend not mouseup), the hook overlay hangs and Escape becomes a no-op.
  // crossStopRef holds the id of an in-flight cross-drag; a window pointerup/
  // pointercancel watchdog finalizes the gesture (verdict via the hook, which
  // clears the overlay through finish(), + revert the source tile) on the next
  // frame IF onDragStop hasn't already claimed it. Escape (crossSectionDrag.jsx)
  // synthesizes a pointerup so it funnels through the same guarantee.
  const crossStopRef = useRef(null);
  const crossDragRef = useRef(null);
  crossDragRef.current = crossDrag;
  const onCrossUp = useCallback(() => {
    const id = crossStopRef.current;
    if (id == null) return;
    requestAnimationFrame(() => {
      if (crossStopRef.current !== id) return;   // onDragStop finalized it normally
      crossStopRef.current = null;
      window.removeEventListener('pointerup', onCrossUp, true);
      window.removeEventListener('pointercancel', onCrossUp, true);
      const cd = crossDragRef.current;
      const verdict = cd ? cd.onStop(id) : 'cancel';   // onStop -> finish() clears the hook overlay
      setDragMulti(null);
      if (verdict !== 'commit') setRevertNonce(n => n + 1);   // leaked drop -> snap the source tile home
    });
  }, []);
  useEffect(() => () => {
    window.removeEventListener('pointerup', onCrossUp, true);
    window.removeEventListener('pointercancel', onCrossUp, true);
  }, [onCrossUp]);
  // bands state removed (T44 S7) -- section framing is CSS in SectionedCanvas
  const widgetLayout = view?.layout ?? [];
  const collapsed = collapsedProp ?? {};
  const visibleWidgets = visibleWidgetsProp ?? widgetLayout;

  const { user } = useAuth();
  const sees = useSeesPerms();
  // F8: governing section_header per widget (nearest preceding by y,x in layout).
  const sectionHeaderByWidget = useMemo(() => {
    const sorted = [...(widgetLayout ?? [])].sort((a, b) => a.y - b.y || a.x - b.x);
    const map = {};
    let active = null;
    for (const w of sorted) {
      if (w.type === 'section_header') active = w;
      else map[w.id] = active;
    }
    return map;
  }, [widgetLayout]);
  // One gate for everybody (hooks/useSeesPerms): roles, and -- for the owner, who
  // passes every role gate -- the owner's own "hide from me in Live" (T697).
  const roleVisibleWidgets = useMemo(
    // Own perms: shared.permissions for enveloped 'data' widgets, flat config otherwise.
    // F8: the governing section header's perms cascade to every widget under it.
    () => visibleWidgets.filter(w => sees(permsOf(w)) && sees(permsOf(sectionHeaderByWidget[w.id]))),
    [visibleWidgets, sectionHeaderByWidget, sees]
  );

  // T44 S7: measureBands (DOM-based section framing) removed -- section framing
  // is now a real CSS box in SectionedCanvas. InterfaceCanvas is the per-section
  // body renderer (record-detail, forms, designers) which never had section_header
  // widgets; the ResizeObserver + getBoundingClientRect loop is gone.

  // [B1/B2] Section filter cascade. sectionConditionsFor → the section's curated
  // layer resolved to FilterControl conditions, used by StatTile (object
  // post-filter). sectionWhereFor → the same as a WHERE string, used by
  // table/chart/pivot/data widgets. Empty in record-detail / designer.
  //
  // T1142, D1: ONE table governs the whole section block, so the match is a
  // single comparison against `header.filterTableId` -- not a per-entry filter of
  // the dropdown list. A widget on any other table is left alone, deliberately
  // and visibly (the config tab says so).
  //
  // The TAB enters as a `group` condition rather than being flattened in: a tab
  // may be internally OR-ed, and splicing its conditions into this AND list would
  // quietly widen it. StatTile already consumes exactly this shape for the
  // widget's own filters, so nothing downstream needed teaching.
  // T2168: the rule itself lives in utils/sectionLinkFilters -- a widget on the
  // section's table gets everything; a widget on ANOTHER table gets only the
  // link dropdowns the designer mapped to one of its own link fields.
  const sectionFiltersFor = useCallback((widget) => sectionFiltersForTable(
    sectionFilter?.header, sectionFilter?.result ?? null,
    widget.shared?.tableId ?? widget.config?.tableId,
  ), [sectionFilter]);
  const sectionConditionsFor = useCallback((widget) => sectionFiltersFor(widget).conditions, [sectionFiltersFor]);
  const sectionWhereFor = useCallback((widget) => {
    const conds = sectionConditionsFor(widget);
    return conds.length ? toWhereString({ logicalOperator: 'and', conditions: conds }) : '';
  }, [sectionConditionsFor]);

  // Stable key — GridLayout handles dynamic children without full remount
  // T998 S3: the lock has to survive into RGL, which reads dragConfig when it
  // builds its items. A stable key means a live `enabled` flip may never reach
  // the already-mounted draggables, so the key carries the lock and the grid
  // remounts on toggle. Remounting is cheap here (layout comes from props) and
  // it is the difference between a lock that works and one that only looks lit.
  const gridKey = layoutLocked ? 'main-locked' : 'main';


  const { layout, resizingId, onResizeStart, onResizeStop } = useCanvasResize({
    roleVisibleWidgets, heightOverrides, selectedId, editViewId, revertNonce, fullBleed,
    editMode, onSelect, onUpdateWidgetConfig, onUpdateWidgetViewTypeConfig, mergeAndSave,
  });

  // T39 S2: stacked single-column layout for narrow live viewports. The
  // proportional 24-col scale made widgets ~75px wide at 390px (audit P-2);
  // instead every widget goes full width in the designed reading order
  // (y, then x). h is kept verbatim, so T80 height semantics (Auto growth,
  // Fixed heightCap, internal scroll) are untouched -- only x/w change
  // (transform = utils/stackLayout.js, guarded by test_stack_layout.cjs).
  // Pure derivation: when stackMode is off this IS the `layout` reference
  // (edit-path consumers stay byte-identical), the stored layout is never
  // mutated, and nothing here can reach a save path (onLayoutChange is a
  // no-op and editMode excludes stack).
  const renderLayout = useMemo(
    () => (stackMode ? stackLayout(layout, COLS) : layout),
    [stackMode, layout]
  );

  // RGL does NOT render the raw `layout` prop -- on mount and on every prop
  // change it runs synchronizeLayoutWithChildren -> verticalCompactor.compact,
  // so each widget's real on-screen row is its COMPACTED y, not its stored y.
  // The moment any sibling's effective height (heightOverrides) differs from its
  // stored h, compaction restacks everything below it. The insert "+" markers and
  // the canvas min-height must read the SAME compacted geometry RGL renders --
  // otherwise (the previous bug) they were positioned from stored y + effective h
  // and drifted onto the widgets below instead of sitting in the gaps between
  // them. compact() clones its input, so it never mutates the RGL layout.
  const compactedLayout = useMemo(
    () => verticalCompactor.compact(renderLayout.map(l => ({ ...l })), COLS),
    [renderLayout]
  );

  // T2191: while a widget is being resized or dragged, RGL moves its neighbours
  // live but `layout` only changes on release -- so the "+" markers (always on
  // with layout guides) stayed where the widgets USED to be, on top of them.
  // RGL's onResize/onDrag hand over the layout it is drawing; the markers follow
  // it until the gesture ends. Set only when a y/h actually changed.
  const [liveLayout, setLiveLayout] = useState(null);
  const trackLive = useCallback((rgl) => {
    const sig = rgl.map(l => `${l.i}:${l.x},${l.y},${l.w},${l.h}`).join('|');
    setLiveLayout(prev => (prev?.sig === sig ? prev : { sig, items: rgl.map(({ i, x, y, w, h }) => ({ i, x, y, w, h })) }));
  }, []);
  const insertLayout = liveLayout?.items ?? compactedLayout;

  const insertYs = useMemo(() => {
    if (!insertLayout.length) return [0];
    const maxY = Math.max(...insertLayout.map(w => w.y + w.h));
    const candidates = new Set([0, maxY]);
    insertLayout.forEach(w => candidates.add(w.y + w.h));
    const visible = [];
    for (const Y of candidates) {
      if (Y === 0 || Y === maxY) { visible.push(Y); continue; }
      const ending  = insertLayout.filter(w => w.y + w.h === Y);
      const spanning = insertLayout.filter(w => w.y < Y && w.y + w.h > Y);
      if (!ending.length) continue;
      if (!spanning.length) { visible.push(Y); continue; }
      if (Math.min(...ending.map(w => w.x)) <= Math.min(...spanning.map(w => w.x))) visible.push(Y);
    }
    return visible.sort((a, b) => a - b);
  }, [insertLayout]);

  const [editPad, editBottom] = editMode && onInsertWidget ? [Math.max(topPad, 26), Math.max(bottomPad, 20)] : [topPad, bottomPad];   // T1914: room for the 20 px first/last "+" clear of a selected widget's ring and the section edge (sections pass 2-4 px); designer only
  const minHeight = useMemo(() => {
    const maxY = compactedLayout.length ? Math.max(...compactedLayout.map(w => w.y + w.h)) : 4;
    // Hug content: lowest widget bottom = maxY*pitch - MARGIN[1] (containerPaddingY=0).
    // The old form double-reserved the top gutter (+MARGIN[1]) AND used maxY*pitch
    // (one extra trailing margin), inflating every section's bottom by ~16px of dead
    // space. Now only topPad (designer paddingTop room) + bottomPad (breathing) sit
    // below the content. Designer == Live: the InsertZone "+" is an absolute,
    // idle-invisible overlay (height:0, opacity-0 until hover) and needs no reserved height.
    // T1295: layout guides only raise its OPACITY -- the overlay stays height:0/absolute, so revealing reflows nothing.
    return editPad + maxY * (ROW_HEIGHT + MARGIN[1]) - MARGIN[1] + editBottom;
  }, [compactedLayout, editBottom, editPad]);

  const gapCenterPx = (y) => y === 0 ? editPad / 2 : editPad + y * (ROW_HEIGHT + MARGIN[1]) - MARGIN[1] / 2;

  useEffect(() => {
    if (!editMode) return;
    const el = gridRef.current;
    if (!el) return;
    const guard = (e) => {
      let node = e.target;
      while (node && node !== el) {
        // T850: opt-in passthrough for widget content that owns its own mousedown.
        // This guard keeps edit mode about LAYOUT, so it swallows mousedown headed
        // for widget internals -- but React delegates onMouseDown to the app ROOT,
        // which sits ABOVE this container, so what is swallowed here does not merely
        // stop bubbling: it NEVER RUNS (T833). A control that must react to mousedown
        // -- or preventDefault the native text selection that follows it, like the
        // grid fill handle -- marks itself with data-canvas-interactive instead of
        // growing its own document-level capture listener. One opt-in per control,
        // not a fresh copy of the same workaround each time.
        // Safe because RGL starts a widget drag ONLY from dragConfig.handle
        // ('.drag-handle', ~line 89): a passed-through mousedown in widget content
        // cannot move the tile. If that handle constraint is ever dropped, revisit.
        if (node.hasAttribute?.('data-canvas-interactive')) return;
        if (node.classList?.contains('drag-handle')) return;
        if (node.hasAttribute?.('data-toolbar')) return;   // T2178: part of the drag handle (dragConfig)
        if (node.classList?.contains('react-resizable-handle')) { e.preventDefault(); return; }
        if (node.classList?.contains('col-resize-handle')) return;
        node = node.parentNode;
      }
      e.stopPropagation();
    };
    el.addEventListener('mousedown',  guard, { capture: true });
    return () => { el.removeEventListener('mousedown', guard, { capture: true }); };
  }, [editMode]);

  useEffect(() => {
    if (!gridRef.current) return;
    const apply = () => { if (!gridRef.current) return; gridRef.current.querySelectorAll('.react-grid-item').forEach(el => el.style.setProperty('overflow', el.classList.contains('edablo-card-frame') ? 'visible' : 'hidden', 'important')); };
    apply(); const t1 = setTimeout(apply, 50); const t2 = setTimeout(apply, 300);
    const obs = new MutationObserver(apply);
    obs.observe(gridRef.current, { childList: true, subtree: true, attributes: true, attributeFilter: ['style'] });
    return () => { clearTimeout(t1); clearTimeout(t2); obs.disconnect(); };
  }, [renderLayout]);

  function mergeAndSave(rglLayout, forceHId = null) {
    if (!onLayoutSave) return;
    const updated = widgetLayout.map(widget => {
      const pos = rglLayout.find(l => l.i === widget.id);
      if (!pos) return widget;
      // heightOverrides owns the RENDERED height of auto-growing widgets (Auto
      // FIELD widgets that report content height via onAutoHeight -- from T267
      // that is EVERY field type by default -- plus data list views). That
      // override is fed back into the RGL layout as each item's h (see the
      // `layout` memo: `h: heightOverrides[w.id] ?? w.h`), so pos.h here carries
      // the inflated content height. Persisting it would BAKE the content height
      // into the stored grid h -- which then permanently defeats a later switch
      // to Fixed: the box can never shrink, it stays at the baked content height
      // across reloads (matching its tall neighbour). So keep the stored h for
      // any widget that currently has an active override; only x/y/w come back
      // from RGL. Fixed widgets report no height -> no override -> a genuine
      // height drag still persists. Mirrors the data-widget heightCap path.
      // T267 exception (forceHId): the drag->Fixed branch in onResizeStop wants
      // the USER-dragged h persisted for exactly that one widget, in the same
      // save that flips it to Fixed -- its override is about to be cleared by
      // FieldWidget's !reportContentH effect, so pos.h IS the intended height.
      const keepH = heightOverrides[widget.id] != null && widget.id !== forceHId;
      return { ...widget, x: pos.x, y: pos.y, w: pos.w, h: keepH ? widget.h : pos.h };
    });
    onLayoutSave(updated);
  }

  if (!view || (!widgetLayout.length && !editMode)) {
    return (
      <div className="flex flex-col items-center justify-center h-64 text-fg-muted">
        <LayoutGrid size={48} className="mb-3" strokeWidth={1} />
        <p className="text-sm">No widgets on this view</p>
      </div>
    );
  }

  return (
    <CanvasDepthContext.Provider value={canvasDepth + 1}>
    <div>
      <div ref={containerRef}><div ref={gridRef} className="edablo-cross-grid" data-canvas-depth={canvasDepth} data-drag-on={dragConfig.enabled ? '' : undefined} style={{ position: 'relative', minHeight, paddingTop: editMode && onInsertWidget ? editPad : 0 }}>
        <style>{STYLES}</style>
        {editMode && onInsertWidget && insertYs.map(y => (
          <InsertZone key={y} yPx={gapCenterPx(y)} shiftPx={insertZoneShift(insertLayout, y, { width, cols: COLS, margin: MARGIN[0], sidePad })} onClick={() => onInsertWidget(y)} revealed={showBorders} />
        ))}
        {roleVisibleWidgets.length > 0 && (
          <GridLayout
            key={gridKey}
            width={width} layout={renderLayout}
            gridConfig={gridConfig} dragConfig={dragConfig} resizeConfig={resizeConfig}
            compactor={verticalCompactor}
            onLayoutChange={() => {}}
            onDragStart={(rgl, old, cur) => {
              // T18 group drag: mark the dragged tile so the rest of the selection dims.
              const isMulti = cur && multiSelectedIds?.has?.(cur.i) && multiSelectedIds.size >= 2;
              if (isMulti) setDragMulti(cur.i);
              // T50: arm cross-section zones. For a 2+ selection pass the id set so
              // the hook drags the whole group across sections (single-widget path
              // unchanged). Group drag WITHIN the home section still reflows natively.
              if (cur && crossDrag) {
                crossDrag.onStart(cur.i, { w: cur.w, h: cur.h }, isMulti ? [...multiSelectedIds] : null);
                crossStopRef.current = cur.i;   // T50 leak-guard: arm the pointer watchdog
                window.addEventListener('pointerup', onCrossUp, true);
                window.addEventListener('pointercancel', onCrossUp, true);
              }
            }}
            onDrag={trackLive} onResize={trackLive}   // T2191
            onDragStop={(rgl, old, cur) => {
              setLiveLayout(null);   // T2191
              // T50: cross-section verdict first — 'commit' means the widget(s) were
              // already moved to another/new section (this grid's layout prop is
              // about to lose them → RGL re-syncs on the prop change); 'cancel'
              // reverts via the nonce re-sync. 'home' falls through to the native
              // intra-section move (single OR T18 group translate) below.
              // T50 leak-guard: claim the stop so the window watchdog can't
              // double-fire, and drop its listeners.
              crossStopRef.current = null;
              window.removeEventListener('pointerup', onCrossUp, true);
              window.removeEventListener('pointercancel', onCrossUp, true);
              const verdict = (crossDrag && cur) ? crossDrag.onStop(cur.i) : 'home';
              if (verdict !== 'home') {
                setDragMulti(null);
                if (verdict === 'cancel') setRevertNonce(n => n + 1);
                return;
              }
              const moved = old.x !== cur.x || old.y !== cur.y;
              let next = rgl;
              // T18: if the dragged widget is part of a 2+ multi-selection, translate
              // the rest of the selection by the same delta (x clamped to the grid).
              if (moved && multiSelectedIds?.has?.(cur.i) && multiSelectedIds.size >= 2) {
                const dx = cur.x - old.x, dy = cur.y - old.y;
                next = rgl.map(it => (it.i !== cur.i && multiSelectedIds.has(it.i))
                  ? { ...it, x: Math.min(Math.max(it.x + dx, 0), COLS - it.w), y: Math.max(it.y + dy, 0) }
                  : it);
              }
              setDragMulti(null);
              if (moved) mergeAndSave(next);
            }}
            onResizeStart={onResizeStart}
            onResizeStop={(...a) => { setLiveLayout(null); onResizeStop(...a); }}   // T2191
          >
            {roleVisibleWidgets.map(widget => {
              const isSHr = widget.type === 'section_header';
              const _dimMulti = dragMulti && dragMulti !== widget.id && !!multiSelectedIds?.has?.(widget.id); // T18: dim hint on the rest of the selection during a group drag
              // Card-framed widgets (stat/text/image flat config, OR data widgets
              // via shared.frameStyle) cast a shadow OUTSIDE their box; let it escape
              // the cell + WidgetWrapper overflow:hidden so the card stays full-size
              // (no inset) and the shadow bleeds into the grid gap. Content is still
              // clipped by the card box's own rounded-lg overflow. Skipped for full-bleed.
              const cardFramed = !fullBleed && (widget.config?.frameStyle === 'card' || widget.shared?.frameStyle === 'card');
              // T45 S3: ONE print flag, both print paths. The server-rendered PDF reads it
              // from the config (pdf_render.widget_prints); the browser print (T113) needs
              // the DOM node dropped -- the same rule the section-level flag already uses in
              // SectionedCanvas (`print:hidden`). Enveloped widgets keep it in `shared` (next
              // to frameStyle/bgColor), flat ones in `config`. Default = printed.
              const _noPrint = (widget.shared && 'print' in widget.shared)
                ? widget.shared.print === false
                : widget.config?.print === false;
              if (renderWidget) {
                return (
                  <div key={widget.id}
                    ref={el => { if (el) itemRefs.current[widget.id] = el; }}
                    data-widget-id={widget.id}
                    {...(isSHr ? { 'data-section-id': widget.id } : {})}
                    onClick={(e) => { if (_fromPortal(e)) return; if ((e.ctrlKey || e.metaKey) && onCtrlSelect && widget.type !== 'master_detail' && !isSHr) { e.stopPropagation(); onCtrlSelect(widget.id); } else { onSelect?.(widget.id); } }}
                    onDoubleClick={editMode && !['table','data'].includes(widget.type) ? e => { if (_fromPortal(e)) return; e.stopPropagation(); onConfigureWidget?.(widget.id); } : undefined}
                    className={`${!isSHr && selectedId === widget.id ? 'selected-widget' : ''}${cardFramed ? ' edablo-card-frame' : ''}${_noPrint ? ' print:hidden' : ''}`.trim() || undefined}
                    style={{ opacity: _dimMulti ? 0.5 : undefined, overflow: cardFramed ? 'visible' : 'hidden', height: '100%', position: 'relative', ...(isSHr ? { scrollMarginTop: '48px' } : {}) }}
                  >
                    <WidgetWrapper id={widget.id} type={widget.type} editMode={editMode} enableCtxMenu={designerChrome} onSwitchToSections={onSwitchToSections} overflowVisible={cardFramed}
                      onConfigure={onConfigureWidget} onEditField={onEditFieldWidget && (widget.type === 'field' || widget.type === 'linked') && widget.config?.fieldId ? () => onEditFieldWidget(widget.config.fieldId) : null} onCopy={fullBleed ? undefined : (onCopyWidget ? () => onCopyWidget(widget.id) : () => navigator.clipboard.writeText(widget.config?.label || widget.id).catch(()=>{}))} onDuplicate={fullBleed ? undefined : onDuplicateWidget} onRemove={onRemoveWidget} onCopyFormat={onCopyFormat} onPasteFormat={onPasteFormat} canPasteFormat={!!formatClipboardType && formatClipboardType === widget.type}
                      isSelected={selectedId === widget.id || resizingId === widget.id} isMultiSelected={!!multiSelectedIds?.has?.(widget.id)} showBorders={showBorders} bare={bareWidgets} onSelect={onSelect} resetKeys={_t61ResetKeys(widget, editViewId)}>
                      {renderWidget(widget, {
                        isCollapsed: collapsed[widget.id] ?? false,
                        onToggle: () => onToggle?.(widget.id),
                        editMode, isSelected: selectedId === widget.id,
                        editViewId: selectedId === widget.id ? editViewId : null,
                        setHeightOverride: (h) => setHeightOverrides(prev => (prev[widget.id] === h ? prev : { ...prev, [widget.id]: h })),
                      })}
                    </WidgetWrapper>
                  </div>
                );
              }
              const entry = getWidget(widget.type);
              if (!entry) return (
                <div key={widget.id} className="flex items-center justify-center bg-canvas rounded-xl text-xs text-fg-muted">Unknown: {widget.type}</div>
              );
              // T1411: a beta widget on a build that does not offer it says so.
              if (entry.beta && !onBetaChannel) return _chan == null ? <div key={widget.id} aria-hidden="true" /> : <BetaWidgetNotice key={widget.id} widgetId={widget.id} label={entry.label} />;   // T1414: the id lets it tell the printer WHY; T1434: hold while unknown
              const Component = entry.component;
              const isSH    = widget.type === 'section_header';
              const isTable = widget.type === 'table' || widget.type === 'data';
              const isStat  = widget.type === 'stat';
              const isMD    = widget.type === 'master_detail';
              const isChart = widget.type === 'chart';
              const isMap   = widget.type === 'map';     // T1233: same wiring as chart
              const isScanner = widget.type === 'scanner';   // T1303
              const isTimer = widget.type === 'timer';   // T1304
              const isCalc = widget.type === 'calculator';   // T1399: needs its id to publish print state
              const isWizard = widget.type === 'wizard';   // T1400: same -- the form publishes its draft under its widget id
              const isScheduler = widget.type === 'scheduler';   // T1307
              const isTree = widget.type === 'tree';   // T1308
              const isMatrix = widget.type === 'matrix';   // T1309
              const isAlerts = widget.type === 'alerts';   // T1311
              // Multi-view (slice 3b): the in-table header menu (column hide /
              // reorder) targets the typeConfig of the SHOWN view.
              // Pre-envelope flat 'table' widgets fall back to flat config.
              // T780: "shown" is resolved by activeViewIndex -- the SAME function
              // ViewRouter renders through. The old inline `findIndex(editViewId)`
              // answered 0 for every unselected widget, so on a Calendar+Table
              // widget these writers patched the calendar while the table rendered.
              const _hasEnv = Array.isArray(widget.views) && widget.views.length > 0;
              const _shownIdx = _hasEnv
                ? activeViewIndex(widget, widget.id, editMode, selectedId === widget.id ? editViewId : null)
                : 0;
              const _curTc = _hasEnv ? (widget.views[_shownIdx]?.typeConfig ?? {}) : (widget.config ?? {});
              const _writeTc = (patch) => {
                if (_hasEnv && onUpdateWidgetViewTypeConfig) onUpdateWidgetViewTypeConfig(widget.id, _shownIdx, patch);
                else if (onUpdateWidgetConfig) onUpdateWidgetConfig(widget.id, { ...(widget.config ?? {}), ...patch });
              };
              // T1159: the PIVOT is not routed through ViewRouter -- it is handed
              // widget.config and reads everything from there (config.colWidths,
              // config.userTabs, config.userDropdowns). _writeTc above branches on
              // whether the widget carries an envelope, which is right for a view
              // renderer and wrong here: a widget that was a DATA widget first and
              // was switched to Pivot afterwards keeps its `views` key, so _hasEnv
              // is true and every pivot write landed in views[<active>].typeConfig
              // -- a place the pivot renderer never looks. Measured on sandbox: one
              // column drag stored {"_rows": 480} under views[0] (a TABLE view of
              // the old envelope) while config.colWidths stayed null, so the width
              // was gone on reload and "Reset column widths" never appeared,
              // because PivotDisplayCfg gates it on c.colWidths.
              // A fresh pivot was never affected (pageconfig_schema envelopes only
              // _DATA_WIDGET_TYPES = {"table"}), which is why this survived: the
              // difference is the envelope, not the pivot.
              // The writer now matches the reader unconditionally. The old comments
              // on both pivot props already CLAIMED "onto the FLAT widget config
              // (no envelope)" -- they described the intent, not the code.
              const _writeFlat = (patch) => {
                if (onUpdateWidgetConfig) onUpdateWidgetConfig(widget.id, { ...(widget.config ?? {}), ...patch });
              };
              const _dayList = isScheduler && narrowViewport && widget.config?.phoneDay === 'list';   // T2593
              const extra = {
                // T1142: a section_header WIDGET (record layouts still have them;
                // v3 pages absorbed theirs into section.header) gets no filter
                // reporter -- there is no cascade host on that path, exactly as
                // before, when the same gate was spelled `onSecChange`.
                ...(isSH ? { isCollapsed: collapsed[widget.id] ?? false, onToggle: () => onToggle(widget.id) } : {}),
                ...(isTable ? {
                  widget, widgetId: widget.id, isDev: editMode, extraFilters: sectionWhereFor(widget),
                  editViewId: selectedId === widget.id ? editViewId : null,
                  fullBleed,
                  chromeless: !fullBleed && !!(widget.shared && (('frameStyle' in widget.shared) || ('bgColor' in widget.shared))),
                  onHeightChange: floorReporter(widget.id, setHeightOverrides),   // T1588: floor while loading, released on the first settled report
                  // The 3rd arg (extra) lets a caller move the column in the
                  // same write -- the header "+" reveals a column AND sends it
                  // to the end of colOrder; two separate patches would race,
                  // since each merges onto this same props snapshot.
                  onColVisibilityChange: (colId, visible, extra) =>
                    _writeTc({ columns: { ...(_curTc.columns ?? {}), [colId]: { ...(_curTc.columns?.[colId] ?? {}), visible } },
                               ...(extra?.colOrder ? { colOrder: extra.colOrder } : {}) }),
                  onColumnPropChange: (colId, prop, value) => {
                    const prev = _curTc.columns?.[colId] ?? {};
                    const next = value !== undefined && value !== '' ? { ...prev, [prop]: value } : (({ [prop]: _, ...rest }) => rest)(prev);
                    _writeTc({ columns: { ...(_curTc.columns ?? {}), [colId]: next } });
                  },
                  onColReorder: (newOrder) => _writeTc({ colOrder: newOrder }),
                  onColWidthsChange: (widths) => _writeTc({ colWidths: widths }),
                  // T86: generic typeConfig writer for the SHOWN view -- lets a
                  // non-table view renderer persist its own designer edits (kanban
                  // columnOrder / hiddenColumns) through the same envelope path as
                  // the table's colOrder above. Renderers gate its use on the
                  // designer capability themselves; hosts that cannot write config
                  // (e.g. the linked-record widget) simply never pass it.
                  onTypeConfigChange: (patch) => _writeTc(patch),
                  onFieldFormatChange: (colId, patch) => {
                    const fmts = { ...(_curTc.fieldFormats ?? {}) };
                    if (patch === null) { delete fmts[colId]; }
                    else {
                      const next = { ...(fmts[colId] ?? {}), ...patch };
                      Object.keys(next).forEach(k => { if (next[k] === '' || next[k] == null) delete next[k]; });
                      if (Object.keys(next).length === 0) delete fmts[colId]; else fmts[colId] = next;
                    }
                    _writeTc({ fieldFormats: fmts });
                  },
                } : {}),
                ...(isStat ? { widgetId: widget.id, extraConditions: sectionConditionsFor(widget) } : {}),
                // T1031 S18: the STANDALONE pivot never got its widget id (the
                // table/stat/chart/master-detail branches all pass one; the two
                // pivot branches below only carried callbacks). With widgetId
                // null the export body reached the server without a widget, so
                // resolve_op_context refused it -- "This export has no widget
                // context" on xlsx/csv -- while the PDF button returned early on
                // !wid and fired no request at all, looking simply dead. The
                // aggregate itself kept working (no context = default-permit),
                // which is why the matrix rendered and only the exports failed.
                // registerPrintState keys off the same id, so a page-scope print
                // could not pick the pivot's state up either.
                // T1094: ...and its section filter. The pivot renderer has ANDed
                // `extraFilters` into its WHERE since T1031, but no branch here
                // ever passed one -- so a section dropdown scoped the table and
                // the chart beside it while the matrix silently kept totalling
                // everything. The comment on sectionWhereFor said "table/chart/
                // data widgets" and that was literally true of the wiring.
                // T1096: fullBleed reaches the pivot too, now that it is a
                // page-class widget -- it flips the height contract inside the
                // renderer (fill the viewport + scroll inside, rather than
                // report content rows).
                ...(widget.type === 'pivot' ? { widgetId: widget.id, extraFilters: sectionWhereFor(widget), fullBleed } : {}),
                // T1094: the flat-config typeConfig writer, so the T1015 in-place
                // reorder of the user-filter strip can persist. Same channel and
                // same designer gate as colWidths below; the hook adds
                // canEditInterface on top, so Live/View-As mount no drag machinery.
                ...(widget.type === 'pivot' && editMode ? { onTypeConfigChange: (patch) => _writeFlat(patch) } : {}),
                // T1393: the tree's user-filter bar reorders tabs in place (T1015) and
                // needs somewhere to write, exactly as pivot does. Flat config, no envelope.
                ...(widget.type === 'tree' && editMode ? { onTypeConfigChange: (patch) => _writeFlat(patch) } : {}),
                // T1031 S7: pivot column widths -- same channel as the table's
                // colWidths, but onto the FLAT widget config (no envelope).
                // Designer-only: without the callback the renderer draws no handles.
                ...(widget.type === 'pivot' && editMode ? { onColWidthsChange: (widths) => _writeFlat({ colWidths: widths }) } : {}),
                // T1031 S9: pivot opts into the data-widget height channel ONLY
                // in Auto mode -- Fixed keeps the chart-like free grid box (no
                // reports at all, so nothing changes for existing widgets).
                // T1096: ...OR when full-bleed, where the reported number is
                // the viewport fill cap and not a content measurement, so the
                // Auto/Fixed config key has no say.
                ...(widget.type === 'pivot' && (fullBleed || widget.config?.autoHeight) ? { onHeightChange: (h) => setHeightOverrides(prev => (prev[widget.id] === h ? prev : { ...prev, [widget.id]: h })) } : {}),
                // T80 S2: standalone chart -- section filter via extraFilters
                // (WHERE string, same form as the table branch). No onHeightChange
                // so it free-resizes to its grid box (like stat).
                ...(isChart || isMap || isScanner || isTimer || isScheduler || isTree || isMatrix || isAlerts || isCalc || isWizard ? { widgetId: widget.id, extraFilters: sectionWhereFor(widget) } : {}),
                // T1386 tree, T1465 calculator: both opt into the height channel
                // the way pivot does (T1031 S9), and only when NOT pinned to Fixed
                // -- a widget the designer sized by hand keeps its grid box and
                // reports nothing. The key is autoHeight (bool): what
                // HeightModeControl writes and useHeightCap reads. Both default to
                // Auto (`!== false`, not `=== true`) -- the calculator's RESULTS,
                // the one thing it exists to show, sat below the fold of a fixed box.
                ...((isTree || isCalc) && (fullBleed || widget.config?.autoHeight !== false)
                  ? { onHeightChange: (h) => setHeightOverrides(prev => (prev[widget.id] === h ? prev : { ...prev, [widget.id]: h })), fullBleed }
                  : {}),
                // T2593: a planner that is a list by hour on a phone is as long as the day, not as its box.
                // T2663: so is a scanner on a phone; the box of the desktop would leave a gap below it.
                ...(_dayList || (isScanner && stackMode)
                  ? { onHeightChange: (h) => setHeightOverrides(prev => (prev[widget.id] === h ? prev : { ...prev, [widget.id]: h })), fullBleed }
                  : {}),
                ...(isMD ? {
                  widgetId: widget.id,
                  // T961: MD mounts in composer sections too; fullBleed picks
                  // the selection contract (?rec= vs local state). The height
                  // callback is ALWAYS wired -- the widget decides what to
                  // report: viewport-fit rows when full-bleed or when the list
                  // view's autoHeight (HeightModeControl, default Auto) is on,
                  // an explicit null in embedded Fixed so the grid h stands.
                  fullBleed,
                  onHeightChange: (h) => setHeightOverrides(prev => (prev[widget.id] === h ? prev : { ...prev, [widget.id]: h })),
                } : {}),
              };
              // Optional shared-level frame on a data widget (table/list/...): wrap
              // the rendered widget so the frame is the single source of chrome. The
              // table drops its own border/shadow via the `chromeless` prop (above) so
              // they don't double up. WidgetFrame is a no-op when unframed.
              const _dataFrameStyle = isTable && !fullBleed ? (widget.shared?.frameStyle ?? 'none') : 'none';
              const _dataBgColor    = isTable && !fullBleed ? (widget.shared?.bgColor ?? 'none') : 'none';
              const _rendered = widget.noTableAccess && !editMode ? <NoTableAccess />
                : <Component config={editMode ? (widget.config ?? {}) : applyOpRoleGates(widget.config ?? {}, user)} {...extra} />;   // T1751: editMode passes everything -- the designer keeps every affordance they configure (T244 parity)
              // T2182: the rest of the page widgets (chart, calculator, tree ...) had
              // no frame at all -- Title & frame offered nothing, and a frameStyle
              // set on them drew nothing. They draw their own surface, so only the
              // border/card is applied here; the background tint stays with the
              // types that leave their surface to the frame (stat/text/image).
              const _genericFrame = !fullBleed && FRAMED_BY_CANVAS.has(widget.type) ? (widget.config?.frameStyle ?? 'none') : 'none';
              const _content = isTable
                ? <WidgetFrame frameStyle={_dataFrameStyle} bgColor={_dataBgColor}>{_rendered}</WidgetFrame>
                : (_genericFrame !== 'none' ? <WidgetFrame frameStyle={_genericFrame}>{_rendered}</WidgetFrame> : _rendered);
              return (
                <div key={widget.id}
                  ref={el => { if (el) itemRefs.current[widget.id] = el; }}
                  data-widget-id={widget.id}
                  {...(isSH ? { 'data-section-id': widget.id } : {})}
                  onClick={onCtrlSelect && widget.type !== 'master_detail' && !isSH ? (e) => { if (_fromPortal(e)) return; if (e.ctrlKey || e.metaKey) { e.stopPropagation(); onCtrlSelect(widget.id); } } : undefined}
                  onDoubleClick={editMode && (!['table','data'].includes(widget.type) || _shownViewType(widget, selectedId, editViewId) === 'gallery') ? e => { if (_fromPortal(e)) return; e.stopPropagation(); onConfigureWidget?.(widget.id); } : undefined}
                  className={`${!isSH && selectedId === widget.id ? 'selected-widget' : ''}${cardFramed ? ' edablo-card-frame' : ''}${_noPrint ? ' print:hidden' : ''}`.trim() || undefined}
                  style={{ opacity: _dimMulti ? 0.5 : undefined, overflow: cardFramed ? 'visible' : 'hidden', height: '100%', position: 'relative', ...(isSH ? { scrollMarginTop: '48px' } : {}) }}
                >
                  {(designer ?? editMode) && _ownerHidden(widget) && <OwnerHiddenBadge />}
                  <WidgetWrapper id={widget.id} type={widget.type} editMode={editMode} enableCtxMenu={designerChrome} onSwitchToSections={onSwitchToSections} overflowVisible={cardFramed}
                    onConfigure={onConfigureWidget} onEditField={onEditFieldWidget && (widget.type === 'field' || widget.type === 'linked') && widget.config?.fieldId ? () => onEditFieldWidget(widget.config.fieldId) : null} onCopy={fullBleed ? undefined : (onCopyWidget ? () => onCopyWidget(widget.id) : () => navigator.clipboard.writeText(widget.config?.label || widget.id).catch(()=>{}))} onDuplicate={fullBleed ? undefined : onDuplicateWidget} onRemove={onRemoveWidget} onCopyFormat={onCopyFormat} onPasteFormat={onPasteFormat} canPasteFormat={!!formatClipboardType && formatClipboardType === widget.type}
                    isSelected={selectedId === widget.id || resizingId === widget.id} isMultiSelected={!!multiSelectedIds?.has?.(widget.id)} showBorders={showBorders} resetKeys={_t61ResetKeys(widget, editViewId)}>
                    {drawNear ? <DrawNear id={widget.id} grows={_dayList} height={heightOverrides[widget.id]}>{_content}</DrawNear> : _content}
                  </WidgetWrapper>
                  {/* T2168: an ACTIVE section link filter that does not reach this widget is said on the widget. */}
                  {!editMode && !isSH && <SectionFilterGap labels={sectionFiltersFor(widget).uncovered} />}
                </div>
              );
            })}
          </GridLayout>
        )}
      </div>
    </div></div>
    </CanvasDepthContext.Provider>
  );
}
