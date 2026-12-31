// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/parentLinks.js -- T2602: "Parent record" on a link to ANOTHER table.
//
// A hand-over is opened from a booking. Its Booking field takes the booking; its
// Machine field links to the machines, and the booking already knows its machine.
// With the default "Parent record" such a field takes what the parent record itself
// links to in that table. Only when the parent has exactly ONE link there: with two,
// for example Customer and Invoice to, a guess would be wrong half of the time.
import { getBrFields, getBrRecord } from '../api/baserow';
import { cellText } from './cellText';

/** The parent's one link field to `targetTableId`, or null. */
export function linkToTable(fields, targetTableId) {
  const hits = (fields || []).filter(f => f?.link_row_table_id != null && Number(f.link_row_table_id) === Number(targetTableId));
  return hits.length === 1 ? hits[0] : null;
}

const sameField = (a, b) => String(a).replace(/^field_/, '') === String(b).replace(/^field_/, '');
const _NUM = new Set(['Number', 'Decimal', 'Rating', 'Currency', 'Percent']);
const _DAY = new Set(['Date', 'DateTime', 'FormulaDate']);
const _TEXT = new Set(['SingleLineText', 'LongText']);
const _SAME = new Set(['SingleSelect', 'Email', 'PhoneNumber']);   // T2747: taken over from a field of the same type only
/** May a form field of type `uidt` start from a parent record at all? */
export function takesParentValue(uidt) { return _NUM.has(uidt) || _TEXT.has(uidt) || _SAME.has(uidt) || uidt === 'Date' || uidt === 'DateTime'; }
/** Does this field of the parent fit a form field of type `uidt`? A text takes anything that reads as text. */
export function canTakeFromParent(field, uidt) {
  const u = field?.uidt;
  if (!u || u === 'Attachment' || u === 'MultipleAttachment') return false;
  if (_NUM.has(uidt)) return _NUM.has(u) || u === 'FormulaNumber' || u === 'Count';
  if (uidt === 'Date' || uidt === 'DateTime') return _DAY.has(u);
  return _SAME.has(uidt) ? u === uidt : _TEXT.has(uidt);
}
/** What a form field of type `uidt` takes over from the parent's `field`, or null. `options`: those of a select field,
 *  because a choice that the form does not offer cannot be saved. */
export function valueOfParent(field, row, uidt, options) {
  const raw = field ? row?.[field.title] : null;
  if (raw == null || raw === '') return null;
  if (_NUM.has(uidt)) { const n = Number(raw); return typeof raw !== 'object' && Number.isFinite(n) ? n : null; }
  if (uidt === 'Date' || uidt === 'DateTime') return typeof raw === 'string' && /^\d{4}-\d{2}-\d{2}/.test(raw) ? (uidt === 'Date' ? raw.slice(0, 10) : raw) : null;
  const text = cellText(raw) || null;
  return uidt === 'SingleSelect' && options && !options.some(o => (o?.title ?? o?.value ?? o) === text) ? null : text;
}

/** {title: [{id, label}]} for `targets` ([{title, target}]; or {title, from, uidt, options}: a value), read with the person's own
 *  rights. What cannot be read is left out: the field stays empty and is picked by hand. */
export async function linksOfParent(parentCtx, targets) {
  const [fields, row] = await Promise.all([
    getBrFields(Number(parentCtx.tableId)), getBrRecord(Number(parentCtx.tableId), Number(parentCtx.rowId), null, null, { silent: true })]);
  const list = Array.isArray(fields) ? fields : (fields?.fields || fields?.list || []);
  const out = {};
  for (const { title, target, from, uidt, options } of targets) {
    if (from) {                                  // T2742: a plain value of the parent record
      const v = valueOfParent(list.find(f => sameField(f.id, from)), row, uidt, options);
      if (v != null) out[title] = v;
      continue;
    }
    const cell = row?.[linkToTable(list, target)?.title];
    const links = (Array.isArray(cell) ? cell : []).filter(x => Number(x?.id) > 0).map(x => ({ id: Number(x.id), label: x.value ?? x.label ?? '' }));
    if (links.length) out[title] = links;
  }
  return out;
}
