// SPDX-License-Identifier: AGPL-3.0-or-later
// state/droppedConditions.js -- T2301: which saved filter conditions a widget's
// reads had to SKIP, so the widget can say its answer is wider than its filter.
//
// The server (filters_sql) cannot build some conditions -- an operator the field
// type has no SQL for, an operand it cannot read, a field that is gone -- and
// then leaves them out, so the result is WIDER than what was saved. Since T2301
// the data reads answer `dropped_conditions: [{field, name, operator, reason}]`
// (only the drops that WIDEN: a missing alternative in an OR, e.g. the
// all-columns search over a file field, narrows and is not listed).
//
// One place sees every read: api/client.js hands each JSON answer here
// (`noteDroppedConditions`). The answer is filed under the widget that asked
// (widgetId from the query string or the body) and under the KIND of read, so a
// tab-count answer with nothing dropped does not erase what the grid read said.
// The marker shows the union. Every read of a kind REPLACES that kind's entry:
// a fixed filter clears the marker on its next refresh, no toast, no history.

const KINDS = [
  // [kind, path test]. Single-row reads (/data/<id>, ?row_id=, ?row_ids=) are not
  // listed: they answer for a record, not for the widget's filter.
  ['data', (p) => /^\/api\/baserow\/tables\/[^/]+\/data(\?|$)/.test(p) && !/[?&]row_ids?=/.test(p)],
  ['tabs', (p) => /^\/api\/baserow\/tables\/[^/]+\/tab-counts$/.test(p)],
  ['footer', (p) => /^\/api\/baserow\/tables\/[^/]+\/aggregate$/.test(p)],
  ['chart', (p) => /^\/api\/baserow\/tables\/[^/]+\/chart-aggregate$/.test(p)],
  ['pivot', (p) => /^\/api\/baserow\/tables\/[^/]+\/pivot-aggregate$/.test(p)],
  ['stat', (p) => /^\/api\/(stat|widget-aggregate)(\?|$)/.test(p)],
];

const byWidget = new Map();   // widgetId -> { [kind]: drops[] }
const merged = new Map();     // widgetId -> stable union array (for useSyncExternalStore)
const listeners = new Set();
const EMPTY = Object.freeze([]);

function _queryParam(path, key) {
  const q = String(path).split('?')[1];
  if (!q) return null;
  try { return new URLSearchParams(q).get(key); } catch { return null; }
}

function _same(a, b) {
  if (a.length !== b.length) return false;
  return a.every((x, i) => x.field === b[i].field && x.operator === b[i].operator && x.reason === b[i].reason);
}

function _union(kinds) {
  const out = [];
  const seen = new Set();
  Object.values(kinds).forEach((list) => (list || []).forEach((d) => {
    const k = `${d.field}|${d.operator}|${d.reason}`;
    if (seen.has(k)) return;
    seen.add(k);
    out.push(d);
  }));
  return out;
}

export function reportDropped(widgetId, kind, drops) {
  if (!widgetId) return;
  const id = String(widgetId);
  const list = Array.isArray(drops) ? drops.filter((d) => d && typeof d === 'object') : [];
  const kinds = byWidget.get(id) || {};
  if (_same(kinds[kind] || EMPTY, list)) return;
  const next = { ...kinds, [kind]: list };
  byWidget.set(id, next);
  const u = _union(next);
  merged.set(id, u.length ? u : EMPTY);
  listeners.forEach((fn) => fn());
}

// Called by api/client.js with every parsed JSON answer. Never throws: a marker
// must not be able to break a read.
export function noteDroppedConditions(path, body, json) {
  try {
    if (!json || typeof json !== 'object') return;
    const p = String(path || '');
    if (p === '/api/widget-aggregate/batch') {
      const qs = Array.isArray(body?.queries) ? body.queries : [];
      const rs = Array.isArray(json.results) ? json.results : [];
      qs.forEach((q, i) => {
        if (rs[i] && !rs[i].error) reportDropped(q?.widgetId, 'stat', rs[i].dropped_conditions);
      });
      return;
    }
    const hit = KINDS.find(([, test]) => test(p));
    if (!hit) return;
    const wid = (body && body.widgetId) || _queryParam(p, 'widgetId');
    reportDropped(wid, hit[0], json.dropped_conditions);
  } catch {
    // silent-ok: a marker is a hint; the read it rides on already succeeded
  }
}

export function getDropped(widgetId) {
  return (widgetId && merged.get(String(widgetId))) || EMPTY;
}

export function subscribeDropped(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Test seam.
export function _resetDropped() {
  byWidget.clear();
  merged.clear();
}
