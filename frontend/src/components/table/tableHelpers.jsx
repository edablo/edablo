// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/tableHelpers.jsx
// Pure presentational/util helpers extracted from TableGrid.jsx (S7 slice 1).
// No closure over component state - safe, reusable module.
import { Lock, LockOpen, Maximize2, ExternalLink } from 'lucide-react';
import { brHex, textOnBg, fmtNumber, numFmtFromSchema, fmtDuration, fmtLinked } from './columnHelpers';
import { evalNode as _evalNode, conditionFieldIds } from '../../utils/conditionEval';
import { categoricalTone } from '../../utils/categoricalColors';
import { rowBgColor, inkOnPaint } from '../../utils/chipColors';   // T1474: rowPaint mixes here now, so the mix rule has one home



export const PX_MAP = { 0: 30, 1: 52, 2: 74, 4: 96, 6: 140 };

// T1389: what "no row height saved" means, in ONE place, plus the px lookup that
// honours it. Before this the answer was given in four -- constants.js seeds 0
// (XS) into every new typeConfig, while Table/index.jsx and TableGrid.jsx each
// destructured a default of ONE (S) and RawViewConfig painted that as the
// selected step, and
// two more sites fell back to a bare `?? 40` px, a height NO ladder step
// produces (the ladder is 30/52/74/96/140). So a keyless view rendered at S,
// was described as S by the config panel, was sized as 40px by the height
// calculator, and would have been saved as XS the moment anyone touched it.
// the maintainer's decision (2026-09-05): unset means XS, the value the seed already
// writes and the only one any saved view actually carries -- measured across
// both tenants, 67 explicit zeros and not one explicit 1.
// NUMERIC ON PURPOSE: the timeline view has its own S/M/L scale and its own
// 'M' default (TimelineDisplayCfg); a string here belongs to that widget, not
// this ladder, so it is not coerced -- it falls to the default like any other
// value the table cannot express.
export const ROW_HEIGHT_DEFAULT = 0;   // XS, 1 line

export function rowHeightPx(rowHeight) {
  return PX_MAP[rowHeight] ?? PX_MAP[ROW_HEIGHT_DEFAULT];
}

// T988 S3: ctrl / cmd / shift + click means "just put the cell cursor here" — open
// no editor, no picker, no modal, and change no value. Every cell-level click
// handler in the grid asks this first.
//
// It lives here, as one exported test, because the first cut of the guard was
// copy-pasted into the handlers that were easy to find and the linked-record cell
// (which opens its picker from LinkedRecordPicker's own div, not from EditableCell)
// was missed — the picker kept opening on ctrl+click after the rest already behaved.
// One list; a new cell type imports the test instead of re-deriving it.
// cmd is in here because on macOS ctrl+click is the system right-click and may not
// deliver a plain click at all.
export const isCursorOnlyClick = e => !!e && (e.ctrlKey || e.metaKey || e.shiftKey);

// —— Cell box (T982) ——————————————————————————————————
// THE definition of vertical alignment for grid body cells: every cell starts at
// the TOP edge with one shared inset. Before T982 this was nine independent
// alignItems:'center' literals across seven files, so a linked-record chip sat in
// the middle of a 140px row while the header above it was already top-aligned.
// Do not reintroduce a per-cell-type variant - pass overrides through `extra`.
// The inset is 4 because longText/RichText already used '4px 10px' and the
// multiline clamp maths keys off rowPx - 8 (T980); changing it breaks that.
export const CELL_INSET_Y = 4;
export const CELL_PAD     = `${CELL_INSET_Y}px 10px`;
export const cellBox = (extra = {}) => ({
  padding: CELL_PAD, display: 'flex', alignItems: 'flex-start', ...extra,
});

export const parseDuration = s => {
  if (s == null || s === '' || s === '—') return null;
  const t = String(s).trim();
  const m = t.match(/^(-?)(\d+):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?$/);
  if (m) {
    const sign = m[1] ? -1 : 1;
    return sign * (parseInt(m[2]) * 3600 + parseInt(m[3]) * 60 + (m[4] ? parseInt(m[4]) : 0));
  }
  const n = Number(t);
  return isNaN(n) ? null : n;
};

// —— Clipboard paste (T23) ——————————————————————————
// Pure, reusable, unit-tested by frontend/scripts/test_paste.cjs.
// parseClipboardGrid: split an Excel/Sheets clipboard string into a 2D array.
// Rows separated by newlines (CRLF or LF), cells by tabs. A single trailing
// newline is a copy artifact and dropped, but blank rows in the MIDDLE are kept
// so column alignment is preserved.
// ——— Reading a clipboard grid ———————————————————————————————
// TSV from a spreadsheet is AMBIGUOUS and cannot be parsed reliably, so it is the
// last resort here, not the main path. Excel wraps a cell in quotes only when it
// contains a newline or a tab, and leaves quotes inside an ordinary cell raw — so
// one string can mix quoted and unquoted conventions, and `"a "b" c"` is genuinely
// undecidable between one cell and three. A stricter parser does not help and
// neither does a library: PapaParse and friends follow RFC 4180, which is exactly
// the convention Excel does not honour.
//
// Excel, Google Sheets and LibreOffice all put a real <table> on the clipboard as
// well, where a row is a <tr> and a cell is a <td> — structural boundaries, nothing
// to guess. readClipboardTable below reads that; parseClipboardGrid stays for
// genuinely plain sources (a text editor, a CSV pasted by hand).
export const parseClipboardGrid = (text) => {
  if (text == null) return [];
  let t = String(text).replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  if (t.endsWith('\n')) t = t.slice(0, -1);
  if (t === '') return [];
  // T988 S4: quoted cells. Excel and Sheets wrap a cell that contains a tab or a
  // newline in "..." (doubling inner quotes) — and so do we now, so this parser has
  // to understand it or our own copy would split a multi-line note into extra rows.
  const rows = [];
  let row = [], cell = '', q = false;
  for (let i = 0; i < t.length; i++) {
    const ch = t[i];
    if (q) {
      if (ch !== '"') { cell += ch; continue; }
      if (t[i + 1] === '"') { cell += '"'; i++; continue; }   // "" -> literal quote
      q = false; continue;
    }
    if (ch === '"' && cell === '') { q = true; continue; }     // only opens a cell
    if (ch === '\t') { row.push(cell); cell = ''; continue; }
    if (ch === '\n') { row.push(cell); rows.push(row); row = []; cell = ''; continue; }
    cell += ch;
  }
  row.push(cell); rows.push(row);
  return rows;
};

// One <td>/<th> -> its text. Excel emits <br> for a line break inside a cell and
// pads with &nbsp;, which would otherwise never match a select option or a number.
const _tdText = td => {
  const clone = td.cloneNode(true);
  clone.querySelectorAll('br').forEach(br => br.replaceWith('\n'));
  clone.querySelectorAll('p, div').forEach(p => { if (p.nextSibling) p.after('\n'); });
  return (clone.textContent || '').replace(/\u00a0/g, ' ').replace(/\r\n?/g, '\n').trim();
};

// The clipboard's HTML flavour -> a rectangular matrix of strings, or null when the
// flavour is absent or holds no table (a copied paragraph, an image).
// Merged cells: a spanning cell repeats its text across every position it covers, so
// the grid the user SEES in Excel is the grid that lands here. Skipping them instead
// would shift every following column left — the misalignment this whole path exists
// to prevent.
export const readClipboardTable = html => {
  if (!html) return null;
  let doc;
  try { doc = new DOMParser().parseFromString(String(html), 'text/html'); } catch { return null; }
  const table = doc && doc.querySelector('table');
  if (!table) return null;
  const trs = Array.from(table.querySelectorAll('tr'));
  if (!trs.length) return null;
  const out = [];
  const pending = [];                       // rowspans still owed to the rows below
  trs.forEach((tr, r) => {
    const row = out[r] || (out[r] = []);
    (pending[r] || []).forEach(({ ci, text }) => { row[ci] = text; });
    let c = 0;
    for (const td of tr.children) {
      if (td.tagName !== 'TD' && td.tagName !== 'TH') continue;
      while (row[c] !== undefined) c++;     // step over a cell held by a rowspan
      const text = _tdText(td);
      const cs = Math.max(1, parseInt(td.getAttribute('colspan'), 10) || 1);
      const rs = Math.max(1, parseInt(td.getAttribute('rowspan'), 10) || 1);
      for (let i = 0; i < cs; i++) {
        row[c + i] = text;
        for (let j = 1; j < rs; j++) (pending[r + j] || (pending[r + j] = [])).push({ ci: c + i, text });
      }
      c += cs;
    }
  });
  const width = out.reduce((w, r) => Math.max(w, r.length), 0);
  if (!width) return null;
  return out.map(r => { const rr = []; for (let i = 0; i < width; i++) rr.push(r[i] ?? ''); return rr; });
};

// ——— Clipboard writing (T988 S4) ————————————————————————————// A copy puts TWO flavours on the clipboard:
//   text/plain — TSV of what the columns SHOW, for Excel and Sheets;
//   text/html  — the same grid as a <table>, carrying the EXACT values in a data
//                attribute (the trick Sheets itself uses).
// So a paste into Excel looks like the screen, and a paste back into EDABLO restores
// values no text format could survive: linked records, multi-selects, collaborators,
// attachments. Nothing here has to be reversible, because the reversible copy travels
// in the attribute.

// One cell -> displayed text. Numbers and durations go through the very formatters the
// column body uses, so a cell showing "96,5 %" copies as "96,5 %" (the maintainer: liczby mają
// iść tak, jak się wyświetlają).
export const cellClipText = (value, type, schema) => {
  if (value == null) return '';
  if (Array.isArray(value)) return value.map(v => cellClipText(v, 'text', null)).filter(s => s !== '').join(', ');
  if (typeof value === 'object') {
    if (value.visible_name != null) return String(value.visible_name);   // attachment
    if (value.name != null && value.value == null) return String(value.name);
    if (value.value != null) return typeof value.value === 'object' ? fmtLinked(value) : String(value.value);
    return fmtLinked(value);
  }
  if (type === 'number') { try { return fmtNumber(value, numFmtFromSchema(schema)); } catch { return String(value); } }
  if (type === 'duration') { try { return fmtDuration(value, schema?.duration_format); } catch { return String(value); } }
  if (type === 'checkbox') return value ? 'true' : 'false';
  return String(value);
};

const _tsvCell = s => (/[\t\n"]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s);
export const buildClipboardText = matrix => matrix.map(r => r.map(_tsvCell).join('\t')).join('\n');

export const CB_MARK = 'data-edablo-cells';
const _htmlEsc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export const buildClipboardHtml = (matrix, payload) => {
  const json = encodeURIComponent(JSON.stringify(payload));
  const body = matrix.map(r => '<tr>' + r.map(c => '<td>' + _htmlEsc(c) + '</td>').join('') + '</tr>').join('');
  return '<table ' + CB_MARK + '="' + json + '"><tbody>' + body + '</tbody></table>';
};

// Chrome wraps pasted HTML in its own <meta>/<html> scaffolding but leaves unknown
// attributes alone, so a regex on the marker is enough and survives the round trip.
export const readClipboardPayload = html => {
  if (!html) return null;
  const m = String(html).match(new RegExp(CB_MARK + '="([^"]*)"'));
  if (!m) return null;
  try { const p = JSON.parse(decodeURIComponent(m[1])); return (p && Array.isArray(p.raw)) ? p : null; } catch { return null; }
};

// An exact value on its way back into a cell. The backend already normalises the
// shapes it receives (validate.py: link_row dicts -> [ids], multiple_select -> option
// values), so this only strips what is display-only and leaves the rest untouched.
export const rawForPatch = (v, type) => {
  if (v == null) return null;
  const arr = Array.isArray(v) ? v : null;
  if (type === 'singleSelect') return (v && typeof v === 'object') ? (v.value ?? null) : v;
  if (type === 'multiSelect') return arr ? arr.map(o => (o && typeof o === 'object' ? (o.value ?? o.id) : o)) : v;
  if (type === 'linkedRecord') return arr ? arr.map(o => (o && typeof o === 'object' ? o.id : o)) : v;
  if (type === 'collaborators') return arr ? arr.map(o => (o && typeof o === 'object' ? { id: o.id } : o)) : v;
  if (type === 'file') return arr ? arr.map(o => (o && typeof o === 'object' ? { name: o.name, visible_name: o.visible_name ?? o.name } : o)) : v;
  return v;
};

// clearValueFor / isEmptyCellValue (T1291): the ONE answer to "what empties a
// cell of this type", shared by the bulk-edit "Clear field" button and the
// Delete key over a cell selection. Kept apart from rawForPatch above, which
// answers a different question -- how to WIRE a value the user already has.
//
// Every entry below was PATCHed against a live sandbox column before landing
// here, because the two obvious guesses were both wrong somewhere:
//   * rating takes 0, NOT null -- validate.py answers 422 "This field may not
//     be null." for null, so the bulk-edit Clear button was silently broken on
//     rating columns until this map existed (it sent the default null).
//   * duration DOES take null (it had never been exercised: no inline duration
//     clear path exists anywhere in the tree).
// multiSelect keeps '' rather than [] purely to stay byte-identical to the
// bulk-edit behaviour it replaces; the server normalises both to [].
export const clearValueFor = (type) => {
  if (['text', 'email', 'phone', 'url', 'longText', 'multiSelect'].includes(type)) return '';
  if (type === 'checkbox') return false;
  if (type === 'collaborators' || type === 'file' || type === 'linkedRecord') return [];
  if (type === 'rating') return 0;
  return null;   // number / duration / date / dateTime / singleSelect / unknown
};

// "This cell already holds nothing", so a clear would be a pointless write.
// Deliberately NOT a JSON compare against clearValueFor: the DISPLAY shape and
// the WIRE shape differ for exactly the types that matter (a cleared multiSelect
// reads back as [] but clears with '', a singleSelect reads back as
// {id,value,colour} but clears with null), so a stringify test would call every
// such cell "changed" and write it on every keystroke.
// `0` and `false` stay REAL values on a number/text column -- only a checkbox
// treats false as empty, and only a rating treats 0 as empty (0 IS its cleared
// state; see clearValueFor).
export const isEmptyCellValue = (type, v) => {
  if (v == null) return true;
  if (Array.isArray(v)) return v.length === 0;
  if (typeof v === 'string') return v === '';
  if (type === 'checkbox') return v === false;
  if (type === 'rating') return v === 0;
  return false;
};

// coercePasteValue: turn one raw clipboard string into a value the field accepts,
// per destination field type. Returns { ok:true, value } to apply (value may be
// '' / null to CLEAR the cell) or { ok:false } to skip the cell (flashed red).
// Read-only / structural types (formula, attachment, linked record, collaborators,
// multi-select) are never pasteable in v1. Number parsing is locale-aware: the LAST
// of ',' or '.' is the decimal separator, the rest grouping; backend validate.py is
// the final gate (422 -> rollback).
export const coercePasteValue = (raw, type, opts) => {
  const NON_PASTEABLE = ['readonly', 'autoNumber', 'file', 'linkedRecord', 'collaborators', 'multiSelect'];
  if (NON_PASTEABLE.indexOf(type) !== -1) return { ok: false };
  const s = raw == null ? '' : String(raw).trim();
  const TEXTY = ['text', 'longText', 'email', 'phone', 'url'];
  if (s === '') return { ok: true, value: TEXTY.indexOf(type) !== -1 ? '' : null };
  if (TEXTY.indexOf(type) !== -1) return { ok: true, value: s };
  if (type === 'number' || type === 'rating') {
    let c = s.replace(/[^0-9.,\-]/g, '');
    if (c === '' || c === '-') return { ok: false };
    const commas = (c.match(/,/g) || []).length;
    const dots = (c.match(/\./g) || []).length;
    if (commas && dots) {
      const dp = Math.max(c.lastIndexOf(','), c.lastIndexOf('.'));
      c = c.slice(0, dp).replace(/[.,]/g, '') + '.' + c.slice(dp + 1).replace(/[.,]/g, '');
    } else if (commas > 1) {
      c = c.replace(/,/g, '');
    } else if (commas === 1) {
      const after = c.split(',')[1] || '';
      c = after.length === 3 ? c.replace(',', '') : c.replace(',', '.');
    }
    const n = Number(c);
    return Number.isNaN(n) ? { ok: false } : { ok: true, value: n };
  }
  if (type === 'duration') {
    const d = parseDuration(s);
    return d == null ? { ok: false } : { ok: true, value: d };
  }
  if (type === 'checkbox') {
    const v = s.toLowerCase();
    if (['true', '1', 'yes', 'y', 'x', 'tak', 't', 'checked', '✓'].indexOf(v) !== -1) return { ok: true, value: true };
    if (['false', '0', 'no', 'n', 'nie', 'f', 'unchecked'].indexOf(v) !== -1) return { ok: true, value: false };
    return { ok: false };
  }
  if (type === 'date' || type === 'dateTime') {
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return { ok: false };
    return { ok: true, value: type === 'date' ? d.toISOString().slice(0, 10) : d.toISOString() };
  }
  if (type === 'singleSelect') {
    const list = Array.isArray(opts) ? opts : [];
    const match = list.find(o => String(o).toLowerCase() === s.toLowerCase());
    return match == null ? { ok: false } : { ok: true, value: match };
  }
  return { ok: true, value: s };
};

// —— Icons ———————————————————————————————————
export const LockClosedIcon = () => <Lock       size={14} strokeWidth={2.5} />;
export const LockOpenIcon   = () => <LockOpen   size={14} strokeWidth={2.5} />;

export const ExpandIcon     = () => <Maximize2  size={12} />;
// T1945: ONE answer to "how wide is the lead column" -- header, body, footer,
// table width and the frozen-column offsets all read it, so widening it for the
// always-visible expand icon cannot leave one of them at the old 36px.
export const leadColWidth = (hasLeadCol, allowEnlarge, tree = false) => (!hasLeadCol ? 0 : (allowEnlarge ? 56 : 36) + (tree ? 40 : 0));   // T2085: +40 = chevron + an outline number like 2.10.3
// T1945 (the maintainer 2026-10-20, "nie wiem, jak otworzyć rekord"): the expand icon is
// in the lead column when the widget allows opening a record -- beside the
// checkbox / row number, HIDDEN at rest and shown on row hover (the maintainer
// 2026-10-20: "nie musi sie wyswietlac caly czas"), always shown on touch (no
// hover there). Its slot is always reserved, so rows never shift. It used to appear only on hover of the FIRST DATA CELL, lost on a
// thumbnail and absent on a phone. Its own click never toggles the row selection.
// T2295: the label comes from TableBody, which translates it once per grid.
export const LeadExpandButton = ({ hovered, onOpen, label = 'Open record' }) => (
  <button type="button" title={label} aria-label={label}
    onMouseDown={e => e.stopPropagation()} onClick={e => { e.stopPropagation(); onOpen(); }}
    className={'inline-flex items-center justify-center shrink-0 ml-1.5 ' + (hovered ? 'opacity-100' : 'opacity-0 [@media(hover:none)]:opacity-100')}
    style={{ lineHeight: 0, color: 'var(--accent)', cursor: 'pointer', background: 'none', border: 'none', padding: 0 }}>
    <Maximize2 size={12} />
  </button>
);

// T204: fill-handle corner (drag-to-copy anchor), shared by every editable cell
// type. EditableCell had its own inline copy (regular text/number/select/etc
// cells); Checkbox/Rating/LinkedRecord are dispatched to their own components
// in TableBody BEFORE EditableCell's _isFillCorner logic runs, so they never
// got a handle even though they're editable. Centralising it here means the
// three "early return" cell types render it identically to a plain cell
// without re-implementing the mousedown wiring in each file. `fh` is the
// bundle TableBody builds per row/col: { isFillCorner, ri, ci, selBounds,
// setSelAnchor, setSelFocus, setFillDragging, setFillFocusSt }.
export function FillHandleCorner({ fh }) {
  if (!fh || !fh.isFillCorner) return null;
  return (
    <div
      data-fill-handle="true"
      data-canvas-interactive="true"
      onMouseDown={e => {
        e.preventDefault(); e.stopPropagation();
        // T988 S2: since a plain click now parks a 1x1 cursor, selBounds is almost
        // always truthy — and usually belongs to a DIFFERENT cell than the corner the
        // user just grabbed, which would fill from the old cell. Re-anchor unless the
        // live selection actually ends here (a real range's corner sits at r2/c2, so
        // dragging it still fills from the whole rectangle).
        const _sb = fh.selBounds;
        if (!_sb || _sb.r2 !== fh.ri || _sb.c2 !== fh.ci) { fh.setSelAnchor({ ri: fh.ri, ci: fh.ci }); fh.setSelFocus({ ri: fh.ri, ci: fh.ci }); }
        fh.setFillDragging(true);
        fh.setFillFocusSt({ ri: fh.ri, ci: fh.ci });
      }}
      style={{ position:'absolute', bottom:-5, right:-5, width:10, height:10, background:'var(--surface)', border:'1px solid var(--fg-faint)', borderRadius:'calc(2px * var(--radius-factor, 1))', zIndex:15, cursor:'crosshair', pointerEvents:'auto' }} /* edablo-lint-allow-radius (micro element below the control step) */
    />
  );
}

// T200/T201: shared right-edge strip that positions the per-cell hover action
// icons (expand, external-link, select edit-chevron). It paints NO background:
// the cell underneath may be canvas, row-hover accent (`hover:bg-accent-bg`),
// a selection/fill tint or a zebra stripe, so the fixed-colour gradient this
// helper used to paint was guaranteed to mismatch -- it showed up as a pale
// patch and, worse, covered neighbouring inline icons (T201 regression).
// The soft dissolve of the value under the icons now lives in contentFade().
export const actionMask = () => ({
  position:'absolute', top:0, right:0, bottom:0,
  display:'flex', alignItems:'center', justifyContent:'flex-end', gap:2,
  paddingRight:4,
});

// contentFade -- alpha-mask the right edge of a cell's content so a long value
// dissolves under the hover action icons instead of being hard-clipped by an
// ellipsis. Masks the CONTENT's alpha rather than painting over it, so it is
// background-agnostic (works on hover / selection / zebra alike). Apply ONLY
// while the icons are visible -- at rest the value keeps the full cell width.
export const contentFade = (px = 30) => ({
  WebkitMaskImage: `linear-gradient(to right, #000 calc(100% - ${px}px), transparent 100%)`, // edablo-lint-allow-literal (mask alpha, not a colour)
  maskImage: `linear-gradient(to right, #000 calc(100% - ${px}px), transparent 100%)`, // edablo-lint-allow-literal (mask alpha, not a colour)
});

// groupDisplayValue — shared group-header label renderer (grid TableBody group
// rows + ListView group separators). Extracted from TableGrid (E7 S2) so both
// views render group values identically: SingleSelect chip, Yes/No for
// booleans, joined array labels, italic Empty.
export function groupDisplayValue(schemaMap, fieldId, rawVal) {
  if (rawVal == null || rawVal === '' || rawVal === '__empty__') return <span style={{ color:'var(--fg-faint)', fontStyle:'italic' }}>Empty</span>;
  const schema = schemaMap?.[fieldId];
  if (schema?.uidt === 'SingleSelect') { const _rv = typeof rawVal === 'object' && rawVal !== null ? (rawVal.value ?? rawVal.title ?? String(rawVal)) : String(rawVal ?? ''); const opt = schema.options?.find(o => o.title === _rv); const bg = opt ? (brHex(opt.color) ?? 'var(--line)') : 'var(--line)'; return <span style={{ background:bg, color:textOnBg(bg) }} className="edablo-chip text-xs font-medium">{_rv}</span>; }
  if (schema?.uidt === 'Checkbox' || schema?.uidt === 'Boolean') return <span>{rawVal ? 'Yes' : 'No'}</span>;
  if (Array.isArray(rawVal)) { const labels = rawVal.map(x => typeof x === 'object' ? (x.value ?? x.title ?? x.name ?? '') : String(x)).filter(Boolean); return <span className="text-xs text-fg-2">{labels.join(', ') || <span style={{ color:'var(--fg-faint)', fontStyle:'italic' }}>Empty</span>}</span>; }
  return <span className="text-xs text-fg-2 font-medium">{String(rawVal)}</span>;
}

// renderStacked — unified display for multi-value cells (linkedRecord, multiSelect).
// S row (1 slot): tag + "+N more" inline on same line.
// Taller rows: stacked tags, "+N more" inline on the LAST visible line.
export function renderStacked(parts, rowPx, tagStyle, colorMap, opts = {}) {
  if (!parts.length) return null;
  const maxV = Math.max(1, Math.floor(rowPx / 22));
  const vis   = parts.slice(0, maxV);
  const hidN  = parts.length - maxV;
  return (
    <div style={{ display:'flex', flexDirection:'column', gap:2, width:'100%', overflow:'hidden' }}>
      {vis.map((p, i) => {
        const isLast  = i === vis.length - 1;
        const showMore = isLast && hidN > 0;
        const label = p.label ?? p;
        const hasColor = colorMap?.[label] != null;
        const plain = opts.plainWhenNoColor && !hasColor;
        const bg = hasColor ? colorMap[label] : tagStyle.background;
        const fg = hasColor ? textOnBg(bg) : (tagStyle.color ?? 'var(--fg)');
        return (
          <div key={i} style={{ display:'flex', alignItems:'center', gap:4, minWidth:0, overflow:'hidden' }}>
            {/* T1254: `opts.chipClass` lets a caller take the chip BOX from the
                shared .edablo-chip class instead of restating padding and radius
                in its style object. `display:inline-block` from the class is
                overridden by the flex item rules below, which is why the class
                only has to carry padding, radius and line-height here. */}
            <span className={'lr-value' + (!plain && opts.chipClass ? ' ' + opts.chipClass : '')} style={plain ? { color:'var(--fg-2)', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap', flex:'0 1 auto', minWidth:0 } : { ...tagStyle, background: bg, color: fg, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap', flex:'0 1 auto', minWidth:0 }}>{label}</span>
            {showMore && <span className='lr-more text-2xs' style={{ color:'var(--fg-faint)', whiteSpace:'nowrap', flexShrink:0 }}>+{hidN}</span>}
          </div>
        );
      })}
    </div>
  );
}
export const ExtLinkIcon    = () => <ExternalLink size={12} />;


// Skeleton loader shown while columns/data are loading
export function GridSkeleton() {
  const rows = 8;
  const cols = [120, 90, 130, 160, 220, 130, 110];
  return (
    <div className="overflow-auto">
      <table style={{ borderSpacing: 0, width: '100%' }} className="text-xs border-separate">
        <thead>
          <tr className="bg-canvas border-b border-line">
            {cols.map((w, i) => (
              <th key={i} style={{ width: w, padding: '8px 10px' }}>
                <div className="h-3 bg-surface-2 rounded-lg animate-pulse" style={{ width: '60%' }} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Array.from({ length: rows }).map((_, ri) => (
            <tr key={ri} style={{ height: 40 }} className="border-b border-line">
              {cols.map((w, ci) => (
                <td key={ci} style={{ width: w, padding: '0 10px' }}>
                  <div className="h-3 rounded-lg animate-pulse" style={{ width: ci === 4 ? '80%' : ci === 3 ? '70%' : '50%', background: 'var(--surface-2)' }} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}


// The condition-tree evaluator lives in utils/conditionEval.js (T947 S0) — one
// vocabulary for colour rules and conditional form-field visibility. Colour
// rules keep the historical unknown-operator answer (false: a rule nobody can
// evaluate must not paint), so no options are passed here.

// Top-level color-rule matcher entry point. rule.conditions is the root filter
// node; returns true/false when it has evaluable content, null when empty
// (inactive rule) — same contract callers (matchRule) already rely on.
export function _evalRule(rule, row, schemaMap) {
  if (!rule || !rule.conditions) return null;
  return _evalNode(rule.conditions, row, schemaMap);
}

// Normalize a color-rule channel (leftBorder / background) to an ordered list of
// rules. Accepts the legacy single-rule object { color, conditions } OR the new
// array of rules; returns [] for null/undefined. Keeps runtime + editor in sync
// so old persisted configs (single object) keep working without migration.
export function _normRules(channel) {
  if (!channel) return [];
  return Array.isArray(channel) ? channel : [channel];
}

// T826: every field id a rule's CONDITION tree reads (leaves + nested groups),
// returned in the shape the caller persisted (`field_XXXX` across the table
// stack). Renderers ask Baserow for an explicit field list, so a condition on a
// column HIDDEN in this view reads undefined and _evalLeaf answers false with
// no word to anyone ('' fails not_empty): the rule matches nothing and looks
// merely wrong. It is also intermittent -- a fetch issued before the column
// config is in place sends fieldsParam '' (every field) and the same rule
// suddenly works -- which is why it reads as flaky rather than broken.
// The calendar grew a private copy of this walk in T794; this is that walk,
// promoted, so the calendar and the table share one definition.
export function ruleConditionFieldIds(node, out = []) {
  return conditionFieldIds(node, out);
}

// Both channels' condition field ids, de-duplicated. This is what a fetch has
// to carry for colour rules to survive a hidden column; in the table stack it
// enters the useTableData ride-along set as its fifth consumer (T783).
export function colorRuleFieldIds(colorRules) {
  const out = [];
  ['background', 'leftBorder'].forEach((ch) =>
    _normRules(colorRules?.[ch]).forEach((r) => ruleConditionFieldIds(r?.conditions, out)));
  return [...new Set(out.filter((v) => v != null && v !== ''))];
}

// Same walk, but hands back the whole matched rule instead of just its color —
// T773 S2 needs the rule's `blink` flag alongside the hue, and a second walk
// would evaluate every condition twice.
export function matchRule(channel, row, schemaMap) {
  const rules = _normRules(channel);
  for (let i = 0; i < rules.length; i++) {
    if (_evalRule(rules[i], row, schemaMap)) return rules[i];
  }
  return null;
}

// T276: single-select option color for a row -- the same resolution the
// calendar used for its legacy colorByFieldId. A select cell arrives either as
// an object { value, color } (record-detail envelope) or as the bare option
// title (list fetch reads the flattened PG column), in which case the option
// list on the schema entry supplies the color. Returns the final chip hex
// (brHex) or null; this is NOT a palette hue -- callers must not re-mix it
// through rowBgColor.
export function selectOptionColor(fieldId, row, schemaMap) {
  if (fieldId == null || fieldId === '') return null;
  const f = schemaMap?.[fieldId];
  if (!f || !f.title) return null;
  const v = row?.[f.title];
  if (v && typeof v === 'object' && v.color) return brHex(v.color);
  const sel = v == null ? '' : (typeof v === 'object' ? String(v.value ?? '') : String(v));
  if (!sel) return null;
  const found = (f.options ?? []).find((o) => o.title === sel);
  return found ? brHex(found.color) : null;
}

// T276: one color channel (leftBorder / background) with the single-select
// fallback. Ordered rules first (first-match-wins, raw palette hue), then the
// row's option color from colorRules.<channel>Field -- the select acts as the
// channel's implicit LAST rule ("color rules win; the option color is the
// fallback", lifted from the calendar into every row-based renderer). Returns
// null or { hue, fromField }: rule hues keep going through rowBgColor at the
// call site (pastel mix), while option colors are already the final chip color
// and render as-is -- identical to the calendar's pre-T276 single-select path.
export function resolveChannelColor(colorRules, channel, row, schemaMap) {
  const rule = matchRule(colorRules?.[channel], row, schemaMap);
  // T954: the owner's stored hex renders in the active categorical tone. Saved
  // rules are never rewritten -- this is a render-time mapping only.
  if (rule?.color) return { hue: categoricalTone(rule.color), fromField: false, blink: rule.blink === true };
  const fHue = selectOptionColor(colorRules?.[channel + 'Field'], row, schemaMap);
  return fHue ? { hue: fHue, fromField: true, blink: false } : null;
}

// T773 S2: a color rule can be marked `blink`, and then its color pulses
// instead of sitting still. All seven row-based renderers hand their colors to
// the element through a plain style OBJECT — there is no className to hook — so
// the animation travels inline, next to the colors it animates. Keyframes live
// in index.css and read these custom properties, which is why one keyframe
// serves every rule instead of a generated class per color.
//
// Resting frame is the color the channel already painted, so switching the flag
// off is a no-op on appearance; the background swings to transparent (the row
// as it looks with no rule at all) rather than to a stronger tint, because a
// row still has to stay readable at the peak of the cycle. 1.2s ~= 0.8 Hz, far
// under the 3 flashes/s ceiling of WCAG 2.3.1. Reduced motion and print freeze
// it — see index.css, where the guard redefines the keyframes rather than
// killing a class, precisely because these arrive inline.
//
// `bgResting` is passed separately: the caller has already mixed the hue
// (rowBgColor / the chip color for fromField), and the pulse has to start from
// what actually landed on the element, not from the raw hue.
const BLINK_TIMING = '1.2s ease-in-out infinite';
export function channelBlinkStyle(bg, bgResting, bd) {
  const anims = [];
  const out = {};
  if (bg?.blink && bgResting) {
    out['--edablo-blink-a'] = bgResting;
    out['--edablo-blink-b'] = 'transparent';
    anims.push('edabloBlinkBg ' + BLINK_TIMING);
  }
  if (bd?.blink) {
    out['--edablo-blink-c'] = bd.hue;
    anims.push('edabloBlinkBd ' + BLINK_TIMING);
  }
  if (!anims.length) return null;
  out.animation = anims.join(', ');
  return out;
}

// T2257: the row-colour stripe in the lead cell is a rounded segment inset from
// the row's top and bottom, not a td border -- a border runs edge to edge, so
// adjacent rows of one colour merged into a single line. The blink
// (edabloBlinkBd animates border-left-color) rides on the segment, which carries
// the colour as its border. The parent td is position relative or sticky.
export function RowStripe({ color, blink }) {
  return <span aria-hidden="true" style={{ position: 'absolute', left: 2, top: 5, bottom: 5, width: 0, borderLeft: `4px solid ${color}`, borderRadius: 4, pointerEvents: 'none', zIndex: 1, ...(blink ?? {}) }} />; // edablo-lint-allow-radius (status pill segment, fixed shape)
}

// T1474: the SPLICE of the two channel lookups, which eleven renderers had each
// pasted for themselves -- Scheduler, Matrix, Tree, Timer, Timeline, Kanban,
// Calendar, Gallery, ListView, Miniatures and table/TableBody. resolveChannelColor
// and rowBgColor were already shared; what was duplicated was the three lines that
// join them, INCLUDING the rule that decides the whole thing:
//
//     a fromField hue is the FINAL chip colour and must not be re-mixed;
//     a rule hue is a raw palette hue and goes through the pastel mix.
//
// Get that backwards in one copy and that renderer paints a different colour from
// its ten siblings for the same row -- and TableBody had already started to drift
// (its two halves sat five lines apart). Changing the mix ratio for dark mode used
// to be eleven edits.
//
// Returns the RAW channel objects as well as the computed colours, because every
// caller needs them for channelBlinkStyle, and because each renderer composes its
// own style object afterwards -- a card, a row, a chip and a bar are genuinely
// different shapes. This helper is the shared DECISION, not the shared markup.
// T2479: `dimOption` -- a renderer that paints a FULL-WIDTH band (the timer's entries) wants an
// option colour dimmed in dark mode like a rule colour; a chip-sized one keeps the pastel.
export function rowPaint(colorRules, row, schemaMap, isDark, dimOption = false) {
  const border = resolveChannelColor(colorRules, 'leftBorder', row, schemaMap);
  const bg = resolveChannelColor(colorRules, 'background', row, schemaMap);
  const bgColor = bg ? (bg.fromField && !(dimOption && isDark) ? bg.hue : rowBgColor(bg.hue, isDark)) : null;
  return {
    border,
    bg,
    borderColor: border ? border.hue : null,
    bgColor,
    ink: inkOnPaint(bgColor, isDark),   // T2396: style to spread on the painted element, or null
  };
}

// ── TableGrid module constants (T81 S3 relocation) ─────────────────────────

// Default header labels for the legacy static column keys (pre-Baserow demo);
// still the getLabel()/HeaderRow fallback between a custom colLabel and the
// live schema title.
export const DEFAULT_LABELS = {
  nr: 'Nr', date: 'Date', machine_type: 'Machine Type',
  customer: 'Customer', machine_name: 'Machine', price: 'Price',
  status: 'Status', modified: 'Modified',
};

// Editor type per column: maps to CellEditor type string (legacy static keys;
// live Baserow columns resolve through TableGrid's fieldTypes state instead).
export const FIELD_TYPES = {
  nr:           'readonly',
  date:         'date',
  machine_type: 'linkedRecord',
  customer:     'linkedRecord',
  machine_name: 'text',
  price:        'number',
  status:       'singleSelect',
  modified:     'readonly',
};

// Pending header flash, keyed by table — survives the grid remount(s). A newly
// created/duplicated column should flash its header (orange frame) for a moment;
// because the grid can remount several times on schema-changed, store the target
// + expiry here and re-apply the flash on every mount until it expires (a single
// relay was consumed once and a later remount wiped the highlight).
export const _pendingFlash = new Map();  // tableKey -> { key, until }
