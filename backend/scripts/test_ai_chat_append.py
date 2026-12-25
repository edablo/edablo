#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_chat_append.py
# T2586 -- an answer that ends after its conversation was deleted.
# Run from repo root:  python3 backend/scripts/test_ai_chat_append.py
#
# The person deletes a conversation while the assistant still streams; the
# `finally` of the stream then calls ai_chat.append() for a thread that is gone.
# It must store nothing and report nothing. Every OTHER failure is still reported.
#
# The first part needs no database. The second runs the real SQL, with the DELETE
# committing while the append waits, against a THROWAWAY Postgres (SKIP without):
#   EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55432 user=postgres password=x dbname=postgres"
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import psycopg2                                          # noqa: E402

from backend import ai_chat                              # noqa: E402

FAILS = []
REPORTED = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


ai_chat.swallow = lambda where, **ctx: REPORTED.append((where, sys.exc_info()[0]))


# ---- no database: a fake that keeps the one rule that matters, the foreign key

class FakeDb:
    def __init__(self):
        self.threads, self.messages, self.fail = {"thr_a"}, [], None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return self

    def close(self):
        pass

    def execute(self, sql, args=()):
        if self.fail:
            raise self.fail
        if not sql.startswith("INSERT INTO %s " % ai_chat.MESSAGES):
            return
        if "FROM %s " % ai_chat.THREADS in sql:       # the row comes from the thread
            if args[-1] in self.threads:
                self.messages.append(args[-1])
        elif args[0] in self.threads:
            self.messages.append(args[0])
        else:
            raise psycopg2.errors.ForeignKeyViolation("ai_chat_messages_thread_id_fkey")


fake = FakeDb()
_real_conn, _real_ddl = ai_chat._conn, ai_chat._DDL_DONE
ai_chat._conn, ai_chat._DDL_DONE = lambda: fake, True

ai_chat.append("thr_a", "user", "hello")
check("a live conversation gets the line", fake.messages == ["thr_a"] and not REPORTED)
fake.threads.clear()
ai_chat.append("thr_a", "assistant", "late answer")
check("deleted conversation: nothing stored", fake.messages == ["thr_a"])
check("deleted conversation: nothing reported", not REPORTED)
check("deleted conversation: it does not come back", not fake.threads)
fake.fail = psycopg2.OperationalError("server closed the connection")
ai_chat.append("thr_a", "assistant", "x")
check("another database error is still reported",
      REPORTED == [("ai_chat.append", psycopg2.OperationalError)])

ai_chat._conn, ai_chat._DDL_DONE = _real_conn, _real_ddl


# ---- real Postgres: the DELETE commits while the append is on its way

def real_pg(dsn):
    ai_chat._conn = lambda: psycopg2.connect(dsn)
    ai_chat._DDL_DONE = False
    REPORTED.clear()

    def rows(tid):
        conn = psycopg2.connect(dsn)
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SELECT (SELECT count(*) FROM %s WHERE id = %%s), "
                            "(SELECT count(*) FROM %s WHERE thread_id = %%s)"
                            % (ai_chat.THREADS, ai_chat.MESSAGES), (tid, tid))
                return cur.fetchone()
        finally:
            conn.close()

    def new_thread():
        return ai_chat.open_thread("_t2586", "_t2586", None, "test")[0]

    tid = new_thread()
    try:
        ai_chat.append(tid, "user", "it's 100% {fine}", {"files": ["a"]})
        got = ai_chat.messages("_t2586", "_t2586", tid)["messages"]
        check("PG: a live conversation gets the line as written",
              [(m["role"], m["text"], m["meta"]) for m in got]
              == [("user", "it's 100% {fine}", {"files": ["a"]})] and not REPORTED)
        ai_chat.append(tid, "assistant", "x", {"bad": "\x00"})   # jsonb refuses it
        check("PG: another database error is still reported",
              [w for w, _ in REPORTED] == ["ai_chat.append"] and rows(tid) == (1, 1))
        REPORTED.clear()

        deleter = psycopg2.connect(dsn)
        try:
            with deleter.cursor() as cur:        # deleted, not yet committed
                cur.execute("DELETE FROM %s WHERE id = %%s" % ai_chat.THREADS, (tid,))
            worker = threading.Thread(target=ai_chat.append, args=(tid, "assistant", "late"))
            worker.start()
            time.sleep(0.5)
            check("PG: the append waits for the running DELETE", worker.is_alive())
            deleter.commit()
            worker.join(10)
            check("PG: DELETE committed meanwhile: nothing stored, not back",
                  not worker.is_alive() and rows(tid) == (0, 0))
            check("PG: DELETE committed meanwhile: nothing reported", not REPORTED)
        finally:
            deleter.close()

        ai_chat.append(tid, "assistant", "later still")
        check("PG: after the DELETE: nothing stored, nothing reported",
              rows(tid) == (0, 0) and not REPORTED)
    finally:
        ai_chat.delete("_t2586", "_t2586", tid)


DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if DSN and "dbname=postgres" in DSN:
    real_pg(DSN)
else:
    print("SKIP the Postgres part: set EDABLO_TEST_PG_DSN to a throwaway Postgres (dbname=postgres)")

print("FAILED: %d" % len(FAILS) if FAILS else "OK")
sys.exit(1 if FAILS else 0)
