// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/jumpTab.js — T1013: one-shot handoff for "land on THIS filter tab".
// A StatTile jump action can name a curated user-filter tab on the widget it
// jumps to; this carries that choice across the navigation, exactly like
// utils/revealRow.js carries "scroll to this section".
//
// Why a one-shot token and NOT a write to `edablo_tab_<user>_<widget>` (the way
// the sibling view jump writes `edablo_view_<widget>`):
//   1. The jump is deliberately SINGLE-USE (the maintainer, 2026-08-12) -- it shows the
//      tab this time and leaves the user's own remembered pick untouched.
//   2. That storage key is only READ when the widget's filterPersistence is
//      'remember'; under 'reset' (a designer opt-out) nothing reads it, so
//      writing there would make the jump a silent no-op on exactly those
//      widgets.
//   3. Building the key needs the userScope from /me, which the sender does not
//      necessarily have resolved at click time.
//
// The payload is scoped to ONE widget: a token written for widget A is invisible
// to widget B, so a stale token cannot move a tab bar the sender never meant.
// TTL retires a token whose widget never mounted (jump to a page whose section
// renders a different view type, target removed, user navigated away mid-flight).
const KEY = 'edablo_jump_tab';
const TTL_MS = 30000;

export function writeJumpTab(widgetKey, tabId) {
  if (!widgetKey || !tabId) return;
  try {
    sessionStorage.setItem(KEY, JSON.stringify({
      widgetKey: String(widgetKey), tabId: String(tabId), ts: Date.now(),
    }));
  } catch (_e) { /* sessionStorage unavailable — jump degrades to the default tab */ }
}

/** Token for THIS widget, or null (wrong widget / expired / absent). Does not consume. */
export function peekJumpTab(widgetKey) {
  if (!widgetKey) return null;
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (!p || typeof p !== 'object' || (Date.now() - (p.ts || 0)) > TTL_MS) {
      sessionStorage.removeItem(KEY);
      return null;
    }
    if (String(p.widgetKey) !== String(widgetKey)) return null;
    return p.tabId || null;
  } catch (_e) { return null; }
}

/** Same as peek, but clears the token when it belonged to this widget. */
export function consumeJumpTab(widgetKey) {
  const tabId = peekJumpTab(widgetKey);
  if (tabId) { try { sessionStorage.removeItem(KEY); } catch (_e) { /* noop */ } }
  return tabId;
}
