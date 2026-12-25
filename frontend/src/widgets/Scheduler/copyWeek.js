// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/copyWeek.js -- T1539
 *
 * "Copy week": take every block the viewer can see in the current window and
 * create the same blocks one week later.
 *
 * WHY THIS AND NOT RECURRING BLOCKS. The ticket's Verify step still asks for
 * recurrence with per-occurrence editing; the maintainer's decision of 2026-09-08 replaced
 * it with this, and the Verify field was corrected by prepend rather than
 * rewritten. Recurrence needs a rule, an expansion, an exception store and an
 * answer for "edit this one or all of them" -- a dispatcher who wants next week
 * to look like this week needs none of that.
 *
 * ⚠ ONE Ctrl+Z UNDOES THE WHOLE WEEK, and that is the reason this file exists
 * separately from the button that calls it. Registering one undo entry per
 * created row would be easy and wrong: the dispatcher performed ONE action, so
 * pressing undo once has to leave the board as it was, not peel rows off one at
 * a time and make them count the clicks. That is why it goes through
 * `undoStore.recordAction` (a single action with its own inverse) and not
 * `undoStore.record` (which is per-cell and would push one entry per field).
 *
 * This module writes, so it is on the T136 allowlist in eslint.config.js -- added
 * in the SAME commit that registers its undoStore action, which is what that
 * allowlist's comment demands. Same shape as Kanban/useKanbanDrop and
 * Calendar/useCalendarWrites: the write moved out of index.jsx together with its
 * inverse, never apart from it.
 */
import { bulkCreateBrRows, bulkDeleteBrRows } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { writeEnd, writeStart } from './dayDates';

export const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/* The rows to create, derived from what is ON SCREEN.
   Blocks are taken from the board, so the copy carries the viewer's filters: you
   duplicate the week you are looking at, not the week the table happens to hold.
   A block mid-drag is skipped -- it is not a booking yet, and its preview
   coordinates are not where it will land. */
export function weekCopyPayloads(blocks, opts) {
  const { startTitle, endTitle = null, startF = null, endF = null, resTitle = null, labelTitle = null,
          isLink = false, unassignedKey = null, shiftMs = WEEK_MS } = opts || {};
  const out = [];
  for (const b of blocks || []) {
    if (b.preview) continue;
    const p = {};
    p[startTitle] = writeStart(b.start + shiftMs, startF);
    if (endTitle) p[endTitle] = writeEnd(b.end + shiftMs, endF);
    if (resTitle) {
      // Unassigned is a REAL lane, not a missing value: copying it forward keeps
      // the backlog of unplanned work instead of silently dropping it.
      const un = b.key === unassignedKey;
      p[resTitle] = un ? (isLink ? [] : null) : (isLink ? [Number(b.key)] : b.key);
    }
    if (labelTitle && b.label != null && b.label !== '') p[labelTitle] = b.label;
    out.push(p);
  }
  return out;
}

/* Create them, and register ONE inverse for the lot.
   `ids` is held in a closure and re-pointed by redo, because a redo creates rows
   with NEW ids -- an undo that deleted the ORIGINAL ids after a redo would delete
   nothing and report success, which is the quiet kind of broken. */
export async function copyWeekRows({ tableId, payloads, pageId = null, widgetId = null,
                                     label = 'Copy week', onChanged = null }) {
  if (!payloads || !payloads.length) return { created: 0 };
  const idsOf = res => (res?.rows ?? res?.created ?? res ?? [])
    .map(r => r?.id ?? r).filter(v => v != null);

  const first = await bulkCreateBrRows(tableId, payloads, pageId, widgetId);
  let ids = idsOf(first);
  if (onChanged) onChanged();

  undoStore.recordAction({
    label,
    op: 'add',
    kind: 'data',
    undo: async () => {
      if (ids.length) await bulkDeleteBrRows(tableId, ids, pageId, widgetId);
      if (onChanged) onChanged();
    },
    redo: async () => {
      const again = await bulkCreateBrRows(tableId, payloads, pageId, widgetId);
      ids = idsOf(again);
      if (onChanged) onChanged();
    },
  });
  return { created: ids.length, unknown: first?.unknown || 0, note: first?.failures?.[0]?.msg };   // T2605: unknown rows come first
}

/* The click handler, assembled where its dependencies are named rather than in
   the widget. Two reasons, and the second is the load-bearing one:
   SchedulerWidget is at its size cap, so twelve lines of orchestration there
   would have cost the feature its seam; and keeping the payload shaping, the
   write, and the inverse in ONE file is what stops a later edit from moving the
   write without the undo -- the failure T136 exists to prevent. */
export function makeCopyWeek(d) {
  return async () => {
    const payloads = weekCopyPayloads((d.board || []).flatMap(r => r.blocks || []), {
      startTitle: d.startF?.title, endTitle: d.endF?.title, startF: d.startF, endF: d.endF, resTitle: d.resF?.title,
      labelTitle: d.labelF?.title, isLink: d.isLink, unassignedKey: d.unassignedKey,
    });
    if (!payloads.length) { d.showToast(d.t('scheduler.copyWeekEmpty')); return; }
    d.setCopying(true);
    try {
      const { created, unknown, note } = await copyWeekRows({
        tableId: d.tableId, payloads, pageId: d.pageId, widgetId: d.wid,
        label: d.t('scheduler.undoCopyWeek'),
      });
      d.showToast(unknown ? note : d.t('scheduler.copyWeekDone', { count: created }));
    } catch (e) {
      d.showToast(e?.message || d.t('scheduler.copyWeekFailed'));
    } finally {
      d.setCopying(false);
    }
  };
}
