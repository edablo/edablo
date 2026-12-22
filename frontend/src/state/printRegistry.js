// SPDX-License-Identifier: AGPL-3.0-or-later
// state/printRegistry.js
// T45 -- per-widget "print state" registry.
//
// WHY THIS EXISTS. The PDF is rendered server-side FROM DATA, never from the DOM:
// the grid is virtualized (F13), so the DOM holds ~30 of N rows and a screenshot
// would silently drop the rest. But the server does not know WHAT THE USER IS
// LOOKING AT -- which columns are visible, which user filter / search / sort is
// active, which view tab is open. That lives only in the browser.
//
// So each data widget registers its own QUERY (never its values): the very payload
// it already sends to its own endpoint -- a table registers the /api/export/table
// body (T27), a chart the chart-aggregate body, a stat tile the aggregate query.
// /api/pdf/page re-runs those queries server-side with limit=0 and role-gating, so
// the client controls the VIEW and the server controls the DATA. Same split as the
// file export, no new trust surface.
//
// A widget that never registers (not mounted, e.g. a view tab the user never
// opened) is skipped on the printout with a visible note -- deliberately: printing
// it without its developer filter would show rows the widget never displays.

const _states = new Map();          // widgetId -> () => state | state

/**
 * Register (or replace) a widget's print state.
 * @param {string} widgetId
 * @param {object|function} state  the query payload, or a getter returning it
 *   (a getter is preferred: it is evaluated at print time, so it always reflects
 *   the CURRENT filter/sort/search without re-registering on every keystroke).
 * @returns {function} unregister -- call from the effect cleanup on unmount.
 */
export function registerPrintState(widgetId, state) {
  if (!widgetId) return () => {};
  _states.set(String(widgetId), state);
  return () => {
    // Only drop it if it is still ours (a remount may have re-registered already).
    if (_states.get(String(widgetId)) === state) _states.delete(String(widgetId));
  };
}

/** Snapshot every mounted widget's print state: { [widgetId]: {...} }. */
export function snapshotPrintStates() {
  const out = {};
  for (const [id, entry] of _states.entries()) {
    try {
      const st = (typeof entry === 'function') ? entry() : entry;
      if (st && typeof st === 'object') out[id] = st;
    } catch {
      /* a widget that cannot describe itself is simply absent -> skipped on paper */
    }
  }
  // T1396 finding: the document's timezone is the FIRST `tz` any widget state
  // reports (pdf_render._doc_tz, T803), and only the table's export state ever
  // set one -- so a page holding only a route map, a wizard, a scheduler or a
  // calculator printed every clock in UTC (measured: a 23:47 CEST plan printed
  // "21:47", the sheet's own header "9:56 PM" for a 23:56 print). Stamp the
  // viewer's zone once, here, on every state that does not carry its own, so no
  // widget has to remember it. Display-only -- never part of the query.
  let tz = '';
  try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch { tz = ''; }
  // T743: attach each widget's filter label, so the renderer can say WHY the
  // printout is narrowed. Display-only -- never part of the query.
  for (const id of Object.keys(out)) {
    const ctx = printContextOf(id);
    if (ctx) out[id] = { ...out[id], __ctx: ctx };
    if (tz && !out[id].tz) out[id] = { ...out[id], tz };
  }
  // T1142 S8: a SECTION registers a context but has no print state of its own --
  // it renders no data, it narrows what its widgets render. Without this second
  // pass its label would be dropped here, because the loop above can only decorate
  // ids that already produced a state. Emitted as a context-ONLY entry; the
  // renderer looks it up by section id and prints the same grey line under the
  // section title that a widget gets under its heading.
  for (const id of listPrintContexts()) {
    if (out[id]) continue;
    const ctx = printContextOf(id);
    if (ctx) out[id] = { __ctx: ctx };
  }
  return out;
}

// ── T743: what the user is FILTERING BY ──────────────────────────────────────
// The states above already carry the live filters (a table registers
// effectiveFilters = user + quick + tab), so the printout has always shown the
// right ROWS. What it could not show is WHY: a "Braki" tab over a quiet month
// prints exactly like an unfiltered calendar with nothing in it, and the reader
// cannot tell "no gaps" from "nothing printed". A filter that changes the data
// but leaves no trace on paper makes the document ambiguous.
//
// So widgets may also register a short human LABEL for their active narrowing
// ("Braki", "Pracownik: Nowak Piotr"). Labels are display-only -- they
// never take part in the query -- and are attached to the state under __ctx,
// which the renderer prints as one grey line under the heading. A widget with
// nothing to say registers nothing and its printout stays clean.
const _contexts = new Map();        // widgetId -> () => string | string

export function registerPrintContext(widgetId, label) {
  if (!widgetId) return () => {};
  _contexts.set(String(widgetId), label);
  return () => {
    if (_contexts.get(String(widgetId)) === label) _contexts.delete(String(widgetId));
  };
}

/** The label a widget (or section) registered, or '' — evaluated at print time. */
export function printContextOf(widgetId) {
  const entry = _contexts.get(String(widgetId));
  try {
    const v = (typeof entry === 'function') ? entry() : entry;
    return (typeof v === 'string') ? v.trim() : '';
  } catch {
    return '';
  }
}

/** Every id that has registered a context (T1142 S8: sections have one without
 *  having a print state, so the snapshot needs to know they exist). */
export function listPrintContexts() {
  return [..._contexts.keys()];
}
