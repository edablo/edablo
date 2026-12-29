# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2696 -- one request's time in the database.

A totals request (footer, tabs, pivot) may run many statements, each as wide as the
table. TimeBudget(cur) gives all of them together SECONDS: arm() before a statement
sets what is left as its statement_timeout (for this transaction only, so the pooled
connection comes back as it was) and answers 503 when nothing is left."""
import contextlib
import sys
import time

from fastapi import HTTPException
from psycopg2.errors import QueryCanceled

SECONDS = 30.0      # ordinary totals take milliseconds
TOO_SLOW = "This calculation takes too long. Narrow the filter and try again."


@contextlib.contextmanager
def answers_when_stopped():
    """A statement the database stopped is the 503 above, not a 500. Also a decorator. An
    `except Exception` inside must not keep it: see rollback_unless_stopped."""
    try:
        yield
    except QueryCanceled:
        raise HTTPException(status_code=503, detail=TOO_SLOW)


def rollback_unless_stopped(conn):
    """For an `except Exception` that goes on without the statement's result."""
    if isinstance(sys.exc_info()[1], QueryCanceled):
        raise HTTPException(status_code=503, detail=TOO_SLOW)
    conn.rollback()


class TimeBudget:
    def __init__(self, cur, seconds=None):
        self.cur = cur
        self.end = time.monotonic() + (SECONDS if seconds is None else seconds)

    def arm(self):
        left = self.end - time.monotonic()
        if left <= 0:
            raise HTTPException(status_code=503, detail=TOO_SLOW)
        self.cur.execute("SET LOCAL statement_timeout = %s", (int(left * 1000) + 1,))

    @contextlib.contextmanager
    def limit(self):
        """arm(), and a statement the database stopped answers the same 503."""
        self.arm()
        with answers_when_stopped():
            yield


def limited_cursor(conn, seconds=None):
    """A cursor whose statements, until the transaction ends, are each stopped after SECONDS."""
    cur = conn.cursor()
    TimeBudget(cur, seconds).arm()
    return cur
