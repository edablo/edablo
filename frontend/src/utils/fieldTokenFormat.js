// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/fieldTokenFormat.js — T1326/T1329: ONE place that turns a schema field
// into the display formatter its tokens use, and ONE place that builds the
// token lookup for a record. The Text widget renders with it; the record
// designer's live preview (T1329) composes with it -- same formatters, same
// lookup, so the preview cannot drift from the widget.
import { fmtNumber, numFmtFromSchema, fmtDateTimeCell, fmtDuration } from '../components/table/columnHelpers';
import { makeLookup } from './composeText';

// T1326: a token reads exactly like the field widget beside it. These are the
// SAME formatters FieldValue uses (columnHelpers: fmtNumber + affix,
// fmtDateTimeCell, fmtDuration), keyed off the same schema props, so there is
// no third copy of number/date formatting -- and the PDF side hands its own
// _fmt_num / date_display into compose_text.py for the same reason. Fields with
// no display format (text, selects, links) get no formatter: their raw is text.
const _NUM_UIDTS  = ['Number', 'Decimal', 'Currency', 'Percent', 'FormulaNumber'];
const _TIME_UIDTS = ['DateTime', 'CreatedTime', 'LastModifiedTime'];
export function fieldFormatter(f) {
  const uidt = f?.uidt;
  if (_NUM_UIDTS.includes(uidt)) {
    const { decimals, separator, prefix, suffix } = numFmtFromSchema(f);
    return (x) => {
      const n = Number(x);
      if (isNaN(n)) return String(x);
      return [prefix, fmtNumber(n, decimals, separator), suffix].filter(Boolean).join(' ');
    };
  }
  if (uidt === 'Date')               return (x) => fmtDateTimeCell(x, f, false);
  if (_TIME_UIDTS.includes(uidt))    return (x) => fmtDateTimeCell(x, f, true);
  if (uidt === 'FormulaDate')        return (x) => fmtDateTimeCell(x, f, !!f.date_include_time);
  if (uidt === 'Duration' || f?.duration_lookup) return (x) => fmtDuration(x, f.duration_format || 'h:mm:ss');
  return null;
}


// record (keyed by title) + schemaMap ({field_N: field}) -> lookup(ref) with the
// field's own formatter attached (see composeText.makeLookup).
export function makeRecordLookup(record, schemaMap) {
  if (!record || !schemaMap) return null;
  const idToTitle = {}, fmtByTitle = {};
  for (const [k, f] of Object.entries(schemaMap)) {
    if (!f?.title) continue;
    idToTitle[k] = f.title;
    const fmt = fieldFormatter(f);
    if (fmt) fmtByTitle[f.title] = fmt;
  }
  return makeLookup(record, idToTitle, fmtByTitle);
}
