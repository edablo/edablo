# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ui_prefs.py -- T1526: per-user UI preferences, one generic key/value store.
#
# Why generic rather than a `favourites` column: the first caller is the widget
# picker's favourites bar, but a per-user UI setting is not a one-off -- every
# one of these that lands without a home ends up in localStorage, where it stops
# following the account (the maintainer's 2026-09-06 decision was explicitly "on the
# account, on the server", precisely so it reaches his other devices). A key/value
# row makes the SECOND such setting cost nothing.
#
# `panel.notif_prefs` is NOT the place for this: it is about e-mail, with typed
# columns for that purpose. Sharing it would have meant a table whose name lies.
#
# Isolation is the same as notifications: (tenant_id, login) comes from the
# SESSION, never from the request body, so a caller can only ever read or write
# their own row. The ensure/never-raise idiom is notif_email's.
import json

from .pg import pg_connect

_ENSURED = False

_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.ui_prefs (
    tenant_id  text NOT NULL DEFAULT '',
    login      text NOT NULL,
    key        text NOT NULL,
    value      jsonb       NOT NULL DEFAULT 'null'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, login, key)
);
"""


def ensure_prefs_table():
    """Idempotent ensure (notif_email pattern). Never raises."""
    global _ENSURED
    if _ENSURED:
        return
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
            _ENSURED = True
        finally:
            conn.close()
    except Exception as e:
        print(f"[UI-PREFS] ensure failed: {e}")


def _keys(tenant_id, login):
    return ((tenant_id or "").strip().lower()), ((login or "").strip().lower())


def get_all(tenant_id, login):
    """-> {key: value} for one user. No rows = {}, which every caller must treat
    as "not set yet" rather than as an error: this store is a convenience, and a
    database hiccup must not stop the picker from opening."""
    tid, rec = _keys(tenant_id, login)
    out = {}
    if not rec:
        return out
    try:
        ensure_prefs_table()
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SELECT key, value FROM panel.ui_prefs "
                            "WHERE tenant_id = %s AND login = %s", (tid, rec))
                for k, v in cur.fetchall():
                    out[str(k)] = v
        finally:
            conn.close()
    except Exception as e:
        print(f"[UI-PREFS] read failed: {e}")
    return out


def set_pref(tenant_id, login, key, value):
    """Upsert one preference. Returns True when it actually landed, so the caller
    can tell the client that the value is on the account and not only on screen."""
    tid, rec = _keys(tenant_id, login)
    k = (key or "").strip()
    if not rec or not k:
        return False
    try:
        ensure_prefs_table()
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO panel.ui_prefs (tenant_id, login, key, value, updated_at) "
                    "VALUES (%s, %s, %s, %s::jsonb, now()) "
                    "ON CONFLICT (tenant_id, login, key) DO UPDATE "
                    "SET value = EXCLUDED.value, updated_at = now()",
                    (tid, rec, k, json.dumps(value)))
            return True
        finally:
            conn.close()
    except Exception as e:
        print(f"[UI-PREFS] write failed: {e}")
        return False
