// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/formDraftStore.js -- the unsaved input of a record CREATE form, kept in the
// browser until the form is submitted or cleared (T2056).
//
// the maintainer's decisions 2026-10-26 (request from the design office): a person half-way
// through a form leaves to copy something from elsewhere, comes back, and the form
// is empty. The draft now survives that:
//   - kept per USER + TABLE + FORM + PARENT RECORD (a line opened from order A
//     must not pre-fill the same form opened from order B);
//   - removed by Create and by "Clear form"; closing the form KEEPS it;
//   - 7 days, then it is swept.
//
// Dependency-free on purpose (no React), like utils/kioskDirtyValue.js: a `.cjs`
// harness can load the real rules instead of restating them.
//
// ⚠ ONLY THE DIFFERENCE FROM THE SEED IS STORED. The seed (form defaults, parent
// link, the calendar day) is recomputed on every open; storing it too would freeze
// yesterday's "today" default and a stale parent label into the draft.

import { readJSON, writeJSON, removeKey, listKeys } from './storage';
import { changedValue } from './kioskDirtyValue';

const DRAFT_PREFIX = 'edablo.formdraft.v1|';
export const DRAFT_TTL_MS = 7 * 24 * 3600 * 1000;

/** Storage key for one form instance, or null when the form has no identity yet. */
export function draftKey({ user, tableId, formId, parentCtx }) {
  if (!user || tableId == null) return null;
  const parent = parentCtx?.rowId != null ? (parentCtx.tableId + ':' + parentCtx.rowId) : '-';
  return DRAFT_PREFIX + user + '|' + tableId + '|' + (formId || '-') + '|' + parent;
}

/** The fields of `draft` that differ from `seed` (absent and empty are one state). */
export function draftDiff(draft, seed) {
  const d = draft || {}, s = seed || {};
  const out = {};
  new Set([...Object.keys(d), ...Object.keys(s)]).forEach(k => {
    if (changedValue(d[k], s[k])) out[k] = d[k] === undefined ? null : d[k];
  });
  return out;
}

/** Stored entry for `key` if present and younger than the TTL, else null. */
export function readDraft(key, now = Date.now()) {
  if (!key) return null;
  const e = readJSON(key, null);
  if (!e || typeof e !== 'object' || !e.values || typeof e.values !== 'object') return null;
  if (!(now - (e.ts || 0) < DRAFT_TTL_MS)) { removeKey(key); return null; }
  return e;
}

/** Save the difference; an unchanged form leaves NO entry behind. */
export function writeDraft(key, draft, seed, now = Date.now()) {
  if (!key) return;
  const values = draftDiff(draft, seed);
  if (Object.keys(values).length) writeJSON(key, { v: 1, ts: now, values });
  else removeKey(key);
}

export function forgetDraft(key) { if (key) removeKey(key); }

/**
 * What to put back into the form: stored values for fields the form still shows,
 * minus those a direct gesture (forcedValues -- the calendar "+" on a day) set
 * for THIS open, which outrank yesterday's input.
 */
export function restorableValues(entry, allowedTitles, forcedValues) {
  const out = {};
  if (!entry?.values) return out;
  const forced = forcedValues || {};
  Object.entries(entry.values).forEach(([t, v]) => {
    if (allowedTitles.has(t) && !(t in forced)) out[t] = v;
  });
  return out;
}

/** Drop every expired draft (all users, all forms) -- once per page load. */
let _swept = false;
export function sweepDrafts(now = Date.now()) {
  if (_swept) return;
  _swept = true;
  listKeys(DRAFT_PREFIX).forEach(k => { readDraft(k, now); });
}

/** T2150: drop EVERY stored draft on logout. Keys carry the e-mail, so another account
 *  never reads them -- this is hygiene: unsaved input of a signed-out person should not
 *  sit in a shared browser for the rest of its 7 days. */
export function clearAllDrafts() {
  listKeys(DRAFT_PREFIX).forEach(k => removeKey(k));
}
