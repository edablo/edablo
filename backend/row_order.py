# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/row_order.py -- T2584: room between records that share ONE position.
#
# Records added at the same moment (parallel requests of a form, an import or a copy) get the
# same value in Baserow's `order` column. They are then read by `order, id`. "In front of R"
# is worked out from the value alone, so Baserow puts the record in front of EVERY record that
# shares it. make_room gives the records of that one group values of their own first.
#
# Written straight to the column, as Baserow does it itself when a gap runs out
# (recalculate_full_orders): no record is changed in the eyes of the history, the webhooks,
# the automations or "last modified", and the order everybody sees stays the same.
from fastapi import HTTPException

from .baserow_client import _pg
from .pg import PgError

_MIN_STEP = "0.000001"   # closer than this Baserow's own arithmetic (floats) is no longer exact


def make_room(tid, before_id, moving=None):
    """Before a record is put in front of `before_id`. Returns how many records got a position."""
    if before_id in (None, "", 0, "0"):
        return 0
    before_id, t = int(before_id), '"database_table_%d"' % int(tid)
    try:
        conn = _pg()
        try:
            with conn, conn.cursor() as cur:
                cur.execute('SELECT 1 FROM %s r JOIN %s a ON a."order" = r."order" AND a.id < r.id AND NOT a.trashed '
                            'AND a.id IS DISTINCT FROM %%s WHERE r.id = %%s LIMIT 1' % (t, t), (moving, before_id))
                if cur.fetchone() is None:
                    return 0
                cur.execute("SET LOCAL lock_timeout = '3s'")
                # Records in the trash too: one that is restored comes back to its place.
                cur.execute('SELECT id, "order" FROM %s WHERE "order" = (SELECT "order" FROM %s WHERE id = %%s) '
                            'ORDER BY id FOR UPDATE' % (t, t), (before_id,))
                group = cur.fetchall()
                ids = [r[0] for r in group]
                if before_id not in ids[1:]:
                    return 0   # somebody else made room while this one waited
                n, at = len(ids), group[0][1]
                cur.execute('SELECT COALESCE(MIN("order"), %%s + %%s), COALESCE(MIN("order"), %%s + %%s) - %%s >= %%s * %s '
                            'FROM %s WHERE "order" > %%s' % (_MIN_STEP, t), (at, n, at, n, at, n, at))
                upto, fits = cur.fetchone()
                if fits:
                    cur.execute('UPDATE %s t SET "order" = %%s + (%%s - %%s) * (g.k - 1) / %%s '
                                'FROM unnest(%%s::int[]) WITH ORDINALITY g(id, k) WHERE t.id = g.id AND g.k > 1' % t,
                                (at, upto, at, n, ids))
                else:   # no room beside them: whole numbers for the table, Baserow's own way out
                    cur.execute('UPDATE %s t SET "order" = g.k FROM (SELECT id, row_number() OVER (ORDER BY "order", id) k '
                                'FROM %s) g WHERE t.id = g.id AND t."order" <> g.k' % (t, t))
                return cur.rowcount
        finally:
            conn.close()
    except PgError:
        from .observability.swallow import swallow
        swallow("row_order.make_room", table=int(tid))
        raise HTTPException(503, "The list is being changed by somebody else right now. Nothing was moved. Try again.")
