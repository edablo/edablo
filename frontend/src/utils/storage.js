// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Thin, fail-silent wrappers around localStorage AND sessionStorage.
 * All callers should use these instead of the raw objects to avoid repetitive
 * try/catch blocks -- and because the raw getter THROWS outright in a private
 * window, in a browser blocking site data, and during thumbnail capture, so a
 * bare `localStorage.getItem` is a white page for that user and nothing at all
 * for us.
 *
 * T1177: the sessionStorage half was missing until now, and that was not a gap
 * in coverage but a gap in the RULE -- 47 of the 72 raw call sites in the tree
 * reach for sessionStorage, so "use the helper instead" was advice they could
 * not take. The gate (check_storage_access.py) went in together with these, so
 * that what it counts is debt somebody can actually pay down.
 */

// T998 S2: the Designer's layout lock. The key lives HERE, not next to either
// side that touches it: the Topbar owns the toggle and InterfacePage seeds its
// initial state from the same value, and a key spelled out twice is a key that
// eventually disagrees with itself. utils imports no components, so both can
// reach it without an import cycle.
export const LAYOUT_LOCK_KEY = 'edablo.layout.locked';

// The open data snapshot of this tab: api/client.js reads it at start and sends it with
// every request; leaving the session drops it (state/interfaceView.js). T2514
export const SNAPSHOT_KEY = 'edablo_snapshot';

/** Read a JSON-serialised value. Returns fallback on missing key or parse error. */
export function readJSON(key, fallback = null) {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return fallback;
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

/** Write a JSON-serialised value. Silently ignores storage errors. */
export function writeJSON(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch {}
}

/** Read a raw string value. Returns fallback (default null) on missing key or error. */
export function readRaw(key, fallback = null) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}

/** Write a raw string value. Silently ignores storage errors. */
export function writeRaw(key, value) {
  try { localStorage.setItem(key, value); } catch {}}

/** Remove a key. Silently ignores storage errors. */
export function removeKey(key) {
  try { localStorage.removeItem(key); } catch {}
}

// T2719: remembered search texts belong to the person who typed them. The same person finds
// them again after signing out and in; somebody else signing in here does not get them.
export function claimSearchTexts(person) {
  if (!person) return;
  try {
    const before = localStorage.getItem('edablo_searcher');
    if (before && before !== String(person)) listKeys('edablo_search_').forEach(removeKey);
    localStorage.setItem('edablo_searcher', String(person));
  } catch {}
}

/** Every localStorage key starting with `prefix` (T2056: form-draft sweep). [] on error. */
export function listKeys(prefix) {
  const out = [];
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(prefix)) out.push(k);
    }
  } catch {}
  return out;
}

/**
 * Widget clipboard (cross-page copy/paste, T18). One key, v2 shape
 * { version:2, widgets:[{type,config,w,h,...}], ts } with a 1h TTL. The reader
 * also accepts the legacy single shape {type,config,w,h} (no ts, never expires).
 */
const _CLIP_KEY = 'edablo_widget_clipboard';
const _CLIP_TTL = 3600000; // 1h

/** Widget clipboard contents as an array of specs (empty if missing/expired). */
export function readClipboardWidgets() {
  const e = readJSON(_CLIP_KEY, null);
  if (!e) return [];
  if (e.ts && Date.now() - e.ts > _CLIP_TTL) return [];
  if (Array.isArray(e.widgets)) return e.widgets;
  if (e.type) return [{ type: e.type, config: e.config, w: e.w, h: e.h }];
  return [];
}

/** Store an array of widget specs in the v2 clipboard shape. */
export function writeClipboardWidgets(widgets) {
  writeJSON(_CLIP_KEY, { version: 2, widgets, ts: Date.now() });
}

/** Forget the copied widgets (sign-out: the next person must not paste them). T2514 */
export function clearClipboardWidgets() { removeKey(_CLIP_KEY); }

/* ── sessionStorage: same five shapes, same fail-silent contract ───────────
 * Separate named exports rather than a `store` argument: the call site names
 * the lifetime it wants, so a per-tab value can never silently become a
 * permanent one by passing the wrong flag.
 */

/** Read a JSON-serialised per-tab value. Returns fallback on missing/parse error. */
export function readSessionJSON(key, fallback = null) {
  try {
    const raw = sessionStorage.getItem(key);
    if (raw === null) return fallback;
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

/** Write a JSON-serialised per-tab value. Silently ignores storage errors. */
export function writeSessionJSON(key, value) {
  try { sessionStorage.setItem(key, JSON.stringify(value)); } catch {}
}

/** Read a raw per-tab string. Returns fallback (default null) on missing key or error. */
export function readSessionRaw(key, fallback = null) {
  try { return sessionStorage.getItem(key) ?? fallback; } catch { return fallback; }
}

/** Write a raw per-tab string. Silently ignores storage errors. */
export function writeSessionRaw(key, value) {
  try { sessionStorage.setItem(key, value); } catch {}
}

/** Every sessionStorage key starting with `prefix` (T2591). [] on error. */
export function listSessionKeys(prefix) {
  try { return Object.keys(sessionStorage).filter(k => k.startsWith(prefix)); } catch { return []; }
}

/** Remove a per-tab key. Silently ignores storage errors. */
export function removeSessionKey(key) {
  try { sessionStorage.removeItem(key); } catch {}
}

/**
 * Key for a table's PER-USER session state (column widths, sort, grouping, row height).
 *
 * Third time is the fix: this state was keyed by tableId alone, so every widget over one
 * table shared one entry -- resizing a column in Raw Data resized it in every widget
 * (T257), a user filter tab moved in one widget moved in all (T270), and grouping the
 * invoices table also grouped the "Powiazane faktury" linked widget in a service record
 * (T1255). Each was patched where it hurt. The recurring cause is that the key was built
 * by hand at each site, and a scope you must remember to add is a scope somebody forgets.
 * Here it is an ARGUMENT: `scopeId` is the representation (widget instance + active view,
 * TableGrid's stateScopeId). Pass null ONLY for a host with no such identity (ListPanel),
 * which keeps the legacy per-table key on purpose.
 */
export function tableStateKey(prefix, tableId, scopeId) {
  if (!tableId) return null;
  return prefix + tableId + (scopeId ? '__' + String(scopeId) : '');
}
