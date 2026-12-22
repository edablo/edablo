// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * StopList.jsx (T1478)
 *
 * The ordered list of stops beside the map: drag to reorder, click to show a pin,
 * and the one small button that opens the record.
 *
 * Split out because it was 60 lines of JSX inside an 800-line component that also
 * planned routes and drove Leaflet. Nothing about it is shared -- it is this
 * widget's list -- so it sits next to the widget rather than in components/.
 *
 * The prop list is the moved fragment's free-variable set, computed with espree
 * rather than typed, because a forgotten one here does not crash: the row simply
 * loses its drag handle, or its colour, or its record button, and looks fine.
 */
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { ExternalLink, GripVertical, MapPin } from 'lucide-react';

import { channelBlinkStyle } from '../../components/table/tableHelpers';
import { fmtDistance, fmtDuration } from './routeLinks';
import { useTranslation } from 'react-i18next';   // T1447

// T1372: one draggable stop row. Module-level rather than an inline closure, for
// the reason RolesPage records (T879): a component re-created every render
// remounts, and a remounted useSortable loses its drag mid-gesture. The row body
// arrives as a render prop so it still reads the widget's own closures.
function SortableStopRow({ id, children }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <div ref={setNodeRef} {...attributes}
      style={{ transform: CSS.Transform.toString(transform), transition,
               opacity: isDragging ? 0.4 : 1, position: 'relative', zIndex: isDragging ? 10 : undefined,
               background: isDragging ? 'var(--surface)' : undefined }}>
      {children({ listeners })}
    </div>
  );
}

export default function StopList({
  listed, ordered, orderIndex, activeId, setActiveId, routing,
  canOrder, canOpen, openRecord, paintOf, rowRefs, sensors, handleDragEnd,
}) {
  const { t } = useTranslation('common');   // T1447
  return (
    <>
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
            <SortableContext items={listed.map(x => x.id)} strategy={verticalListSortingStrategy}>
          {listed.map((s) => {
            const n = orderIndex.get(s.id) ?? null;
            // T1372: while a manual order is in flight the old legs belong to the OLD
            // sequence, so showing them would put confident wrong distances on screen.
            const leg = (n && !routing) ? ordered[n - 1]?.leg : null;
            const active = s.id === activeId;
            // T1437: the same painter the pin uses. The ACTIVE row keeps the accent
            // border, because selection has to win over data -- otherwise the answer
            // to "which stop am I on" depends on whether a rule matched it.
            const _p = paintOf(s.row);
            const _rowStyle = (!active && _p && (_p.bgColor || _p.borderColor))
              ? { ...(_p.bgColor ? { backgroundColor: _p.bgColor } : {}),
                  ...(_p.borderColor ? { borderLeftColor: _p.borderColor } : {}),
                  ...(channelBlinkStyle(_p.bg, _p.bgColor, _p.border) ?? {}) }
              : undefined;
            return (
              <SortableStopRow key={s.id} id={s.id}>{({ listeners }) => (
              <div role="button" tabIndex={0}
                ref={el => { if (el) rowRefs.current.set(s.id, el); else rowRefs.current.delete(s.id); }}
                /* T1412 (the maintainer): a click on a stop shows it on the map (pin grows, map flies, T1371 kept) and
                   a pin on the map points at its stop in the list -- neither opens a record. The record opens
                   ONLY from the small icon on the row, shown when the Interactions chapter allows it for the
                   role (T1404). Enter on the row = the map click; the icon is its own focusable button. */
                onClick={() => setActiveId(active ? null : s.id)}
                onKeyDown={e => { if (e.key === 'Enter') setActiveId(active ? null : s.id); }}
                title={t('routeMap.showOnMap')}
                style={_rowStyle}
                className={'flex items-start gap-2 px-2 py-1.5 border-b border-line border-l-2 cursor-pointer ' + (active ? 'border-l-accent text-accent' : (_rowStyle ? '' : 'border-l-transparent hover:bg-surface-2'))}>
                {/* T1372: the grip owns the drag, not the whole row -- the row body already
                    means "show me this stop" and a row that both selects and drags does
                    neither predictably. */}
                {canOrder && (
                  <span {...listeners} data-canvas-interactive title={t('routeMap.dragOrder')}
                    className="mt-0.5 shrink-0 cursor-grab active:cursor-grabbing text-fg-faint hover:text-fg-2"
                    onClick={e => e.stopPropagation()}><GripVertical size={14} /></span>
                )}
                {n
                  ? <span className="mt-0.5 w-5 h-5 shrink-0 rounded-full bg-accent text-accent-fg text-2xs font-semibold flex items-center justify-center tabular-nums">{n}</span>
                  : <MapPin size={14} className="mt-0.5 shrink-0 text-fg-faint" />}
                <div className="min-w-0 flex-1">
                  <div className={'truncate font-medium ' + (active ? '' : 'text-fg')}>{s.label}</div>
                  {s.address && <div className="truncate text-2xs text-fg-faint">{s.address}</div>}
                  {leg && (
                    <div className="text-2xs text-fg-muted tabular-nums">
                      +{fmtDistance(leg.distance_m)}{leg.duration_s != null && ' · ' + fmtDuration(leg.duration_s)}
                    </div>
                  )}
                </div>
                {canOpen && (
                  <button type="button" title={t('routeMap.openRecord')} data-open-record={s.id} data-tap
                    onClick={e => { e.stopPropagation(); openRecord(s); }} onMouseDown={e => e.stopPropagation()}
                    className="mt-0.5 shrink-0 rounded-lg p-1 text-fg-faint hover:text-fg-2 hover:bg-surface">
                    <ExternalLink size={14} />
                  </button>
                )}
              </div>
              )}</SortableStopRow>
            );
          })}
            </SortableContext>
          </DndContext>
    </>
  );
}
