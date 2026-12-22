// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/xlsxParse.js — T72 (Excel file import) + T317 (CSV)
// Thin wrapper over SheetJS (xlsx) plus a small CSV front door (decode +
// delimiter-aware split → one-sheet workbook). Pure, no React. Used by
// ExcelImportModal:
//   S0  — sheet listing + header / row-count readout (this slice).
//   S1+ — the column mapper + per-type coercion build row objects on top of the
//         positional matrix returned here.
// We never hand-roll an .xlsx parser — SheetJS is the single source of parsing.
import * as XLSX from 'xlsx';

// T1226 — resource limits around SheetJS.
//
// `xlsx` 0.20.3 carries a prototype-pollution advisory (GHSA-4r6h-8v6p-xvw6)
// and a ReDoS one (GHSA-5pgg-2g8v-p4x9), and OSV lists NO fixed version, so
// there is nothing to upgrade to. The workbook bytes come from whatever file
// the user picked -- realistically one that arrived by e-mail -- and parsing
// happens in THEIR browser, so they are the one who pays for a malicious file.
// Bounding the work is what is available to us.
//
// The file-size cap alone would not be enough: .xlsx is a ZIP, so a small file
// can declare an enormous grid. Hence the second check, which reads each
// sheet's declared range (`!ref`) WITHOUT materialising any cells.
export const MAX_WORKBOOK_BYTES = 15 * 1024 * 1024;   // compressed input
export const MAX_SHEETS = 64;
export const MAX_TOTAL_CELLS = 2000000;               // summed declared grid

export class WorkbookTooLargeError extends Error {
  constructor(message) { super(message); this.name = 'WorkbookTooLargeError'; }
}

// Declared cell count for one worksheet, from its range header only.
export function declaredCells(ws) {
  const ref = ws && ws['!ref'];
  if (!ref) return 0;
  try {
    const r = XLSX.utils.decode_range(ref);
    const rows = (r.e.r - r.s.r + 1);
    const cols = (r.e.c - r.s.c + 1);
    if (!isFinite(rows) || !isFinite(cols) || rows < 0 || cols < 0) return 0;
    return rows * cols;
  } catch { return 0; }
}

// Read an ArrayBuffer (from FileReader) into a SheetJS workbook.
// cellDates:true → date cells become JS Date objects (S1 coercion → ISO); other
// cell types keep their raw value.
export function readWorkbook(arrayBuffer) {
  const size = arrayBuffer?.byteLength ?? 0;
  if (size > MAX_WORKBOOK_BYTES) {
    throw new WorkbookTooLargeError(
      `This workbook is ${Math.round(size / (1024 * 1024))} MB. The import limit is ` +
      `${Math.round(MAX_WORKBOOK_BYTES / (1024 * 1024))} MB — split it into smaller files.`);
  }
  const wb = XLSX.read(arrayBuffer, { type: 'array', cellDates: true });

  const names = Array.isArray(wb?.SheetNames) ? wb.SheetNames : [];
  if (names.length > MAX_SHEETS) {
    throw new WorkbookTooLargeError(
      `This workbook has ${names.length} sheets. The import limit is ${MAX_SHEETS}.`);
  }
  let cells = 0;
  for (const n of names) {
    cells += declaredCells(wb?.Sheets?.[n]);
    if (cells > MAX_TOTAL_CELLS) {
      throw new WorkbookTooLargeError(
        `This workbook declares more than ${MAX_TOTAL_CELLS.toLocaleString('en-US')} cells, ` +
        `which is past the import limit. Reduce the used range or split the file.`);
    }
  }
  return wb;
}

export function sheetNames(wb) {
  return Array.isArray(wb?.SheetNames) ? wb.SheetNames : [];
}

// Full positional matrix (array of rows, each an array of cells) for one sheet.
//  - header:1   → array-of-arrays (no key inference).
//  - blankrows:true → keep row positions intact so a *configurable* header row
//    (BOMs often carry a title/metadata row above the real header) maps to the
//    correct index.
//  - defval:null → empty cells become null (not dropped) so columns stay aligned.
//  - T2314: raw:true hands back the NUMBER of a numeric cell, so a cell holding 0
//    with number format "000" (shown as 000) or 1.1 formatted "0.00" (1.10) lost
//    its zeros on the way into a text field. The shown text is kept on the side:
//    matrix.formatted = Map("row:col" -> "000"), keyed by matrix indexes, filled
//    ONLY for cells whose shown text is the same number written differently
//    (leading / trailing zeros). Percent, currency and grouped numbers stay raw.
export function readMatrix(wb, sheetName) {
  const ws = wb?.Sheets?.[sheetName];
  if (!ws) return [];
  const matrix = XLSX.utils.sheet_to_json(ws, { header: 1, defval: null, blankrows: true, raw: true });
  matrix.formatted = collectFormattedNumbers(ws);
  return matrix;
}

// Same number, different text: "000" for 0, "001" for 1, "1.10" for 1.1.
export function isSameNumberText(w, v) {
  return typeof w === 'string' && typeof v === 'number' && Number.isFinite(v)
    && /^\d+(\.\d+)?$/.test(w) && w !== String(v) && Number(w) === v;
}

function collectFormattedNumbers(ws) {
  const out = new Map();
  try {
    const ref = ws['!ref'];
    if (!ref) return out;
    const range = XLSX.utils.decode_range(ref);
    for (const addr of Object.keys(ws)) {
      if (addr.charCodeAt(0) === 33) continue;          // "!ref", "!merges", ...
      const cell = ws[addr];
      if (!cell || cell.t !== 'n' || !isSameNumberText(cell.w, cell.v)) continue;
      const rc = XLSX.utils.decode_cell(addr);
      out.set(`${rc.r - range.s.r}:${rc.c - range.s.c}`, cell.w);
    }
  } catch { /* best effort: without it the import behaves as before */ }
  return out;
}

// Normalize a header cell to a display string. Date → ISO date; number → string.
function headerLabel(cell) {
  if (cell == null) return '';
  if (cell instanceof Date) return cell.toISOString().slice(0, 10);
  return String(cell).trim();
}

// A matrix row is "blank" when every cell is null/empty.
export function isBlankRow(row) {
  return !row || !row.some(c => c != null && String(c).trim() !== '');
}

/**
 * Inspect a sheet against a 1-indexed header row.
 * @returns {{
 *   headers: {index:number,label:string}[],  // one entry per column in the header row
 *   headerRow: number,                        // clamped 1-indexed header row used
 *   colCount: number,
 *   dataRowCount: number,                     // non-blank rows strictly below the header
 *   totalRows: number,                        // total rows in the sheet (incl. blanks)
 *   sampleRows: any[][],                       // up to sampleLimit non-blank data rows (S1 preview)
 *   duplicateLabels: string[],                 // header labels that repeat (S1 mapping must disambiguate)
 * }}
 */
export function inspectSheet(wb, sheetName, headerRow = 1, sampleLimit = 5) {
  const matrix    = readMatrix(wb, sheetName);
  const totalRows = matrix.length;
  const hIdx      = Math.max(1, headerRow | 0) - 1;     // 0-indexed header row
  const headerCells = matrix[hIdx] || [];
  const colCount  = headerCells.length;

  const headers = [];
  for (let i = 0; i < colCount; i++) headers.push({ index: i, label: headerLabel(headerCells[i]) });

  // duplicate non-empty labels (case/space-insensitive) — informational for S0, load-bearing for S1.
  const seen = new Map();
  const dupes = new Set();
  for (const h of headers) {
    const k = h.label.toLowerCase().replace(/\s+/g, ' ').trim();
    if (!k) continue;
    if (seen.has(k)) dupes.add(h.label); else seen.set(k, true);
  }

  const dataRows = matrix.slice(hIdx + 1);
  let dataRowCount = 0;
  const sampleRows = [];
  for (const r of dataRows) {
    if (isBlankRow(r)) continue;
    dataRowCount++;
    if (sampleRows.length < sampleLimit) sampleRows.push(r);
  }

  return { headers, headerRow: hIdx + 1, colCount, dataRowCount, totalRows, sampleRows, duplicateLabels: [...dupes] };
}

// ── CSV (T317) ──────────────────────────────────────────────────────────────
// CSV enters the SAME pipeline as .xlsx/.xls by being converted into a regular
// one-sheet SheetJS workbook — inspectSheet / ColumnMapper / coerce / presets /
// preview stay untouched and format-agnostic. We do NOT hand SheetJS the raw
// bytes: (a) Polish Excel saves "CSV (comma delimited)" as Windows-1250 with
// semicolons, and a binary decode would garble the diacritics; (b) the user
// gets an explicit delimiter picker, which SheetJS's read() does not expose.

// Decode CSV bytes to text. A BOM wins; otherwise strict UTF-8 with a
// Windows-1250 fallback (the default encoding of Polish Excel CSV exports).
export function decodeCsvText(arrayBuffer) {
  const b = new Uint8Array(arrayBuffer);
  if (b.length >= 3 && b[0] === 0xEF && b[1] === 0xBB && b[2] === 0xBF) return new TextDecoder('utf-8').decode(b.subarray(3));
  if (b.length >= 2 && b[0] === 0xFF && b[1] === 0xFE) return new TextDecoder('utf-16le').decode(b.subarray(2));
  if (b.length >= 2 && b[0] === 0xFE && b[1] === 0xFF) return new TextDecoder('utf-16be').decode(b.subarray(2));
  try { return new TextDecoder('utf-8', { fatal: true }).decode(b); }
  catch { return new TextDecoder('windows-1250').decode(b); }
}

export const CSV_DELIMS = [',', ';', '\t', '|'];

// Occurrences of `ch` in `line` outside double-quoted spans ("" escapes count
// as quoted content — fine for counting).
function countOutsideQuotes(line, ch) {
  let n = 0, inQ = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === '"') inQ = !inQ;
    else if (!inQ && c === ch) n++;
  }
  return n;
}

// Guess the delimiter from the first non-empty lines. A candidate present on
// EVERY sampled line always beats one that misses lines (a stray comma inside
// a quoted value must not outvote the semicolon structuring every row).
export function detectCsvDelimiter(text, sampleLines = 10) {
  const lines = [];
  for (const l of text.split(/\r\n|\r|\n/)) {
    if (l.trim() === '') continue;
    lines.push(l);
    if (lines.length >= sampleLines) break;
  }
  if (!lines.length) return ',';
  let best = ',', bestScore = -1;
  for (const d of CSV_DELIMS) {
    const counts = lines.map(l => countOutsideQuotes(l, d));
    const min = Math.min(...counts);
    const sum = counts.reduce((a, b) => a + b, 0);
    const score = min > 0 ? 1e9 + min * 1000 + sum : sum;
    if (score > bestScore) { bestScore = score; best = d; }
  }
  return best;
}

// RFC 4180 split: double quotes, "" escapes, CRLF/LF/CR row breaks. Empty
// cells come back as null to match readMatrix's defval:null, so a CSV matrix
// is indistinguishable from an .xlsx one downstream.
export function parseCsvMatrix(text, delim) {
  const rows = [];
  let row = [], cell = '', inQ = false;
  const pushCell = () => { row.push(cell === '' ? null : cell); cell = ''; };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQ) {
      if (c === '"') {
        if (text[i + 1] === '"') { cell += '"'; i++; }
        else inQ = false;
      } else cell += c;
    } else if (c === '"') {
      inQ = true;
    } else if (c === delim) {
      pushCell();
    } else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      pushCell(); rows.push(row); row = [];
    } else {
      cell += c;
    }
  }
  if (cell !== '' || row.length) { pushCell(); rows.push(row); }
  return rows;
}

// Wrap a parsed CSV as a one-sheet workbook. Strings stay strings — numbers
// and dates are coerced later by the mapper, exactly like Excel text cells.
export function csvToWorkbook(text, delim) {
  const ws = XLSX.utils.aoa_to_sheet(parseCsvMatrix(text, delim));
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, 'CSV');
  return wb;
}

// T1226: parse in a worker so the parse can be GIVEN UP ON.
//
// The ReDoS advisory on xlsx 0.20.3 has no fixed version, so a crafted
// workbook can spin inside the parser indefinitely. A synchronous read on the
// main thread cannot be interrupted -- the tab is simply gone. Here the worker
// is terminated when it overruns, which is the only move that actually stops
// the work.
//
// Falls back to the synchronous path when Worker is unavailable (older
// browsers, and the jsdom-less node tests): the limits above still apply, only
// the timeout is lost.
export const PARSE_TIMEOUT_MS = 20000;

export function readWorkbookAsync(arrayBuffer, { timeoutMs = PARSE_TIMEOUT_MS } = {}) {
  if (typeof Worker === 'undefined') {
    return Promise.resolve().then(() => readWorkbook(arrayBuffer));
  }
  return new Promise((resolve, reject) => {
    let worker;
    try {
      worker = new Worker(new URL('./xlsxWorker.js', import.meta.url), { type: 'module' });
    } catch {
      resolve(readWorkbook(arrayBuffer));
      return;
    }
    const timer = setTimeout(() => {
      worker.terminate();
      reject(new WorkbookTooLargeError(
        'This workbook took too long to read and was stopped. It may be corrupt '
        + 'or deliberately malformed — try re-exporting it from Excel.'));
    }, timeoutMs);
    worker.onmessage = (e) => {
      clearTimeout(timer);
      worker.terminate();
      const d = e.data || {};
      if (d.ok) { resolve(d.wb); return; }
      reject(d.tooLarge ? new WorkbookTooLargeError(d.message) : new Error(d.message));
    };
    worker.onerror = (err) => {
      clearTimeout(timer);
      worker.terminate();
      reject(new Error((err && err.message) || 'Could not read this workbook.'));
    };
    worker.postMessage(arrayBuffer);
  });
}
