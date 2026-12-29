// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/buttonPress.js -- T2700: a press the SERVER carried out itself (backend/button_press.py).
// The page writes nothing here: it learns WHICH records changed, never the values, and
// can ask for the press to be taken back -- by its id, once, by the same person.
import { apiPost } from '../api/client';
import { invalidateRecord } from '../api/recordCache';
import { notifyRowsStale } from '../state/rowRefresh';
import { undoStore } from '../state/undoStore';

// Many selected rows, or a table with many links, outlast the 15 s default; the
// server finishes the work either way (same reason as RECORD_FORM_SUBMIT_TIMEOUT_MS).
export const PRESS_TIMEOUT_MS = 120_000;

const refresh = (touched) => {
  (touched || []).forEach(({ tableId, rowId }) => invalidateRecord(tableId, rowId));
  if (touched?.length) notifyRowsStale(touched);
};

async function takeBack(pressId, touched) {
  try {
    const res = await apiPost('/api/actions/undo', { pressId }, { timeoutMs: PRESS_TIMEOUT_MS });
    refresh(res?.touched);
  } catch (e) {
    refresh(touched);      // T2715: some of the records may have been put back before it stopped
    // A refusal is final and says why; no answer or a server error may pass.
    const final = e?.status >= 400 && e?.status < 500;
    if (final && e.message) e.undoMessage = e.message;
    if (!final) e.undoRetry = true;
    throw e;
  }
}

/** Shows a press in the open views and puts its one undo step on the stack. */
export function pressWritten(res, label) {
  refresh(res.touched);
  if (res.pressId) undoStore.recordAction({ label, op: 'cell', final: true, undo: () => takeBack(res.pressId, res.touched) });
}
