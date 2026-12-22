# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/stat_link_labels.py  (T1430)
# Link-label population for the Stat/aggregate read path, lifted out of
# router_stat.py so the loop can be exercised without a database -- and so the
# router stays under the file-size ratchet it was pushed over when this logic
# grew its explanation. Leaf module: it takes an OPEN cursor and touches
# nothing else.
from .observability.swallow import swallow
from . import sql_ident as _sid

def _populate_link_labels(cur, ltar: dict, rows: list) -> None:
    """Fill each LTAR field's labels from its junction table, one field at a time.

    T1430 -- why every field runs inside its own SAVEPOINT. `pg_connect()` hands
    back a connection with `autocommit = False` (pg.py), so a single failing
    statement aborts the whole transaction and EVERY later `cur.execute()` on
    that connection raises InFailedSqlTransaction. The `swallow` below then
    reported the cascade instead of the cause, and the user saw a widget with
    some link columns filled and the rest silently empty -- no error anywhere.
    Measured 2026-09-03 (GlitchTip, release 937a07b6, one trace_id 5417d558):
    4x UndefinedColumn on a self-link column name, followed by 8x
    InFailedSqlTransaction from this frame. That trigger was fixed in 9373bafe
    [T1347]; the cascade that turned ONE bad field into ALL of them was not,
    and it will return with the next schema surprise.

    A SAVEPOINT is used rather than `conn.rollback()` because the caller is
    mid-transaction with the row set already read: rolling the whole
    transaction back to rescue one optional label column is a bigger hammer
    than the problem, while ROLLBACK TO SAVEPOINT restores exactly the state
    the failing statement spoiled.
    """
    for lf, lmeta in ltar.items():
        if not lmeta or not lmeta.get("rel_id") or not lmeta.get("pf_col"):
            continue
        try:
            # Every statement for this field lives inside the try, SAVEPOINT and
            # RELEASE included: this function exists because a broken connection
            # must degrade one field rather than take the request down, and a
            # SAVEPOINT issued outside the guard would itself raise on an
            # already-aborted transaction -- the same mistake one level up.
            cur.execute("SAVEPOINT link_field")
            # Read inside the try on purpose: a malformed lmeta used to raise
            # KeyError here and be swallowed per field, and that stays true.
            rel_id = lmeta["rel_id"]
            main_col = lmeta["main_col"]
            linked_col = lmeta["linked_col"]
            linked_tid = lmeta["linked_tid"]
            pf_col = lmeta["pf_col"]
            cur.execute(
                f"""SELECT r."{ main_col }", r."{ linked_col }", t."{ pf_col }"
                    FROM "{ _sid.rel(rel_id) }" r
                    JOIN "{ _sid.tbl(linked_tid) }" t ON t.id = r."{ linked_col }"
                    WHERE NOT t.trashed"""
            )
            link_map: dict = {}
            for main_id, lnk_id, lnk_label in cur.fetchall():
                link_map.setdefault(main_id, []).append(
                    {"id": lnk_id, "value": str(lnk_label) if lnk_label is not None else ""}
                )
            for row in rows:
                row[lf] = link_map.get(row["Id"], [])
            cur.execute("RELEASE SAVEPOINT link_field")
        except Exception:
            try:
                cur.execute("ROLLBACK TO SAVEPOINT link_field")
            except Exception:
                # The connection itself is gone, not just this statement: every
                # remaining field would fail the same way, so stop instead of
                # logging the same corpse once per field. Their columns keep the
                # empty default set by the caller.
                swallow('router_stat.link_labels_rollback', field=lf)
                return
            swallow('router_stat.link_labels', field=lf)   # T1348: the column stays unlabelled, counted

