// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useTimeGrid.js -- T2608: the state of the calendar's hour grid.
//
// ONE SUBJECT: is the hour grid on, what are its entries, who may change them, and the three
// writes a gesture ends in (move, resize, create). The rules are timeGrid.js (pure, tested);
// the gestures and the look are TimeGrid.jsx. This file is the part between: it turns config
// and rows into what the grid draws, and a finished gesture into ONE write and ONE undo entry.
//
// THE DEFAULT IS OFF. `dayLayout` must say 'hours'; every calendar saved before T2608 has no
// such key and draws its day boxes exactly as before. Month, 2 weeks and custom weeks never
// use the grid -- there is no room for hours in a row of weeks.
//
// Writes follow the contract of useCalendarDrag: the row flips at once, the write goes through
// the widget's queue (one at a time), the undo entry is recorded only when the server has
// accepted it, and a refusal puts the old values back and says why. A record the server
// refuses to change (a lock, a role) therefore jumps back; nothing is greyed in advance that
// the server has not said.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { useAuth } from '../../context/AuthContext';
import { canEditByRoles } from '../../utils/roles';
import { showToast } from '../../utils/toast';
import useNarrowViewport from '../../hooks/useNarrowViewport';
import { fieldByAnyId, ymd } from './constants';
import { DRAG_WRITE_TIMEOUT_MS } from './writeQueue';
import { gridSettings, readEntry, hourRange, layoutAllDay, dragRights, movedEntry, resizedEntry, createdRange, writePatch } from './timeGrid';

const HOUR_SCALES = ['day', '3day', 'week', 'custom'];
const FOLD_QUERY = '(min-width: 600px)';
export const TG_HEAD_PX = 34;      // the row of day names
export const TG_ALLDAY_PX = 22;    // one lane of the all-day strip
export const TG_PAD_PX = 8;        // room above the first hour line, so its label is not cut

export default function useTimeGrid({
  config, scale, rows, setRows, schemaMap, tableId, pageId, widgetId,
  allowDragEdit, addActions, createRecordOnDay, addRowOnDay, isBlockedDay, writeQueue, refetchSoft, t, days,
}) {
  const { dayLayout, dateFieldId, endFieldId = null, lengthFieldId = null } = config;
  const on = dayLayout === 'hours' && HOUR_SCALES.includes(scale) && dateFieldId != null;
  const narrow = useNarrowViewport();
  // how many day columns fit: all on a desktop, three on an open foldable (600-767 px), one on a phone
  const [roomy, setRoomy] = useState(() => typeof window === 'undefined' || window.matchMedia(FOLD_QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(FOLD_QUERY), on = (e) => setRoomy(e.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  const fit = !narrow ? Infinity : roomy ? 3 : 1;
  const { user } = useAuth();
  const [allHours, setAllHours] = useState(false);

  const set = useMemo(() => gridSettings(config), [config]);
  const fields = useMemo(() => {
    const endF = endFieldId != null ? fieldByAnyId(schemaMap, endFieldId) || null : null;
    return { startF: fieldByAnyId(schemaMap, dateFieldId) || null, endF,
      // an end field wins over a length field: two answers to "when does it end" is one too many
      lengthF: !endF && lengthFieldId != null ? fieldByAnyId(schemaMap, lengthFieldId) || null : null,
      lengthUnit: set.lengthUnit, defaultLength: set.defaultLength };
  }, [schemaMap, dateFieldId, endFieldId, lengthFieldId, set.lengthUnit, set.defaultLength]);

  const entries = useMemo(() => (on && fields.startF ? (rows || []).map((r) => readEntry(r, fields)).filter(Boolean) : []), [on, rows, fields]);
  const hours = useMemo(() => (allHours ? { first: 0, last: 24 } : hourRange(entries, days, set.first, set.last)), [allHours, entries, days, set.first, set.last]);

  const rights = useMemo(() => {
    const r = dragRights({ allowDragEdit, ...fields, canEdit: (f) => canEditByRoles(f.editRoles, user) });
    // adding needs one of the calendar's own add actions as well: the grid adds nothing the setup did not allow
    return { ...r, create: r.create && !!(addActions?.addRow || addActions?.createRecord) };
  }, [allowDragEdit, fields, user, addActions]);

  const send = useCallback((rowId, patch) => patchBrRecord(tableId, rowId, patch, pageId, widgetId, null, { timeoutMs: DRAG_WRITE_TIMEOUT_MS }),
    [tableId, pageId, widgetId]);

  // One finished gesture on an existing entry: optimistic flip, queued write, undo on success.
  const commit = useCallback((entry, patch, label) => {
    const rowId = entry.id, before = {};
    Object.keys(patch).forEach((k) => { before[k] = entry.row[k] ?? null; });
    if (Object.keys(patch).every((k) => String(before[k] ?? '') === String(patch[k] ?? ''))) return;   // dropped where it was
    const put = (vals) => setRows((prev) => (prev ? prev.map((r) => ((r.Id ?? r.id) === rowId ? { ...r, ...vals } : r)) : prev));
    put(patch);
    const write = writeQueue ? writeQueue.enqueue(rowId, patch, before, send)
      : send(rowId, patch).then(() => ({ superseded: false, before, patch }));
    write.then((done) => {
      if (done.superseded) return;   // a newer gesture on this entry carries the change and its undo
      undoStore.record(Object.keys(done.patch).map((ft) => ({ tableId, rowId, ft, oldVal: done.before[ft] ?? null, newVal: done.patch[ft] })),
        label, { ctx: { pageId, widgetId } });
    }).catch((err) => {
      if (err?.isTimeout) { setTimeout(() => refetchSoft?.(), 20_000); return; }   // T2052: a timeout is not a refusal
      if (err?.writeInfo?.stillPending) return;
      put(err?.writeInfo?.before || before);
      showToast(err?.fieldErrors ? Object.values(err.fieldErrors).join(' ') : (err?.message || t('calendar.loadFailed')));
    });
  }, [setRows, writeQueue, send, tableId, pageId, widgetId, refetchSoft, t]);

  const blocked = useCallback((ms) => {
    if (!isBlockedDay?.(ymd(new Date(ms)))) return false;
    showToast(t('calendar.specialDays.blocked'));
    return true;
  }, [isBlockedDay, t]);

  const move = useCallback((entry, day, minute) => {
    if (!rights.move) return;
    const next = movedEntry(entry, day, minute);
    if (next.start === entry.start || blocked(next.start)) return;
    // an entry without a real end keeps having none: only its start is written
    commit(entry, writePatch(next, entry.hasEnd ? fields : { ...fields, endF: null, lengthF: null }, fields.lengthF ? 'start' : null), 'Move event');
  }, [rights.move, fields, commit, blocked]);

  const resize = useCallback((entry, day, minute) => {
    if (!rights.resize) return;
    commit(entry, writePatch(resizedEntry(entry, day, minute, set.step), fields, 'end'), 'Resize event');
  }, [rights.resize, fields, commit, set.step]);

  const create = useCallback((day, minuteA, minuteB) => {
    if (!rights.create) return;
    const range = createdRange(day, minuteA, minuteB, set.step, set.defaultLength);
    if (blocked(range.start)) return;
    const values = writePatch(range, fields);
    // the form when the setup offers one (the user sees and confirms the record), else the blank row
    if (addActions.createRecord) createRecordOnDay(new Date(range.start), values); else addRowOnDay(new Date(range.start), values);
  }, [rights.create, set.step, set.defaultLength, fields, addActions, createRecordOnDay, addRowOnDay, blocked]);

  // how tall the grid is by itself (day names + all-day strip + hours); the widget reports it
  const naturalPx = useMemo(() => {
    const lanes = layoutAllDay(entries, days).lanes;
    return TG_HEAD_PX + (lanes ? lanes * TG_ALLDAY_PX + 4 : 0) + (hours.last - hours.first) * set.hourPx + TG_PAD_PX * 2
      + ((days?.length || 0) > fit ? 62 : 0);   // the row of round day buttons
  }, [entries, days, hours, set.hourPx, fit]);

  return { on, narrow, fit, naturalPx, set, fields, entries, hours, rights, move, resize, create, allHours, setAllHours };
}
