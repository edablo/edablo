// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/columnHelpers.jsx
// Pure, stateless helpers extracted from TableGrid.jsx (Slice 3b).
// Shared by TableGrid (render) and useTableData (buildColumns).
import { createColumnHelper } from '@tanstack/react-table';
import { CheckSquare, Square } from 'lucide-react';
import { BR_HEX, brToHex, textOnHex } from '../../utils/chipColors';
import { fmtNumber } from '../../utils/numberFormat';   // T1344: one formatter, shared with StatTile

const fmtDuration = (v, fmt) => {
  if (v == null || v === '') return '';
  const s = Number(v);
  if (isNaN(s)) return String(v);
  const sign = s < 0 ? '-' : '';
  const abs = Math.abs(s);
  const days = Math.floor(abs / 86400);
  const h = Math.floor((abs % 86400) / 3600);
  const H = Math.floor(abs / 3600);
  const m = Math.floor((abs % 3600) / 60);
  const sec = abs % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(Math.floor(sec)).padStart(2, '0');
  if (fmt === 'd h')         return sign+days+'d '+h+'h';
  if (fmt === 'd h:mm')      return sign+days+'d '+h+':'+mm;
  if (fmt === 'd h:mm:ss')   return sign+days+'d '+h+':'+mm+':'+ss;
  if (fmt === 'h:mm')        return sign+H+':'+mm;
  if (fmt === 'h:mm:ss.s')   return sign+H+':'+mm+':'+sec.toFixed(1).padStart(4,'0');
  if (fmt === 'h:mm:ss.ss')  return sign+H+':'+mm+':'+sec.toFixed(2).padStart(5,'0');
  if (fmt === 'h:mm:ss.sss') return sign+H+':'+mm+':'+sec.toFixed(3).padStart(6,'0');
  return sign+H+':'+mm+':'+ss;
};

// fmtBytes: attachment `total_size` rendered for humans. Lives here rather than
// inside TableFooter because the group-header chip (T1244) shows the SAME
// aggregation and must not print a raw byte count next to the footer's "1.4 MB".
const fmtBytes = (n) => {
  if (n == null || n === 0) return '0 B';
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
  if (n < 1024 * 1024 * 1024) return (n / (1024 * 1024)).toFixed(1) + ' MB';
  return (n / (1024 * 1024 * 1024)).toFixed(2) + ' GB';
};

// numFmtFromSchema: extract the number display-format (decimals/separator/prefix/
// suffix) from a native Baserow field schema. SINGLE source shared by the grid
// cell (useTableData) and the footer aggregation (TableFooter) so Sum/Avg/Min/Max
// etc. render with the SAME format as the column body.
const numFmtFromSchema = (schema) => ({
  decimals: schema?.dtxs != null ? parseInt(schema.dtxs) : 2,
  separator: schema?.number_separator ?? '',
  prefix: schema?.number_prefix ?? '',
  suffix: schema?.number_suffix ?? '',
});

// textOnBg: auto-contrast text colour for a hex background.
// Thin alias over chipColors.textOnHex — kept for backward-compat with callers.
const textOnBg = textOnHex;

// BR_HEX_TG: raw (undimmed) Baserow colour map — used by CellEditor and
// FieldEditorModal for colour-picker swatches where the original saturated
// colour should be shown, not the dimmed chip variant.
// Aliased from chipColors.BR_HEX so the two never drift apart.
const BR_HEX_TG = BR_HEX;

// brHex: Baserow colour name → dimmed hex (via chipColors.brToHex).
// Kept as the same export name so all callers (useTableData, tableHelpers,
// EditableCell, UserDropdownBar) get dimmed chip colours with zero changes.
const brHex = brToHex;

const ch = createColumnHelper();

const LINKED_FIELDS = {
  customer:     { field:'customers',    rawKey:'Customer',    labelKey:'Nazwa skrócona', multi:false },
  machine_type: { field:'machine_types', rawKey:'MachineType', labelKey:'MachineType',   multi:false },
};

const BR_FIELD_TYPE_MAP = {
  'ID':'readonly','AutoNumber':'autoNumber','Formula':'readonly','FormulaButton':'readonly','Rollup':'readonly',
  'Lookup':'readonly','Count':'readonly','FormulaNumber':'readonly','FormulaBoolean':'readonly','FormulaDate':'readonly','CreatedTime':'readonly','LastModifiedTime':'readonly',
  'UUID':'readonly','Password':'readonly','CreatedBy':'readonly','LastModifiedBy':'readonly','Attachment':'file',
  'Button':'readonly',
  'SingleLineText':'text','Email':'email','URL':'url','PhoneNumber':'phone',
  'Duration':'duration','Time':'text',
  'LongText':'longText',
  'Number':'number','Decimal':'number','Currency':'number','Percent':'number',
  'Date':'date','DateTime':'dateTime',
  'SingleSelect':'singleSelect',
  'MultiSelect':'multiSelect',
  'Checkbox':'checkbox',
  'Rating':'rating',
  'Links':'linkedRecord','LinkToAnotherRecord':'linkedRecord',
  'MultipleCollaborators':'collaborators',
};

const CheckboxOn  = () => <CheckSquare size={18} fill="var(--accent)" stroke="white"  strokeWidth={2.5} />;
const CheckboxOff = () => <Square      size={18} fill="none"    stroke="var(--line-2)" strokeWidth={2}  />;

// fmtLinked: display value from a Baserow linked record object.
// Tries common field names first, then picks first non-Id string field.
const fmtLinked = v => {
  if (v == null) return '';
  if (typeof v !== 'object') return String(v);
  const c = v.value ?? v.title ?? v.Title ?? v.label ?? v.Label ?? v.name ?? v.Name;
  // Lookup of a single select nests the option object one level deeper:
  // [{id, value: {id, color, value}}] — unwrap recursively instead of String(obj).
  if (c != null) return typeof c === 'object' ? fmtLinked(c) : String(c);
  for (const [k, val] of Object.entries(v)) {
    if (k !== 'Id' && k !== 'id' && typeof val === 'string' && val) return val;
  }
  return '';
};

const _MONTHS_SHORT = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
// E18-S1: map native Baserow date_format (EU/US/ISO) -> internal applyDateFormat string.
// Field format is now global/native (no per-view fieldFormats.dateFormat override).
const _BR_DATE_FMT = { EU: 'dmy_slash', US: 'mdy_slash', ISO: 'iso' };
const brDateFmt = (schema) => {
  const f = schema && schema.date_format;
  return f ? (_BR_DATE_FMT[f] || '') : '';
};
// E10-S7: per-view date display override. Input ymd = 'YYYY-MM-DD'; returns reformatted string.
const applyDateFormat = (ymd, fmt) => {
  if (!ymd || !fmt) return ymd;
  const m = /^([0-9]{4})-([0-9]{2})-([0-9]{2})/.exec(String(ymd));
  if (!m) return ymd;
  const Y = m[1], Mo = m[2], D = m[3];
  if (fmt === 'iso')       return Y + '-' + Mo + '-' + D;
  if (fmt === 'dmy_slash') return D + '/' + Mo + '/' + Y;
  if (fmt === 'dmy_dot')   return D + '.' + Mo + '.' + Y;
  if (fmt === 'mdy_slash') return Mo + '/' + D + '/' + Y;
  if (fmt === 'd_mon_y')   return parseInt(D, 10) + ' ' + _MONTHS_SHORT[parseInt(Mo, 10) - 1] + ' ' + Y;
  return ymd;
};

// fmtDateTimeCell: shared date / datetime cell formatter. SINGLE source used by
// the grid cell (useTableData) AND FieldValue (record detail) so Date / DateTime /
// CreatedTime / LastModifiedTime render identically — native Baserow timezone
// (date_force_timezone), date_format (EU/US/ISO) and 12/24h, with local-time
// conversion for the time part. includeTime=false (plain Date) returns the date
// only via string-slice (no Date() parse → no tz day-shift). Returns a string, or
// JSX when date_show_tzinfo appends the tz label.
const fmtDateTimeCell = (value, schema, includeTime = true) => {
  if (value == null || value === '') return '';
  const _df = brDateFmt(schema);                       // native date format (EU/US/ISO)
  if (!includeTime) {
    const ymd = String(value).slice(0, 10);
    return _df ? applyDateFormat(ymd, _df) : ymd;
  }
  const _forceTz = (schema && schema.date_force_timezone) || null;
  const _showTz  = !!(schema && schema.date_show_tzinfo);
  const _12h     = schema && schema.date_time_format === '12';
  const d = new Date(value);
  if (isNaN(d)) return String(value).slice(0, 16).replace('T', ' ');
  const tz = _forceTz || undefined;                    // undefined = browser local
  const _dsRaw  = d.toLocaleDateString('sv-SE', { timeZone: tz }); // sv-SE = YYYY-MM-DD
  const dateStr = _df ? applyDateFormat(_dsRaw, _df) : _dsRaw;
  const timeStr = d.toLocaleTimeString(_12h ? 'en-US' : 'en-GB', { hour: '2-digit', minute: '2-digit', hour12: _12h, timeZone: tz });
  if (_showTz) {
    const tzLabel = d.toLocaleTimeString('en-GB', { timeZoneName: 'short', timeZone: tz }).split(' ').pop();
    return <span>{dateStr} {timeStr} <span style={{ color: 'var(--fg-faint)', fontSize: '0.9em', /* edablo-lint-allow-font (relative to cell font) */ display: 'inline-block', width: '4ch', textAlign: 'left' }}>{tzLabel}</span></span>;
  }
  return `${dateStr} ${timeStr}`;
};

// True when `iso` is 'YYYY-MM-DD' naming a day that EXISTS. Built from parts and
// compared back, because `new Date('2026-02-31')` is a valid Date (3 March) and an
// isNaN test therefore passes days no calendar has (T1848).
const isRealIsoDate = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
  if (!m) return false;
  const Y = +m[1], Mo = +m[2], D = +m[3];
  const d = new Date(Date.UTC(Y, Mo - 1, D));
  return d.getUTCFullYear() === Y && d.getUTCMonth() === Mo - 1 && d.getUTCDate() === D;
};

// Parse user-typed text (in given display format) back to ISO YYYY-MM-DD, or null if invalid.
const parseDateInput = (text, fmt) => {
  if (text == null) return null;
  const t = String(text).trim();
  if (!t) return '';
  const f = fmt || 'iso';
  const pad = n => String(n).padStart(2, '0');
  // T1848: a ROUND TRIP, not `isNaN(new Date(...))`. V8 does not reject day 29-31
  // in a shorter month -- it rolls over ('2026-09-31' is 1 October) -- so the old
  // check let "31.09.2026" through as '2026-09-31' and Baserow answered 422 "Date
  // has wrong format" (GlitchTip EDABLO-FRONTEND-2V). Same rule as isRealIsoDate.
  const ok = (Y, Mo, D) => {
    const iso = Y + '-' + pad(Mo) + '-' + pad(D);
    return isRealIsoDate(iso) ? iso : null;
  };
  let m;
  if (f === 'iso') {
    m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t);
    return m ? ok(m[1], m[2], m[3]) : null;
  }
  if (f === 'dmy_dot' || f === 'dmy_slash') {
    m = /^(\d{1,2})[.\/](\d{1,2})[.\/](\d{4})$/.exec(t);
    return m ? ok(m[3], m[2], m[1]) : null;
  }
  if (f === 'mdy_slash') {
    m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(t);
    return m ? ok(m[3], m[1], m[2]) : null;
  }
  // T2063: free-text fallback (d_mon_y / unknown fmt). getFullYear() is not
  // padded, so a half-typed "30 Oct 202" became '202-10-30' and Baserow
  // answered 422 "Date has wrong format". Only a 4-digit year leaves here.
  const d = new Date(t);
  if (isNaN(d.getTime())) return null;
  const Y = d.getFullYear();
  return Y < 1000 || Y > 9999 ? null : ok(String(Y), d.getMonth() + 1, d.getDate());
};

// E18-S9-cards: shared number-affix renderer. Prefix/suffix render smaller and
// faint, INLINE with the value — single source used by the grid cell, FieldValue
// (record detail) and the card views (Miniatures/Gallery/Kanban) so the affix
// style is consistent everywhere. Returns the plain number string (no wrapper)
// when there is no affix.
// T2523: plain inline text, never inline-flex. A flex box is ONE unbreakable piece
// for text-overflow, so a narrow column cut "2284.80" to "2284" without the "…".
// The flex box also dropped a space at the seam (prefix "€ "); the 2 px stand for it.
const renderNumberAffix = (numStr, prefix, suffix) => {
  if (!prefix && !suffix) return numStr;
  return (
    <span>
      {prefix && <span className="text-2xs text-fg-faint leading-none mr-0.5">{String(prefix).trimEnd()}</span>}
      <span>{numStr}</span>
      {suffix && <span className="text-2xs text-fg-faint leading-none ml-0.5">{String(suffix).trimStart()}</span>}
    </span>
  );
};

// parseNumberInput: convert a display-formatted number string (locale thousands
// separator + decimal mark per `sep`) back to a raw numeric string ("66.00")
// that Baserow / the backend accepts. Graceful: a period typed as the decimal in
// a comma-decimal column is accepted. SINGLE source shared by the table cell
// editor (CellEditor) AND the record-detail number editor (FieldDisplay.
// NumberControl) so commit-time parsing never drifts between the two.
const parseNumberInput = (val, sep) => {
  if (val === '' || val == null) return val;
  let s = String(val).trim();
  const fmt = String(sep ?? '').toUpperCase();
  if (fmt === 'PERIOD_COMMA' || fmt === 'SPACE_COMMA') {
    // decimal = comma; thousands = period / space
    if (!s.includes(',') && s.includes('.')) {
      s = s.replace(/\s/g, '');                 // user typed a period as decimal — accept
    } else {
      s = s.replace(/\./g, '').replace(/\s/g, '').replace(',', '.');
    }
  } else if (fmt === 'COMMA_PERIOD' || fmt === 'SPACE_PERIOD') {
    // decimal = period; thousands = comma / space
    s = s.replace(/,/g, '').replace(/\s/g, '');
  }
  return s;
};

// fmtNumberEdit: format a number for the EDIT field — the field's decimal mark
// but NO thousands separator. During editing the grouped separator is removed
// entirely (it otherwise lingers as a stray position under arrow-key navigation
// and can be deleted); the read-only display (fmtNumber) regroups on blur. Prefix/
// suffix are rendered as separate decorations, so they are not included here.
const fmtNumberEdit = (n, decimals, sep) => {
  if (n == null || n === '' || isNaN(Number(n))) return '';
  const s = String(sep ?? '').toUpperCase();
  const dec = (s === 'PERIOD_COMMA' || s === 'SPACE_COMMA') ? ',' : '.';
  const out = Number(n).toFixed(Math.max(0, decimals || 0));
  return dec === ',' ? out.replace('.', ',') : out;
};

export { fmtDuration, fmtNumber, fmtBytes, numFmtFromSchema, textOnBg, BR_HEX_TG, brHex, ch, LINKED_FIELDS, BR_FIELD_TYPE_MAP, CheckboxOn, CheckboxOff, fmtLinked, applyDateFormat, brDateFmt, fmtDateTimeCell, parseDateInput, isRealIsoDate, renderNumberAffix, parseNumberInput, fmtNumberEdit };
