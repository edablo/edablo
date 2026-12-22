// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/MonthGrid.jsx
// T1479 action (4). The weekday header, the day cells and the drag surface.
//
// It reads the GRID context and cannot reach the CHIP one: it renders
// <CalendarChip row=… /> and has no way to find out how a chip is painted. See
// gridContext.jsx -- that absence is the boundary, not an oversight.
//
// What stayed in index.jsx: the toolbar, the filter bar, every portalled popover
// (scale, weekend, day, context menu, delete confirm) and all the state they
// drive. They never belonged to the grid; a "MonthGrid" that also owned the
// widget's menus would be the same monolith under a smaller name.
import { DndContext, DragOverlay, pointerWithin } from '@dnd-kit/core';
import { Plus, FilePlus } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import portal from '../../utils/portal';
import { DayCell } from './chips';
import CalendarChip from './CalendarChip';
import { useCalendarGrid } from './gridContext';
import { categoricalText } from '../../utils/categoricalColors';
import { useTheme } from '../../context/ThemeContext';
import { DAY_ACTION_CLS, ymd, isWknd } from './constants';   // module constants: imported, not passed through a context

export default function MonthGrid() {
  const { t } = useTranslation();
  const isDark = useTheme().theme === 'dark';
  const {
    colTemplate, rowTemplate, visibleHeaders, visibleCells, byDay, maxChips,
    isMonth, cursor, effWeekendMode, todayKey, autoScrolls, rows, canDrop,
    addActions, addRowOnDay, createRecordOnDay, openDayPop, dayMarks, markColor, isBlockedDay,
    sensors, handleDragStart, handleDragEnd, clearDrag, dragRow,
  } = useCalendarGrid();

  return (
    <>
      {/* Weekday header */}
      <div className="grid border-b border-line flex-shrink-0"
        style={{ gridTemplateColumns: colTemplate }}>
        {visibleHeaders.map((w) => (
          <div key={w} className="px-2 py-1 text-2xs font-medium text-fg-faint text-center">{w}</div>
        ))}
      </div>

      {/* Month grid (T273: droppable day cells, draggable chips, hover "+") */}
      <DndContext sensors={sensors} collisionDetection={pointerWithin} onDragStart={handleDragStart} onDragEnd={handleDragEnd} onDragCancel={clearDrag}>
        <div className={'relative grid flex-1 min-h-0 ' + (autoScrolls ? 'overflow-y-auto' : '')}
          style={{ gridTemplateColumns: colTemplate, gridTemplateRows: rowTemplate }}>
          {visibleCells.map((d, i) => {
            const k         = ymd(d);
            // Dimming is a month-grid affordance (out-of-month filler days); a
            // strip's every column is "in scope", so nothing dims there.
            const inMonth   = !isMonth || d.getMonth() === cursor.m;
            const collapsed = effWeekendMode === 'collapse' && isWknd(d);
            const dayEvents = byDay[k] || [];
            const shown     = dayEvents.slice(0, maxChips);   // T274: collapsed cells clip, not drop
            const extra     = dayEvents.length - shown.length;
            // T2050: a special day (holiday from another table) is the cell's
            // BACKGROUND plus a label -- never a chip. The tint is a mix over the
            // surface, so it holds in light and dark alike; 'block' also takes the
            // add actions away (specialDays.js has the rules).
            const marks     = dayMarks[k];
            const markLabel = marks ? marks.filter(Boolean).join(' · ') : '';
            const blocked   = isBlockedDay(k);
            const adds      = blocked ? null : addActions;
            return (
              <DayCell key={i} dropKey={'day:' + k} canDrop={canDrop} blocked={blocked}
                style={marks ? { background: `color-mix(in srgb, ${markColor} 16%, var(--surface))` } : undefined}
                title={markLabel || undefined}
                className={'group/day border-r border-b border-line overflow-hidden flex flex-col '
                  + (inMonth ? 'bg-surface' : 'bg-canvas')
                  + (collapsed ? ' p-0.5' : ' p-1')}>
                <div className={'flex items-center mb-0.5 ' + (collapsed ? 'justify-center' : 'justify-between')}>
                  {/* T302: two independent day actions, told apart by ICON SHAPE
                      only (same colour, no labels -- the maintainer's call): Plus = blank
                      row, FilePlus = open the form with this date pre-filled. */}
                  {!collapsed && ((adds?.addRow || adds?.createRecord) ? (
                    <span className="flex items-center gap-0.5">
                      {adds.addRow && (
                        <button type="button" onClick={() => addRowOnDay(d)} title="Add a row on this day" aria-label="Add a row on this day"
                          className={DAY_ACTION_CLS}>
                          <Plus size={12} />
                        </button>
                      )}
                      {adds.createRecord && (
                        <button type="button" onClick={() => createRecordOnDay(d)} title="Create a record on this day" aria-label="Create a record on this day"
                          className={DAY_ACTION_CLS}>
                          <FilePlus size={12} />
                        </button>
                      )}
                    </span>
                  ) : <span />)}
                  {!collapsed && markLabel && (
                    <span data-special-day className="flex-1 min-w-0 truncate px-1 text-2xs font-medium leading-none" style={{ color: categoricalText(markColor, isDark) }}>{markLabel}</span>
                  )}
                  <span className={'text-2xs leading-none flex items-center justify-center w-5 h-5 rounded-full ' + (k === todayKey ? 'bg-accent text-accent-fg font-semibold' : inMonth ? 'text-fg-2' : 'text-fg-faint')}>
                    {d.getDate()}
                  </span>
                </div>
                {/* T274: a collapsed weekend cell renders the SAME chips as a weekday
                    one -- only clipped by the narrow column, exactly like Airtable.
                    The thumbnail keeps its full width (shrink-0), the label ellipsises
                    down to a letter or two, and the hover title carries the rest. */}
                <div className="flex flex-col gap-0.5 overflow-hidden">
                  {/* T1804 S2: the day key and "is this the first column of the
                      row" go down with the chip. They are the only two things a
                      chip needs to draw a run correctly, and both are GEOMETRY --
                      which is exactly what MonthGrid owns and CalendarChip cannot
                      reach (gridContext.jsx). `visibleHeaders.length` is the
                      column count in BOTH layouts: a month row is one week wide,
                      and a strip gives every cell its own header, so the modulo
                      reduces to "the very first cell" there. */}
                  {shown.map((row, j) => (
                    <CalendarChip key={j} row={row} compact={collapsed} fallbackId={'tmp' + j}
                      dayKey={k} weekStart={visibleHeaders.length > 0 && i % visibleHeaders.length === 0} />
                  ))}
                  {/* T277: the overflow marker is a BUTTON -- it opens the day
                      popover with the full list, keeping T274's compact form in a
                      collapsed column where there is no room for the long label. */}
                  {extra > 0 && (
                    <button type="button" onClick={(e) => openDayPop(e, d)}
                      className={'text-fg-faint rounded-lg hover:text-accent hover:bg-accent-tint/5 transition-colors '
                        + (collapsed ? 'text-2xs leading-none text-center' : 'text-2xs px-1 text-left')}
                      title={collapsed ? t('calendar.eventCount', { count: dayEvents.length }) : t('calendar.showAll')}>
                      {collapsed ? `+${extra}` : t('calendar.moreEvents', { count: extra })}
                    </button>
                  )}
                </div>
              </DayCell>
            );
          })}
          {/* T790: the loading state this widget never had. `rows` has carried a
              `// null = loading` comment at its declaration since day one, but
              nothing ever rendered it -- so a cold load read as an EMPTY calendar
              rather than a loading one. Gated on `rows === null`, which only a
              HARD load produces -- a soft re-centre keeps its rows and must not
              flash this. */}
          {rows === null && (
            <div className="absolute inset-0 z-10 flex items-center justify-center bg-surface text-xs text-fg-faint">
              {t('viewState.loading')}
            </div>
          )}
        </div>
        {/* T283: the overlay MUST portal to <body>. The widget shell carries a
            react-grid-layout transform, and a transformed ancestor re-anchors
            position:fixed -- an inline overlay positioned itself against the
            widget instead of the viewport and the travelling clone rendered
            off-screen, i.e. an invisible drag. */}
        {portal(
          <DragOverlay dropAnimation={null}>
            {dragRow ? <CalendarChip row={dragRow} overlay /> : null}
          </DragOverlay>,
          document.body
        )}
      </DndContext>
    </>
  );
}
