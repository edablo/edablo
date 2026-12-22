// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/saveImpact.js -- what a field save would break, asked
// BEFORE it is written: saved filters (T68 S6) and, for a select field, the
// records that lose a value because their option is being deleted (T2475).
import { apiPost } from '../../api/client';

const SELECTS = new Set(['single_select', 'multiple_select']);

// T68 S6: derive the pending narrowing change (if any) from the edit payload
// vs the loaded field. Option RENAMES count as removals -- conditions store
// option labels, so a label that disappears breaks them exactly like a
// deleted option. typeLocked edits never send p.type, so retype cannot fire
// for computed fields. Priority: retype > options_removed > rating_max (one
// change kind per save is enough for the warning).
const detectNarrowing = (field, p) => {
  if (!field) return null;
  if (p.type && field.type && p.type !== field.type) return { kind: 'retype', newType: p.type };
  if (Array.isArray(p.select_options) && Array.isArray(field.select_options)) {
    const after = new Set(p.select_options.map(o => String(o.value ?? '').trim()));
    const removed = [...new Set(field.select_options
      .map(o => String(o.value ?? '').trim())
      .filter(v => v && !after.has(v)))];
    if (removed.length) return { kind: 'options_removed', removed };
  }
  if (p.max_value != null && field.max_value != null && Number(p.max_value) < Number(field.max_value)) {
    return { kind: 'rating_max', newMax: Number(p.max_value) };
  }
  return null;
};

// T2475: the options this save deletes that records still hold, counted by the
// server with the SAME matching as the save -- so an option somebody added after
// the editor was opened is in the list too. Unlike the filter check below this
// does NOT fail open: without the count nobody was warned, and the values are gone.
const optionsInUse = async ({ field, p, tableId, fieldId }) => {
  if (!SELECTS.has(field?.type) || !Array.isArray(p.select_options)) return [];
  let res;
  try {
    res = await apiPost(`/api/raw/tables/${tableId}/fields/${fieldId}/options-impact`, { select_options: p.select_options });
  } catch (e) {
    throw new Error('Could not check which records use the removed options, so nothing was saved. Try again.', { cause: e });
  }
  return (res?.removed || []).filter(o => o.records > 0);
};

export const optionLossText = (o, multiple) => {
  const n = `${o.records} record${o.records === 1 ? '' : 's'}`;
  return multiple
    ? `Option "${o.value}" is used in ${n} - it will be removed from ${o.records === 1 ? 'it' : 'them'}`
    : `Option "${o.value}" is used in ${n} - ${o.records === 1 ? 'its' : 'their'} value will be cleared`;
};

// -> null (save), or the warning to show. `confirmed` is the warning the person
// just accepted: it covers exactly the options it listed, so one removed (or
// taken into use) since then asks again.
export async function checkSaveImpact({ field, p, tableId, fieldId, confirmed }) {
  const options = await optionsInUse({ field, p, tableId, fieldId });
  const key = options.map(o => o.id).sort((a, b) => a - b).join(',');
  if (confirmed && (key === '' || key === confirmed.optionsKey)) return null;
  const change = detectNarrowing(field, p);
  let imp = null;
  if (change) {
    try { imp = await apiPost('/api/config/integrity/impact', { tableId, fieldId, change }); }
    catch { /* fail-open: a filter can be repaired, the save stays possible */ }
  }
  const breaks = !!imp && (imp.count > 0 || (imp.coarse || []).length > 0);
  if (!breaks && !options.length) return null;
  return { ...(breaks ? imp : { count: 0 }), breaks, options, optionsKey: key, multiple: field?.type === 'multiple_select' };
}
