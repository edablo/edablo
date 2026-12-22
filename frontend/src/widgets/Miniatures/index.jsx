// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Miniatures/index.jsx
// "Miniatures" view renderer for multi-view ('data') widgets (U20, Mode 2).
// Renders rows as a VERTICAL STACK of compact cards (one below the other, never
// side-by-side) -- a mini kanban-card per record. Plugs into VIEW_RENDERERS
// keyed by view.type='miniatures'; ViewRouter feeds it viewToFlat(shared,view)
// as `config` plus viewNav. Self-contained on the data side (getBrFields +
// getBrTableData, the same primitives Calendar/useTableData use), so it honors
// scopeRowIds (E1 S7a) when hosted inside the linked record widget and stays
// decoupled from TableGrid.
//
// config keys (from view.typeConfig + shared, flattened by viewToFlat):
//   tableId        - Baserow table id (shared)
//   filters        - developer filter (shared) -> server WHERE
//   cardHeight     - fixed card height in px (default 64)
//   photoFieldId   - Attachment field id rendered as a square photo, or null
//   photoSide      - 'left' | 'right'
//   maxHeight      - 'S'|'M'|'L'|'XL' -> 160|320|480|640 px clamp on the stack
//   lines          - [{ size:'main'|'small', fields:[{fieldId}] }]
//   colorRules     - { background:{conditions,color}, leftBorder:{...} } (reused)
//   title,titleMode- optional heading
//
// Card click -> edablo:open-record (same public API as table / calendar / search).

import useSchemaThenRows from '../../hooks/useSchemaThenRows';   // T1449: schema -> narrowed rows, with the scoping
import { printFieldIds } from '../../utils/printState';   // T1449
import { colorRuleFieldIds } from '../../components/table/tableHelpers';   // T1449
import { useState, useEffect, useMemo, useCallback, useContext, useRef } from 'react';
import { GalleryVertical } from 'lucide-react';
import MiniatureCard from '../../components/MiniatureCard';
import { rowPaint, channelBlinkStyle } from '../../components/table/tableHelpers';
import { toWhereString } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';
import useRowsMinusDeleted from '../../hooks/useRowsMinusDeleted';
import WidgetActionButtons, { hasWidgetActionButtons } from '../../components/WidgetActionButtons';
import { useTheme } from '../../context/ThemeContext';
import { useTranslation } from 'react-i18next';
import useOpenRecord from '../../hooks/useOpenRecord';
import { useHeightCap } from '../useHeightCap';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render
import { toolbarTitleCls } from '../../utils/textSizes';   // T2304: title size / alignment in the toolbar

const CARD_GAP = 6;
import { defaultTitleMode } from '../../utils/titleModeDefaults';

export default function MiniaturesWidget({ config = {}, viewNav, actionWidgetId = null, widgetId = null, onHeightChange, scopeRowIds = null, fullBleed = false, onUnlinkRow = null }) {
  const emitOpenRecord = useOpenRecord();
  const {
    tableId, filters, photoFieldId = null,
    photoSide = 'left', lines, colorRules = EMPTY_OBJECT,
    title, titleMode = defaultTitleMode('miniatures'), headingSize, align = 'left', allowEnlarge = true, recordLayoutId = null, recordSectionId = null,
    buttons = [],   // T787: header action buttons, same as every other page widget
    slot1FieldId = null, slot2Fields = null,
  } = config;
  const cardHeight = 64;

  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { t } = useTranslation('common');

  const [schemaMap, setSchemaMap] = useState({});
  const [rawRows, setRows] = useState(null);
  // T798: a record deleted by an action button leaves the strip immediately
  // instead of waiting for the SSE echo. Read-time filter -- setRows and the
  // refetch keep seeing the untouched list.
  const rows = useRowsMinusDeleted(tableId, rawRows);
  const [err, setErr] = useState(null);
  const rootRef = useRef(null);
  const scrollRef = useRef(null);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const whereStr = useMemo(() => toWhereString(filters), [JSON.stringify(filters || {})]);

  // E1 S7a: optional scopeRowIds restricts the fetch to the host record links.
  const _scoped = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowIdsParam = _scoped ? scopeRowIds.filter((v) => v != null).join(',') : '';

  // T1449: the columns this widget reads -- the photo, every field placed on a
  // card line or slot, and the columns the colour rules test. cardFieldIds is
  // the same helper the print state uses, fed the same def shape the card
  // component gets below, so screen and paper cannot disagree about the list.
  const wantFieldIds = useMemo(
    () => printFieldIds({ photoFieldId, lines, slot1FieldId, slot2Fields },
                        [...colorRuleFieldIds(colorRules),
                         colorRules?.backgroundField, colorRules?.leftBorderField]),
    [photoFieldId, lines, slot1FieldId, slot2Fields, colorRules]);

  // T1449: schema first, then rows narrowed BY it -- the shape Tree, Scheduler
  // and Matrix already share (T1474). `rowIds` and `scopeEmpty` travel with it on
  // purpose: without them a linked host with nothing linked would fetch the WHOLE
  // table and render perfectly, showing the wrong rows.
  const reload = useSchemaThenRows({
    tableId, pageId, wid: actionWidgetId || widgetId,
    wantFieldIds, where: whereStr, lastEvent,
    rowIds: rowIdsParam, scopeEmpty: _scopeEmpty,
    setSchema: sch => setSchemaMap(Object.fromEntries(sch.map(f => [f.id, f]))),
    setRows, setErr, errText: 'Failed to load',
  });

  useEffect(() => { reload(); }, [reload]);

  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) reload();
  }, [lastEvent]);


  // Default to one main line with the primary field when nothing is configured.
  const effectiveLines = useMemo(() => {
    const ls = Array.isArray(lines) ? lines.filter((l) => l && Array.isArray(l.fields) && l.fields.length) : [];
    if (ls.length) return ls;
    const primary = Object.values(schemaMap).find((f) => f.primary);
    return primary ? [{ size: 'main', fields: [{ fieldId: primary.id }] }] : [];
  }, [lines, schemaMap]);

  // Card background / left-border from the reused color-rules system (hex colors).
  const cardStyle = useCallback((row) => {
    const out = {};
    // T276: rules first, then colorRules.<channel>Field (single-select fallback);
    // fromField hues are the final chip color, rule hues keep the pastel mix.
    const { bg: _bg, border: _bd, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, row, schemaMap, _isDark);
    if (_bg) Object.assign(out, { background: _bgColor }, _ink);
    if (_bd) out.borderLeft = '3px solid ' + _bd.hue;
    Object.assign(out, channelBlinkStyle(_bg, out.background, _bd) ?? {});
    return out;
  }, [colorRules, schemaMap, _isDark]);

  // T1808 (decyzja opiekuna projektu 2026-09-26): Miniatures join the T1464 contract -- a card
  // opens only through its OWN pinned layout, and with none it is not offered as
  // clickable. It used to emit with no layoutId and let the host resolve one from
  // the widgetId, so a card opened SOMETHING the designer never chose.
  const canOpen = !!recordLayoutId, clickable = !!allowEnlarge && canOpen;
  const openRecord = useCallback((row) => {
    const rowId = row?.Id ?? row?.id;
    if (rowId == null) return;
    if (!canOpen) return;
    emitOpenRecord({ tableId, rowId, pageId, widgetId: actionWidgetId || widgetId, layoutId: recordLayoutId ?? undefined, sectionId: recordSectionId ?? undefined });
  }, [tableId, pageId, actionWidgetId, widgetId, recordLayoutId, recordSectionId, canOpen, emitOpenRecord]);

  const hasToolbar = (viewNav && viewNav.canSwitch) || (title && titleMode !== 'off') || hasWidgetActionButtons(buttons);

  // T80 S5: shared Auto/Fixed height cap (measures the card stack + chrome,
  // reports the widget grid height, returns the scroll-area px cap).
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef,
    contentKey: rows?.length ?? 0, ready: rows != null, fullBleed,
  });

  if (!tableId) {
    return <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">Select a data source.</div>;
  }

  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden">
      {hasToolbar && (
        <div data-toolbar className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0">
          {title && titleMode !== 'off' && (
            <span className={'font-semibold text-fg-2 truncate flex items-center gap-1 ' + toolbarTitleCls(headingSize, align, 'text-xs')}><GalleryVertical size={12} className="shrink-0 text-fg-muted" />{title}</span>
          )}
          <div className="ml-auto flex items-center gap-1.5">
            {err && <span className="text-2xs text-red-500">{err}</span>}
            {/* T787: buttons LEFT of the view picker (the picker owns the far
                right edge on every toolbar -- T779). */}
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
            {viewNav && viewNav.canSwitch && (
              <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
            )}
          </div>
        </div>
      )}
      <div ref={scrollRef} className="flex-1 min-h-0 px-2 py-1" style={{ maxHeight: scrollCapPx, overflowY }}>
        {rows == null ? (
          <ViewState>{t('viewState.loading')}</ViewState>
        ) : rows.length === 0 ? (
          <ViewState>{t('viewState.noRecords')}</ViewState>
        ) : (
          <div className="flex flex-col" style={{ gap: CARD_GAP }}>
            {rows.map((row, ri) => {
              const st = cardStyle(row);
              return (
                <MiniatureCard key={row.Id ?? row.id ?? ri}
                  as={clickable ? 'button' : 'div'}
                  def={{ photoFieldId, photoSide, cardHeight, lines: effectiveLines, slot1FieldId, slot2Fields }}
                  row={row} schemaMap={schemaMap}
                  onClick={clickable ? () => openRecord(row) : undefined}
                  onUnlink={(onUnlinkRow && (row.Id ?? row.id) != null) ? () => onUnlinkRow(row.Id ?? row.id) : undefined}
                  className={(clickable ? 'hover:border-accent/60 hover:shadow-sm cursor-pointer ' : 'cursor-default ') + 'transition-all'}
                  style={st} />
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
