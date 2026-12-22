// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/xlsxWorker.js — T1226. Parses a workbook OFF the main thread.
//
// The point is not tidiness, it is that a synchronous XLSX.read cannot be
// interrupted. xlsx 0.20.3 carries a ReDoS advisory with no fixed version
// upstream, so a crafted workbook can spin inside the parser for as long as it
// likes; on the main thread that is a frozen tab with no way out. In a worker
// the caller can give up and terminate() it, which is the only thing that
// actually STOPS the work rather than relocating it.
//
// Limits are enforced HERE (same module as the main thread uses) so the bytes
// are bounded before the parser sees them, wherever the call came from.
import { readWorkbook, WorkbookTooLargeError } from './xlsxParse';

self.onmessage = (e) => {
  const buf = e.data;
  try {
    const wb = readWorkbook(buf);
    // A parsed workbook is plain data (objects, strings, numbers, Dates), so
    // it survives structured clone. Sending it back beats re-parsing on the
    // main thread, which would undo the whole point.
    self.postMessage({ ok: true, wb });
  } catch (err) {
    // Error classes do not survive the worker boundary, so the KIND travels as
    // a string and the caller rebuilds it.
    self.postMessage({
      ok: false,
      tooLarge: err instanceof WorkbookTooLargeError,
      message: String((err && err.message) || 'Could not read this workbook.'),
    });
  }
};
