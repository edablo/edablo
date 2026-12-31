// SPDX-License-Identifier: AGPL-3.0-or-later
// api/rowEdits.js -- T2728: several single-row edits in one request (POST rows/patch-each).
// The same edits as patchBrRecord per row, with the same rights for every row; Baserow
// recalculates once instead of once per row (13 rows: 6 s instead of 44 s).
import { apiFetch, jsonOrThrowQuiet } from './client';
import { rowCtxQS, countedWrite } from './baserow';

export const ROW_EDITS_MAX = 200;   // = backend/row_batch.MAX, the rows of one request

// The answer of one row -> null when it is stored, else the Error the single edit would have
// thrown. `unknown` reads like a request without an answer (proposalProbe.outcomeUnknown).
async function errorOf(r, stopped) {
  if (r?.status === 'ok') return null;
  if (r?.status === 'refused') {
    try { await jsonOrThrowQuiet({ ok: false, status: r.code || 422, json: async () => ({ detail: r.detail }) }); } catch (e) { return e; }
  }
  if (r?.status === 'skipped') return Object.assign(new Error(stopped === 'time' ? 'Not sent: the server was busy' : 'Not sent: an earlier record was not saved'), { notSent: true });
  return Object.assign(new Error('The server did not confirm this record'), { status: r?.code || 504, isDbError: true });
}

/**
 * rows = [{ id, values: { <field title>: value } }], no id twice. Resolves to one entry per
 * row, in order: null (stored) or an Error. Rejects only when a request got no usable answer
 * before anything was stored; later, its rows carry that error.
 * whole: a row refused beforehand means that nothing is written.
 */
export async function patchRowsEach(tableId, rows, pageId = null, widgetId = null, { headers, whole = false } = {}) {
  const out = [];
  let left = rows;
  while (left.length) {
    const part = left.slice(0, ROW_EDITS_MAX);
    let res;
    try {
      res = await countedWrite(() => apiFetch(`/api/baserow/tables/${tableId}/rows/patch-each` + rowCtxQS(pageId, widgetId), {
        method: 'POST', body: JSON.stringify({ rows: part, whole }), ...(headers ? { headers } : {}),
        timeoutMs: 180_000, noOfflineReport: true,
      }).then(jsonOrThrowQuiet));
    } catch (e) {
      if ([502, 503, 504].includes(e?.status)) e.isDbError = true;   // no answer, not a refusal
      if (!out.length) throw e;
      return [...out, ...part.map(() => e), ...await Promise.all(left.slice(part.length).map(() => errorOf({ status: 'skipped' })))];
    }
    const said = Array.isArray(res?.rows) && res.rows.length === part.length ? res.rows : part.map(() => null);
    // Out of time: the rows that were not sent go in the next request.
    const sent = res?.stopped === 'time' ? said.findIndex(r => r?.status === 'skipped') : -1;
    const n = sent > 0 ? sent : part.length;
    out.push(...await Promise.all(said.slice(0, n).map(r => errorOf(r, res?.stopped))));
    left = left.slice(n);
    if (out.some(Boolean) && (whole || (res?.stopped && res.stopped !== 'time'))) {
      return [...out, ...await Promise.all(left.map(() => errorOf({ status: 'skipped' })))];
    }
  }
  return out;
}
