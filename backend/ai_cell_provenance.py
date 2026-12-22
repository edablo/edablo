# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_cell_provenance.py
# T24 S2 "override wins": the per-cell "AI computed" flag (panel.ai_provenance)
# is cleared when a HUMAN writes the cell through the ordinary row routes.
#
# Moved out of router_baserow_write.py with T2371, unchanged in behaviour: that
# router is the role-gated WRITE surface and sits on a size cap, and this is
# bookkeeping about a different table (the provenance flags), called from two
# places there after the write has already happened. The flags are SET by the AI
# fill path (router_ai_fill._fill_prov_set), which re-sets them AFTER it PATCHes
# through the same routes, so the net order stays correct.

from .pg import pg_connect
from .observability.swallow import swallow


def clear(tenant_id, tid, pairs):
    """T24 S2 override-wins: best-effort DELETE of per-cell AI provenance for the
    given (row_id, [field_db_ids]) pairs. A HUMAN write through the normal data
    path clears the "AI computed" flag, so a manually edited cell stops showing
    as AI-filled and a future auto-trigger (S3) will skip clobbering it. The AI
    apply flow PATCHes through this same path and re-sets its flags AFTERWARDS,
    so the net order stays correct. Cosmetic bookkeeping: swallow everything
    (incl. the table not existing yet -- it is created lazily on first set)."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            cur = conn.cursor()
            for rid, fids in pairs:
                if fids:
                    cur.execute(
                        "DELETE FROM panel.ai_provenance "
                        "WHERE tenant_id=%s AND table_id=%s AND row_id=%s AND field_id = ANY(%s)",
                        (tenant_id, int(tid), int(rid), [int(x) for x in fids]))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        swallow('ai_cell_provenance.clear', table=tid)


def fids_of(t2c, titles):
    """Map written field TITLES to db field ids via a _field_title_to_col map."""
    fids = []
    for k in titles:
        c = t2c.get(k, "")
        if isinstance(c, str) and c.startswith("field_"):
            try:
                fids.append(int(c.split("_", 1)[1]))
            except ValueError:
                pass
    return fids
