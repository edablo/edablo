// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalFieldMeta.js -- T2116: the field_meta.save executor and its
// inverse, out of proposalApply.js (which crossed its size cap with them).
//
// field_meta.save is a PATCH of ONE field's EDABLO settings (Location, unique,
// display label...), laid over the envelope read NOW: the route takes the whole
// table's envelope, exactly as the field editor sends it (useFieldSave.js reads,
// merges one entry, PUTs). The inverse records, per key the op names, the value
// it had (null = absent), so the undo puts back exactly those keys and nothing a
// later edit touched. The merge rule is backend field_meta_schema.merge_entry_patch;
// the connector's builder.py carries the same one.
//
// Contract and inverse format: see proposalApply.js (executors) and
// backend/proposal_inverse.py (the server checks `restore` against the op).

import { putFieldMeta } from '../api/builder';
import { apiGet } from '../api/client';

function mergeMetaEntry(entry, patch) {
  const out = { ...(entry || {}) };
  for (const [k, v] of Object.entries(patch || {})) {
    if (v === null || v === undefined) delete out[k]; else out[k] = v;
  }
  return out;
}

// The write both directions use: read the envelope, change one entry, PUT it.
// Returns the entry as it was BEFORE, so the forward op can record its inverse.
export async function writeMetaPatch(tableId, fieldId, patch, h) {
  // Read past the schema cache: the before-state must be what is stored NOW.
  const env = await apiGet(`/api/field-meta/${tableId}`);
  const fkey = `field_${fieldId}`;
  const fields = { ...(env?.fields || {}) };
  const before = fields[fkey] || {};
  const next = mergeMetaEntry(before, patch);
  if (Object.keys(next).length) fields[fkey] = next; else delete fields[fkey];
  const saved = await putFieldMeta(tableId, { ...env, fields }, h);
  return { before, saved };
}

const canon = (v) => JSON.stringify(v ?? null, (_k, x) =>
  (x && typeof x === 'object' && !Array.isArray(x) ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : 1))) : x));

/** T2452: why this field_meta.restore must not run (a setting it would overwrite changed
 *  since the op wrote it), or null. Inverses stored before T2452 carry no `applied`. */
export async function fieldMetaChangedSince(inv) {
  const keys = Object.keys(inv.applied && typeof inv.applied === 'object' ? inv.applied : {});
  if (!keys.length) return null;
  const env = await apiGet(`/api/field-meta/${inv.tableId}`);
  const cur = (env?.fields || {})[`field_${inv.fieldId}`] || {};
  const moved = keys.filter(k => canon(cur[k]) !== canon(inv.applied[k]));
  if (!moved.length) return null;
  const e = new Error(`field ${inv.fieldId} of table ${inv.tableId}: setting(s) ${moved.join(', ')} were changed after the proposal; nothing was undone`);
  e.status = 409;
  return e;
}

// Executor contract as in proposalApply.js: { result, inverse, undo, redo }.
// undo == runInverse('field_meta.restore'), which calls writeMetaPatch the same way.
export async function execFieldMetaSave(op, ctx = {}) {
  const { tableId } = op.target;
  const fid = String(op.target.fieldId).startsWith('field_') ? String(op.target.fieldId).slice(6) : op.target.fieldId;
  const h = { headers: ctx.headers };
  const { before, saved } = await writeMetaPatch(tableId, fid, op.payload, h);
  const restore = {};
  for (const k of Object.keys(op.payload || {})) restore[k] = k in before ? before[k] : null;
  // T2452: `applied` = what this op wrote per key (null = key removed). Undo refuses when
  // a setting named here holds something else now (somebody changed it since).
  const applied = {};
  for (const k of Object.keys(op.payload || {})) applied[k] = op.payload[k] ?? null;
  const inverse = { kind: 'field_meta.restore', tableId, fieldId: fid, restore, applied };
  return {
    result: saved,
    inverse,
    undo: async () => { const why = await fieldMetaChangedSince(inverse); if (why) throw why; return writeMetaPatch(tableId, fid, restore, h); },
    redo: () => writeMetaPatch(tableId, fid, op.payload, h),
  };
}
