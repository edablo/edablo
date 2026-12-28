# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/invite_tokens.py — one-time invite / password-reset tokens.
#
# The token IS the secret: a random 256-bit string bound to exactly one user row;
# holding it lets you set that user's password. Single use (cleared when the
# password is set), expires after 72h, and ends earlier when the account changes: a new
# password, a new e-mail, "sign out everywhere" (T2674).
#
# Storage: the token lives in panel.user_secrets (PG meta schema), NOT in the
# tenant's in-app users table -- so a Baserow token the tenant might mint (e.g. for
# n8n) can never read a live reset token. A tenant without a users table of its own
# has no links: the old path through the shared table 850 is gone (T2513).
# panel.user_secrets is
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


def _own_users_table(table_id, fmap):
    """A 'tenant' column marks the old users table shared by several companies."""
    return bool(table_id and fmap and "tenant" not in fmap)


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
    so either both happen or neither does."""
    tok = (token or "").strip()
    tkey = (tenant_id or "").strip().lower()
    if not tok:
        return False
    from .tenant_manager import tenant_users_table
    if not _own_users_table(*tenant_users_table(tkey)):
        return False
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


def create_for_row(row_id: int, tenant_id: str = None, table_id: int = None,
                   fmap: dict = None) -> str:
    """Mint a fresh one-time token for a user of `tenant_id` and store its hash in
    panel.user_secrets (keyed by tenant + row), out of reach of any Baserow token. A
    previous link of that user stops working. `table_id`/`fmap` come from
    tenant_users_table() and must be the company's own users table."""
    if not tenant_id or not _own_users_table(table_id, fmap):
        raise ValueError("This workspace has no users table of its own")
    token = secrets.token_urlsafe(32)
    _store_secret(tenant_id, int(row_id), token, int(time.time() + _TTL))
    return token


def end_link_of(login: str, tenant_id: str) -> None:
    """T2674: the open invite/reset link of this account stops working ("sign out
    everywhere"). Says so when it could not be done, instead of answering ok."""
    from .tenant_manager import clear_user_invite, get_user_record, tenant_users_table
    table_id, fmap = tenant_users_table(tenant_id)
    rec = get_user_record(login, tenant_id) if table_id else None
    if not rec:
        from fastapi import HTTPException
        raise HTTPException(503, "Your other sessions are signed out, but an open password link "
                                 "may still work. Try again in a moment.")
    clear_user_invite(tenant_id, table_id, fmap, rec["row_id"])


def peek(token: str, tenant_id: str = None) -> dict | None:
    """Resolve a token to {row_id, email, tenant_id, returning} if valid (present +
    not expired), else None. `returning` (T2559) picks the wording of the page:
    the account was in use before, so the person is choosing a NEW password.
    Read-only. The HOST decides the tenant, and the token is
    looked up among that tenant's own rows only, by its hash (or, for a link an older
    release minted, its plaintext). Expiry is part of the match."""
    tok = (token or "").strip()
    tkey = (tenant_id or "").strip().lower()
    if not tok or not tkey:
        return None
    from .pg import pg_connect
    from .tenant_manager import tenant_users_table
    tid, fmap = tenant_users_table(tkey)
    if not _own_users_table(tid, fmap) or not fmap.get("email"):
        return None
    try:
        row_id = _find_secret(tkey, tok)
    except Exception:
        from .observability.swallow import swallow
        swallow("invite_tokens.peek", tenant=tkey)
        return None
    if row_id is None:
        return None
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                # Not "has a password": an invited account gets an unusable random
                # one at once. A first invite leaves must_reset set and no sign-in.
                cur.execute(
                    f"SELECT {fmap['email']}, {fmap.get('must_reset') or 'NULL'}, "
                    f"{fmap.get('last_login') or 'NULL'} FROM database_table_{tid} "
                    f"WHERE id = %s AND NOT trashed LIMIT 1", (row_id,))
                r = cur.fetchone()
    except Exception:
        return None
    if not r:
        return None
    email, must_reset, last_login = r
    # must_reset alone is not enough: the operator's "send reset" (router_customers)
    # sets it on accounts in use, and those have signed in.
    returning = bool(last_login) or (bool(fmap.get("must_reset")) and not must_reset)
    return {"row_id": row_id, "email": (email or "").strip().lower(), "tenant_id": tkey,
            "returning": returning}
