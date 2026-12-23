// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalAccess.js -- T2562: the table_access.save executor and its inverse.
//
// Who sees a table, over the route of the owner's own dialog (state/tableAccess.js).
// It works at once, not after Publish. The server stamped `target.before` when the
// proposal was made and refuses the apply when the access changed since; the stored
// inverse carries the list the SERVER read under the lock (backend/proposal_inverse.py).
// Rules: backend/proposal_access.py. The connector's builder.py carries the same pair.
import { apiGet, apiPut } from '../api/client';
import { loadTableAccess } from './tableAccess';

/** Does this proposal change who sees or edits data? Such a change works at once, without Publish. */
export const changesAccess = (ops) => (ops || []).some(o => o?.kind === 'table_access.save'
  || (o?.kind === 'field_meta.save' && ['roleAccess', 'editRoles', 'addRoles'].some(k => k in (o.payload || {}))));

const key = (roles) => JSON.stringify([...(roles || [])].sort());

async function rolesNow(tableId) {
  const r = await apiGet('/api/table-access');
  return r?.tables?.[String(tableId)] || [];
}

/** Write one table's role list ([] = everyone) with the proposal's provenance headers. */
export async function writeTableRoles(tableId, roles, h) {
  const saved = await apiPut(`/api/table-access/${tableId}`, { roles }, h);
  loadTableAccess().catch(() => { /* badges only: the next open of Databases reads it again */ });
  return saved;
}

/** Why this table_access.restore must not run (somebody changed the access since), or null. */
export async function tableAccessChangedSince(inv) {
  if (!Array.isArray(inv?.applied?.roles)) return null;
  if (key(await rolesNow(inv.tableId)) === key(inv.applied.roles)) return null;
  const e = new Error(`who may see table ${inv.tableId} was changed after the proposal; nothing was undone`);
  e.status = 409;
  return e;
}

// Executor contract as in proposalApply.js: { result, inverse, undo, redo }.
export async function execTableAccessSave(op, ctx = {}) {
  const { tableId } = op.target;
  const h = { headers: ctx.headers };
  const before = await rolesNow(tableId);
  const roles = op.payload.roles;
  const saved = await writeTableRoles(tableId, roles, h);
  const inverse = { kind: 'table_access.restore', tableId, restore: { roles: before }, applied: { roles } };
  return {
    result: saved,
    inverse,
    undo: async () => {
      const why = await tableAccessChangedSince(inverse);
      if (why) throw why;
      return writeTableRoles(tableId, before, h);
    },
    redo: () => writeTableRoles(tableId, roles, h),
  };
}
