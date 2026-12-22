// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/revealRow.js — T230 S3: sessionStorage handoff for "reveal in context".
// GlobalSearch writes a payload {pageId, sectionId, widgetId, tableId, rowId, ts}
// before navigating; InterfacePage PEEKS it (section scroll) and the target
// widget's row-reveal CONSUMES it (one-shot). TTL keeps a payload that never
// found its widget (other view type, filtered-out row) from going stale.
const KEY = 'edablo_reveal';
const TTL_MS = 30000;

export function writeReveal(payload) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ ...payload, ts: Date.now() }));
  } catch (_e) { /* sessionStorage unavailable — reveal degrades to plain nav */ }
}

export function peekReveal() {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (!p || typeof p !== 'object' || (Date.now() - (p.ts || 0)) > TTL_MS) {
      sessionStorage.removeItem(KEY);
      return null;
    }
    return p;
  } catch (_e) { return null; }
}

export function consumeReveal() {
  const p = peekReveal();
  if (p) { try { sessionStorage.removeItem(KEY); } catch (_e) { /* noop */ } }
  return p;
}
