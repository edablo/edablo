# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2430 -- a GROUP BY over a field with many distinct values must not return them all.

fetch_capped asks for one row more than the cap; refuse_if_capped (called after the
caller's own try/except, so its message is not replaced by the generic one) turns
"got more than the cap" into a 400 that says what to do. Nothing is cut silently.
"""
from fastapi import HTTPException


def fetch_capped(cur, sql, params, cap):
    cur.execute(sql + " LIMIT %d" % (int(cap) + 1), params)
    return cur.fetchall()


def refuse_if_capped(rows, cap):
    if len(rows) > cap:
        raise HTTPException(400, "Too many distinct groups (limit %d): pick a coarser field or add a filter." % cap)
    return rows
