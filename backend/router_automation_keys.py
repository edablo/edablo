# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_automation_keys.py
# T852: the AUTOMATION-KEY surface -- a tenant-scoped key lets a machine mint
# public form links with no browser session.
#
# WHY IT LIVES APART (T1533, 2026-09-11). router_public_form.py was holding THREE
# trust surfaces at once: a signed-in OWNER (mint, list, revoke), a MACHINE
# carrying a tenant key (this file), and a STRANGER with no account at all (read
# and submit a form, authorised by nothing but the token in the URL). They want
# opposite things from the lines they share -- an owner-facing error should name
# the field it rejected, while the anonymous surface collapses every failure into
# one generic 404 so that nothing can be enumerated, and a machine wants neither.
# Yesterday's split took the mint CORE out (public_form_mint.mint_link); this
# takes the key surface, which is the same idea finished rather than a new one.
#
# The dependency runs ONE WAY -- this module reads helpers from
# router_public_form and nothing there reads back -- so unlike the mint seam
# these imports need no deferral.

# A tenant-scoped key (owner-managed on the API access page) lets automations
# (n8n and friends) mint public form links without a browser session:
#   POST /api/automation/public-links   header X-Automation-Key: edablok_...
# The recommended distribution pattern is "mint, then WRITE THE URL INTO A ROW
# FIELD" -- never derive links from row data with formulas: the whole security
# model is the unguessable token. Minted links inherit created_by from the KEY
# CREATOR (a real owner login), so anonymous submits stay attributed to a real,
# accountable identity exactly like hand-minted links.

import hashlib
import secrets
import threading
import time

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .audit import log_change
from .deps import get_current_user
from .pg import pg_connect
from .automation_key_rotation import DDL as _ROTATION_DDL   # T2703
from .tenant_context import request_host, tenant_id_from_host
from .public_form_mint import mint_link
from .limits import RateLimiter, ip_key   # T2426: per-tenant, not per-IP

# T2426 p3: every call to the unattended mint comes from the Baserow container, so a
# per-IP window was ONE bucket for every tenant. The window is per tenant (after the
# key resolved); wrong keys are counted per IP, which is the only thing an
# unauthenticated caller has.
_MINT_RL = RateLimiter("automation mint", 60, 60.0)
_BAD_KEY = RateLimiter("wrong automation keys", 20, 600.0)


router = APIRouter()


# ── the key table lives with the key surface (T1743) ─────────────────────────
# It used to be appended to router_public_form's DDL, left behind when T1533
# moved this surface out. A table whose only reader is here should be created
# here: the public-form module had no reason to know this schema, and its size
# cap was the thing that eventually said so out loud.
_KEYS_DDL = """
CREATE TABLE IF NOT EXISTS panel.automation_keys (
    id           bigserial PRIMARY KEY,
    token        text        NOT NULL UNIQUE,   -- T1743: legacy plaintext, backfilled to NULL
    tenant_id    text        NOT NULL,
    label        text,
    created_by   text        NOT NULL,      -- owner login; minted links inherit it
    created_at   timestamptz NOT NULL DEFAULT now(),
    revoked_at   timestamptz,
    last_used_at timestamptz
);
-- T1743: the key is a SECRET the panel itself verifies, so the panel must not
-- keep a readable copy of it. `token_sha256` is what a presented key is matched
-- against; `token_prefix` is the first characters, kept in the clear ONLY so the
-- owner can tell two keys apart in the list. The plaintext `token` column stays
-- (a NOT NULL UNIQUE column cannot simply vanish from an existing table) but is
-- backfilled to NULL below, which is what actually removes the secret at rest.
ALTER TABLE panel.automation_keys ALTER COLUMN token DROP NOT NULL;
ALTER TABLE panel.automation_keys ADD COLUMN IF NOT EXISTS token_sha256 text;
ALTER TABLE panel.automation_keys ADD COLUMN IF NOT EXISTS token_prefix text;
CREATE UNIQUE INDEX IF NOT EXISTS automation_keys_sha_idx
    ON panel.automation_keys (token_sha256);
-- T1746: what a key is FOR. 'mint' = the owner-managed key on the API access
-- page, which mints public form links. 'email' = a key the panel mints for one
-- "Send email (edablo)" action and stores in that action's node config, where a
-- designer can read it -- so it must NOT be able to mint links. Existing rows
-- keep 'mint', which is what they have always been.
ALTER TABLE panel.automation_keys ADD COLUMN IF NOT EXISTS scope text NOT NULL DEFAULT 'mint';
-- One-time upgrade of keys minted before the hash existed. It hashes what is
-- already there, so every live key KEEPS WORKING; what it removes is only our
-- ability to read it back. An owner who never saved their key must revoke and
-- mint a new one -- that is the intended cost, not an oversight. Matches
-- hashlib.sha256(raw.encode()).hexdigest() byte for byte.
UPDATE panel.automation_keys
   SET token_sha256 = encode(sha256(token::bytea), 'hex'),
       token_prefix = left(token, 14),
       token        = NULL
 WHERE token IS NOT NULL;"""

_KEYS_ENSURED = False
_KEYS_LOCK = threading.Lock()


def _ensure_table():
    """Idempotent create/upgrade of panel.automation_keys. Fail-open, same
    pattern as router_public_form._ensure_table (which this no longer calls)."""
    global _KEYS_ENSURED
    if _KEYS_ENSURED:
        return
    with _KEYS_LOCK:
        if _KEYS_ENSURED:
            return
        try:
            conn = pg_connect(connect_timeout=5)
            try:
                with conn, conn.cursor() as cur:
                    cur.execute(_KEYS_DDL + _ROTATION_DDL)
                _KEYS_ENSURED = True
            finally:
                conn.close()
        except Exception as exc:
            print(f"[T1743] automation_keys ensure failed: {exc}")


def _require_owner_current(current) -> None:
    from .router_tokens import _require_owner
    _require_owner(current)


def mint_key(tenant_id: str, login: str, scope: str = "mint", label=None) -> tuple:
    """Mint one key and return (raw_key, id). The raw key is returned ONCE and
    never stored -- only its digest is (T1743). Shared by the owner-facing
    endpoint below and by T1746, which needs a key it can hand to one automation
    node; both mint the same way so there is one place where a key is born.
    """
    # ⚠ Ensure HERE, not only in the endpoints. Measured on beta 2026-09-19: the
    # owner endpoint called _ensure_table() before minting, so when T1746 added a
    # second caller that did not, the first "Send email (EDABLO)" step on a fresh
    # process died with `column "scope" does not exist` -- a migration that runs
    # only when somebody happens to take the other door. It is idempotent and
    # returns immediately once done, so it belongs in the function that needs the
    # schema rather than in each of its callers.
    _ensure_table()
    token = "edablok_" + secrets.token_urlsafe(32)
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO panel.automation_keys "
                "(token_sha256, token_prefix, tenant_id, label, created_by, scope) "
                "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id, created_at",
                (_key_sha(token), _key_prefix(token), tenant_id, label, login, scope))
            kid, created = cur.fetchone()
    finally:
        conn.close()
    return token, kid, created


@router.post("/api/automation-keys")
def create_automation_key(body: dict = Body(...), current=Depends(get_current_user)):
    _require_owner_current(current)
    _ensure_table()
    label = (str(body.get("label") or "").strip() or None)
    if label and len(label) > 120:
        label = label[:120]
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    try:
        token, kid, created = mint_key(current["tenant_id"], login, scope="mint", label=label)
    except Exception as exc:
        print(f"[T852] key mint failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not create the key.")
    log_change("automation_key.create", None, None, {"key": kid, "label": label}, current=current)   # T2426 p3
    # The ONLY moment this key is ever readable. The client must show it now
    # with "copy it, you will not see it again" -- there is no second chance and
    # no reveal endpoint, because the panel no longer holds the secret.
    return {"id": kid, "key": token, "keyPrefix": _key_prefix(token), "label": label,
            "shownOnce": True,
            "createdAt": created.isoformat() if created else None}


@router.get("/api/automation-keys")
def list_automation_keys(current=Depends(get_current_user)):
    """Owner-only; returns the PREFIX, never the key (T1743).

    ⚠ This used to return the raw key on every read, arguing the T97 line that
    re-surfacing a secret the owner minted is no new capability. That argument
    does not carry here, and the difference is worth stating because the two
    surfaces look alike: a T97 API token lives in Baserow's own plaintext column
    (Baserow authenticates by exact match, so the panel re-reads a secret it does
    not own and stores nothing), while an automation key is verified BY THE PANEL
    -- so "keep a readable copy" was a choice we were making, not a fact we were
    reporting. A key is now shown once, at creation."""
    _require_owner_current(current)
    _ensure_table()
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    # T2718: every key that still works is listed; only revoked ones are cut at 50
                    "SELECT id, token_prefix, label, created_by, created_at, revoked_at, last_used_at "
                    "FROM (SELECT *, row_number() OVER (PARTITION BY revoked_at IS NULL ORDER BY created_at DESC) AS n "
                    "      FROM panel.automation_keys WHERE tenant_id=%s) AS k "
                    "WHERE revoked_at IS NULL OR n <= 50 ORDER BY created_at DESC",
                    (current["tenant_id"],))
                rows = cur.fetchall()
        finally:
            conn.close()
    except Exception as exc:
        print(f"[T852] key list failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not list keys.")
    return {"keys": [{
        # `key` is gone from this payload on purpose; `keyPrefix` is enough to
        # tell two keys apart, which is all the list ever needed it for.
        "id": r[0], "keyPrefix": r[1], "label": r[2],
        "createdBy": r[3], "createdAt": r[4].isoformat() if r[4] else None,
        "revoked": r[5] is not None,
        "lastUsedAt": r[6].isoformat() if r[6] else None,
    } for r in rows]}


@router.post("/api/automation-keys/{key_id}/revoke")
def revoke_automation_key(key_id: int, current=Depends(get_current_user)):
    _require_owner_current(current)
    _ensure_table()
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE panel.automation_keys SET revoked_at=now() "
                    "WHERE id=%s AND tenant_id=%s AND revoked_at IS NULL RETURNING id",
                    (int(key_id), current["tenant_id"]))
                hit = cur.fetchone()
        finally:
            conn.close()
    except Exception as exc:
        print(f"[T852] key revoke failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not revoke the key.")
    if not hit:
        raise HTTPException(status_code=404, detail="Key not found.")
    log_change("automation_key.revoke", None, None, {"key": int(key_id)}, current=current)   # T2426 p3
    return {"ok": True}


def _key_sha(raw: str) -> str:
    """The stored form of an automation key. sha256 of the raw string, hex.

    Plain sha256 and NOT a password hash on purpose: this is a 32-byte random
    secret, not a human-chosen password, so there is no dictionary to slow an
    attacker down with -- and a per-row salt would make the O(1) lookup in
    _verify impossible (we must find the row BY the presented key). The SQL
    backfill in router_public_form's DDL computes the identical digest.
    """
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()


def _key_prefix(raw: str) -> str:
    """The part kept in the clear, so the owner can tell two keys apart in the
    list. 14 chars = 'edablok_' + 6 of the random tail: enough to distinguish keys
    a person actually holds, far too little to guess the remaining ~220 bits.
    Keys made before T2568 start differently; only the digest of a whole key is checked."""
    return (raw or "")[:14]


def revoke_key_by_value(raw: str, tenant_id: str) -> bool:
    """Revoke the key whose plaintext is `raw`, if it belongs to this tenant.

    T1746: a "Send email (EDABLO)" step carries its key in its own node config,
    so deleting the step would otherwise leave a live credential behind with
    nothing pointing at it -- exactly the state T1743 spent a migration getting
    out of. We cannot look the row up by id (we never stored the Baserow-side
    id), but we do not need to: the plaintext is right there in the node, and its
    digest is the key's identity. Tenant-scoped so one tenant cannot revoke
    another's by presenting a guessed value.
    """
    if not raw:
        return False
    _ensure_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE panel.automation_keys SET revoked_at=now() "
                        "WHERE token_sha256=%s AND tenant_id=%s AND revoked_at IS NULL "
                        "RETURNING id", (_key_sha(raw), tenant_id))
            return cur.fetchone() is not None
    finally:
        conn.close()


def verify_automation_key(raw: str, scope: str = "mint") -> dict:
    """Raw key -> {id, tenant_id, created_by, scope}, or 401. NO Request, so any
    surface can call it (T1746 verifies on the mail route); the HOST cross-check
    lives in the wrapper below, because it is a property of an HTTP request and
    not of the key. Bumps last_used_at fail-open.

    ⚠ `scope` is checked, not reported. A key minted for the mail action is
    readable by anyone who can open that automation -- that is unavoidable, since
    the node has to carry a credential -- so the thing that must be small is what
    the key can DO. A mail key presented to the link-mint route fails here, and
    the failure is the same flat 401 as an unknown key: which kind of key it is
    is not something an unauthenticated caller gets to learn.
    """
    _ensure_table()
    raw = (raw or "").strip()
    if not raw or len(raw) > 300:
        raise HTTPException(status_code=401, detail="Invalid automation key.")
    row = None
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                # T1743: matched on the DIGEST. An equality lookup on a hash
                # column is also why the digest is unsalted -- see _key_sha.
                cur.execute(
                    "SELECT id, tenant_id, created_by, scope FROM panel.automation_keys "
                    "WHERE token_sha256=%s AND revoked_at IS NULL AND scope=%s",
                    (_key_sha(raw), str(scope or "mint")))
                row = cur.fetchone()
                if row:
                    cur.execute(
                        "UPDATE panel.automation_keys SET last_used_at=now() WHERE id=%s",
                        (row[0],))
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception as exc:
        print(f"[T852] key verify failed: {exc}")
        raise HTTPException(status_code=503, detail="Try again.")
    if not row:
        raise HTTPException(status_code=401, detail="Invalid automation key.")
    # T2412: a suspended company's keys stop with it, the same as its sessions
    # and personal tokens (get_tenant answers None for an inactive tenant).
    from .tenant_manager import get_tenant
    if not get_tenant(row[1]):
        raise HTTPException(status_code=401, detail="Invalid automation key.")
    return {"id": row[0], "tenant_id": row[1], "created_by": row[2], "scope": row[3]}


# T2462 (R2-39): is this one of the live keys -- answered from memory, for a caller
# already past the wrong-key limit. The list is read at most once per _KNOWN_TTL_S
# however many requests arrive, so a flood of invented keys costs no query each,
# while a valid key behind the same address (every automation of every company
# calls from the one Baserow container) keeps working.
_KNOWN_TTL_S = 10.0
_known = {}                       # scope -> (read at, {digests})
_known_lock = threading.Lock()


def _load_key_digests(scope: str) -> set:
    _ensure_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT token_sha256 FROM panel.automation_keys "
                        "WHERE revoked_at IS NULL AND scope=%s", (scope,))
            return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()


def key_is_known(raw: str, scope: str) -> bool:
    """A hint, not a verdict: _verify_automation_key still decides."""
    with _known_lock:
        at, digests = _known.get(scope, (None, set()))
        if at is None or time.monotonic() - at > _KNOWN_TTL_S:
            try:
                digests = _load_key_digests(scope)
            except Exception as exc:   # noqa: BLE001 -- the old list (or none) stands until the next try
                print(f"[T2462] key list not read: {exc}")
            _known[scope] = (time.monotonic(), digests)
    return _key_sha((raw or "").strip()) in digests


def _verify_automation_key(request: Request, scope: str = "mint") -> dict:
    """X-Automation-Key -> the same dict, plus the HOST cross-check against the
    key's tenant (same rule as public links)."""
    k = verify_automation_key(request.headers.get("x-automation-key") or "", scope=scope)
    host_tid = tenant_id_from_host(request_host(request))
    if host_tid and host_tid != k["tenant_id"]:
        raise HTTPException(status_code=401, detail="Invalid automation key.")
    return k


@router.post("/api/automation/public-links")
def automation_mint(request: Request, body: dict = Body(...)):
    """Unattended mint. Single: same body as the panel mint (tableId, mode,
    formId / editableFields, rowId, ttlHours, singleUse, requireLogin, label)
    -> {id, url, expiresAt}. Batch: rowIds:[...] (update mode, <=200) -> one
    link PER ROW, partial-tolerant: {links: {rowId: {...} | {error}}} so one
    dead row does not sink an n8n loop."""
    _ip = ip_key(request)
    # a valid key from the same shared address still passes, as on the mail route
    if _BAD_KEY.count(_ip) >= 20 and not key_is_known(request.headers.get("x-automation-key"), "mint"):
        raise HTTPException(status_code=429, detail="Too many requests.")
    try:
        k = _verify_automation_key(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            _BAD_KEY.add(_ip)
        raise
    _MINT_RL.require(k["tenant_id"])
    row_ids = body.get("rowIds")
    if isinstance(row_ids, list):
        if not row_ids or len(row_ids) > 200:
            raise HTTPException(status_code=400, detail="rowIds must contain 1-200 ids.")
        out = {}
        for rid in row_ids:
            b = dict(body)
            b.pop("rowIds", None)
            b["rowId"] = rid
            try:
                out[str(rid)] = mint_link(k["tenant_id"], k["created_by"], b)
            except HTTPException as e:
                out[str(rid)] = {"error": e.detail if isinstance(e.detail, str) else "invalid"}
        res = {"links": out}
        n = len(row_ids)
    else:
        res = mint_link(k["tenant_id"], k["created_by"], body)
        n = 1
    try:
        log_change("form_link_mint", int(body.get("tableId") or 0),
                   int(body.get("rowId") or 0),
                   {"via": "automation", "key": k["id"], "count": n},
                   {"tenant_id": k["tenant_id"], "session": {"login": k["created_by"]}},
                   source=f"automation_key:{k['id']}")
    except Exception as exc:
        print(f"[T852] mint audit skipped: {exc}")
    return res
