// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Activity/activityModel.js — T1537, the decisions behind an activity row.
//
// Pure: an audit entry in, a display description out. No React, no fetch, so the
// branches below are reachable from a .cjs guard instead of only from a running
// page with a populated audit log.
//
// WHY THREE ROW SHAPES AND NOT ONE. The maintainer's decision described a row as
// "actor · field · old → new · time", which is the shape of an UPDATE. Measured on
// the live log 2026-09-10: delete 34,603 · create 28,025 · update 11,403 ·
// restore 5,358. That format therefore describes 14% of the journal — creates and
// deletes carry the whole row under a `row` key, not a field diff. Rendering only
// updates would hide 85% of what happened, so the shape is chosen per entry. This
// is a refinement of the decision, not a departure from it.
//
// WHY A DETAIL-LESS CREATE IS CORRECT AND NOT A BUG. Retention (T1146) strips the
// `row` payload from OLD create/delete entries while keeping the entry itself. An
// older creation therefore has nothing to show but the fact that it happened, and
// must read as deliberate rather than as an empty diff.

/** Windows offered in setup -> the ISO instant the query starts at. */
export const WINDOWS = [
  { value: 'today', label: 'Today', hours: 24 },
  { value: '7d', label: 'Last 7 days', hours: 24 * 7 },
  { value: '30d', label: 'Last 30 days', hours: 24 * 30 },
];

export function sinceFor(window, now = Date.now()) {
  const w = WINDOWS.find(x => x.value === window) || WINDOWS[1];
  return new Date(now - w.hours * 3600 * 1000).toISOString();
}

// No titles at all = they are still loading, so nothing can be said about a single key.
const isGone = (key, titles) => !!titles && Object.keys(titles).length > 0 && !titles[key];

/** Field key -> display name. A field without a live title was deleted since the entry
 *  was written, or is hidden from this reader; T2508: say so, never `field_9165`. */
function nameOf(key, titles, masked = false) {
  if (isGone(key, titles)) return masked ? 'Hidden field' : 'Deleted field';
  return (titles && titles[key]) || key;
}

// T2494: a deletion is logged with the whole database row, so it carries the row's own columns
// (id, order, trashed, created_on) beside the fields. They are not something a person changed.
const isField = (k) => /^field_/.test(k);
const isEmpty = (v) => v == null || v === '' || (Array.isArray(v) && !v.length);
const isMasked = (v) => !!(v && typeof v === 'object' && v.redacted);
// JSON, not ===: link and select values are objects. A masked value is never called unchanged.
const isSame = (d) => !!d && !isMasked(d) && 'old' in d && 'new' in d && JSON.stringify(d.old) === JSON.stringify(d.new);

/**
 * Describe one audit entry for rendering.
 *
 * Returns {kind, detail, diffs, redactedCount}:
 *   kind          'update' | 'create' | 'delete' | 'restore'
 *   detail        'diff'   -> diffs carries field-level old/new pairs
 *                 'same'   -> a save that left every value as it was; the list skips it
 *                 'row'    -> diffs carries the row's values as new-only
 *                 'none'   -> nothing survived retention; say so, show no diff
 *   diffs         [{key, name, diff}] where diff is {old,new} | {redacted:true}
 *   redactedCount how many of them the server masked (drives "n hidden")
 */
export function describeEntry(entry, titles) {
  const kind = entry?.action || 'update';
  const changes = entry?.changes;
  if (!changes || typeof changes !== 'object') {
    return { kind, detail: 'none', diffs: [], redactedCount: 0 };
  }

  // create / delete / restore: the whole row sits under `row`.
  if (changes.row && typeof changes.row === 'object') {
    // T2508: a value of a deleted field has no name left to put before it -- in the list of a
    // whole record it says nothing, so it is left out.
    const keys = Object.keys(changes.row).filter(k => isField(k) && !isEmpty(changes.row[k])
      && (isMasked(changes.row[k]) || !isGone(k, titles)));
    if (!keys.length) return { kind, detail: 'none', diffs: [], redactedCount: 0 };
    const diffs = keys.map(k => {
      const v = changes.row[k];
      const redacted = isMasked(v);
      return { key: k, name: nameOf(k, titles, redacted), diff: redacted ? { redacted: true } : { new: v } };
    });
    return { kind, detail: 'row', diffs, redactedCount: diffs.filter(d => d.diff.redacted).length };
  }

  // update: field keys at the top level, each {old, new} or {redacted:true}.
  // Provenance sits among them as plain values (`duplicated_from: 41`, a restore's `baserow_trash`)
  // or under `__origin__`: not fields, they must not render as one -- and not be read as a pair.
  const named = Object.keys(changes).filter(k => !k.startsWith('__') && changes[k] && typeof changes[k] === 'object');
  if (!named.length) return { kind, detail: 'none', diffs: [], redactedCount: 0 };
  const keys = named.filter(k => !isSame(changes[k]));
  if (!keys.length) return { kind, detail: 'same', diffs: [], redactedCount: 0 };
  const diffs = keys.map(k => ({ key: k, name: nameOf(k, titles, isMasked(changes[k])), diff: changes[k] }));
  return {
    kind,
    detail: 'diff',
    diffs,
    redactedCount: diffs.filter(d => d.diff && d.diff.redacted).length,
  };
}

/** One line summarising an entry when its detail is 'none' or collapsed. */
export function summaryFor(kind, count) {
  const noun = count === 1 ? 'field' : 'fields';
  if (kind === 'create') return 'created a record';
  if (kind === 'delete') return 'deleted a record';
  if (kind === 'restore') return 'restored a record';
  return count ? `changed ${count} ${noun}` : 'changed a record';
}
