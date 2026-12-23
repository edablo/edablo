// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/kioskRefresh.js -- when a kiosk page may reload itself, and when it must
// not (T1534 S3).
//
// A kiosk is a screen nobody is standing at: a wallboard in a hall, a tablet on a
// wall. It reloads on a timer so the numbers on it are not yesterday's. The whole
// difficulty is the case that contradicts the premise -- SOMEBODY IS STANDING AT
// IT AND TYPING. The maintainer's decision 2026-09-12, second question:
//
//   chosen   -- HOLD the refresh while a form has unsaved changes, AND SAY SO.
//   rejected -- hold silently: a held kiosk looks exactly like a broken one, and
//               nobody walks up to a wallboard to check whether it is stale.
//   rejected -- refresh anyway: it deletes work with no warning.
//
// ⚠ THE REJECTED OPTIONS DECIDE SOMETHING THE QUESTION DID NOT ASK, and it is
// written here because the next reader will have good reasons to assume the
// opposite: A KIOSK IS EDITABLE. Had it been read-only, the question would have
// had no subject and "refresh anyway" would have been correct. Do not "simplify"
// this by making kiosk pages read-only -- that reverses a decision, it does not
// tidy one.
//
// Pure and dependency-free on purpose: the timer, the Wake Lock and the banner
// are DOM, but WHETHER to refresh is a rule, and a rule can be asserted without a
// browser. Everything below is a decision the caller only executes.

/** Reasons a tick did not refresh. The caller shows the first one to the user. */
export const HELD_DIRTY = 'dirty';     // unsaved changes -- the one worth saying
export const HELD_HIDDEN = 'hidden';   // tab in the background: pointless, not held
export const HELD_EARLY = 'early';     // interval has not elapsed
export const HELD_OFF = 'off';         // this page is not a kiosk

/**
 * @param enabled     is THIS page a kiosk (page-config flag)
 * @param dirty       does any open form hold unsaved changes
 * @param hidden      is the tab in the background (document.hidden)
 * @param lastMs      when the last refresh happened (epoch ms; 0 = never)
 * @param nowMs       now (epoch ms) -- passed in, never read here, so this is testable
 * @param intervalMs  how often the page wants to reload
 * @returns {{refresh: boolean, held: string|null, announce: boolean}}
 *          `announce` is true ONLY for the hold a human needs explained. A tab in
 *          the background has nobody to explain it to, and "not yet" is not a hold
 *          at all -- announcing either would train people to ignore the banner,
 *          which is how the visible-hold decision loses its value.
 */
export function refreshDecision({ enabled, dirty, hidden, lastMs, nowMs, intervalMs }) {
  if (!enabled) return { refresh: false, held: HELD_OFF, announce: false };
  // Dirty is checked BEFORE the clock, so the banner appears the moment someone
  // starts typing -- not one interval later, when the refresh they are about to
  // lose would have been due. The point is to reassure the person standing there,
  // and reassurance that arrives after the scare is not reassurance.
  if (dirty) return { refresh: false, held: HELD_DIRTY, announce: true };
  if (hidden) return { refresh: false, held: HELD_HIDDEN, announce: false };
  const due = !(intervalMs > 0) ? false : (nowMs - (lastMs || 0)) >= intervalMs;
  if (!due) return { refresh: false, held: HELD_EARLY, announce: false };
  return { refresh: true, held: null, announce: false };
}

// A kiosk left at 5 s would hammer the API; one left at a day is not a kiosk. The
// floor is not a guess: the smoke run measures a cold page load at ~2 s, so
// anything under ~15 s spends most of its life loading.
export const MIN_INTERVAL_S = 15;
export const MAX_INTERVAL_S = 3600;
export const DEFAULT_INTERVAL_S = 120;

/**
 * The stored flag, normalised. Absent, malformed or disabled all mean "not a
 * kiosk" -- and they mean it IDENTICALLY, because a page whose kiosk block is
 * junk must render as an ordinary page rather than as a kiosk with guessed
 * numbers. An out-of-range interval is CLAMPED rather than rejected: the flag is
 * still a clear "yes, kiosk", and refusing the whole thing over a number would
 * turn a typo into a silently ordinary page.
 */
export function normaliseKiosk(raw) {
  if (!raw || typeof raw !== 'object' || raw.enabled !== true) {
    return { enabled: false, intervalS: DEFAULT_INTERVAL_S, keepAwake: false };
  }
  const n = Number(raw.intervalS);
  const intervalS = Number.isFinite(n)
    ? Math.min(MAX_INTERVAL_S, Math.max(MIN_INTERVAL_S, Math.round(n)))
    : DEFAULT_INTERVAL_S;
  // keepAwake defaults ON: a wallboard that sleeps is not showing anything, which
  // is the one thing a kiosk is for. It stays a separate flag because a kiosk on a
  // laptop somebody also uses should be allowed to sleep.
  return { enabled: true, intervalS, keepAwake: raw.keepAwake !== false };
}

/**
 * What the Kiosk switch stores (T2523). A page that is not a kiosk normalises to
 * keepAwake: false, and saving that together with enabled: true switched the
 * wake lock off for good, against the default above and the manual.
 */
export function switchKiosk(k, on) {
  return on ? { ...k, enabled: true, keepAwake: true } : { ...k, enabled: false };
}
