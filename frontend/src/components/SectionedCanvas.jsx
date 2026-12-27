// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SectionedCanvas.jsx
// T44 S1-S3 — render a page-config envelope v3 (config._v === 3) as a VERTICAL
// STACK of sections. Each section is its own auto-height grid; the section body
// is rendered by reusing InterfaceCanvas:
//   body.kind === 'composer'   -> body.layout[]  (widgets on a 24-col grid)
//   body.kind === 'composer' -> body.layout[] (grid widgets; the sole
//   full-width widget may carry config.fillPage - the Fill height mode)
//
// The section header owns section chrome: when header.visible, the reused
// SectionHeader widget renders the title (+ description / icons / collapse)
// above the body, and framing (frameStyle / bgColor) is drawn as a REAL CSS box
// around the whole section. In EDIT mode the header is clickable to configure
// the section (-> onSelectSection); sections whose header is hidden get a faint
// "click to configure" strip so root/invisible sections stay reachable.
//
// SCOPE: intra-section drag/resize + save is wired (editMode flows to each
// section's grid via onSectionLayoutSave), the section-header editor is
// reachable (onSelectSection), widgets can be added/configured/removed inside a
// section, and sections themselves can be added / removed / reordered (hover
// toolbar + "Add section"). Section-filter cascade (runtime) + print are wired;
// cross-section widget move is via the WCP "Move to section" picker. v2 pages are
// unaffected: InterfacePage mounts this ONLY when config._v === 3; v2 pages keep
// rendering through InterfaceCanvas directly, so the legacy path is untouched.
import { useRef, useState, useContext, useMemo } from 'react';
import InterfaceCanvas from './InterfaceCanvas';
import InsertZone from './InsertZone';
import { useGrowingWidgets } from './DrawNear';
import { useCrossSectionDrag, sectionHeaderState } from './crossSectionDrag';
import SectionHeader from '../widgets/SectionHeader';
import { DraftLayoutContext } from './RecordButtonStrip';
import { sidebarColorSection, sidebarColorSectionDark } from './sidebarColors';
import { useTheme } from '../context/ThemeContext';
import { COLS } from '../constants.js';
import { LayoutGrid, Settings2, ArrowUp, ArrowDown, ArrowUpToLine, ArrowDownToLine, Plus, Lock } from 'lucide-react';
import useLayoutLock from '../hooks/useLayoutLock';
import { DndContext, MeasuringStrategy } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, verticalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { pointerRectCollision, usePointerDragPoint, usePointerTravel, PointerDragChip } from './pointerDrag';
import SmartPortal from './SmartPortal';
import { MenuSurface, MenuItem, MenuSeparator } from './MenuPrimitives';
import useEscapeKey from '../hooks/useEscapeKey';
import { PageIdContext } from '../context/PageIdContext';
import useSectionStatVisibility, { statHidesSection } from '../hooks/useSectionStatVisibility';   // T1076
import { permsOf } from '../utils/roles';
import useSeesPerms from '../hooks/useSeesPerms';   // T1141 role gate + T697 owner's Live view
import SectionBadges from './SectionBadges';
import { FRAME_BORDER_CLS } from './WidgetFrame';   // T2304: section frames share the widget frame look

// T742 — section drag&drop. The whole top edge of a section (its header strip,
// or the dashed "click to configure" bar when the header is hidden) is the drag
// handle; a clean click still selects/configures the section because the sensor
// only activates after 5px of travel (same contract as SectionNav's tabs).
// SortableSlot is a thin hook-carrier: useSortable must run unconditionally, so
// the "no reorder handler on this surface" case renders through SectionSlot
// WITHOUT mounting it at all rather than calling the hook and ignoring it.
function SortableSlot({ id, children }) {
  const sortable = useSortable({ id });
  return children(sortable);
}
function SectionSlot({ id, enabled, children }) {
  if (!enabled || !id) return children(null);
  return <SortableSlot id={id}>{children}</SortableSlot>;
}

// T742 follow-up — the grab cursor has to survive every child the SectionHeader
// widget paints (title, description, icons): those children sit ON TOP of the
// strip, so a `cursor-*` utility on the strip alone never reaches the pointer.
// The strip carries an INLINE cursor (the same trick WidgetWrapper's .drag-handle
// uses, which is where the maintainer knows the affordance from), children inherit it,
// and real controls keep the pointer — mirroring exactly the pointer-down guard
// that lets those controls through instead of arming a drag.
//
// T998: `touch-action:none` is the OTHER half of the same drag, and its absence
// is why a section could never be moved by finger -- not before T994, not after
// its revert. Without it the browser claims the gesture as a scroll and cancels
// the drag before dnd-kit sees one move (the rule is already written down in
// utils/pointerDrag.js; this handle simply never got it). Note this class is
// attached ONLY when the section is sortable, i.e. in the Designer: outside it
// the header strip stays an ordinary scroll surface. Inside the Designer those
// 36px stop scrolling, which is the deliberate trade -- the maintainer's call, since a
// section that cannot be moved at all is the worse of the two. The escape from
// accidental moves is leaving Designer mode.
const SECTION_HANDLE_CSS = `
  .edablo-sec-handle *{cursor:inherit;}
  .edablo-sec-handle button,.edablo-sec-handle a,.edablo-sec-handle [role="button"],.edablo-sec-handle input,.edablo-sec-handle select,.edablo-sec-handle textarea{cursor:pointer;}
  .edablo-sec-handle{touch-action:none;}
`;

// T742 fix — EVERYTHING about this drag is anchored to the POINTER, never to the
// dragged element's own rect: the drag-time collapse removes hundreds of pixels
// from the list in the same frame the drag starts, so the rect dnd-kit captures
// at activation instantly stops describing where the cursor is. The primitives
// (collision detector, live pointer hook, portalled chip) live in ./pointerDrag,
// shared with SectionNav — see the header comment there for the full reasoning.

export default function SectionedCanvas({
  view, editMode = false, sectionVerdicts = null, onSectionLayoutSave,
  selectedSectionId = null, onSelectSection,
  onConfigureWidget, onRemoveWidget, onDuplicateWidget, onCopyWidget, onEditFieldWidget = null, onSelectWidget, multiSelIds = null, multiSelSectionId = null, onToggleMultiSelect, onCopyFormat, onPasteFormat, formatClipboardType = null,
  onUpdateWidgetConfig, onUpdateWidgetViewTypeConfig, onInsertWidget,
  onAddSection, onMoveSection, onReorderSections = null,
  onMoveWidgetToSection = null, onCreateSectionFromWidget = null,   // T50: cross-section drag commit primitives (null = drag-across off)
  onMoveWidgetsToSection = null, onCreateSectionFromWidgets = null,   // T50 multi: batch (group) commit primitives
  sectionFilterResults = null, onSectionFilters = null,
  selectedWidgetId = null, editViewId = null,
  renderWidget = null, bareWidgets = false,
  collapsed = null, onToggleCollapse = null, collapsible = true,   // T1468: a wizard STEP has one section and nothing to collapse it into
  showBorders = false,
  // T998 S4: the lock is no longer a prop — every canvas asks useLayoutLock()
  // itself, so a canvas mounted somewhere new (record card, designer, a future
  // host) is locked without anyone remembering to thread it through.
  recordCtx = null,   // T44 fix: record-detail/forms pass {tableId,rowId,record,layoutId} so a section-header button uses the record-layout source instead of falling through to the page source (pageId from context)
}) {
  const sections = Array.isArray(view?.sections) ? view.sections : [];
  // T2647 (public demos): a widget that does not know its height yet would push the sections
  // below it off the screen a moment after they were drawn, so they are not shown until it does.
  const growing = useGrowingWidgets();
  const heldFrom = growing.length ? sections.findIndex(s => (s?.body?.layout ?? []).some(w => growing.includes(w.id))) : -1;
  // T1141: the section role gate for renderSection. The viewer comes from context,
  // through the same hook InterfaceCanvas uses, so the section gate and the widget
  // gate cannot answer about two different users. RECORD surfaces hand this canvas
  // sections RecordLayoutEngine has already filtered; nothing is left to remove.
  const sees = useSeesPerms();
  // T1076: the stat-sourced visibility verdicts for THIS canvas's sections.
  // Called here, once, on the whole list rather than per section, because a hook
  // inside the render map would break the rules of hooks the moment a section is
  // added or removed. `record` scoping comes from recordCtx when this canvas is
  // the record-detail one; on a page there is nothing mounted and the rule may
  // only ask about a table.
  //
  // enabled={!editMode} for the same reason the record arm skips `editing`: a
  // section whose condition is false has to stay on the designer canvas or it
  // becomes uneditable. The RECORD canvas answers its own sections through
  // RecordLayoutEngine and passes them here already filtered, so gating on
  // recordCtx would double-answer; the map below simply finds nothing to hide.
  const _pageIdCtx = useContext(PageIdContext);
  // T2494: the page asks for its own section strip too and hands the answers in.
  const ownVerdicts = useSectionStatVisibility(sections, {
    pageId: recordCtx?.layoutId ? null : _pageIdCtx,
    hostTable: recordCtx?.tableId ?? null,
    hostRow: recordCtx?.rowId ?? null,
    enabled: !editMode && !sectionVerdicts,
  });
  const statVerdicts = sectionVerdicts ?? ownVerdicts;
  // T1141 S10: the same verdicts, one level down. Flattened across EVERY section
  // and computed here rather than inside renderSection, for the reason the
  // comment above gives about sections: a hook in the render map breaks the
  // rules of hooks the moment a section or widget appears. Widgets carry the
  // rule on `config`, which the hook now reads alongside `header`.
  //
  // A page widget only ever gets the STAT arm -- there is no mounted record to
  // ask about, which is exactly why the editor hides the source switch when
  // tableId is null (T1076). Inside a RECORD layout the widgets are answered by
  // RecordLayoutEngine against the row and arrive here already filtered, so this
  // pass finds nothing left to hide and does not double-answer.
  const _allWidgets = useMemo(() => {
    const out = [];
    for (const sec of sections) {
      for (const w of (Array.isArray(sec?.body?.layout) ? sec.body.layout : [])) {
        if (w?.id) out.push(w);
      }
    }
    return out;
  }, [sections]);
  const widgetStatVerdicts = useSectionStatVisibility(_allWidgets, {
    pageId: recordCtx?.layoutId ? null : _pageIdCtx,
    hostTable: recordCtx?.tableId ?? null,
    hostRow: recordCtx?.rowId ?? null,
    enabled: !editMode,
  });
  // T1136 S8: the full-bleed page mode is retired - sections are composer-only,
  // so the Add-section affordances and section dnd have no page-mode gate.
  // Collapse state: CONTROLLED when the parent supplies `collapsed` +
  // `onToggleCollapse` (InterfacePage owns it so SectionNav can drive
  // collapse-all / expand-all / navigate). Otherwise UNCONTROLLED via internal
  // state (record-detail / forms surfaces that don't supply it). Initial state
  // honours each header's defaultCollapsed.
  const [internalCollapsed, setInternalCollapsed] = useState({});
  const collapsedMap = collapsed ?? internalCollapsed;
  const toggleCollapse = onToggleCollapse ?? ((id) => { if (id) setInternalCollapsed(p => ({ ...p, [id]: !p[id] })); });
  // Dark-mode aware section background colour resolver.
  const { theme } = useTheme();
  const _bgFn = theme === 'dark' ? sidebarColorSectionDark : sidebarColorSection;
  // Right-click section reorder (replaces the old hover up/down arrows). The
  // menu is anchored at the cursor via a floating-ui virtual element; it offers
  // Move up / Move down (disabled at the ends) and drives onMoveSection.
  const [ctxMenu, setCtxMenu] = useState(null); // { secId, idx, anchor }
  useEscapeKey(() => setCtxMenu(null), !!ctxMenu);
  const openSectionMenu = (e, secId, idx) => {
    if (!editMode || sections.length <= 1) return;
    e.preventDefault();
    e.stopPropagation();
    const x = e.clientX, y = e.clientY, el = e.currentTarget;
    setCtxMenu({ secId, idx, anchor: { getBoundingClientRect: () => ({ width: 0, height: 0, x, y, top: y, left: x, right: x, bottom: y }), contextElement: el } });
  };

  // T742 — drag&drop reorder of the sections THEMSELVES (the context menu keeps
  // Move up/down/top/bottom as the keyboard-free fallback). While a section is
  // being dragged every section renders COLLAPSED, so a 12-section layout fits
  // on one screen and a 10-place move is one gesture instead of ten clicks. The
  // collapse is a render-time override — `collapsedMap` is never written, so the
  // expanded/collapsed state the designer had is back verbatim on drop.
  // T998 S2/S4: Topbar's layout lock, read at the point of use. Kills reorder
  // AND resize without leaving the Designer, so a layout can be inspected on
  // touch without a stray press moving something. Note what it also does for
  // free: with dnd off, the section header loses its .edablo-sec-handle class and
  // with it `touch-action: none`, so the header strip goes back to being a
  // scroll surface -- locked really does mean "this behaves like a page again".
  const layoutLocked = useLayoutLock();
  const dndOn = !!(editMode && onReorderSections && sections.length > 1 && !layoutLocked);
  const [dragSecId, setDragSecId] = useState(null);
  const dragging = dndOn && dragSecId != null;
  const { pt: dragPt, seed: seedDragPt } = usePointerDragPoint(dragging);
  const dndSensors = useDndSensors();
  const travel = usePointerTravel();   // T2480: a wobbly click is not a reorder
  const handleSectionDragStart = ({ active, activatorEvent }) => {
    seedDragPt(activatorEvent); travel.begin(activatorEvent);
    setDragSecId(active.id);
  };
  const handleSectionDragEnd = ({ active, over }) => {
    setDragSecId(null);
    if (!travel.finish() || !over || active.id === over.id) return;
    onReorderSections?.(active.id, over.id);
  };
  // Move to top / bottom = an arbitrary reorder onto the first/last section, so
  // it rides the exact same commit path (and undo step) as the drag.
  const moveSectionTo = (secId, edge) => {
    const target = edge === 'top' ? sections[0] : sections[sections.length - 1];
    if (!target?.id || target.id === secId) return;
    onReorderSections?.(secId, target.id);
  };
  const dragSec = dragging ? sections.find(s => s?.id === dragSecId) : null;

  // T50 — cross-section drag&drop: rect registry + zones + chip/marker/band
  // overlay live in the hook; this component only wires refs, the away-class
  // and the per-section crossDrag contract into InterfaceCanvas.
  const rootRef = useRef(null);
  const secEls = useRef({});
  const cross = useCrossSectionDrag({
    enabled: editMode && !!onMoveWidgetToSection,
    sections, secEls, rootRef, collapsedMap,
    onMoveWidgetToSection, onCreateSectionFromWidget,
    onMoveWidgetsToSection, onCreateSectionFromWidgets,
  });

  if (!sections.length) {
    return (
      <div className="flex flex-col items-center justify-center h-64 text-fg-muted">
        <LayoutGrid size={48} className="mb-3" strokeWidth={1} />
        <p className="text-sm">No sections on this view</p>
      </div>
    );
  }

  // One section block. `sortable` is the useSortable bundle when this surface
  // reorders by drag (T742), null otherwise — the render is identical either way
  // apart from the transform, the drag listeners on the top edge and the
  // drag-time collapse override.
  const renderSection = (sec, idx, sortable) => {
        const header = sec?.header ?? {};
        // T1141: the ROLE gate on a page section -- the other axis, and the one
        // that was missing entirely. The Access tab on a section header has
        // always written header.visibleTo, and nothing on either side read it
        // for a v3 page: InterfaceCanvas cascades from `section_header` WIDGETS
        // (the pre-v3 shape, of which no page has a single one) and the server's
        // _governing_section_perms scanned for the same thing. So a designer
        // could take a role off a section and the section stayed on that role's
        // screen -- the exact case the maintainer's report opens with, one level above
        // the widget gate that did work.
        //
        // Gated on !editMode for the same reason the condition above is: a
        // section restricted to another role has to stay on the canvas of the
        // person doing the restricting, or the act of restricting it deletes it
        // from their own view. View-As is NOT edit mode, so the preview narrows
        // with the previewed role (canSeeByPerms -> rolesOf, which reads
        // view_as) -- which is the whole point of View-As.
        //
        // The server is the enforcement (data + PDF now inherit the same
        // cascade); this is the mirror, so nothing is fetched for a section the
        // viewer may not see.
        if (!editMode && !sees(header)) return null;
        // T1076: a page section hidden by its stat rule renders NOTHING -- not a
        // frame, not a header strip. Only `hide`; `collapse` falls through and is
        // handled by defaultCollapsed below, exactly as on the record side.
        if (!editMode && statHidesSection(sec, statVerdicts)) return null;
        const body = sec?.body ?? {};
        // T1136 S8: sections are composer-only (files migrated at the release;
        // the load/serve normalizers rewrite any resurrected legacy config).
        // sectionFill: the sole full-width widget opted into Fill
        // (widget.config.fillPage) - same renderer contract as the retired
        // full_bleed (fullBleed prop -> fillCap + inner scroll + windowing;
        // sidePad 0) on a normal, fully editable composer section.
        const layout = Array.isArray(body.layout) ? body.layout : [];
        // T1141 S10: the widget arm of the condition, applied at the ONE point
        // where a section's widgets reach InterfaceCanvas. `pending` hides for
        // the same reason a section does (T1081): a widget that appears and then
        // vanishes shoves the grid under it, so the question is answered before
        // anything renders. Absent verdict == visible, which keeps "no rule",
        // "rule says yes" and "grace timer expired" indistinguishable here --
        // all three mean the same thing to a reader.
        // editMode is untouched: a widget whose rule came out false must stay on
        // the designer canvas or it becomes unreachable to edit.
        const visibleLayout = editMode ? layout : layout.filter(w => {
          const v = widgetStatVerdicts[w?.id];
          return v !== false && v !== 'pending'
            && sees(permsOf(w));   // T697: here too, so an emptied section leaves with its widgets
        });
        // T1141 S10: computed from the FILTERED list. A Fill section is one whose
        // sole full-width widget opted in -- if the condition hid that widget,
        // there is no longer a widget to fill with, and reading the unfiltered
        // list would leave the section in Fill mode around nothing.
        const sectionFill = visibleLayout.length === 1
          && (visibleLayout[0]?.w ?? 0) >= COLS && !!visibleLayout[0]?.config?.fillPage;
        // Framing as a real CSS box wrapping header + body.
        const frameStyle = header.frameStyle ?? 'none';
        const bgColor = header.bgColor ?? 'none';
        const framed = (frameStyle && frameStyle !== 'none') || (bgColor && bgColor !== 'none');
        const selected = editMode && selectedSectionId === sec?.id;
        const boxCls = (framed ? 'p-2 rounded-xl' : '')
          + (FRAME_BORDER_CLS[frameStyle] ? ' ' + FRAME_BORDER_CLS[frameStyle] : '')   // T2304: one map with widget frames
          + (selected ? ' ring-2 ring-[var(--accent)] rounded-xl' : '');  // T80: no extra p-2 on select -- the 5px side gutter comes from the grid (sidePad), identical in designer + live
        const boxStyle = (bgColor && bgColor !== 'none')
          ? { backgroundColor: _bgFn(bgColor) ?? undefined }
          : undefined;

        // T44: the header strip shows when it has content -- a visible/tooltip
        // title, a description, section filters, or buttons. The explicit
        // header.visible toggle is gone; title visibility (set in CommonFields)
        // is the single control. Rules live in sectionHeaderState — shared with
        // the T50 cross-drag hook, which needs the same droppability answer.
        const { showHeader, isCollapsed: baseCollapsed } = sectionHeaderState(sec, collapsedMap);
        if (!editMode && !visibleLayout.length && !showHeader) return null;   // T1930: no 256px 'No widgets' placeholder in Live
        // T1076 'collapse' outcome on the page arm: a render-time override, the
        // same shape the drag path uses (collapsedMap is never written), so a
        // section the reader opens by hand stays open.
        const statCollapsed = !editMode && statVerdicts[sec?.id] === false
          && header.visibleWhenMode === 'collapse';
        // T742: while ANY section is being dragged every body is hidden, so the
        // whole list shrinks to a stack of header bars. Purely visual — the real
        // collapse state (collapsedMap) is untouched and returns on drop.
        const isCollapsed = dragging ? true : (statCollapsed || baseCollapsed);
        // T742: the drag handle is the WHOLE top edge. A pointer-down that lands
        // on a control inside the header (collapse chevron, section-filter
        // dropdown, RecordButtonStrip action) must reach that control instead of
        // arming the drag — same guard the click handler already uses. dnd-kit's
        // a11y `attributes` are deliberately NOT spread here: they would put
        // role="button" on the strip, which the guard's closest() would then
        // match, swallowing every click-to-configure.
        const dragHandle = sortable ? {
          onPointerDown: (e) => {
            if (e.target.closest('button, a, input, select, textarea, [role="button"]')) return;
            sortable.listeners?.onPointerDown?.(e);
          },
        } : null;
        // Section-filter cascade (runtime only): the header owns the curated
        // filter state (T1142) and the section's conditions are applied to every
        // data widget in its body that reads the section's filter table.
        // Disabled in edit mode so it doesn't fight click-to-configure and the
        // designer sees unfiltered data.
        const runtime = !editMode;
        const secReporter = (runtime && onSectionFilters) ? onSectionFilters : null;
        const secResult = sectionFilterResults?.[sec?.id] ?? null;

        return (
          <section data-section-id={sec?.id}
            ref={el => {
              if (sortable) sortable.setNodeRef(el);
              if (!sec?.id) return;
              if (el) secEls.current[sec.id] = el; else delete secEls.current[sec.id];
            }}
            className={boxCls + ' relative group' + (header.print === false ? ' print:hidden' : '') + (cross.awaySecId != null && cross.awaySecId === sec?.id ? ' edablo-cross-away' : '') + (sortable?.isDragging ? ' opacity-40' : '')}
            style={sortable
              ? { ...(boxStyle ?? {}),
                  // The dragged block stays PUT as a faded ghost in its slot;
                  // the thing that tracks the cursor is the pointer-anchored
                  // chip. Applying the drag transform here would move it by the
                  // stale, pre-collapse delta - the visible drift the maintainer hit.
                  transform: sortable.isDragging ? undefined : CSS.Transform.toString(sortable.transform),
                  transition: sortable.transition }
              : (heldFrom >= 0 && idx > heldFrom ? { ...(boxStyle ?? {}), visibility: 'hidden' } : boxStyle)}>
            {/* T50 S3: gap affordance — a hover "+" strip reaching into the gap
                ABOVE this section; click inserts an EMPTY section at this index
                (the bottom "Add section" button still covers the last gap). */}
            {editMode && onAddSection && !dragging && (
              <div className="print:hidden" style={{ position: 'absolute', left: 0, right: 0, top: 0, height: 0, zIndex: 25, overflow: 'visible' }}>
                <InsertZone yPx={-7} onClick={() => onAddSection(idx)} revealed={showBorders} />
              </div>
            )}
            {showBorders && <div className="print:hidden" style={{ position:'absolute', inset:0, border:'1px dashed var(--fg-faint)', borderRadius: framed ? 'calc(0.75rem * var(--radius-factor, 1))' : 'calc(0.5rem * var(--radius-factor, 1))', pointerEvents:'none', zIndex:5 }} />}
            {editMode && <SectionBadges header={header} />}
            {showHeader ? (
              <div
                className={'px-1 min-h-[36px]' + (sortable ? ' edablo-sec-handle' : (editMode ? ' cursor-pointer' : ''))}
                style={sortable ? { cursor: sortable.isDragging ? 'grabbing' : 'grab' } : undefined}
                {...(dragHandle ?? {})}
                onClick={editMode ? (e) => {
                  // A button/dropdown inside the header (e.g. RecordButtonStrip action buttons)
                  // must run its own handler, not open the section config. The chevron/tooltip
                  // buttons already stopPropagation; this guards the rest.
                  if (e.target.closest('button, a, input, select, textarea, [role="button"]')) return;
                  onSelectSection?.(sec?.id);
                } : undefined}
                onContextMenu={editMode ? (e) => openSectionMenu(e, sec?.id, idx) : undefined}
                title={editMode ? (sortable ? 'Click to configure · drag to reorder · right-click for more' : 'Click to configure · right-click to reorder') : undefined}
              >
                <SectionHeader config={header} isCollapsed={isCollapsed} onToggle={collapsible ? (() => toggleCollapse(sec?.id)) : undefined} widgetId={sec?.id} openOnTitle={!editMode}
                  record={recordCtx?.record} tableId={recordCtx?.tableId} rowId={recordCtx?.rowId} layoutId={recordCtx?.layoutId} recordWidgetId={recordCtx ? sec?.id : null}
                  onSectionFilters={secReporter} designPreview={editMode && typeof onSectionFilters === 'function'} />
              </div>
            ) : editMode ? (
              <button
                type="button"
                onClick={() => onSelectSection?.(sec?.id)}
                onContextMenu={(e) => openSectionMenu(e, sec?.id, idx)}
                {...(sortable?.listeners ?? {})}
                className={'w-full flex items-center gap-2 px-2 py-1 mb-1 text-left text-fg-faint hover:text-fg-muted hover:bg-surface-2 rounded-lg border border-dashed border-line transition-colors print:hidden' + (sortable ? ' edablo-sec-handle' : '')}
                style={sortable ? { cursor: sortable.isDragging ? 'grabbing' : 'grab' } : undefined}
                title={sortable ? 'Click to configure · drag to reorder · right-click for more' : 'Click to configure · right-click to reorder'}
              >
                <Settings2 size={14} className="shrink-0" />
                <span className="text-xs truncate">{header.title || (recordCtx ? 'Section' : 'Page section')} — click to configure</span>{/* T2171 */}
              </button>
            ) : null}
            {!isCollapsed && (
              <InterfaceCanvas
                view={{ id: sec?.id ?? ('sec_' + idx), label: '', layout: visibleLayout }}
                editMode={editMode}
                onLayoutSave={(nl) => onSectionLayoutSave?.(sec?.id, nl)}
                onConfigureWidget={(wid) => onConfigureWidget?.(sec?.id, wid)}
                onRemoveWidget={(wid) => onRemoveWidget?.(sec?.id, wid)}
                onDuplicateWidget={(wid) => onDuplicateWidget?.(sec?.id, wid)}
                onEditFieldWidget={onEditFieldWidget}
                onSelect={(editMode && onSelectWidget) ? ((wid) => onSelectWidget(sec?.id, wid)) : undefined}
                multiSelectedIds={multiSelSectionId === sec?.id ? multiSelIds : null}
                onCtrlSelect={(editMode && onToggleMultiSelect) ? ((wid) => onToggleMultiSelect(sec?.id, wid)) : undefined}
                onCopyWidget={(editMode && onCopyWidget) ? ((wid) => onCopyWidget(sec?.id, wid)) : undefined}
                onCopyFormat={(editMode && onCopyFormat) ? ((wid) => onCopyFormat(sec?.id, wid)) : undefined}
                onPasteFormat={(editMode && onPasteFormat) ? ((wid) => onPasteFormat(sec?.id, wid)) : undefined}
                formatClipboardType={formatClipboardType}
                onUpdateWidgetConfig={(wid, cfg) => onUpdateWidgetConfig?.(sec?.id, wid, cfg)}
                onUpdateWidgetViewTypeConfig={(wid, vi, patch) => onUpdateWidgetViewTypeConfig?.(sec?.id, wid, vi, patch)}
                onInsertWidget={(editMode && onInsertWidget) ? ((atY) => onInsertWidget(sec?.id, atY)) : null}
                sectionFilter={runtime ? { header, result: secResult } : null}
                selectedId={selectedWidgetId}
                editViewId={editViewId}
                fullBleed={sectionFill}
                designer={editMode}
                sidePad={sectionFill ? 0 : 5}
                renderWidget={renderWidget}
                bareWidgets={bareWidgets}
                showBorders={showBorders}
                topPad={showHeader ? 2 : 4}
                bottomPad={4}
                crossDrag={cross.enabled ? cross.forSection(sec?.id) : null}
              />
            )}
          </section>
        );
  };

  const sectionNodes = sections.map((sec, idx) => (
    <SectionSlot key={sec?.id ?? idx} id={sec?.id} enabled={dndOn}>
      {(sortable) => renderSection(sec, idx, sortable)}
    </SectionSlot>
  ));

  return (
    <DraftLayoutContext.Provider value={!!recordCtx?.draft}>
    <div ref={rootRef} className="flex flex-col gap-3">
      {/* T998 S3: while the layout is locked, SAY so on the canvas. A Designer
          where nothing moves and nothing explains why is indistinguishable from
          a broken Designer -- and this badge reads the same `layoutLocked` prop
          the gates read, so it doubles as the honest answer to "did the lock
          actually reach the canvas?". print:hidden: it is chrome, not content. */}
      {editMode && layoutLocked && (
        <div className="print:hidden flex items-center gap-1.5 self-start px-2 py-0.5 rounded-lg bg-accent-bg text-accent text-2xs font-medium">
          <Lock size={12} />
          Layout locked
        </div>
      )}
      {dndOn && <style>{SECTION_HANDLE_CSS}</style>}
      {dndOn ? (
        <DndContext
          sensors={dndSensors}
          collisionDetection={pointerRectCollision}
          // Always re-measure: the drag-time collapse changes every section's
          // height in the same commit that starts the drag, so rects captured
          // once at drag start would place the drop zones where the EXPANDED
          // sections used to be.
          measuring={{ droppable: { strategy: MeasuringStrategy.Always } }}
          onDragStart={handleSectionDragStart}
          onDragCancel={() => { travel.finish(); setDragSecId(null); }}
          onDragEnd={handleSectionDragEnd}
        >
          <SortableContext items={sections.map(s => s?.id).filter(Boolean)} strategy={verticalListSortingStrategy}>
            {sectionNodes}
          </SortableContext>
        </DndContext>
      ) : sectionNodes}
      <PointerDragChip pt={dragPt} label={dragSec ? (dragSec.header?.title || 'Section') : null} iconName={dragSec?.header?.titleIcon} />
      {editMode && onAddSection && (
        <button
          type="button"
          onClick={() => onAddSection()}
          className="w-full flex items-center justify-center gap-2 py-2 text-xs text-fg-faint hover:text-fg-muted hover:bg-surface-2 border border-dashed border-line rounded-lg transition-colors print:hidden"
          title="Add a new section"
        >
          <Plus size={14} /> Add section
        </button>
      )}
      {ctxMenu && (
        <SmartPortal anchor={ctxMenu.anchor} placement="bottom-start" onClose={() => setCtxMenu(null)} zIndex={9999}>
          {/* T963/T971: the section context menu joins MenuPrimitives. */}
          <MenuSurface style={{ minWidth: 172 }}>
            <MenuItem icon={ArrowUp} disabled={ctxMenu.idx === 0}
              onClick={() => { const id = ctxMenu.secId; setCtxMenu(null); onMoveSection?.(id, -1); }}>
              Move section up</MenuItem>
            <MenuItem icon={ArrowDown} disabled={ctxMenu.idx === sections.length - 1}
              onClick={() => { const id = ctxMenu.secId; setCtxMenu(null); onMoveSection?.(id, 1); }}>
              Move section down</MenuItem>
            {/* T742: the long-distance pair. Same commit path as the drag
                (onReorderSections), so it produces ONE undo step, not N. */}
            {onReorderSections && (
              <>
                <MenuSeparator />
                <MenuItem icon={ArrowUpToLine} disabled={ctxMenu.idx === 0}
                  onClick={() => { const id = ctxMenu.secId; setCtxMenu(null); moveSectionTo(id, 'top'); }}>
                  Move section to top</MenuItem>
                <MenuItem icon={ArrowDownToLine} disabled={ctxMenu.idx === sections.length - 1}
                  onClick={() => { const id = ctxMenu.secId; setCtxMenu(null); moveSectionTo(id, 'bottom'); }}>
                  Move section to bottom</MenuItem>
              </>
            )}
          </MenuSurface>
        </SmartPortal>
      )}
      {cross.overlay}
    </div>
    </DraftLayoutContext.Provider>
  );
}
