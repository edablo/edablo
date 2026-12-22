// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RecordDetailView.jsx
// Record-detail view renderer for multi-view ('data') widgets (E1, S6).
// Renders a designed record layout INLINE bound to a single resolved row -- a
// pinned row or the first row of the view's filter. Plugs into VIEW_RENDERERS
// keyed by view.type='record_detail'; ViewRouter feeds it viewToFlat(shared,view)
// as `config` plus viewNav.
//
// config keys (view.typeConfig + shared, flattened by viewToFlat):
//   tableId, filters (shared); recordSource 'firstOfFilter'|'pinned';
//   pinnedRowId; recordLayoutId (else the table default layout);
//   autoHeight / heightCap (shared useHeightCap keys, Auto default).
//
// T959: the body is the SHARED RecordDetailBody -- the exact mechanism of the
// master-detail pane and the record modal: pinned header canvas
// (RecordSummaryBar) + section nav + read-first click-to-edit fields, and for
// designers the live embedded layout designer. No widget-level Edit toggle --
// editing follows per-field editability, same as everywhere else.
//
// Height: shared useHeightCap (Auto default). Auto -> RecordDetailBody in
// fitContent mode grows to the layout's natural height (the PAGE scrolls);
// Fixed / full-bleed -> a definite-height box, Body scrolls internally. The
// live designer needs a definite canvas, so design mode always gets the
// filled box (a designer-set Fixed cap, else the viewport fill) even under Auto.

import { useState, useEffect, useMemo, useRef, useContext, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { getBrTableData } from '../api/baserow';
import { getRecordLayouts } from '../api/builder';
import { toWhereString } from '../components/FilterControl/utils';
import { resolveLayout, layoutIssueMessage } from '../utils/recordLayouts';
import { usePageSSE } from '../hooks/usePageSSE';
import { useHeightCap, viewportFillCapPx } from './useHeightCap';
import { PageIdContext } from '../context/PageIdContext';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';
import ViewSwitcher from '../components/ViewSwitcher';
import RecordDetailBody from '../components/RecordDetailBody';
import Spinner from '../components/Spinner';
import { peekReveal } from '../utils/revealRow';
import WidgetHeader from '../components/WidgetHeader';   // T2304
import { HEADING_SIZE } from '../utils/textSizes';   // T2304

export default function RecordDetailView({ config = {}, viewNav, actionWidgetId = null, widgetId = null, onHeightChange, fullBleed = false }) {
  const { tableId, filters, recordSource = 'firstOfFilter', pinnedRowId = null, recordLayoutId = null } = config;
  const { title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null } = config;   // T2304
  const hasHeader = (titleMode !== 'off' && !!title) || (descriptionMode !== 'off' && !!description);
  const wId = actionWidgetId || widgetId;
  const pageId = useContext(PageIdContext);
  const whereStr = useMemo(() => toWhereString(filters) || '', [filters]);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { t } = useTranslation('common');
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  // Designer, View-As ignored (T940) -- gates the embedded designer below AND
  // which layout diagnostic a reader gets (T1009 S5).
  const isDesigner = canEditInterface(user, previewMode);

  const [rowId, setRowId] = useState(recordSource === 'pinned' ? pinnedRowId : null);
  const [resolving, setResolving] = useState(recordSource !== 'pinned');
  const [layouts, setLayouts] = useState(null);

  // Resolve the bound row id. pinned uses the configured id; firstOfFilter
  // fetches a single row matching the (developer) filter. No filter at all is
  // VALID (T959): /data orders by the table's row order, so an unfiltered
  // fetch binds the FIRST record of the table -- "first of the list" without
  // requiring a filter.
  useEffect(() => {
    if (recordSource === 'pinned') { setRowId(pinnedRowId); setResolving(false); return; }
    if (!tableId) { setRowId(null); setResolving(false); return; }
    let alive = true; setResolving(true);
    getBrTableData(tableId, 1, '', whereStr, pageId, wId)
      .then(res => {
        if (!alive) return;
        const first = (res?.list ?? [])[0];
        setRowId(first ? (first.Id ?? first.id ?? null) : null);
      })
      .catch(() => { if (alive) setRowId(null); })
      .finally(() => { if (alive) setResolving(false); });
    return () => { alive = false; };
  }, [tableId, whereStr, recordSource, pinnedRowId, pageId, wId]);

  // T1017: the SSE re-resolve is a SEPARATE, SILENT effect -- it must never
  // touch `resolving`. While resolving is true the render below swaps
  // <RecordDetailBody> for <Spinner>, and a different component type in the
  // same slot UNMOUNTS the body: section collapse state (useSectionCollapse is
  // plain useState, no persistence) reset to defaultCollapsed, scroll jumped to
  // the top and every widget inside reloaded. With lastEvent in the effect
  // above's deps that fired on every write anywhere -- to the user it read as
  // "the page refreshes itself whenever I change a value".
  //
  // Two rules, the same ones every other SSE consumer already follows:
  //  * table guard -- without it a write to ANY table on the page re-resolved
  //    this widget. Since T1018 usePageSSE filters per subscriber, so this is
  //    a second line of defence, not the only one.
  //  * identity keep -- returning `prev` when the row did not change means no
  //    state update, hence no re-render at all. Field VALUES are refreshed by
  //    useRecordLiveSync inside the body; this effect only answers "is the
  //    first row of the filter still the same row?".
  useEffect(() => {
    if (recordSource === 'pinned' || !tableId) return;
    if (Number(lastEvent?.table) !== Number(tableId)) return;
    let alive = true;
    getBrTableData(tableId, 1, '', whereStr, pageId, wId)
      .then(res => {
        if (!alive) return;
        const first = (res?.list ?? [])[0];
        const next = first ? (first.Id ?? first.id ?? null) : null;
        setRowId(prev => (String(prev ?? '') === String(next ?? '') ? prev : next));
      })
      .catch(() => {});
    return () => { alive = false; };
  }, [lastEvent]); // eslint-disable-line

  // Layouts for the table (refresh when the designer saves).
  useEffect(() => {
    if (!tableId) { setLayouts([]); return; }
    let alive = true;
    const load = () => getRecordLayouts(tableId)
      .then(r => { if (alive) setLayouts(Array.isArray(r?.layouts) ? r.layouts : []); })
      .catch(() => { if (alive) setLayouts([]); });
    load();
    const h = (e) => { if (String(e.detail?.tableId) === String(tableId)) load(); };
    window.addEventListener('edablo:record-layouts-changed', h);
    return () => { alive = false; window.removeEventListener('edablo:record-layouts-changed', h); };
  }, [tableId]);

  // T1020: a StatTile jump can name a section INSIDE this record (the layout's
  // own sections, invisible to the page-level section scroll). The payload is
  // the T230 reveal handoff, so it is only PEEKED here -- nothing else consumes
  // it and the 30s TTL retires it. Two guards:
  //  * address -- `widgetId` must name THIS widget, otherwise a page holding two
  //    record_detail widgets would scroll both to a section only one of them has.
  //  * one token, one scroll -- the payload ts is carried on as the key, so
  //    RecordDetailBody re-runs its deep-link for a NEW jump (same-page repeat)
  //    and never re-scrolls on an unrelated re-render.
  // Same-page jumps do not remount anything, hence the event listener: the
  // sender fires `edablo:reveal-row` when the target page is already open.
  const [jumpSection, setJumpSection] = useState(null);
  useEffect(() => {
    const attempt = () => {
      const p = peekReveal();
      if (!p?.recordSectionId || !p.widgetId) return;
      if (String(p.widgetId) !== String(wId ?? '')) return;
      setJumpSection(prev => (prev && prev.key === p.ts ? prev : { id: p.recordSectionId, key: p.ts }));
    };
    attempt();
    window.addEventListener('edablo:reveal-row', attempt);
    return () => window.removeEventListener('edablo:reveal-row', attempt);
  }, [wId]);

  const { layout, missing: layoutMissing, unset: layoutUnset } = useMemo(() => resolveLayout(layouts, recordLayoutId), [layouts, recordLayoutId]);

  // T959: shared Auto/Fixed widget height (same hook as list/gallery). Auto by
  // default -- a record layout has a natural height and a fixed cell clips it.
  //
  // MEASUREMENT SHAPE (the "only header renders" bug): the hook re-measures on
  // scroll-area RESIZE and on contentKey change. The outer box here is flex-1
  // of an h-full root -- its size is the CELL's, constant no matter what the
  // record body renders -- so with scrollRef on the box, the engine finishing
  // its async load fired NO trigger: the report stayed at spinner height and
  // the root's overflow-hidden clipped everything below the section nav.
  // scrollRef therefore sits on an INNER, auto-height div that grows with the
  // body (its ResizeObserver fires on every content change); the outer box
  // (boxRef) carries the Fixed/design height cap. loadTick (Body onLoaded)
  // additionally re-triggers on record swaps that don't change the box.
  const rootRef = useRef(null);
  const boxRef = useRef(null);
  const scrollRef = useRef(null);
  const [loadTick, setLoadTick] = useState(0);
  const handleBodyLoaded = useCallback(() => setLoadTick(t => t + 1), []);
  const { scrollCapPx } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef,
    contentKey: `${rowId}|${layout?.layoutId ?? ''}|${loadTick}`,
    ready: layouts !== null && !resolving,
    defaultAuto: true, fullBleed,
  });

  // Design mode mirrors RecordDetailBody's own predicate: the embedded live
  // designer needs a definite-height canvas even when the widget is Auto.
  // T959: that canvas is the VIEWPORT FILL (widget top -> viewport bottom, the
  // same ceiling every full-bleed Auto view uses), not an arbitrary px -- a
  // 600px box under Auto read as "Auto is broken" in the Designer, showing a
  // strip of the layout with an inner scrollbar. Live Auto still fits the
  // full layout (page scroll); a designer-set Fixed cap still wins.
  const isDesign = isDesigner && !!layout?.layoutId;
  const effCap = scrollCapPx != null ? scrollCapPx : (isDesign ? viewportFillCapPx(rootRef.current) : null);
  // A capped box lets the BODY scroll internally -- the outer wrapper never
  // shows a second scrollbar. Uncapped (Auto, read) = fitContent, page scroll.
  // PROBED (T959 debug overlay): the capped box previously kept className
  // flex-1 (flex-basis:0%) alongside style height -- and in a column flexbox
  // FLEX-BASIS WINS over height on the main axis, so the box collapsed to the
  // cell's free space (45px) no matter the computed cap (1147px), closing a
  // self-feeding loop (box=cell -> inner h-full=box -> span=box -> report ->
  // cell). The capped branch therefore pins flex: 0 0 <cap>px.
  const fit = effCap == null;

  return (
    <div ref={rootRef} className="h-full flex flex-col bg-surface rounded-xl overflow-hidden">
      {/* VIEW SWITCHER -- ALWAYS the last element of the toolbar: flush against
          the right edge, nothing may render to its right (T779). Bar only when
          there is something to switch; the record header itself is Body's. */}
      {viewNav && (
        <div className="flex items-center gap-2 px-3 py-2 border-b border-line shrink-0">
          <div className="flex-1" />
          <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
        </div>
      )}
      {/* T2304: the view's own Title & frame title. Record detail had none, so every
          option in that chapter (title, size, alignment) was a dead control here.
          Chrome above the scroll box -- useHeightCap measures it. */}
      {hasHeader && (
        <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
          description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
          align={align} className="px-3 pt-2 pb-1 shrink-0"
          titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
      )}
      <div ref={boxRef} className={fit ? 'flex-1 min-h-0' : 'min-h-0'}
        style={fit ? undefined : { flex: `0 0 ${effCap}px`, height: effCap, maxHeight: effCap, overflowY: 'hidden' }}>
        {/* Measure target: auto-height in fit (grows with the body -> the hook's
            ResizeObserver fires on content changes); h-full in a capped box so
            the filled Body structure gets its definite height. */}
        <div ref={scrollRef} className={fit ? undefined : 'h-full'}>
        {layouts === null || resolving ? (
          <Spinner />
        ) : rowId == null ? (
          <div style={{minHeight:120}} className="h-full flex items-center justify-center text-sm text-fg-muted">{t('viewState.noRecord')}</div>
        ) : (layoutUnset || layoutMissing) ? (
          // T1009 S5: designer-only diagnostics. This widget always has a setup
          // behind it, so either state is a declared intent that cannot be met --
          // the message stays, but a live user is asked to report it instead of
          // being sent to a screen they cannot open. View-As reads as live (T940).
          <div style={{minHeight:120}} className="h-full flex items-center justify-center text-sm text-fg-muted px-6 text-center">{layoutIssueMessage(layoutMissing ? 'deleted' : 'unset', isDesigner, t)}</div>
        ) : !layout ? (
          <div style={{minHeight:120}} className="h-full flex items-center justify-center text-sm text-fg-muted">{t('viewState.noLayoutConfigured')}</div>
        ) : (
          <RecordDetailBody
            tableId={tableId}
            rowId={rowId}
            layout={layout}
            pageId={pageId}
            widgetId={wId}
            fitContent={fit}
            onLoaded={handleBodyLoaded}
            initialSectionId={jumpSection?.id ?? null}
            initialSectionKey={jumpSection?.key ?? null}
          />
        )}
        </div>
      </div>
    </div>
  );
}
