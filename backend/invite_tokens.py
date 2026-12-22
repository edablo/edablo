# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/invite_tokens.py — one-time invite / password-reset tokens.
#
# The token IS the secret: a random 256-bit string bound to exactly one user row;
# holding it lets you set that user's password. Single use (cleared when the
# password is set), expires after 72h.
#
# Storage: for a MIGRATED tenant the token lives in panel.user_secrets (PG meta
# schema), NOT in the tenant's in-app users table -- so a Baserow token the tenant
# might mint (e.g. for n8n) can never read a live reset token. The dormant legacy
# shared panel_users (850) path keeps the token on the row column (app 257 is never
# handed to a tenant as a token, so it is not exposed). panel.user_secrets is
# shared between DEV and LIVE (one postgres), so a link minted anywhere resolves
# everywhere -- the invite URL can point at LIVE while the owner works on DEV.

from contextlib import closing
import hashlib
import secrets
import time

_TTL = 72 * 3600                      # 72 hours

# T2399: the secret store keeps sha256(token), never a usable token -- a dump of the
# database or a read-only PG account used to hold a live account takeover for every
# open link. LIVE and beta share the database, so the move takes two releases (plan
# in T2399): while _WRITE_PLAINTEXT is True a new link is ALSO written in plaintext,
# so the previous release, still on LIVE, can open a link minted by this code. The
# lookup already accepts both. Phase 2 sets this to False; the chat then hashes the
# rows that are left (UPDATE in T2399) and no plaintext remains.
# Phase 2 (2026-12-17): phase 1 (a0ce9136e) is on LIVE since release c6830b518.
_WRITE_PLAINTEXT = False
_HASH_READY = False


def token_hash(token: str) -> str:
    return hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


def _ensure_hash_column(cur):
    """Additive and idempotent: old code names its columns and never sees this one."""
    global _HASH_READY
    if _HASH_READY:
        return
    cur.execute("ALTER TABLE panel.user_secrets ADD COLUMN IF NOT EXISTS invite_hash text")
    cur.execute("CREATE INDEX IF NOT EXISTS user_secrets_invite_hash_idx "
                "ON panel.user_secrets (invite_hash) WHERE invite_hash IS NOT NULL")
    _HASH_READY = True


# Which row a token names. `invite IS NULL OR invite = token`: the previous release
# re-mints by overwriting `invite` and leaves an older invite_hash behind, and that
# superseded link must stay dead. `invite_exp IS NOT NULL`: the previous release burns
# a used link by clearing invite + invite_exp only, so a hash without an expiry is a
# used link.
_MATCH = ("tenant_id = %s AND invite_exp IS NOT NULL AND invite_exp >= %s AND "
          "((invite_hash = %s AND (invite IS NULL OR invite = %s)) OR invite = %s)")


def _match_args(tkey, tok):
    return (tkey, int(time.time()), token_hash(tok), tok, tok)


def _store_secret(tenant_id, row_id, token, exp):
    from .pg import pg_connect
    from .tenant_manager import _ensure_user_secrets_table
    _ensure_user_secrets_table()
    tkey = (tenant_id or "").strip().lower()
    with closing(pg_connect(connect_timeout=5)) as conn:
        with conn.cursor() as cur:
            _ensure_hash_column(cur)
            cur.execute(
                "INSERT INTO panel.user_secrets (tenant_id, user_row_id, invite, invite_exp, invite_hash) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (tenant_id, user_row_id) DO UPDATE SET "
                "invite = EXCLUDED.invite, invite_exp = EXCLUDED.invite_exp, "
                "invite_hash = EXCLUDED.invite_hash, updated_on = now()",
                (tkey, int(row_id), token if _WRITE_PLAINTEXT else None, exp, token_hash(token)))
        conn.commit()


def _find_secret(tkey, tok):
    """user_row_id of a live token in panel.user_secrets, or None. Read-only."""
    from .pg import pg_connect
    with closing(pg_connect(connect_timeout=5)) as conn:
        with conn.cursor() as cur:
            _ensure_hash_column(cur)
            cur.execute("SELECT user_row_id FROM panel.user_secrets WHERE " + _MATCH + " LIMIT 1",
                        _match_args(tkey, tok))
            r = cur.fetchone()
        conn.commit()
    return int(r[0]) if r else None


def consume(token: str, tenant_id: str, row_id: int, password_hash=None) -> bool:
    """T2399: burn the link in ONE statement. True for exactly one caller: two
    parallel POSTs both passed peek(), and only the UPDATE decides who set the
    password.

    `password_hash` is written by THAT SAME UPDATE (review finding: burning first
    and writing the password after left a person with no link and no password
    when the second write failed). Both live in the same panel.user_secrets row,
    so either both happen or neither does. The dormant shared-850 path (no tenant
    uses it today) is not atomic: it writes the password first and burns the link
    after, so a failure there leaves the link usable rather than the person
    stranded."""
    tok = (token or "").strip()
    tkey = (tenant_id or "").strip().lower()
    if not tok:
        return False
    from .tenant_manager import tenant_users_table, clear_user_invite, set_user_password
    tid, fmap = tenant_users_table(tkey)
    if tid and fmap and "tenant" not in fmap:
        from .pg import pg_connect
        sets = "invite = NULL, invite_exp = NULL, invite_hash = NULL, updated_on = now()"
        args = ()
        if password_hash is not None:
            sets = "password_hash = %s, " + sets
            args = (password_hash,)
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                _ensure_hash_column(cur)
                cur.execute(
                    "UPDATE panel.user_secrets SET " + sets + " WHERE user_row_id = %s AND "
                    + _MATCH + " RETURNING user_row_id",
                    args + (int(row_id),) + _match_args(tkey, tok))
                won = cur.fetchone() is not None
            conn.commit()
        return won
    if password_hash is not None:                     # dormant shared-850 path
        set_user_password(tkey, tid, fmap, int(row_id), password_hash)
    clear_user_invite(tkey, tid, fmap, int(row_id))
    return True


def _scan_table_invite(table_sql, e_col, inv_col, exp_col, ten_col, tok, tkey):
    """Column scan: find a token directly on a users-table row (legacy 850, or a
    migrated table whose invite column is not yet dropped -- transition fallback).
    Returns {row_id, email, tenant_id} if present + unexpired, else None."""
    from .pg import pg_connect
    sel = f"id, {e_col}"
    if exp_col:
        sel += f", {exp_col}"
    if ten_col:
        sel += f", {ten_col}"
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {sel} FROM {table_sql} WHERE {inv_col} = %s AND NOT trashed LIMIT 1",
                    (tok,))
                r = cur.fetchone()
    except Exception:
        return None
    if not r:
        return None
    row_id = int(r[0]); email = (r[1] or "").strip().lower()
    idx = 2
    exp = None
    if exp_col:
        exp = r[idx]; idx += 1
    ten = r[idx] if ten_col else None
    if exp is not None and float(exp) < time.time():
        return None
    resolved_tenant = (ten or "").strip().lower() if ten_col else tkey
    return {"row_id": row_id, "email": email, "tenant_id": resolved_tenant}


def create_for_row(row_id: int, tenant_id: str = None, table_id: int = None,
                   fmap: dict = None) -> str:
    """Mint a fresh one-time token and persist it (+ expiry). For a MIGRATED tenant
    the token lands in panel.user_secrets (keyed by tenant_id + row_id), keeping it
    out of reach of any Baserow token. The legacy shared panel_users (850) path
    writes the row column. Any previous token for the user is overwritten (one
    active invite per user). `table_id`/`fmap` come from tenant_users_table()."""
    from .tenant_manager import _U_INVITE, _U_INVITE_EXP
    token = secrets.token_urlsafe(32)
    exp = int(time.time() + _TTL)
    migrated = bool(table_id and fmap and "tenant" not in fmap)
    if migrated:
        _store_secret(tenant_id, int(row_id), token, exp)   # T2399: hashed
    else:
        # legacy / no-tenant -> shared master panel_users (850) row column
        from .baserow_admin import _br_j
        inv_c = (fmap.get("invite") if fmap else None) or _U_INVITE
        exp_c = (fmap.get("invite_exp") if fmap else None) or _U_INVITE_EXP
        _br_j(f"/api/database/rows/table/850/{int(row_id)}/", "PATCH",
              {inv_c: token, exp_c: exp})
    return token


def peek(token: str, tenant_id: str = None) -> dict | None:
    """Resolve a token to {row_id, email, tenant_id} if valid (present + not
    expired), else None. Read-only. For a MIGRATED tenant the token is looked up in
    panel.user_secrets first; a still-present in-table column is a transition
    fallback. Unmigrated / tenant_id=None -> shared master panel_users (850), where
    the tenant comes from the row's tenant column. The HOST decides the tenant."""
    tok = (token or "").strip()
    if not tok:
        return None
    from .pg import pg_connect
    from .tenant_manager import (tenant_users_table,
                                 _U_TBL, _U_EMAIL, _U_TENANT, _U_INVITE, _U_INVITE_EXP)
    tkey = (tenant_id or "").strip().lower()

    if tkey:
        tid, fmap = tenant_users_table(tkey)
        if tid and fmap and "tenant" not in fmap and fmap.get("email"):
            # migrated tenant: token lives in the secret store, keyed (tenant, row);
            # T2399: matched by its hash (or, for a link the previous release
            # minted, its plaintext). Expiry is part of the match.
            try:
                row_id = _find_secret(tkey, tok)
            except Exception:
                from .observability.swallow import swallow
                swallow("invite_tokens.peek", tenant=tkey)
                return None
            if row_id is not None:
                try:
                    with closing(pg_connect(connect_timeout=5)) as conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                f"SELECT {fmap['email']} FROM database_table_{tid} "
                                f"WHERE id = %s AND NOT trashed LIMIT 1", (row_id,))
                            r = cur.fetchone()
                except Exception:
                    return None
                if not r:
                    return None
                return {"row_id": row_id, "email": (r[0] or "").strip().lower(),
                        "tenant_id": tkey}
            # T2399: the in-table invite column fallback (links minted before the
            # T54 move to the secret store) is gone: those links expired long ago, and
            # a path consume() cannot burn atomically must not open an account.
            return None

    # legacy / no tenant -> shared master panel_users (850), tenant from row column
    return _scan_table_invite(_U_TBL, _U_EMAIL, _U_INVITE, _U_INVITE_EXP,
                              _U_TENANT, tok, tkey)
