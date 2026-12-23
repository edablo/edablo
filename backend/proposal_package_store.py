# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_package_store.py -- T2519: the two writes a proposal with linked
# steps needs on its panel.ai_proposals row, beside ai_proposals.transition:
#   store_resolution  while it is applied: the steps with the real ids found so far
#   replace_waiting   while it waits: the smaller proposal after a part was taken out
# Both are compare-and-set on the status, like every other write on that row.
import json

from . import ai_proposals


def store_resolution(tenant_id, pid, proposal, floor):
    """T2519: while `pid` is being applied, store its ops with the real ids found so far
    (proposal_package.resolve_ops) and the id floor with the verified bindings. Returns
    the row, or None when the proposal is no longer `applying`."""
    conn = ai_proposals._conn()
    try:
        with conn, conn.cursor() as cur:
            ai_proposals._ensure(cur)
            cur.execute(f"UPDATE {ai_proposals.TABLE} SET proposal=%s::jsonb, id_floor=%s::jsonb "
                        "WHERE id=%s AND tenant_id=%s AND status='applying' RETURNING id",
                        (json.dumps(proposal, default=str), json.dumps(floor, default=str), pid, tenant_id))
            hit = cur.fetchone()
    finally:
        conn.close()
    return ai_proposals.get(tenant_id, pid) if hit else None


def replace_waiting(tenant_id, pid, proposal, description):
    """T2519: a part was taken out of a package that still waits -- store the smaller
    proposal in its place. None when it is no longer `proposed`."""
    conn = ai_proposals._conn()
    try:
        with conn, conn.cursor() as cur:
            ai_proposals._ensure(cur)
            cur.execute(f"UPDATE {ai_proposals.TABLE} SET proposal=%s::jsonb, description=%s::jsonb, ops_count=%s, "
                        "risk=%s, page_ids=%s::jsonb WHERE id=%s AND tenant_id=%s AND status='proposed' RETURNING id",
                        (json.dumps(dict(proposal, id=pid), default=str),
                         json.dumps(description, default=str) if description is not None else None,
                         len(proposal.get("ops") or []), proposal.get("risk") or "low",
                         json.dumps(ai_proposals.page_ids_of(proposal)), pid, tenant_id))
            hit = cur.fetchone()
    finally:
        conn.close()
    return ai_proposals.get(tenant_id, pid) if hit else None
