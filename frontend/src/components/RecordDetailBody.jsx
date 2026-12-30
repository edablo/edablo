// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordDetailBody.jsx
// Shared record-detail BODY — the layered, partially-pinned render of a designed
// record layout, extracted from RecordLayoutModal so the master-detail right
// pane (RecordDetailPane) reuses the EXACT same mechanism instead of a simpler
// custom one. No modal chrome here (no backdrop, no resize handle, no close /
// prev-next bar, no fixed positioning) — the host supplies that.
//
// Layered structure (only the body scrolls):
//   1. RecordSummaryBar  — the "always-on-top" header canvas (layout.headerGrid
//      / headerWidgets), designed in the RecordLayoutDesigner top zone. shrink-0.
//   2. record action buttons (live only)                       — shrink-0
//   3. SectionNav (Details / Included / …)                     — shrink-0
//   4. scrolling content (the main layout grid)                — flex-1 overflow
//
// Edit model (mirrors the modal):
//   - owner editing (real owner, not previewing, layoutId present): the body IS
//     the live layout designer bound to THIS record (click a field → setup on the
//     left, drag / resize, debounced auto-save). Domain-agnostic (T57).
//   - everyone else: read engine; fields flagged editable are click-to-edit.

import {useState, useCallback, useEffect, useRef, useMemo, Suspense } from 'react';
import { useAuth } from '../context/AuthContext';
import { canDesign } from '../utils/roles';
import { EmptyRecordLayout } from './EmptyStates';   // T1752 S5
import { withDraft } from '../state/interfaceView';
import { canEditInterface, permsOf } from '../utils/roles';
import useSeesPerms from '../hooks/useSeesPerms';   // T238 role gate + T697 owner's Live view
import { usePreview } from '../context/PreviewContext';
import RecordLayoutEngine from '../widgets/recordWidgets/RecordLayoutEngine';
import lazyWithReload from '../utils/lazyWithReload';   // T1138
// T1591: designer-only, reached from a READER surface -- lazy so it does not
// ride in the chunk that paints a record for someone who will never edit it.
const RecordLayoutDesigner = lazyWithReload(() => import('./RecordLayoutDesigner'), 'recordlayoutdesigner');
import { RecordModalStackProvider } from '../context/RecordModalStack';
import { apiGet } from '../api/client';
import { useCardSectionJump, layoutSaveMessage } from '../hooks/useCardSectionJump';
import { saveRecordLayoutDesign } from '../api/builder';
import ActionButton from './ActionButton';
import useActions from '../hooks/useActions';
import { showToast } from '../utils/toast';
import { useSectionCollapse, useV3SectionCollapse } from '../hooks/useSectionCollapse';
import { scrollSectionIntoView } from '../utils/scrollSectionIntoView';
import RecordSummaryBar from './RecordSummaryBar';
import SectionNav from './SectionNav';
import RecordViewTabs from './RecordViewTabs';
import useRecordViews from '../hooks/useRecordViews';   // T684
import { layoutHasContent } from '../utils/recordViews';
import { useEngineNavFilter } from '../hooks/useSectionNavReport';   // T1928

export default function RecordDetailBody({
  tableId, rowId, pageId = null, widgetId = null,
  layout, depth = 0, onLoaded = null,
  // T959: fitContent — the body flows at its natural height (no internal
  // scroll; the HOST or the page scrolls) so an Auto-height record-detail
  // WIDGET can grow to fit the layout. Default false keeps the filled
  // (h-full, internally scrolling) behaviour every existing host relies on
  // (modal, master-detail pane, full page). The DESIGN branch ignores it:
  // the embedded designer needs a definite-height canvas, so hosts must give
  // it a filled container regardless (RecordDetailView does).
  fitContent = false,
  // T962: noDesigner -- force the READ engine even for a designer-capable
  // viewer. The pane a linked master-detail view nests inside a record layout
  // must never mount the live auto-saving layout designer (the host layout may
  // itself be under design); T940 parity concerns the END-USER render, which
  // IS the read engine. Default false keeps every existing host (modal,
  // page master-detail pane, record_detail view) exactly as it was.
  noDesigner = false,
  // T248: deep-link target — expand this section and scroll it to the top once
  // the record has rendered (widget Interactions: "Open record details … at
  // section"). Applied ONCE per target; prev/next row nav keeps the user's
  // own scroll position.
  initialSectionId = null,
  // T1020: optional freshness token for the line above. Callers that mount a
  // fresh body per open (RecordHostStack, RecordLayoutModal) leave it null and
  // get the historical once-per-value behaviour; a caller living across jumps
  // (RecordDetailView) bumps it to re-arm the deep-link for a repeat jump to the
  // same section.
  initialSectionKey = null,
  onViewChange = null,   // T684: the tab on screen (null = no tabs), for the host's PDF button
}) {
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  // T63-S2: design mode follows the `designer` capability (View-As ignored), NOT
  // owner-only. A designer designs record layouts on their own tenant domain.
  const editMode = canEditInterface(user, previewMode);
  const sees = useSeesPerms();
  const [loaded, setLoaded] = useState(null);
  const handleLoaded = useCallback((p) => { setLoaded(p); onLoaded?.(p); }, [onLoaded]);
  // No-remount switch (engine perf): during a row switch the engine keeps the
  // PREVIOUS record on screen until the next one lands; its onLoaded payload
  // carries the rowId that record belongs to. Header + record action buttons
  // bind to THAT id, never to the in-flight target rowId prop (no old-record /
  // new-rowId mismatch). Designer path has no payload rowId -> prop fallback.
  const shownRowId = loaded?.rowId ?? rowId;

  // Local layout override so the embedded designer's auto-save reflects
  // immediately. Reset when the host swaps to a different layout (master-detail
  // can change recordLayoutId; the modal never does).
  const [layoutOverride, setLayoutOverride] = useState(null);
  useEffect(() => { setLayoutOverride(null); }, [layout?.layoutId]);
  const effLayout = layoutOverride ?? layout;
  // T44 S10b: a record whose resolved layout has NO content (the synthetic
  // rl_default, or a layout that was emptied) is "unconfigured". Live users see
  // a blocked placeholder instead of the old auto-fields drawer; the owner in
  // edit mode still gets the designer (isDesign below) to build it.
  const hasContent = useMemo(() => layoutHasContent(effLayout), [effLayout]);
  const isDesign = editMode && !!effLayout?.layoutId && !noDesigner;
  // T684: `viewLayout` = the layout cut down to the tab on screen.
  const { tabs, activeId: activeViewId, select: selectView, viewLayout, showSection } = useRecordViews(effLayout, sees, isDesign ? null : onViewChange);

  const handleApply = useCallback(async (layoutId, design) => {
    setLayoutOverride(prev => ({
      ...(prev ?? layout),
      // T44 S6d: sections-mode design carries sections[] (no grid/widgets); legacy
      // design carries grid/widgets. Clear the unused shape so the read path picks
      // the right branch (RecordLayoutEngine keys off layout.sections).
      ...(design.sections
        ? { sections: design.sections, views: design.views, grid: undefined, widgets: undefined }
        : { grid: design.grid, widgets: design.widgets, sections: undefined }),
      headerGrid: design.headerGrid ?? [], headerWidgets: design.headerWidgets ?? {},
    }));
    try {
      const res = await saveRecordLayoutDesign(tableId, layoutId, design);
      const saved = (res?.layouts ?? []).find(l => l.layoutId === layoutId); if (saved) setLayoutOverride(saved);
      window.dispatchEvent(new CustomEvent('edablo:record-layouts-changed', { detail: { tableId } }));
    } catch (e) {
      if (!e?.isDbError) showToast(layoutSaveMessage(e));   // T2196 #5: a stale copy says so
    }
  }, [tableId, layout]);
  const { run: runAction, pendingId } = useActions({ pageId, widgetId });
  const [recordButtons, setRecordButtons] = useState([]);

  const flatLayout = useMemo(() => {
    if (!effLayout?.grid || !effLayout?.widgets) return [];
    return effLayout.grid.map(g => ({
      id: g.i, type: effLayout.widgets[g.i]?.type ?? '', config: effLayout.widgets[g.i]?.config ?? {},
      x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
    }));
  }, [effLayout]);
  const { collapsed, toggle, expand, collapseAll, expandAll, visibleWidgets } = useSectionCollapse(flatLayout);
  // V3 collapse state for sections-based record layouts (T44). `effLayout?.sections ?? []`
  // yields [] for flat layouts so the hook is a no-op there; isSectionsLayout gates usage.
  const { collapsed: v3Collapsed, toggle: v3Toggle, expand: v3Expand, collapseAll: v3CollapseAll, expandAll: v3ExpandAll } = useV3SectionCollapse(viewLayout?.sections ?? []);
  const navSections = useMemo(
    () => flatLayout.filter(w => w.type === 'section_header' && sees(permsOf(w))), [flatLayout, sees]);
  // Sections-based layouts (T44) store nav in layout.sections[].header.title.
  // Lifted here so the nav is PINNED (outside scroll), matching the flat-layout
  // path. RecordLayoutEngine receives hideSectionNav when we're showing it here.
  // T238: the SAME role gate the body applies -- this bar is rendered HERE, not by
  // the engine, so gating only the engine's own list left a chip that scrolled to a
  // section the viewer could not see.
  const isSectionsLayout = Array.isArray(effLayout?.sections);
  const sectionsModeNav = useMemo(() =>
    isSectionsLayout
      ? (viewLayout.sections ?? [])
          .filter(s => sees(s.header))
          .filter(s => String(s.header?.title ?? '').trim() !== '')
          .map(s => ({ id: s.id, config: { title: s.header.title, titleIcon: s.header.titleIcon } }))
      : [],
    [isSectionsLayout, viewLayout?.sections, sees]);
  // Threshold mirrors RecordLayoutEngine (>1 titled sections for sections mode).
  const [shownModeNav, setEngineNavIds] = useEngineNavFilter(sectionsModeNav);   // T1928: minus condition-hidden
  const pinnedNavSections = navSections.length > 0
    ? navSections
    : (shownModeNav.length > 1 ? shownModeNav : []);

  const contentRef = useRef(null);
  // Scope the section lookup to THIS body's own scroll container. A global
  // document.querySelector returns the first matching [data-section-id] in DOM
  // order, which — when this detail is stacked over another record detail using
  // the same layout (identical section ids) — is the record UNDERNEATH. That
  // made the nav tabs scroll the wrong (lower) record.
  const scrollToSection = useCallback((id) => {
    // T248: SectionNav fires onExpand(id) SYNCHRONOUSLY before onNavigate(id),
    // so at call time the collapse map still shows the pre-click state. When the
    // section was collapsed, an immediate scrollIntoView measured the collapsed
    // page (often too short to bring the header to the top at all) — expand
    // landed a frame later and the section sat mid-viewport. Mirror the
    // InterfacePage fix: defer the scroll past the expand render/animation
    // (250ms when it was collapsed, 80ms otherwise).
    const wasCollapsed = showSection(id) || !!(isSectionsLayout ? v3Collapsed[id] : collapsed[id]);
    setTimeout(() => {
      if (contentRef.current) scrollSectionIntoView(contentRef.current, id, { behavior: 'smooth' });
    }, wasCollapsed ? 250 : 80);
  }, [isSectionsLayout, v3Collapsed, collapsed, showSection]);
  useCardSectionJump(contentRef, (id) => { (isSectionsLayout ? v3Expand : expand)(id); scrollToSection(id); });   // T2196 #3

  // Record action buttons. T940 parity: the strip is part of what the END USER
  // sees, so it is NOT gated on who is looking. It used to bail on `editMode`,
  // which cost twice over: a designer-capable viewer lost the buttons even
  // where no designer was on screen at all (a linked master-detail pane forces
  // the read engine, noDesigner/T962), and the designer who CONFIGURED the
  // buttons -- they live in the widget's Buttons tab, not in the record layout
  // -- could not see them without leaving Designer for View-As.
  //
  // Deliberately unlike the pinned header canvas below, which stays `!isDesign`:
  // that header has a replacement on screen (the designer owns its own header
  // zone), so showing both would duplicate it. This strip has no counterpart
  // inside the layout designer, so hiding it in design mode subtracts
  // information instead of avoiding a duplicate. Buttons placed INSIDE the
  // layout (ButtonsWidget / section-header strips) are a different surface and
  // already render in every mode.
  //
  // Clicking one in Designer runs the real action, exactly as a widget action
  // button on the canvas already does; a destructive action guards itself with
  // its own per-button `confirm` (ButtonsTab), which is the same guard the end
  // user gets.
  useEffect(() => {
    if (!pageId || !widgetId) { setRecordButtons([]); return; }
    let alive = true;
    apiGet(withDraft('/api/actions/buttons?pageId=' + encodeURIComponent(pageId) + '&widgetId=' + encodeURIComponent(widgetId) + '&tableId=' + encodeURIComponent(tableId ?? '')))
      .then(d => { if (alive) setRecordButtons(Array.isArray(d?.buttons) ? d.buttons : []); })
      .catch(() => { if (alive) setRecordButtons([]); });
    return () => { alive = false; };
  }, [pageId, widgetId, tableId]);

  // T248: "open at section" deep-link. Once per mount, after the record has
  // rendered: expand the target (idempotent) and scroll it to the top. Fail-open
  // when the section is role-hidden (T238 gate) or gone from the layout — the
  // record just opens at the top, no error.
  // T1020: the guard is keyed by TARGET, not by mount -- see initialSectionKey.
  // A repeat jump to the same section on an already-mounted body arrives with a
  // new key, so the deep-link re-arms; everything else (SWR revalidate handing
  // `loaded` a fresh object, a parent re-render) keeps the same token and stays
  // a no-op, which is what the per-mount flag was protecting.
  const initialSectionDoneRef = useRef(null);
  const initialSectionToken = initialSectionId ? `${initialSectionKey ?? ''}|${initialSectionId}` : null;
  useEffect(() => {
    if (!initialSectionToken || initialSectionDoneRef.current === initialSectionToken || isDesign) return;
    if (!loaded || !effLayout) return;
    initialSectionDoneRef.current = initialSectionToken;
    const ok = isSectionsLayout
      ? (effLayout.sections ?? []).some(s => s?.id === initialSectionId && sees(s.header))
      : flatLayout.some(w => w.id === initialSectionId && w.type === 'section_header' && sees(permsOf(w)));
    if (!ok) return;
    showSection(initialSectionId);
    (isSectionsLayout ? v3Expand : expand)(initialSectionId);
    // One-shot, deliberately NOT cleaned up: a re-run of this effect (loaded is
    // a fresh object after every SWR revalidate) would cancel the pending
    // scroll before it fired. Post-unmount align() no-ops (isConnected guard).
    // Instant align + a settle window instead of one smooth scrollIntoView:
    // async content ABOVE the target keeps loading and shifting it, so a single
    // measured animation landed somewhere slightly different every time.
    setTimeout(() => {
      if (contentRef.current) scrollSectionIntoView(contentRef.current, initialSectionId, { behavior: 'auto', settleMs: 2500 });
    }, 100);
  }, [initialSectionToken, initialSectionId, isDesign, loaded, effLayout, isSectionsLayout, flatLayout, sees, v3Expand, expand, showSection]);

  // T959: fit only ever applies to the READ engine; the designer keeps the
  // filled structure whatever the caller asked for.
  const fit = fitContent && !isDesign;

  return (
    <div className={fit ? "flex flex-col bg-surface" : "h-full flex flex-col overflow-hidden bg-surface"}>
      {/* 1. Pinned header canvas (always-on-top fields). Designer owns its own
            header zone, so this shows live only; an empty one draws nothing (T2396). */}
      {!isDesign && hasContent && (effLayout?.headerGrid?.length ?? 0) > 0 && (
        <div className="flex items-stretch gap-2 px-4 border-b border-line shrink-0 bg-popover overflow-hidden">
          <RecordSummaryBar
            headerGrid={effLayout?.headerGrid ?? []}
            headerWidgets={effLayout?.headerWidgets ?? {}}
            record={loaded?.record}
            schemaMap={loaded?.schemaMap ?? {}}
            tableId={tableId}
            rowId={shownRowId}
            layoutId={effLayout?.layoutId}
          />
        </div>
      )}
      {/* 2. Record action buttons. T940: no mode gate -- the designer sees the
            chrome they configured, and every viewer sees the same strip. */}
      {recordButtons.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 px-5 py-2.5 border-b border-line bg-canvas shrink-0">
          {recordButtons.map((bn) => (
            <ActionButton
              key={bn.buttonId}
              button={bn}
              onRun={runAction}
              pending={pendingId === bn.buttonId}
              context={{ tableId, rowId: shownRowId, recordUuid: loaded?.record?.uuid ?? loaded?.record?.Uuid ?? null, fields: loaded?.record ?? {} }}
            />
          ))}
        </div>
      )}
      {!isDesign && hasContent && <RecordViewTabs tabs={tabs} activeId={activeViewId} onSelect={selectView} contentRef={contentRef} />}
      {/* 3. Section nav (pinned). Covers both legacy flat-grid (section_header
            widgets) and sections-based layouts (T44 sections[]).
            Sections-mode uses collapsedSections={} — no collapse tracking. */}
      {!isDesign && pinnedNavSections.length > 0 && (
        <div className="shrink-0">
          <SectionNav
            sections={pinnedNavSections}
            collapsedSections={isSectionsLayout ? v3Collapsed : collapsed}
            onNavigate={scrollToSection}
            onExpand={isSectionsLayout ? v3Toggle : toggle}
            onCollapseAll={isSectionsLayout ? v3CollapseAll : collapseAll}
            onExpandAll={isSectionsLayout ? v3ExpandAll : expandAll}
          />
        </div>
      )}
      {/* 4. Scrolling body / designer. */}
      <div className={fit ? "relative bg-surface" : "flex-1 relative overflow-hidden bg-surface"}>
        <RecordModalStackProvider value={depth + 1}>
        {isDesign ? (
          <Suspense fallback={null}><RecordLayoutDesigner
            embedded
            autoSave
            tableId={tableId}
            rowId={rowId}
            pageId={pageId}
            widgetId={widgetId}
            layout={effLayout}
            onApply={handleApply}
            onRecordLoaded={handleLoaded}
            initialSectionId={initialSectionId}
            hideClose
          /></Suspense>
        ) : !hasContent ? (
          /* T1752 S5: the sentence was accurate and led nowhere -- it names a
             thing the reader may never have heard of. EmptyRecordLayout adds the
             route for whoever can create one, and tells everyone else who can. */
          <EmptyRecordLayout canFix={canDesign(user)} className={fit ? "" : "absolute inset-0"} />
        ) : (
          <div ref={contentRef} className={fit ? "p-4 print:static" : "absolute inset-0 overflow-y-auto p-4 print:static"}>
              <RecordLayoutEngine
                tableId={tableId}
                rowId={rowId}
                layout={viewLayout}
                pageId={pageId}
                widgetId={widgetId}
                onLoaded={handleLoaded}
                editing={false}
                collapsed={collapsed}
                toggle={toggle}
                collapseAll={collapseAll}
                expandAll={expandAll}
                visibleWidgets={visibleWidgets}
                sectionsCollapsed={isSectionsLayout ? v3Collapsed : undefined}
                onSectionToggle={isSectionsLayout ? v3Toggle : undefined}
                hideSectionNav={isSectionsLayout && sectionsModeNav.length > 1} onNavSections={isSectionsLayout ? setEngineNavIds : null}
              />
          </div>
        )}
        </RecordModalStackProvider>
      </div>
    </div>
  );
}
