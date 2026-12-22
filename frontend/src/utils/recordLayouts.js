// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordLayouts.js
import * as Sentry from '@sentry/react';
// Shared record-layout resolution (E7 S3, rewritten T913).
//
// T913: a PINNED layoutId that no longer resolves is an ERROR, not something to
// paper over. It used to fall back to the table default (and, with no layouts
// at all, to the flat drawer), so deleting a layout left every widget pinned to
// it opening a different one and nobody found out. Callers need to tell that
// case apart from "never pinned", which is why the old boolean `strict` flag is
// gone: it collapsed missing and none into the same null.
//
//   { layout, missing, unset }
//   unset   -> nothing was ever picked. T927: this used to resolve to the table
//              default and then to the first layout; now it opens nothing, so
//              every record view is a choice somebody made on purpose.
//   missing -> picked, then deleted (T913).
//   neither -> layout is the pinned one.
// The two non-states are kept apart because "deleted" and "never selected" are
// different bugs for whoever has to fix them.
export function resolveLayout(layouts, layoutId) {
  const list = Array.isArray(layouts) ? layouts : [];
  if (!layoutId) return { layout: null, missing: false, unset: true };
  const exact = list.find((l) => l.layoutId === layoutId) ?? null;
  return { layout: exact, missing: !exact, unset: false };
}

// ── T1009: the per-table ROW-CLICK pin ──────────────────────────────
// `clickLayoutId` on the envelope ROOT is what an open with NO widget behind it
// resolves to -- a Raw Data row click, a global-search hit, a notification
// deep-link, a linked-record chip. Absent means the affordance is not offered at
// all; it is NEVER auto-filled, and the per-item `default` flag is deliberately
// not reused for it (the server forces that flag onto the first layout, so it
// would resurrect the implicit fallback T927 removed).
export function clickLayoutIdOf(envelope) {
  const v = envelope && typeof envelope === 'object' ? envelope.clickLayoutId : null;
  return (typeof v === 'string' && v.trim()) ? v.trim() : null;
}

// What to SAY when an open cannot be honoured, and to whom (T1009).
//
// The two diagnostics that exist today ("nothing picked", T927; "the pinned
// layout was deleted", T913) both end in "pick another one in the widget setup"
// -- an instruction only a designer can follow. A live user has no widget setup
// to open, so for them the sentence is noise that names a surface they cannot
// reach, and the thing that would actually help -- somebody being told -- never
// happens. View-As reads as live on purpose: previewing a role has to show what
// that role gets (T940).
//
// Silence is NOT one of the answers here. This is only ever called once an
// affordance was offered, i.e. an intent was declared and cannot be met; the
// case with no intent at all (no pin, no widget enlarge toggle) never reaches a
// message because there is nothing to click.
export const LAYOUT_ISSUE_LIVE = 'This record view is unavailable — please report it.';

// ONE branch for a sentence that has to come out of two stores. Some of these
// surfaces are translated (RecordDetailView, via viewState.*) and some are not
// (the host stack's overlay, the master-detail pane) -- so `t` is optional and
// the English literals below are the fallback for the untranslated callers.
// What must NOT be duplicated is the DECISION of which sentence applies: two
// copies of that is how one surface ends up still telling a live user to open
// the widget setup.
const _ISSUE_KEY = {
  live:    'viewState.layoutUnavailable',
  unset:   'viewState.layoutNotSelected',
  deleted: 'viewState.layoutDeleted',
};
const _ISSUE_EN = {
  live:    LAYOUT_ISSUE_LIVE,
  unset:   'No record layout selected. Pick one in the widget setup.',
  deleted: 'This record layout was deleted. Pick another one in the widget setup.',
};

export function layoutIssueMessage(issue, isDesigner, t = null) {
  if (!issue) return null;
  const which = !isDesigner ? 'live' : (issue === 'deleted' ? 'deleted' : 'unset');
  return typeof t === 'function' ? t(_ISSUE_KEY[which]) : _ISSUE_EN[which];
}

// ── T1009 S6: a pin that points at nothing must not wait to be noticed ──
// A dangling pin (the pinned layout was deleted) is deliberately NOT auto-cleared
// -- clearing it would turn "missing" into "never set" and silently kill the row
// click, which is the failure T913 removed. So it stays, the click keeps its
// affordance, and the person who gets there sees a neutral line asking them to
// report it. That line is the LAST line of defence, not the detection: it needs
// somebody to notice, care, and write in. This is the detection.
//
// Fired from the shared read (useRecordLayouts) rather than from a click, so it
// arrives whether or not anyone happens to click; deduped per table+pin per
// session so one broken table is one issue, not one per render. Pinned
// fingerprint for the same reason as the other markers (T1133): unpinned,
// GlitchTip groups on the minified calling stack and one marker becomes a fresh
// issue every release.
const _reportedPins = new Set();

export function reportDanglingClickPin(tableId, envelope) {
  const pin = clickLayoutIdOf(envelope);
  if (!pin) return false;
  const layouts = Array.isArray(envelope?.layouts) ? envelope.layouts : [];
  if (layouts.some(l => l?.layoutId === pin)) return false;
  const key = `${tableId}:${pin}`;
  if (_reportedPins.has(key)) return true;
  _reportedPins.add(key);
  try {
    Sentry.captureMessage('record-click-pin-unresolvable', {
      level: 'warning',
      fingerprint: ['record-click-pin-unresolvable'],
      extra: {
        table_id: String(tableId),
        click_layout_id: pin,
        layout_ids: layouts.map(l => l?.layoutId).filter(Boolean).slice(0, 20),
        path: typeof window !== 'undefined' ? window.location?.pathname : null,
      },
    });
  } catch { /* telemetry must never break a render */ }
  return true;
}
