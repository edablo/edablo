# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/twofa.py — TOTP two-factor authentication (T33).
#
# Storage: panel.user_totp, keyed (tenant_id, user_row_id) — the same PG-only
# "panel.*" surface as panel.user_secrets (T54-S3): addressable ONLY by this
# backend via pg.py, unreachable by any Baserow token a tenant could mint.
# The TOTP seed is Fernet-encrypted at rest (crypto.py, BASEROW_TOKEN_KEY,
# fail-closed — we never store a seed in plaintext; a missing key surfaces as
# 503 at setup time, never as a silent plaintext write).
#
# Model:
#   * A row with enabled=false is a PENDING setup (secret issued, QR shown,
#     not yet confirmed) — it never gates login and is freely overwritten.
#   * enabled=true gates login (tenant_auth.tenant_login -> "totp_required").
#   * recovery = jsonb array of sha256 hex digests of UNUSED one-time recovery
#     codes (plaintext shown exactly once, at enable time). A used code is
#     removed; an empty list means "TOTP app only".
#   * last_counter = replay guard: the highest 30-s TOTP timestep that has been
#     accepted. A code is valid only for a counter STRICTLY greater than it,
#     so the same code can never sign in twice inside its validity window.
#
# Login challenges: a successful password check against a TOTP-enabled account
# mints a short-lived, single-use challenge token (process-local dict, like
# auth.SESSIONS / router_auth._FORGOT_HITS) instead of a session. The client
# exchanges challenge+code at POST /api/auth/login/2fa (router_twofa).

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import secrets as _secrets
import threading
import time

import psycopg2.errors
from fastapi import HTTPException
from psycopg2.extras import Json

from .pg import pg_connect
from .observability.swallow import swallow
from . import crypto

# ── constants ─────────────────────────────────────────────────────────────────
_STEP = 30                    # TOTP timestep (seconds), the app-standard default
_WINDOW = 1                   # accept counter-1 / counter / counter+1 (clock skew)
_DIGITS = 6
RECOVERY_COUNT = 8
_RC_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O/1/I lookalikes

CHALLENGE_TTL = 300           # s — password step stays valid this long
CHALLENGE_MAX_TRIES = 5       # wrong codes before the challenge burns

# ── panel.user_totp storage ───────────────────────────────────────────────────

def _ensure_table():
    """Idempotently create panel.user_totp. Cheap; called before writes only
    (mirrors tenant_users._ensure_user_secrets_table)."""
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS panel.user_totp ("
                "  tenant_id    text    NOT NULL,"
                "  user_row_id  bigint  NOT NULL,"
                "  secret       text    NOT NULL,"          # Fernet ciphertext
                "  enabled      boolean NOT NULL DEFAULT false,"
                "  recovery     jsonb,"                     # [sha256hex, ...] unused codes
                "  last_counter bigint  NOT NULL DEFAULT 0,"
                "  created_on   timestamptz NOT NULL DEFAULT now(),"
                "  updated_on   timestamptz NOT NULL DEFAULT now(),"
                "  PRIMARY KEY (tenant_id, user_row_id))")
        conn.commit()
    finally:
        conn.close()


def _tkey(tenant_id) -> str:
    return (tenant_id or "").strip().lower()


class TwofaUnavailable(HTTPException):
    """T2437 p1: the 2FA store could not be READ. Not "no 2FA" -- unknown.
    A 503 with a readable text wherever it surfaces; tenant_login turns it into
    a refused sign-in (no session, not "wrong password", not a failed attempt)."""

    def __init__(self):
        super().__init__(503, "Two-factor sign-in is temporarily unavailable, try again in a moment")


def _row(tenant_id, row_id):
    """(secret_ct, enabled, recovery_list, last_counter) or None. Missing table
    (pre-first-setup deploy) reads as 'no row'. Any OTHER failure raises
    TwofaUnavailable (T2437 p1): it used to read as 'no row', so a pool
    exhaustion or timeout signed a 2FA account in on its password alone."""
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT secret, enabled, recovery, last_counter FROM panel.user_totp "
                    "WHERE tenant_id = %s AND user_row_id = %s LIMIT 1",
                    (_tkey(tenant_id), int(row_id)))
                r = cur.fetchone()
    except psycopg2.errors.UndefinedTable:
        return None
    except Exception as exc:                      # noqa: BLE001 -- any DB failure = unknown
        swallow('twofa._row', tenant_id=tenant_id)
        raise TwofaUnavailable() from exc
    if not r:
        return None
    rec = r[2] if isinstance(r[2], list) else (json.loads(r[2]) if r[2] else [])
    return r[0], bool(r[1]), rec, int(r[3] or 0)


def totp_enabled(tenant_id, row_id) -> bool:
    """True when the user has a CONFIRMED authenticator. This is the login gate;
    a pending (unconfirmed) setup never locks anyone out. Raises TwofaUnavailable
    when the store cannot be read -- never False for "do not know"."""
    r = _row(tenant_id, row_id)
    return bool(r and r[1])


def enabled_row_ids(tenant_id) -> set:
    """Row ids of this tenant's users with 2FA enabled (owner list enrichment).
    Empty set on any failure — the users list must never break on this."""
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_row_id FROM panel.user_totp "
                    "WHERE tenant_id = %s AND enabled", (_tkey(tenant_id),))
                rows = cur.fetchall()
        return {int(r[0]) for r in rows}
    except Exception:
        swallow('twofa.enabled_row_ids', tenant_id=tenant_id)
        return set()


def purge(tenant_id, row_id) -> bool:
    """Remove the user's TOTP row entirely (self-disable / owner reset /
    user deletion). Best-effort: an orphan row only ever ADDS a login gate for
    a row id that no longer logs in, but we clean up anyway. False = the row
    could not be removed (`edablo reset-2fa` reports it, T2374)."""
    done = True
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM panel.user_totp "
                            "WHERE tenant_id = %s AND user_row_id = %s",
                            (_tkey(tenant_id), int(row_id)))
            conn.commit()
    except Exception:
        swallow('twofa.purge', tenant_id=tenant_id)
        done = False
    clear_code_tries(tenant_id, row_id)
    for fn in _ON_CHANGE:
        fn(tenant_id)
    return done


def copy_account(from_tenant, from_row, to_tenant, to_row) -> bool:
    """T2675: the second account of the same person gets the 2FA of the first one: the same
    authenticator entry, unused recovery codes and replay guard. The target ends up exactly
    like the source, so a source without confirmed 2FA leaves the target without.
    -> does the target have 2FA now. Raises when the store cannot be read or written."""
    row = _row(from_tenant, from_row)
    on = bool(row and row[1])
    if on:
        _ensure_table()
    elif _row(to_tenant, to_row) is None:
        return False
    with closing(pg_connect(connect_timeout=5)) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM panel.user_totp WHERE tenant_id = %s AND user_row_id = %s",
                        (_tkey(to_tenant), int(to_row)))
            if on:
                cur.execute(
                    "INSERT INTO panel.user_totp (tenant_id, user_row_id, secret, enabled, recovery, last_counter) "
                    "VALUES (%s, %s, %s, true, %s, %s)",
                    (_tkey(to_tenant), int(to_row), row[0], Json(row[2]), row[3]))
        conn.commit()
    for fn in _ON_CHANGE:
        fn(to_tenant)
    return on


# T2365: whoever caches "this account has 2FA" registers here, so a removal in
# this process is seen at once (the other serving process follows its own TTL).
_ON_CHANGE: list = []


def on_change(fn):
    _ON_CHANGE.append(fn)


# ── wrong codes over time (T2691) ─────────────────────────────────────────────
# Every CODE_TRIES codes in a row that did not end in a sign-in, the code step
# waits: 15 minutes, then twice as long each time, at most a day. A completed
# sign-in, a new password and a new 2FA setup start the count again.
CODE_TRIES = 10
_CODE_WAIT, _CODE_WAIT_MAX = 900, 86400
_CODE_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.totp_tries (
    tenant_id    text        NOT NULL,
    user_row_id  bigint      NOT NULL,
    tries        integer     NOT NULL,
    password_tag text        NOT NULL,
    locked_until timestamptz,
    told         timestamptz,
    PRIMARY KEY (tenant_id, user_row_id)
)
"""
_told_ready = False   # a table made before `told` gets the column once per process
_CODE_CLAIM = """
INSERT INTO panel.totp_tries AS t (tenant_id, user_row_id, tries, password_tag)
VALUES (%(t)s, %(r)s, 1, %(p)s)
ON CONFLICT (tenant_id, user_row_id) DO UPDATE SET
    tries = CASE WHEN t.password_tag = %(p)s THEN t.tries + 1 ELSE 1 END,
    password_tag = %(p)s,
    locked_until = CASE WHEN t.password_tag = %(p)s AND (t.tries + 1) %% %(every)s = 0
        THEN now() + make_interval(secs =>
             LEAST(%(wait)s * power(2, LEAST((t.tries + 1) / %(every)s - 1, 10)), %(most)s))
        ELSE NULL END
WHERE t.password_tag <> %(p)s OR t.locked_until IS NULL OR t.locked_until <= now()
RETURNING tries
"""


def claim_code_try(tenant_id, row_id, password_hash) -> int:
    """Counts one code before it is checked. 0 = check it; else the seconds to wait.
    Raises TwofaUnavailable when it cannot be counted."""
    args = {"t": _tkey(tenant_id), "r": int(row_id), "every": CODE_TRIES, "wait": _CODE_WAIT,
            "most": _CODE_WAIT_MAX,
            "p": hashlib.sha256(str(password_hash or "").encode("utf-8")).hexdigest()[:16]}
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute(_CODE_DDL)
                cur.execute(_CODE_CLAIM, args)
                counted = cur.fetchone()
                left = None
                if not counted:
                    cur.execute("SELECT CEIL(EXTRACT(EPOCH FROM locked_until - now())) "
                                "FROM panel.totp_tries WHERE tenant_id = %(t)s "
                                "AND user_row_id = %(r)s", args)
                    left = cur.fetchone()
            conn.commit()
    except Exception as exc:                      # noqa: BLE001 -- not counted = not checked
        swallow('twofa.claim_code_try', tenant_id=tenant_id)
        raise TwofaUnavailable() from exc
    if counted:
        return 0
    return max(1, int((left or [1])[0] or 1))


def code_wait_began(tenant_id, row_id) -> bool:
    """True once for each waiting period: the caller that gets it tells the person."""
    global _told_ready
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                if not _told_ready:   # ALTER TABLE locks the table even when there is nothing to add
                    cur.execute("ALTER TABLE panel.totp_tries ADD COLUMN IF NOT EXISTS told timestamptz")
                cur.execute("UPDATE panel.totp_tries SET told = locked_until "
                            "WHERE tenant_id = %s AND user_row_id = %s AND locked_until > now() "
                            "AND told IS DISTINCT FROM locked_until RETURNING 1",
                            (_tkey(tenant_id), int(row_id)))
                won = cur.fetchone() is not None
            conn.commit()
        _told_ready = True   # only after the commit: a rolled back ALTER added nothing
        return won
    except psycopg2.errors.UndefinedTable:
        return False   # silent-ok: nothing has been counted yet
    except Exception:
        swallow('twofa.code_wait_began', tenant_id=tenant_id)
        return False


def clear_code_tries(tenant_id, row_id):
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM panel.totp_tries WHERE tenant_id = %s AND user_row_id = %s",
                            (_tkey(tenant_id), int(row_id)))
            conn.commit()
    except psycopg2.errors.UndefinedTable:
        pass   # silent-ok: nobody has typed a wrong code yet
    except Exception:
        swallow('twofa.clear_code_tries', tenant_id=tenant_id)


# ── TOTP primitives ───────────────────────────────────────────────────────────

def _match_counter(secret: str, code: str, now: float | None = None):
    """Return the matched TOTP timestep for `code` within ±_WINDOW of the current
    step, or None. Explicit-counter matching (pyotp.at) instead of pyotp.verify so
    the caller can enforce the strictly-increasing replay guard."""
    import pyotp
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != _DIGITS:
        return None
    totp = pyotp.TOTP(secret, digits=_DIGITS, interval=_STEP)
    counter = int((now if now is not None else time.time()) // _STEP)
    for off in range(-_WINDOW, _WINDOW + 1):
        if _secrets.compare_digest(totp.at((counter + off) * _STEP), code):
            return counter + off
    return None


def _hash_rc(code: str) -> str:
    norm = (code or "").strip().upper().replace("-", "").replace(" ", "")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _gen_recovery_codes():
    """(plaintexts, hashes). Format XXXX-XXXX from an unambiguous alphabet."""
    plain = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(_secrets.choice(_RC_ALPHABET) for _ in range(8))
        plain.append(raw[:4] + "-" + raw[4:])
    return plain, [_hash_rc(p) for p in plain]


# ── setup / enable / disable (self-service, router_twofa) ─────────────────────

def begin_setup(tenant_id, row_id, account_name: str, issuer: str):
    """Issue a fresh secret as a PENDING row (enabled=false) and return
    (secret_b32, otpauth_uri). Overwrites any previous pending secret; refuses
    (returns None) when 2FA is already enabled — disable first.
    Raises crypto.CryptoKeyMissing when the at-rest key is absent (caller -> 503)."""
    import pyotp
    r = _row(tenant_id, row_id)
    if r and r[1]:
        return None
    secret = pyotp.random_base32()
    ct = crypto.encrypt(secret)          # fail-closed: raises without a key
    _ensure_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO panel.user_totp (tenant_id, user_row_id, secret, enabled,"
                " recovery, last_counter) VALUES (%s, %s, %s, false, NULL, 0) "
                "ON CONFLICT (tenant_id, user_row_id) DO UPDATE SET "
                "secret = EXCLUDED.secret, enabled = false, recovery = NULL, "
                "last_counter = 0, updated_on = now()",
                (_tkey(tenant_id), int(row_id), ct))
        conn.commit()
    finally:
        conn.close()
    uri = pyotp.TOTP(secret, digits=_DIGITS, interval=_STEP).provisioning_uri(
        name=account_name or "user", issuer_name=issuer or "edablo")
    return secret, uri


def confirm_enable(tenant_id, row_id, code: str):
    """Verify `code` against the PENDING secret; on success flip enabled=true,
    mint recovery codes and return their plaintexts (shown exactly once).
    Returns None on a wrong code / no pending setup / already enabled."""
    r = _row(tenant_id, row_id)
    if not r or r[1]:
        return None
    try:
        secret = crypto.decrypt(r[0])
    except Exception:
        return None
    matched = _match_counter(secret, code)
    if matched is None:
        return None
    plain, hashes = _gen_recovery_codes()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE panel.user_totp SET enabled = true, recovery = %s, "
                "last_counter = %s, updated_on = now() "
                "WHERE tenant_id = %s AND user_row_id = %s",
                (Json(hashes), matched, _tkey(tenant_id), int(row_id)))
        conn.commit()
    finally:
        conn.close()
    clear_code_tries(tenant_id, row_id)
    for fn in _ON_CHANGE:        # T2403 p7: the policy cache sees the new 2FA at once
        fn(tenant_id)
    return plain


def verify_code(tenant_id, row_id, code: str) -> bool:
    """Second-factor check against an ENABLED row: a fresh TOTP code (replay-
    guarded by last_counter) or an unused recovery code (burned on use)."""
    r = _row(tenant_id, row_id)
    if not r or not r[1]:
        return False
    secret_ct, _enabled, recovery, last_counter = r
    try:
        secret = crypto.decrypt(secret_ct)
    except Exception:
        return False

    matched = _match_counter(secret, code)
    if matched is not None:
        if matched <= last_counter:          # replay inside the validity window
            return False
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE panel.user_totp SET last_counter = %s, updated_on = now() "
                    "WHERE tenant_id = %s AND user_row_id = %s AND last_counter < %s",
                    (matched, _tkey(tenant_id), int(row_id), matched))
                won = cur.rowcount == 1      # concurrent replay loses the race
            conn.commit()
        finally:
            conn.close()
        return won

    # recovery code path — one-time, removed atomically on use
    h = _hash_rc(code)
    if h not in (recovery or []):
        return False
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE panel.user_totp SET recovery = (recovery - %s), updated_on = now() "
                "WHERE tenant_id = %s AND user_row_id = %s AND recovery ? %s",
                (h, _tkey(tenant_id), int(row_id), h))
            won = cur.rowcount == 1          # jsonb '-' + '?' guard = single burn
        conn.commit()
    finally:
        conn.close()
    return won


def recovery_left(tenant_id, row_id) -> int:
    r = _row(tenant_id, row_id)
    return len(r[2] or []) if r else 0


# ── login challenges (password verified, second factor pending) ───────────────
# Process-local, like auth.SESSIONS — a restart simply asks the user to re-enter
# their password, which is the safe direction.

_CHALLENGES: dict = {}
# T2403 p6: handlers run in the threadpool, so every read-modify-write of a
# challenge happens under this lock -- `tries += 1` outside it let parallel
# POST /login/2fa requests each read the same count and try more than five codes.
_CH_LOCK = threading.Lock()
# A live challenge costs a correct password, so the cap is never reached by
# guessing; when it is reached anyway, the NEW sign-in waits (503) and no live
# challenge is dropped early.
CHALLENGE_CAP = 10000


def new_challenge(login: str, tenant_id: str, remember: bool) -> str:
    tok = _secrets.token_urlsafe(32)
    with _CH_LOCK:
        _prune_challenges()
        if len(_CHALLENGES) >= CHALLENGE_CAP:
            raise HTTPException(503, "Sign-in is busy, try again in a minute")
        _CHALLENGES[tok] = {
            "login": (login or "").strip().lower(),
            "tenant_id": _tkey(tenant_id),
            "remember": bool(remember),
            "created": time.time(),
            "tries": 0,
        }
    return tok


def peek_challenge(token: str):
    """A copy of the challenge while it is alive, else None. Does not consume."""
    with _CH_LOCK:
        _prune_challenges()
        ch = _CHALLENGES.get(token or "")
        return dict(ch) if ch else None


def claim_try(token: str):
    """T2403 p6: reserve ONE attempt before the code is checked. A copy of the
    challenge, or None when it is gone, expired or out of attempts (then burned).
    Counting before the check is what makes the limit hold under parallel calls."""
    with _CH_LOCK:
        _prune_challenges()
        ch = _CHALLENGES.get(token or "")
        if not ch:
            return None
        if ch["tries"] >= CHALLENGE_MAX_TRIES:
            _CHALLENGES.pop(token, None)
            return None
        ch["tries"] += 1
        return dict(ch)


def bump_challenge(token: str) -> bool:
    """After a failed code: False when the challenge has no attempt left (burned)."""
    with _CH_LOCK:
        ch = _CHALLENGES.get(token or "")
        if not ch:
            return False
        if ch["tries"] >= CHALLENGE_MAX_TRIES:
            _CHALLENGES.pop(token, None)
            return False
        return True


def consume_challenge(token: str):
    with _CH_LOCK:
        return _CHALLENGES.pop(token or "", None)


def _prune_challenges():
    """Caller holds _CH_LOCK. Drops expired challenges only."""
    now = time.time()
    for k in [k for k, v in _CHALLENGES.items()
              if now - v.get("created", 0) > CHALLENGE_TTL]:
        _CHALLENGES.pop(k, None)
