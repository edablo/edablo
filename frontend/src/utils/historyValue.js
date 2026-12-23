// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/historyValue.js
// One place that turns an audit-log value into a line a person can read.
//
// Extracted from HistoryWidget so it can be tested, and because the bug it fixes
// was a CONVENTION drift: everywhere else in this codebase a file object is read
// visible_name-first (utils/cellText.js:22, utils/attachmentThumb.js:22), and the
// history formatter was the single place that read `name` first.
//
// Baserow's file object is {name, visible_name, size, mime_type, ...} where
// `name` is the STORAGE id -- a 64-char hash, and extension-less for
// Airtable-synced files -- while `visible_name` is what the person uploaded.
// So a changed photo logged two walls of hex and told the reader nothing about
// which file replaced which. The maintainer, 2026-09-06: "powinna byc tam nazwa zalacznika
// z rozszerzeniem, nawet moze jego rozmiar ... a nie jakis taki wielki kod".

const _UNITS = ['B', 'kB', 'MB', 'GB'];

/** Byte count as a short human string; null when there is nothing to say. */
export function fmtSize(n) {
  const v = typeof n === 'number' ? n : Number(n);
  if (!Number.isFinite(v) || v < 0) return null;
  let i = 0, x = v;
  while (x >= 1024 && i < _UNITS.length - 1) { x /= 1024; i += 1; }
  // whole numbers for bytes/kB, one decimal above that -- "1.4 MB" reads better
  // than "1 MB" and "1433.6 kB" reads worse than either.
  const s = i <= 1 ? String(Math.round(x)) : String(Math.round(x * 10) / 10);
  return s + ' ' + _UNITS[i];
}

/** Is this an attachment object rather than some other {value}/{name} shape? */
export function isFileValue(o) {
  if (!o || typeof o !== 'object' || Array.isArray(o)) return false;
  if ('visible_name' in o) return true;
  return 'name' in o && ('size' in o || 'mime_type' in o || 'is_image' in o);
}

/** One attachment: "photo.jpg (240 kB)". Falls back to a TRUNCATED storage id --
 *  keeping the whole hash would reproduce the very thing this fixes, and the id
 *  is still recognisable from its first characters if anyone needs to match it. */
export function fmtFile(o) {
  const label = String(o.visible_name ?? '').trim();
  const size = fmtSize(o.size);
  if (label) return size ? `${label} (${size})` : label;
  const raw = String(o.name ?? '').replace(/\.$/, '');   // Airtable-synced ids end in a bare dot
  const short = raw.length > 14 ? raw.slice(0, 12) + '…' : raw;
  if (!short) return size ? `(${size})` : null;
  return size ? `${short} (${size})` : short;
}

/** Compact, human-readable value for the history timeline (never [object Object]). */
export function fmtHistoryValue(v) {
  if (v === null || v === undefined) return null;
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'string')  return v || null;
  if (typeof v === 'number')  return String(v);
  if (Array.isArray(v)) {
    const parts = v.map(i => {
      if (isFileValue(i)) return fmtFile(i);
      return typeof i === 'object' && i !== null
        ? (i?.value ?? i?.name ?? i?.filename ?? JSON.stringify(i))
        : String(i);
    }).filter(Boolean);
    return parts.join(', ') || null;
  }
  if (typeof v === 'object') {
    if (isFileValue(v)) return fmtFile(v);
    return v.value ?? v.name ?? v.filename ?? JSON.stringify(v);
  }
  return String(v);
}

/** Does the snapshot of a created or deleted record answer the search `q` (lower case)?
 *  T2523: a field counts by its name only when it held something. The snapshot lists
 *  EVERY column, so "signed" found "Record created" of each record of a table that has
 *  a field "Signed on", long before anybody signed. An unticked box holds nothing. */
export function snapshotMatches(row, titles, q) {
  return Object.entries(row || {}).some(([key, val]) => {
    const text = val === false ? null : fmtHistoryValue(val);
    if (text === null) return false;
    return String(titles?.[key] || key).toLowerCase().includes(q) || String(text).toLowerCase().includes(q);
  });
}
