// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useTimerEntries.js (T1478)
 *
 * Every WRITE the timer makes, and the state those writes own.
 *
 * The widget was 637 lines and roughly a third of them were this: start, resume,
 * stop, discard, add by hand, edit the times, correct the note or the link while
 * the clock runs. They are one subject -- a stretch of work becoming a row -- and
 * they were interleaved with fetching, filtering, printing and rendering.
 *
 * The hook OWNS the state rather than receiving setters, which is the opposite of
 * the choice useSchemaThenRows makes, and for the opposite reason: there, the
 * state was read a dozen lines above the fetch, so owning it would have meant
 * reordering hooks. Here the whole block (running, note, linkId, nextMode,
 * manual, busy, now) is declared together, is read nowhere before these
 * functions, and exists ONLY for them. Passing seven setters back and forth would
 * have described the same thing twice.
 *
 * `err` is the ONE exception and it arrives as a setter (T1431): the error banner
 * belongs to the WIDGET, not to the write side. The two fetches in index.jsx can
 * fail too, and they sit above this call, so an error owned here would have been
 * unreachable to them without reordering hooks -- the very thing the paragraph
 * above says to avoid. One channel, written by whatever failed.
 *
 * The per-second tick USED to come along for the same reason -- it moved `now` so
 * a running stretch counted up. T1454 took it back out, and the reason is the
 * mirror image of the one above: `now` is read by exactly one thing (the digits
 * of a clock), but state declared here is state of the widget ROOT, so moving
 * one digit re-rendered the toolbar, the filter bar and the whole day list once
 * a second. The tick now lives in the leaf that draws it (RunningClock.jsx) and
 * this hook hands out `running.startedAt` -- a fact, not a ticking value.
 *
 * That is also why resume/removeEntry/editTimes are the three functions wrapped
 * in useCallback here and the others are not: those three cross into the
 * memoized EntryList, where a fresh identity per render would make React.memo
 * do nothing. The rest are read by the widget's own JSX, which re-renders with
 * them anyway.
 *
 * What stays outside: the row is created on START, not on stop, so an unfinished
 * stretch survives a reload -- and what localStorage remembers is only WHICH row
 * is running (T1376/T1377). That contract is why `running` is seeded from storage
 * here rather than reset to null.
 */
import { useState, useCallback } from 'react';

import { addBrRow, patchBrRecord, deleteBrRow, restoreBrRows } from '../../api/baserow';
import { isoFromHhmm, spanSeconds } from './timerModel';
import { readJSON, writeJSON, removeKey } from '../../utils/storage';
import { useTranslation } from 'react-i18next';   // T1447
import { startLinked } from './startLinked';   // T2742
import { undoStore } from '../../state/undoStore';   // T136: every write registers its inverse

const rid = row => row?.Id ?? row?.id;
// T1478 fix: a LOCAL constant of the old index.jsx, which the split left behind --
// it was not an import, so nothing on any import list pointed at it and no gate
// looked for it. What localStorage remembers per widget is WHICH row is running
// (T1376), so the key has to stay byte-identical or a reload loses the stretch.
const storeKey = wid => 'edablo_timer:' + (wid || 'widget');

export default function useTimerEntries({
  tableId, pageId, wid, startF, endF, durF, noteF, linkF,
  durationUnit, durationValue, linkOpts, linkStart = null, setupIssue, reload, setErr,
}) {
  // T1447: `t` is a DEPENDENCY of every memoized callback that reads it. Leaving it
  // out is not an eslint nag here -- a stale closure would keep serving the language
  // the widget mounted in after the user switches, and nothing tests that.
  const { t } = useTranslation('common');
  const [running, setRunning] = useState(() => { const r = readJSON(storeKey(wid), null); return r && typeof r === 'object' && r.rowId != null ? r : null; });
  // T2742: the boxes describe the stretch on the clock from the first paint, as persist() keeps them.
  const [note, setNote] = useState(() => running?.note || '');
  const [linkId, setLinkId] = useState(() => (running?.linkIds?.length ? String(running.linkIds[0]) : ''));
  // T1377: while a stretch runs the two inputs describe THAT stretch and edit
  // it. `nextMode` is the explicit escape into "I am about to start something
  // else", so the same pair of boxes never means two things at once.
  const [nextMode, setNextMode] = useState(false);
  const [manual, setManual] = useState(null);   // {from, to} while adding by hand
  const [busy, setBusy] = useState(false);
  // T1377: the inputs mirror whatever is on the clock, so opening the page with
  // a stretch already running shows what it is -- and leaving `nextMode` behind
  // on every transition means the boxes never keep describing a stretch that
  // has ended.
  const persist = useCallback((r) => {
    setRunning(r);
    if (r) writeJSON(storeKey(wid), r); else removeKey(storeKey(wid));
    setNote(r?.note || '');
    setLinkId(r?.linkIds?.length ? String(r.linkIds[0]) : '');
    setNextMode(false);
  }, [wid]);

  // T1376: closing a stretch is one write, and three gestures perform it --
  // Stop, starting the next task, and replaying an old entry. It lived inside
  // stop() before, which is why the other two could not have existed without a
  // second copy of the end/duration rules.
  const closeAt = useCallback(async (r, endedAt) => {
    const secs = spanSeconds(r.startedAt, endedAt) ?? 0;
    const patch = {}, revert = {};
    if (endF) { patch[endF.title] = endedAt; revert[endF.title] = null; }
    if (durF) { patch[durF.title] = durationValue(secs, durF.uidt, durationUnit); revert[durF.title] = null; }
    await patchBrRecord(tableId, r.rowId, patch, pageId, wid);
    return { patch, revert };
  }, [endF, durF, durationUnit, tableId, pageId, wid]);

  // T1376: the one path that opens a stretch. `seed` says what to work on --
  // the inputs for the Start button, an existing entry's own note and link when
  // the user replays it from the list. If something is already running it is
  // closed at the SAME instant the new row opens, so the two stretches meet
  // exactly: no gap to explain, no overlap to double-count.
  // T2742: the record one works on moves on with the clock (a task from "To do" to "In work").
  const moveOn = useCallback((ids) => startLinked({ rule: linkStart, linkF, id: ids?.[0], pageId, wid }), [linkStart, linkF, pageId, wid]);

  const startStretch = useCallback(async (seed) => {
    if (setupIssue || busy) return;
    setBusy(true); setErr(null);
    const at = new Date().toISOString();
    const prev = running;
    let closed = null;
    try {
      if (prev) {
        closed = await closeAt(prev, at);
        // The old row is closed the moment the write lands: if the new row then
        // fails, the widget is "stopped", which is true, instead of showing a
        // clock for a stretch the table has already ended.
        persist(null);
      }
      const body = { [startF.title]: at };
      if (noteF && seed.note) body[noteF.title] = seed.note;
      if (linkF && seed.linkIds?.length) body[linkF.title] = seed.linkIds.map(Number);
      const row = await addBrRow(tableId, body, null, pageId, wid);
      const id = rid(row);
      if (id == null) throw new Error(t('timer.noRowId'));
      // One gesture, one undo entry: undoing a switch must put the old stretch
      // back on the clock, not merely delete the new row and leave the old one
      // closed at a time the user never chose.
      undoStore.recordAction(prev ? {
        label: t('timer.undoSwitched'), op: 'row-add',
        undo: async () => { await deleteBrRow(tableId, id, pageId, wid); await patchBrRecord(tableId, prev.rowId, closed.revert, pageId, wid); },
        redo: async () => { await patchBrRecord(tableId, prev.rowId, closed.patch, pageId, wid); await restoreBrRows(tableId, [id]); },
      } : {
        label: t('timer.undoStarted'), op: 'row-add',
        undo: () => deleteBrRow(tableId, id, pageId, wid),
        redo: () => restoreBrRows(tableId, [id]),
      });
      moveOn(seed.linkIds);
      persist({ rowId: id, startedAt: at, note: seed.note || '', linkLabel: seed.linkLabel || '',
                linkIds: (seed.linkIds || []).map(Number) });
      reload();
    } catch (e) {
      setErr(e?.message || t('timer.startFailed'));
    } finally { setBusy(false); }
  }, [setupIssue, busy, running, closeAt, persist, startF, noteF, linkF, tableId, pageId, wid, reload, setErr, moveOn, t]);

  // T1377: change what you are on without stopping the clock. Writes the field
  // the designer mapped and nothing else, registers its inverse, and updates the
  // remembered running record so a reload shows the corrected value rather than
  // the one the stretch opened with.
  const patchRunning = async (field, value, revertValue, patchLocal) => {
    if (!running || !field || busy) return;
    const id = running.rowId;
    try {
      await patchBrRecord(tableId, id, { [field.title]: value }, pageId, wid);
      undoStore.recordAction({
        label: t('timer.undoChanged'), op: 'cell',
        undo: () => patchBrRecord(tableId, id, { [field.title]: revertValue }, pageId, wid),
        redo: () => patchBrRecord(tableId, id, { [field.title]: value }, pageId, wid),
      });
      const next = { ...running, ...patchLocal };
      setRunning(next); writeJSON(storeKey(wid), next);
      reload();
    } catch (e) { setErr(e?.message || t('timer.saveFailed')); }
  };

  const commitRunningNote = () => {
    const v = note.trim();
    if (!noteF || !running || v === (running.note || '')) return;
    patchRunning(noteF, v, running.note || '', { note: v });
  };
  const commitRunningLink = (v) => {
    setLinkId(v ?? '');
    if (!linkF || !running) return;
    const ids = v ? [Number(v)] : [];
    moveOn(ids);
    patchRunning(linkF, ids, running.linkIds || [], {
      linkIds: ids, linkLabel: linkOpts.find(o => o.value === v)?.label || '',
    });
  };

  const start = () => startStretch({
    note: note.trim(),
    linkIds: linkId ? [Number(linkId)] : [],
    linkLabel: linkOpts.find(o => o.value === linkId)?.label || '',
  });
  // T1376: "I am doing that again" -- a NEW stretch carrying the old entry's
  // note and link. The old row is history and is never reopened; its end time
  // is a fact about when that stretch ended.
  const resume = useCallback((e) => startStretch({ note: e.note, linkIds: e.linkIds, linkLabel: e.link }), [startStretch]);

  const stop = async () => {
    if (!running || busy) return;
    setBusy(true); setErr(null);
    try {
      const { patch, revert } = await closeAt(running, new Date().toISOString());
      const id = running.rowId;
      undoStore.recordAction({
        label: t('timer.undoStopped'), op: 'cell',
        undo: () => patchBrRecord(tableId, id, revert, pageId, wid),
        redo: () => patchBrRecord(tableId, id, patch, pageId, wid),
      });
      persist(null); reload();
    } catch (e) {
      // A row deleted under us (404) is not worth keeping a clock for.
      if (e?.status === 404) persist(null);
      setErr(e?.message || t('timer.stopFailed'));
    } finally { setBusy(false); }
  };

  const discard = async () => {
    if (!running || busy) return;
    setBusy(true); setErr(null);
    const id = running.rowId;
    try {
      await deleteBrRow(tableId, id, pageId, wid);
      undoStore.recordAction({
        label: t('timer.undoDiscarded'), op: 'row-delete',
        undo: () => restoreBrRows(tableId, [id]),
        redo: () => deleteBrRow(tableId, id, pageId, wid),
      });
      persist(null); reload();
    } catch (e) {
      if (e?.status === 404) persist(null);
      setErr(e?.message || t('timer.discardFailed'));
    } finally { setBusy(false); }
  };

  // T1376: the trash button used to exist only for the RUNNING stretch, so a
  // mistyped entry could be fixed only by opening the record. Same write and
  // same inverse as discard(); undo restores the row.
  const removeEntry = useCallback(async (id) => {
    if (busy) return;
    setBusy(true); setErr(null);
    try {
      await deleteBrRow(tableId, id, pageId, wid);
      undoStore.recordAction({
        label: t('timer.undoDeleted'), op: 'row-delete',
        undo: () => restoreBrRows(tableId, [id]),
        redo: () => deleteBrRow(tableId, id, pageId, wid),
      });
      if (running && running.rowId === id) persist(null);
      reload();
    } catch (e) {
      if (e?.status === 404) reload();
      setErr(e?.message || t('timer.deleteFailed'));
    } finally { setBusy(false); }
  }, [busy, tableId, pageId, wid, running, persist, reload, setErr, t]);

  // T1377: hours you remembered afterwards. A hand-written stretch is a closed
  // row from the start -- it is never "running", so it cannot collide with the
  // clock or be stopped by a switch.
  const addManual = async () => {
    if (setupIssue || busy || !manual) return;
    const day = new Date().toISOString();
    const fromIso = isoFromHhmm(manual.from, day), toIso = isoFromHhmm(manual.to, day);
    if (!fromIso || !toIso) { setErr(t('timer.typeBothTimes')); return; }
    const secs = spanSeconds(fromIso, toIso);
    // A stretch that ends before it starts is a typo, not a negative duration.
    if (secs == null) { setErr('The end has to come after the start'); return; }
    setBusy(true); setErr(null);
    try {
      const body = { [startF.title]: fromIso };
      if (endF) body[endF.title] = toIso;
      if (durF) body[durF.title] = durationValue(secs, durF.uidt, durationUnit);
      if (noteF && note.trim()) body[noteF.title] = note.trim();
      if (linkF && linkId) body[linkF.title] = [Number(linkId)];
      const row = await addBrRow(tableId, body, null, pageId, wid);
      const id = rid(row);
      if (id == null) throw new Error('Could not add the entry');   // T2140: never record an undo for rowId null
      undoStore.recordAction({
        label: 'Added a time entry', op: 'row-add',
        undo: () => deleteBrRow(tableId, id, pageId, wid),
        redo: () => restoreBrRows(tableId, [id]),
      });
      // the boxes go back to describing whatever is on the clock (or to empty)
      setManual(null);
      if (running) persist(running); else { setNote(''); setLinkId(''); }
      reload();
    } catch (e) { setErr(e?.message || 'Could not add the entry'); }
    finally { setBusy(false); }
  };

  // T1377: correcting the times of a logged stretch. The duration is rewritten
  // with them when the designer mapped one -- leaving it at the old value would
  // make the row disagree with itself.
  const editTimes = useCallback(async (entry, fromHhmm, toHhmm) => {
    if (busy) return;
    const fromIso = isoFromHhmm(fromHhmm, entry.start);
    const toIso = toHhmm ? isoFromHhmm(toHhmm, entry.start) : null;
    if (!fromIso || (toHhmm && !toIso)) { setErr('Type the time as HH:MM'); return; }
    if (toIso && spanSeconds(fromIso, toIso) == null) { setErr('The end has to come after the start'); return; }
    const patch = { [startF.title]: fromIso }, revert = { [startF.title]: entry.start };
    if (endF) { patch[endF.title] = toIso; revert[endF.title] = entry.end ?? null; }
    if (durF) {
      patch[durF.title] = toIso ? durationValue(spanSeconds(fromIso, toIso), durF.uidt, durationUnit) : null;
      revert[durF.title] = entry.seconds != null ? durationValue(entry.seconds, durF.uidt, durationUnit) : null;
    }
    setBusy(true); setErr(null);
    try {
      await patchBrRecord(tableId, entry.id, patch, pageId, wid);
      undoStore.recordAction({
        label: 'Corrected a time entry', op: 'cell',
        undo: () => patchBrRecord(tableId, entry.id, revert, pageId, wid),
        redo: () => patchBrRecord(tableId, entry.id, patch, pageId, wid),
      });
      reload();
    } catch (e) { setErr(e?.message || 'Could not save the times'); }
    finally { setBusy(false); }
  }, [busy, startF, endF, durF, durationUnit, durationValue, tableId, pageId, wid, reload, setErr]);

  return {
    running, note, setNote, linkId, setLinkId, nextMode, setNextMode,
    manual, setManual, busy,
    persist, closeAt, start, resume, stop, discard,
    removeEntry, addManual, editTimes, commitRunningNote, commitRunningLink,
  };
}
