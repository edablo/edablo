// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/TimeGrid.jsx -- T2608: the calendar's hour grid. Days as columns, hours at
// the side, an all-day strip on top, a line for now.
//
// WHAT LIVES WHERE. The rules (where an entry stands, what a drag writes) are timeGrid.js;
// the state and the writes are useTimeGrid.js; this file draws and turns a pointer into
// "this entry, that day, that minute". It reads the SAME two contexts as MonthGrid: how an
// entry is painted (colour, label, open, menu) and where the days sit.
//
// GESTURES -- one primitive (utils/pointerDrag), three modes:
//   move    grab a block; it follows the pointer over days and hours, snapped to the step
//   resize  grab the lower edge; only the end changes
//   create  drag over an empty place; a click alone adds nothing (an accident is not a record)
// A press that never travels is a click and opens the record, as a chip does.
//
// FINGER. A touch must scroll the page, so nothing is lifted on touch-down: the entry (or the
// empty place) has to be HELD for HOLD_MS without moving. Only then does the grid take the
// finger (it stops the scroll with a non-passive touchmove) and the same three modes apply.
// A finger that moves before the hold is a scroll and changes nothing -- T711's rule.
// On a narrow screen one day is shown, chosen from the round day buttons on top.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Plus, FilePlus, UnfoldVertical, FoldVertical } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import startPointerDrag from '../../utils/pointerDrag';
import useEscapeKey from '../../hooks/useEscapeKey';
import { HOLD_MS, MOVE_PX } from '../../utils/longPress';
import { hhmm } from '../../utils/timeOfDay';
import { weekdaysShort } from '../../utils/calendarLabels';
import { categoricalText } from '../../utils/categoricalColors';
import { useTheme } from '../../context/ThemeContext';
import { minuteOfDay, startOfDay, atMinute, dayDiff } from '../../utils/timeMath';
import { useCalendarChip, useCalendarGrid } from './gridContext';
import { DAY_ACTION_CLS, ymd, isWknd } from './constants';
import { layoutDay, layoutAllDay, minuteToPx, pxToMinute, startMinute, movedEntry, resizedEntry, createdRange, spanLabel } from './timeGrid';
import { TG_HEAD_PX, TG_ALLDAY_PX, TG_PAD_PX } from './useTimeGrid';

const ONE_LINE_PX = 30, BLOCK_PAD_PX = 18;   // below this height a block has one line; padding + border + a little air
const GUTTER_PX = 48, GUTTER_NARROW_PX = 40, GRIP_PX = 7, TRAVEL_PX = 4;
// the hour at the side, the way the viewer's own clock writes it ("08" or "8 AM")
const hourLabel = (h) => new Date(2000, 0, 1, h % 24).toLocaleTimeString([], { hour: 'numeric' });

// One block of the hour grid. Dumb: geometry and paint come in, pointer-down goes out.
function Block({ seg, top, height, st, label, time, lift, ghost, canResize, onDown, onCtx, title }) {
  const w = 100 / seg.lanes, oneLine = height < ONE_LINE_PX;
  return (
    <div data-tg-entry={seg.id} title={title} onPointerDown={onDown} onContextMenu={onCtx}
      className={'group/tg absolute overflow-hidden rounded-lg px-1.5 text-2xs leading-tight select-none border border-surface '
        + (lift ? 'z-20 ring-2 ring-accent ' : 'z-10 ') + (ghost ? 'opacity-40 ' : '') + (seg.cutTop ? 'rounded-t-none ' : '') + (seg.cutBottom ? 'rounded-b-none ' : '')}
      style={{ ...st, top, height: Math.max(14, height - 1), left: `calc(${seg.lane * w}% + 1px)`, width: `calc(${w}% - 2px)`,
        touchAction: lift ? 'none' : undefined }}>
      {/* `time` arrives already fitted (fitTime): the whole range, the start alone, or nothing */}
      {oneLine ? (
        <div className="flex gap-1"><span className="truncate min-w-0 font-semibold">{label}</span>{time && <span data-tg-time className="shrink-0 whitespace-nowrap opacity-75">{time}</span>}</div>
      ) : (
        <>
          <div className="truncate font-semibold">{label}</div>
          {time && <div data-tg-time className="whitespace-nowrap overflow-hidden opacity-75">{time}</div>}
        </>
      )}
      {canResize && !seg.cutBottom && (
        <div data-tg-grip className="absolute inset-x-0 bottom-0 cursor-ns-resize flex justify-center items-end" style={{ height: GRIP_PX }}>
          <span className="block w-6 h-0.5 mb-px rounded-full bg-current opacity-0 group-hover/tg:opacity-40" />
        </div>
      )}
    </div>
  );
}

export default function TimeGrid() {
  const { t, i18n } = useTranslation('common');
  const isDark = useTheme().theme === 'dark';
  const { visibleCells, todayKey, dayMarks, markColor, isBlockedDay, addActions, addRowOnDay, createRecordOnDay,
    rows, autoScrolls, cursor, setCursor, tg } = useCalendarGrid();
  const { eventStyle, eventLabel, openRecord, allowOpenRecord, onChipCtxMenu } = useCalendarChip();
  const { set, entries, hours, rights, narrow, fit, allHours, setAllHours } = tg;
  const hourPx = set.hourPx, gutter = narrow ? GUTTER_NARROW_PX : GUTTER_PX;

  // A narrow screen shows as many days as fit (one on a phone, three on an open foldable),
  // starting at the cursor's day when it is among the days of the scale.
  const days = useMemo(() => {
    if (visibleCells.length <= fit) return visibleCells;
    const k = ymd(new Date(cursor.y, cursor.m, cursor.d ?? 1));
    const at = Math.max(0, visibleCells.findIndex((d) => ymd(d) === k));
    return visibleCells.slice(Math.min(at, visibleCells.length - fit), Math.min(at, visibleCells.length - fit) + fit);
  }, [fit, visibleCells, cursor]);
  const dayMs = useMemo(() => days.map((d) => startOfDay(d.getTime())), [days]);
  const columns = useMemo(() => dayMs.map((d) => layoutDay(entries, d)), [entries, dayMs]);
  const strip = useMemo(() => layoutAllDay(entries, dayMs), [entries, dayMs]);
  const colTemplate = `${gutter}px repeat(${days.length}, minmax(0, 1fr))`;
  const bodyPx = (hours.last - hours.first) * hourPx;
  const wd = weekdaysShort(i18n.language);

  // the line for now moves by itself
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 60_000); return () => clearInterval(id); }, []);
  const nowMin = minuteOfDay(now), nowIn = nowMin >= hours.first * 60 && nowMin <= hours.last * 60;

  // --- gestures -------------------------------------------------------------------------
  const plotRef = useRef(null);
  const [drag, setDrag] = useState(null);   // { mode, entry?, col, from, to } -- the live preview
  const dragRef = useRef(null);
  // Escape drops the gesture: through the shared stack, so a layer above keeps its own Escape
  useEscapeKey(() => { const d = dragRef.current; if (d) { d.cancelled = true; d.stop?.(); } }, !!drag);
  // where the pointer is, in grid terms: which day column and which minute (unsnapped px offset)
  const locate = (clientX, clientY) => {
    const cols = plotRef.current ? [...plotRef.current.querySelectorAll('[data-tg-col]')] : [];
    let col = cols.findIndex((c) => { const r = c.getBoundingClientRect(); return clientX >= r.left && clientX < r.right; });
    if (col < 0 && cols.length) col = clientX < cols[0].getBoundingClientRect().left ? 0 : cols.length - 1;
    const top = cols[0] ? cols[0].getBoundingClientRect().top : 0;
    return { col, y: clientY - top };
  };
  const minuteAt = (y) => pxToMinute(y, hours.first, hours.last, hourPx, set.step);

  const begin = (e, mode, entry, col) => {
    if (e.button != null && e.button !== 0) return;
    const touch = e.pointerType === 'touch';
    const can = mode === 'move' ? rights.move : mode === 'resize' ? rights.resize : rights.create;
    const open = () => { if (entry && allowOpenRecord !== false) openRecord(entry.row); };
    if (!can) { if (mode !== 'create') { e.stopPropagation(); startPointerDrag(e, { onEnd: (ev) => { if (ev?.type !== 'pointercancel') open(); } }); } return; }
    e.stopPropagation();
    if (!touch) e.preventDefault();
    const p0 = locate(e.clientX, e.clientY);
    const d = { mode, entry, col, sx: e.clientX, sy: e.clientY, live: !touch, travelled: false,
      // a move keeps the place where the block was grabbed under the pointer, measured from its real
      // start: for the second-day part of an entry that is above the column, on the evening before
      grab: entry && mode === 'move' ? p0.y - minuteToPx(startMinute(entry, dayMs[col]), hours.first, hourPx) : 0,
      lowest: entry && entry.start < dayMs[col] ? -24 * 60 : hours.first * 60,
      a: minuteAt(p0.y) };
    dragRef.current = d;
    const stopScroll = (ev) => ev.preventDefault();
    let hold = null;
    const preview = (x, y) => {
      const p = locate(x, y);
      if (d.mode === 'move') {
        const m = pxToMinute(p.y - d.grab, hours.first, hours.last, hourPx, set.step, d.lowest);
        const next = movedEntry(entry, dayMs[p.col], m);
        d.result = { col: p.col, minute: m };
        setDrag({ mode: 'move', id: entry.id, col: p.col, start: next.start, end: next.end });
      } else if (d.mode === 'resize') {
        const m = minuteAt(p.y);
        const next = resizedEntry(entry, dayMs[d.col], m, set.step);
        d.result = { col: d.col, minute: m };
        setDrag({ mode: 'resize', id: entry.id, col: d.col, start: next.start, end: next.end });
      } else {
        const b = minuteAt(p.y);
        const r = createdRange(dayMs[d.col], d.a, b, set.step, set.step);
        d.result = { a: d.a, b };
        setDrag({ mode: 'create', col: d.col, start: r.start, end: r.end });
      }
    };
    const lift = () => { d.live = true; window.addEventListener('touchmove', stopScroll, { passive: false }); try { navigator.vibrate?.(15); } catch { /* no haptics here */ } preview(d.sx, d.sy); };
    if (touch) hold = setTimeout(() => { hold = null; lift(); }, HOLD_MS);
    d.stop = startPointerDrag(e, {
      onMove: (ev) => {
        const far = Math.abs(ev.clientX - d.sx) > (touch ? MOVE_PX : TRAVEL_PX) || Math.abs(ev.clientY - d.sy) > (touch ? MOVE_PX : TRAVEL_PX);
        if (!d.live) { if (far && hold) { clearTimeout(hold); hold = null; } return; }   // a finger that moves first is a scroll
        if (far) d.travelled = true;
        if (d.travelled) preview(ev.clientX, ev.clientY);
      },
      onEnd: (ev) => {
        if (hold) clearTimeout(hold);
        window.removeEventListener('touchmove', stopScroll);
        dragRef.current = null; setDrag(null);
        if (d.cancelled || ev?.type === 'pointercancel') return;
        if (!d.travelled) { if (!touch || !d.live) open(); return; }
        const r = d.result; if (!r) return;
        if (d.mode === 'move') tg.move(entry, dayMs[r.col], r.minute);
        else if (d.mode === 'resize') tg.resize(entry, dayMs[r.col], r.minute);
        else if (r.a !== r.b) tg.create(dayMs[d.col], r.a, r.b);
      },
    });
  };
  // an all-day entry moves by whole days: only the column under the pointer counts
  const beginAllDay = (e, entry) => {
    if (e.button != null && e.button !== 0) return;
    const open = () => { if (allowOpenRecord !== false) openRecord(entry.row); };
    // a finger only opens: the strip is short, and a hold there would fight the page scroll for little
    if (e.pointerType === 'touch' || !rights.move) { startPointerDrag(e, { onEnd: (ev) => { if (ev?.type !== 'pointercancel') open(); } }); return; }
    e.preventDefault(); e.stopPropagation();
    const c0 = locate(e.clientX, e.clientY).col; let c = c0, travelled = false;
    startPointerDrag(e, {
      onMove: (ev) => { c = locate(ev.clientX, ev.clientY).col; if (c !== c0) travelled = true; if (travelled) setDrag({ mode: 'allday', id: entry.id, shift: c - c0 }); },
      onEnd: (ev) => {
        setDrag(null);
        if (ev?.type === 'pointercancel') return;
        if (!travelled || c === c0) { if (!travelled) open(); return; }
        // by the days between the two columns (not their count: a hidden weekend lies between Friday and Monday)
        tg.move(entry, atMinute(startOfDay(entry.start), dayDiff(dayMs[c0], dayMs[c]) * 24 * 60), 0);
      },
    });
  };

  const timeOf = (s, e) => spanLabel(s, e, hhmm);

  // THE HOURS OF A BLOCK ARE NEVER CUT IN THE MIDDLE. The text is measured against the room
  // the block really has: the whole range when it fits, else the start alone, else no time.
  // In a block of one line the label comes first and the time takes only what is left.
  const probeRef = useRef(null);
  const [room, setRoom] = useState({ col: 0, fonts: 0 });
  useEffect(() => {
    const el = plotRef.current; if (!el) return undefined;
    const read = (fonts) => {
      const c = el.querySelector('[data-tg-col]');
      setRoom((r) => ({ col: c ? c.getBoundingClientRect().width : 0, fonts: r.fonts + (fonts ? 1 : 0) }));
    };
    read(false);
    const ro = new ResizeObserver(() => read(false)); ro.observe(el);
    document.fonts?.ready?.then(() => read(true)).catch(() => {});   // widths measured in the fallback font are wrong
    return () => ro.disconnect();
  }, [days.length]);
  // measured in the page's own text element (same font, size and spacing as a block), once per text
  const textPx = useMemo(() => {
    const seen = new Map();
    return (text, bold) => {
      const el = probeRef.current;
      if (!el) return Infinity;   // not measurable yet: show no time rather than a cut one
      const k = (bold ? 'b' : 'n') + text;
      if (!seen.has(k)) { el.style.fontWeight = bold ? '600' : '400'; el.textContent = text; seen.set(k, el.getBoundingClientRect().width); el.textContent = ''; }
      return seen.get(k);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps -- room.fonts: a new cache when the web font has arrived
  }, [room.fonts]);
  const fitTime = (seg, heightPx, label) => {
    const inner = room.col / seg.lanes - BLOCK_PAD_PX;
    // one line: the label first, but the time may take up to 45% of the line (the label is then shortened, never the time)
    const free = heightPx < ONE_LINE_PX ? Math.max(inner - textPx(label, true), inner * 0.45) - 6 : inner;
    const whole = timeOf(seg.start, seg.end), start = hhmm(seg.start);
    return textPx(whole, false) <= free ? whole : textPx(start, false) <= free ? start : '';
  };
  const hourMarks = []; for (let h = hours.first; h <= hours.last; h++) hourMarks.push(h);

  return (
    <div ref={plotRef} data-time-grid className={'relative flex-1 min-h-0 flex flex-col ' + (autoScrolls ? 'overflow-y-auto' : '')}>
      <span ref={probeRef} aria-hidden className="absolute invisible pointer-events-none whitespace-nowrap text-2xs" />
      {/* the days of the scale as round buttons, when only one of them fits */}
      {visibleCells.length > fit && (
        <div className="grid border-b border-line shrink-0 py-1" style={{ gridTemplateColumns: `repeat(${visibleCells.length}, minmax(0, 1fr))` }}>
          {visibleCells.map((d) => {
            const k = ymd(d), sel = days.some((x) => ymd(x) === k), has = entries.some((x) => x.end > startOfDay(d.getTime()) && x.start < atMinute(d.getTime(), 24 * 60));
            return (
              <button key={k} type="button" data-tg-day={k} onClick={() => setCursor({ y: d.getFullYear(), m: d.getMonth(), d: d.getDate() })}
                className="flex flex-col items-center text-2xs text-fg-faint">
                {wd[(d.getDay() + 6) % 7].slice(0, 1)}
                <span className={'mt-0.5 flex items-center justify-center w-8 h-8 rounded-full text-xs font-semibold '
                  + (sel ? 'bg-accent text-accent-fg' : k === todayKey ? 'text-accent' : 'text-fg-2')}>{d.getDate()}</span>
                <span className={'mt-0.5 w-1 h-1 rounded-full ' + (has ? 'bg-fg-faint' : '')} />
              </button>
            );
          })}
        </div>
      )}

      {/* day names (not on a narrow screen with several days: the buttons above say it) */}
      <div className="grid border-b border-line shrink-0 sticky top-0 z-30 bg-surface" style={{ gridTemplateColumns: colTemplate, minHeight: TG_HEAD_PX }}>
        <button type="button" onClick={() => setAllHours((v) => !v)} title={t(allHours ? 'calendar.timeGrid.workHours' : 'calendar.timeGrid.allHours')}
          aria-label={t(allHours ? 'calendar.timeGrid.workHours' : 'calendar.timeGrid.allHours')} data-tg-all-hours
          className="flex items-center justify-center text-fg-faint hover:text-accent">
          {allHours ? <FoldVertical size={14} /> : <UnfoldVertical size={14} />}
        </button>
        {days.map((d) => {
          const k = ymd(d), marks = dayMarks[k], markLabel = marks ? marks.filter(Boolean).join(' · ') : '';
          const adds = isBlockedDay(k) ? null : addActions;
          return (
            <div key={k} className={'group/day flex items-center justify-center gap-1 px-1 text-2xs font-medium text-fg-faint border-l border-line min-w-0 '
              + (isWknd(d) ? 'bg-canvas' : '')} title={markLabel || undefined}
              style={marks ? { background: `color-mix(in srgb, ${markColor} 16%, var(--surface))` } : undefined}>
              {adds?.addRow && <button type="button" onClick={() => addRowOnDay(d)} title="Add a row on this day" aria-label="Add a row on this day" className={DAY_ACTION_CLS}><Plus size={12} /></button>}
              {adds?.createRecord && <button type="button" onClick={() => createRecordOnDay(d)} title="Create a record on this day" aria-label="Create a record on this day" className={DAY_ACTION_CLS}><FilePlus size={12} /></button>}
              <span className="truncate">{wd[(d.getDay() + 6) % 7]}</span>
              <span className={'shrink-0 flex items-center justify-center w-5 h-5 rounded-full ' + (k === todayKey ? 'bg-accent text-accent-fg font-semibold' : 'text-fg-2')}>{d.getDate()}</span>
              {markLabel && <span data-special-day className="truncate" style={{ color: categoricalText(markColor, isDark) }}>{markLabel}</span>}
            </div>
          );
        })}
      </div>

      {/* all-day strip: only when something stands in it */}
      {strip.lanes > 0 && (
        <div data-tg-allday className="grid border-b border-line shrink-0 relative" style={{ gridTemplateColumns: colTemplate, height: strip.lanes * TG_ALLDAY_PX + 4 }}>
          <div className="text-2xs text-fg-faint text-right pr-1.5 pt-1 leading-none">{t('calendar.timeGrid.allDay')}</div>
          {days.map((d) => <div key={ymd(d)} data-tg-col-allday className="border-l border-line" />)}
          {strip.items.map((it) => {
            const shift = drag?.mode === 'allday' && drag.id === it.id ? drag.shift : 0;
            const col = Math.min(days.length - 1, Math.max(0, it.col + shift));
            return (
              <div key={it.id + ':' + it.col} data-tg-entry={it.id} onPointerDown={(e) => beginAllDay(e, it)} onContextMenu={(e) => onChipCtxMenu(e, it.row)}
                title={eventLabel(it.row)}
                className={'absolute truncate rounded-lg px-1.5 text-2xs font-medium select-none ' + (shift ? 'z-20 ring-2 ring-accent' : '')}
                style={{ ...eventStyle(it.row), top: 2 + it.lane * TG_ALLDAY_PX, height: TG_ALLDAY_PX - 2, lineHeight: (TG_ALLDAY_PX - 2) + 'px',
                  left: `calc(${gutter}px + (100% - ${gutter}px) * ${col / days.length} + 2px)`,
                  width: `calc((100% - ${gutter}px) * ${Math.min(it.span, days.length - col) / days.length} - 4px)` }}>
                {eventLabel(it.row)}
              </div>
            );
          })}
        </div>
      )}

      {/* the hours */}
      <div className="grid relative shrink-0" style={{ gridTemplateColumns: colTemplate, height: bodyPx + TG_PAD_PX * 2 }}>
        <div className="relative" style={{ marginTop: TG_PAD_PX }}>
          {hourMarks.map((h) => (
            <span key={h} className="absolute right-1.5 text-2xs text-fg-faint leading-none whitespace-nowrap -translate-y-1/2" style={{ top: (h - hours.first) * hourPx }}>{hourLabel(h)}</span>
          ))}
          {nowIn && days.some((d) => ymd(d) === todayKey) && (
            <span data-tg-now-label className="absolute right-1 px-0.5 bg-surface text-2xs font-semibold text-danger leading-none whitespace-nowrap -translate-y-1/2" style={{ top: minuteToPx(nowMin, hours.first, hourPx) }}>{hhmm(now).replace(/\s?[AP]M$/i, '')}</span>
          )}
        </div>
        {days.map((d, ci) => {
          const k = ymd(d), isToday = k === todayKey, blocked = isBlockedDay(k);
          const sel = drag && drag.mode !== 'allday' && drag.col === ci ? drag : null;
          return (
            <div key={k} data-tg-col={k} onPointerDown={blocked ? undefined : (e) => begin(e, 'create', null, ci)}
              className={'relative border-l border-line ' + (isToday ? 'bg-accent-tint/5 ' : isWknd(d) ? 'bg-canvas ' : '') + (rights.create && !blocked ? 'cursor-crosshair' : '')}
              style={{ marginTop: TG_PAD_PX, height: bodyPx, ...(dayMarks[k] ? { background: `color-mix(in srgb, ${markColor} 10%, var(--surface))` } : {}) }}>
              {hourMarks.map((h) => (
                <div key={h} className="absolute inset-x-0 border-t border-line pointer-events-none" style={{ top: (h - hours.first) * hourPx, opacity: 0.55 }} />
              ))}
              {hourMarks.slice(0, -1).map((h) => (
                <div key={'h' + h} className="absolute inset-x-0 border-t border-dotted border-line pointer-events-none" style={{ top: (h - hours.first + 0.5) * hourPx, opacity: 0.4 }} />
              ))}
              {columns[ci].map((seg) => {
                const moving = drag && drag.id === seg.id && (drag.mode === 'move' || drag.mode === 'resize');
                const hPx = minuteToPx(seg.to, hours.first, hourPx) - minuteToPx(seg.from, hours.first, hourPx);
                return (
                  <Block key={seg.id + ':' + seg.from} seg={seg} ghost={moving}
                    top={minuteToPx(seg.from, hours.first, hourPx)} height={hPx}
                    st={eventStyle(seg.row)} label={eventLabel(seg.row)} time={fitTime(seg, hPx, eventLabel(seg.row))} title={eventLabel(seg.row) + ' · ' + timeOf(seg.start, seg.end)}
                    canResize={rights.resize}
                    onDown={(e) => begin(e, e.target.closest?.('[data-tg-grip]') || (e.pointerType === 'touch' && rights.resize && e.currentTarget.getBoundingClientRect().bottom - e.clientY < 14) ? 'resize' : 'move', seg, ci)}
                    onCtx={(e) => onChipCtxMenu(e, seg.row)} />
                );
              })}
              {/* the entry in the air, where it would land: a part in every day it touches */}
              {drag && (drag.mode === 'move' || drag.mode === 'resize') && (() => {
                const e = entries.find((x) => x.id === drag.id); if (!e) return null;
                const air = layoutDay([{ id: 'air', start: drag.start, end: drag.end }], dayMs[ci])[0];
                const top = air ? minuteToPx(air.from, hours.first, hourPx) : 0, hPx = air ? ((air.to - air.from) / 60) * hourPx : 0;
                return (
                  <>
                    {air && <Block seg={air} lift top={top} height={hPx}
                      st={eventStyle(e.row)} label={eventLabel(e.row)} time={fitTime(air, hPx, eventLabel(e.row))} />}
                    {drag.col === ci && <div data-tg-badge className="absolute z-30 left-1 px-1.5 py-0.5 rounded-lg bg-fg text-surface text-2xs font-semibold whitespace-nowrap pointer-events-none"
                      style={{ top: Math.max(0, top - 20) }}>{timeOf(drag.start, drag.end)}</div>}
                  </>
                );
              })()}
              {sel && sel.mode === 'create' && (
                <div data-tg-new className="absolute z-20 inset-x-0.5 rounded-lg border border-dashed border-accent bg-accent-tint/10 px-1.5 text-2xs font-semibold text-accent pointer-events-none"
                  style={{ top: minuteToPx(minuteOfDay(sel.start), hours.first, hourPx), height: Math.max(14, ((sel.end - sel.start) / 3600000) * hourPx) }}>
                  {timeOf(sel.start, sel.end)}
                </div>
              )}
              {isToday && nowIn && (
                <div data-tg-now className="absolute inset-x-0 z-20 border-t-2 border-danger pointer-events-none" style={{ top: minuteToPx(nowMin, hours.first, hourPx) }}>
                  <span className="absolute -left-1 -top-[5px] w-2 h-2 rounded-full bg-danger" />
                </div>
              )}
            </div>
          );
        })}
        {rows === null && (
          <div className="absolute inset-0 z-30 flex items-center justify-center bg-surface text-xs text-fg-faint">{t('viewState.loading')}</div>
        )}
      </div>
    </div>
  );
}
