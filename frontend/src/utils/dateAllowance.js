// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/dateAllowance.js -- T2266: per-field "Date allowance" rule for the PANEL
// date picker (field_meta.dateAllowance, enriched onto the field by applyFieldMeta).
//   absent         -> any date (default; nothing changes for existing fields)
//   'future'       -> from tomorrow            (min = tomorrow)
//   'today_future' -> today and later          (min = today)
//   'today'        -> today only               (min = max = today)
//   'today_past'   -> today and earlier        (max = today)
//   'past'         -> until yesterday          (max = yesterday)
// Legacy key field_meta.pastDates (first cut of T2266, never on LIVE) is read as an
// alias: 'block_today' -> 'future', 'block' -> 'today_future'.
// UI only: the server does NOT enforce it, so API / connector / n8n writes keep
// working. An existing out-of-range value is never "rejected" -- callers compare the
// new pick against the value the editor opened with and let an unchanged one through.

export const DATE_ALLOWANCE_OPTIONS = [
  ['', 'Any date'],
  ['future', 'Future only (from tomorrow)'],
  ['today_future', 'Today and future'],
  ['today', 'Today only'],
  ['today_past', 'Today and past (no future)'],
  ['past', 'Past only (until yesterday)'],
];

export const DATE_ALLOWANCE_MODES = ['future', 'today_future', 'today', 'today_past', 'past'];
const LEGACY_PAST_DATES = { block_today: 'future', block: 'today_future' };

// The field_meta entry's allowance: dateAllowance wins, else the legacy pastDates alias.
export function allowanceFromMeta(fm) {
  if (!fm) return '';
  if (DATE_ALLOWANCE_MODES.includes(fm.dateAllowance)) return fm.dateAllowance;
  return LEGACY_PAST_DATES[fm.pastDates] || '';
}

const _pad = n => String(n).padStart(2, '0');

// Today's calendar day as YYYY-MM-DD, in `tz` (IANA) when given, else the browser's.
export function todayIso(tz, now = new Date()) {
  if (tz) {
    try { return now.toLocaleDateString('sv-SE', { timeZone: tz }); }
    catch { /* invalid tz -> browser local below */ }
  }
  return now.getFullYear() + '-' + _pad(now.getMonth() + 1) + '-' + _pad(now.getDate());
}

function _shift(iso, days) {
  const d = new Date(iso + 'T12:00:00Z');   // midday UTC: no DST edge can skip a day
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

// The selectable range {min, max} (YYYY-MM-DD or null) for a mode. Unknown / absent
// mode -> {min: null, max: null} (nothing blocked).
export function dateRange(mode, tz, now = new Date()) {
  if (!DATE_ALLOWANCE_MODES.includes(mode)) return { min: null, max: null };
  const t = todayIso(tz, now);
  switch (mode) {
    case 'future':       return { min: _shift(t, 1), max: null };
    case 'today_future': return { min: t, max: null };
    case 'today':        return { min: t, max: t };
    case 'today_past':   return { min: null, max: t };
    default:             return { min: null, max: _shift(t, -1) };   // 'past'
  }
}

// True when `iso` (YYYY-MM-DD...) falls outside `range`. Empty / clear is never blocked.
export function isBlockedIso(iso, range) {
  if (!iso || !range) return false;
  const d = String(iso).slice(0, 10);
  return (!!range.min && d < range.min) || (!!range.max && d > range.max);
}

// The editor-side question: may this new value be committed? An unchanged value
// (the one the editor opened with) always may -- existing out-of-range values stay put.
export function canCommitDate(iso, range, originalIso) {
  if (!isBlockedIso(iso, range)) return true;
  return !!originalIso && String(iso).slice(0, 10) === String(originalIso).slice(0, 10);
}

// The hint shown when a typed date is refused.
export function blockedHint(mode) {
  const o = DATE_ALLOWANCE_OPTIONS.find(([v]) => v === mode);
  return o ? 'Allowed for this field: ' + o[1] : 'Date not allowed for this field';
}
