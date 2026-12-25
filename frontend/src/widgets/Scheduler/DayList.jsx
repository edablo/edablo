// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scheduler/DayList.jsx
/*
 * T2593: one day as a LIST BY HOUR, for a screen too narrow for the board.
 *
 * On a 390px phone the board shows about three hours of the day and a half-hour
 * block is 24px wide, so neither the patient nor the time can be read. The same
 * blocks (after the same filters and colours) stand here under their hour, each
 * with its time, its label and the resource it belongs to. The picker narrows the
 * list to one resource. Which of the two a phone opens with is a setting of the
 * widget ("On a phone"); week and month keep the board.
 *
 * It draws what the board already computed: no fetch, no second rule of what is
 * in the window. Dragging is not offered, because a finger never drags here (T711).
 */
import { useMemo, useState } from 'react';
import SearchableSelect from '../../components/SearchableSelect';
import { hhmm } from '../../utils/timeOfDay';
import { blockTimes } from './dayDates';
import { byHour } from './schedulerMath';

export default function DayList({ board, win, startF, endF, paint, onOpen, t }) {
  const [only, setOnly] = useState('');
  const picked = board.some(r => String(r.key) === only) ? only : '';   // a resource that left the board filters nothing
  const hours = useMemo(() => byHour(board, win, picked), [board, win, picked]);
  return (
    <div data-scheduler-daylist="1">
      <div className="px-2 py-1.5 border-b border-line">
        <SearchableSelect value={picked} onChange={v => setOnly(v ?? '')} title={t('scheduler.resource')}
          options={[{ value: '', label: t('scheduler.allResources') }, ...board.map(r => ({ value: String(r.key), label: r.label }))]} />
      </div>
      {hours.length === 0 && <div className="px-3 py-4 text-sm text-fg-muted">{t('scheduler.nothingToday')}</div>}
      {hours.map(h => (
        <div key={h.at} className="flex border-b border-line">
          <div className="w-14 shrink-0 px-2 py-2.5 text-xs text-fg-muted tabular-nums">{hhmm(h.at)}</div>
          <div className="min-w-0 flex-1 py-1 pr-2 space-y-1">
            {h.blocks.map(b => {
              const style = paint(b.raw);
              return (
                <button key={b.id + ':' + b.key} type="button" data-tap disabled={!onOpen} onClick={() => onOpen?.(b.id)}
                  data-scheduler-block={b.id}
                  className={'w-full min-h-11 text-left rounded-lg border px-2 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent '
                    + (style ? 'border-line text-fg' : 'border-accent/50 bg-accent-tint/25 text-fg')}
                  style={style ?? undefined}>
                  <span className="block text-sm leading-snug break-words">{b.label}</span>
                  <span className="block text-xs leading-snug tabular-nums">{blockTimes(b, startF, endF, hhmm)}{picked ? '' : ' · ' + b.who}</span>
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
