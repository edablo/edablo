# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_chat.py -- T2107 (AI Builder G2): the in-panel assistant's conversations.
#
# Two tables, both bookkeeping in panel.* like ai_usage / ai_proposals:
#   panel.ai_chat_threads   one row per conversation (tenant + user + mode + title)
#   panel.ai_chat_messages  the turns, in order
#
# A thread belongs to ONE user in ONE tenant, and every read and write here takes
# both: a thread id from another tenant or another user is "not found", never
# "forbidden" -- saying it exists would already tell the caller something.
#
# WHAT IS STORED: the text a person typed and the text the assistant answered,
# plus `meta` (proposal ids, tools used, rounds). NOT the tool transcript: the
# schema the model read is the tenant's current state and goes stale, and
# replaying it on every later turn would multiply the cost of a conversation.
# A continued thread therefore sends the model the TEXT of earlier turns; it
# reads the schema again when it needs it.
#
# MODE (T2134): a thread belongs to one assistant mode -- "design" (structure, the
# original assistant) or "ask" (data questions). Histories are separate per mode: a
# thread of the other mode is "not found" like another user's, so an Ask conversation
# can never be continued with the Designer's tools, or the reverse. Rows from before
# the column existed are "design" -- that was the only mode then.
#
# RETENTION: as panel.audit_log (T1146) -- a thread untouched for
# PURGE_AFTER_MONTHS is dropped with its messages.

import json
import secrets
import threading

from .audit import PURGE_AFTER_MONTHS
from .observability.swallow import swallow
from .pg import pg_connect

THREADS = "panel.ai_chat_threads"
MESSAGES = "panel.ai_chat_messages"
ROLES = ("user", "assistant")
MODES = ("design", "ask")
_TITLE_MAX = 80

_ddl_lock = threading.Lock()
_DDL_DONE = False


def _ensure(cur):
    global _DDL_DONE
    if _DDL_DONE:
        return
    with _ddl_lock:
        if _DDL_DONE:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {THREADS} ("
            "  id          TEXT        PRIMARY KEY,"
            "  tenant_id   TEXT        NOT NULL,"
            "  actor       TEXT        NOT NULL,"
            "  title       TEXT        NOT NULL DEFAULT '',"
            "  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now())")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {MESSAGES} ("
            "  id          BIGSERIAL   PRIMARY KEY,"
            f"  thread_id   TEXT        NOT NULL REFERENCES {THREADS}(id) ON DELETE CASCADE,"
            "  role        TEXT        NOT NULL,"
            "  content     TEXT        NOT NULL,"
            "  meta        JSONB       NOT NULL DEFAULT '{}'::jsonb,"
            "  created_at  TIMESTAMPTZ NOT NULL DEFAULT now())")
        cur.execute(f"ALTER TABLE {THREADS} ADD COLUMN IF NOT EXISTS "
                    "mode TEXT NOT NULL DEFAULT 'design'")
        cur.execute(f"CREATE INDEX IF NOT EXISTS ai_chat_threads_owner_idx "
                    f"ON {THREADS} (tenant_id, actor, updated_at DESC)")
        cur.execute(f"CREATE INDEX IF NOT EXISTS ai_chat_messages_thread_idx "
                    f"ON {MESSAGES} (thread_id, id)")
        _DDL_DONE = True


def _conn():
    return pg_connect(connect_timeout=6)


def new_id():
    return "thr_" + secrets.token_hex(6)


def title_from(text):
    t = " ".join(str(text or "").split())
    return t if len(t) <= _TITLE_MAX else t[:_TITLE_MAX - 1].rstrip() + "…"


def _mode(mode):
    m = str(mode or "design")
    if m not in MODES:
        raise ValueError("mode must be one of %s" % (MODES,))
    return m


def _owned(cur, tenant_id, actor, thread_id, mode=None):
    """(id, title, mode) of the caller's thread, or None. With `mode`, a thread of
    the other mode is None too."""
    sql = f"SELECT id, title, mode FROM {THREADS} WHERE id = %s AND tenant_id = %s AND actor = %s"
    args = [str(thread_id), str(tenant_id), str(actor)]
    if mode is not None:
        sql += " AND mode = %s"
        args.append(_mode(mode))
    cur.execute(sql, args)
    return cur.fetchone()


def open_thread(tenant_id, actor, thread_id, first_message, mode="design"):
    """(thread_id, title) -- the existing thread when the id is the caller's own
    AND of this mode, a new one when the id is empty. KeyError otherwise."""
    mode = _mode(mode)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            if thread_id:
                row = _owned(cur, tenant_id, actor, thread_id, mode)
                if not row:
                    raise KeyError(thread_id)
                return row[0], row[1]
            tid, title = new_id(), title_from(first_message)
            cur.execute(f"INSERT INTO {THREADS} (id, tenant_id, actor, title, mode) "
                        "VALUES (%s,%s,%s,%s,%s)", (tid, str(tenant_id), str(actor), title, mode))
            return tid, title
    finally:
        conn.close()


def append(thread_id, role, content, meta=None):
    """One turn. Fail-open like ai_usage.record: losing the history line must not
    cost the person the answer they already received -- it is logged instead."""
    if role not in ROLES:
        raise ValueError("role must be one of %s" % (ROLES,))
    try:
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                _ensure(cur)
                # T2586: the person may delete the conversation while the answer
                # still streams. The row comes from the thread itself, locked: a
                # thread that is gone gives no row and no foreign key error, and a
                # DELETE that arrives now waits for this commit.
                cur.execute(f"INSERT INTO {MESSAGES} (thread_id, role, content, meta) "
                            f"SELECT id, %s, %s, %s::jsonb FROM {THREADS} WHERE id = %s "
                            "FOR KEY SHARE",
                            (role, str(content or ""),
                             json.dumps(meta or {}, ensure_ascii=False, default=str),
                             thread_id))
                cur.execute(f"UPDATE {THREADS} SET updated_at = now() WHERE id = %s", (thread_id,))
        finally:
            conn.close()
    except Exception:
        swallow("ai_chat.append", thread=thread_id, role=role)


def messages(tenant_id, actor, thread_id, limit=200, mode=None):
    """{id, title, mode, messages: [{role, text, at, meta}] oldest first}, or KeyError
    when not the caller's (or, with `mode`, not of that mode)."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            row = _owned(cur, tenant_id, actor, thread_id, mode)
            if not row:
                raise KeyError(thread_id)
            cur.execute(f"SELECT role, content, created_at, meta FROM ("
                        f"  SELECT * FROM {MESSAGES} WHERE thread_id = %s ORDER BY id DESC LIMIT %s"
                        f") m ORDER BY id", (thread_id, int(limit)))
            out = [{"role": r[0], "text": r[1], "at": r[2].isoformat(), "meta": r[3] or {}}
                   for r in cur.fetchall()]
            return {"id": row[0], "title": row[1], "mode": row[2], "messages": out}
    finally:
        conn.close()


def threads(tenant_id, actor, limit=50, mode="design"):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT id, title, updated_at FROM {THREADS} "
                        "WHERE tenant_id = %s AND actor = %s AND mode = %s "
                        "ORDER BY updated_at DESC LIMIT %s",
                        (str(tenant_id), str(actor), _mode(mode), int(limit)))
            return [{"id": r[0], "title": r[1], "updated_at": r[2].isoformat()}
                    for r in cur.fetchall()]
    finally:
        conn.close()


def delete(tenant_id, actor, thread_id):
    """True when the caller's thread was deleted (messages go with it)."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"DELETE FROM {THREADS} WHERE id = %s AND tenant_id = %s AND actor = %s",
                        (str(thread_id), str(tenant_id), str(actor)))
            return cur.rowcount > 0
    finally:
        conn.close()


def forget_actor(tenant_id, actor):
    """Every thread of one login, for an account that no longer exists."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"DELETE FROM {THREADS} WHERE tenant_id = %s AND lower(actor) = lower(%s)",
                        (str(tenant_id), str(actor)))
    finally:
        conn.close()


def move_actor(tenant_id, old, new):
    """A changed address: the person keeps their threads. Whatever an earlier holder of
    the new address left behind goes first."""
    forget_actor(tenant_id, new)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"UPDATE {THREADS} SET actor = %s WHERE tenant_id = %s AND lower(actor) = lower(%s)",
                        (str(new), str(tenant_id), str(old)))
    finally:
        conn.close()


def purge_old():
    """Retention like audit_log (T1146). Returns threads dropped; never raises."""
    try:
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                _ensure(cur)
                cur.execute(f"DELETE FROM {THREADS} WHERE updated_at < now() - "
                            "make_interval(months => %s)", (PURGE_AFTER_MONTHS,))
                return cur.rowcount
        finally:
            conn.close()
    except Exception:
        swallow("ai_chat.purge_old")
        return 0
