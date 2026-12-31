# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_identity.py
# T53: per-user Baserow identity.
#   S1 (this file, now): encrypted per-user API-token STORE.
#   S2 (next): provisioning (create account + workspace member + mint token).
#   S3 (own session): acting-user token RESOLVER for the REST write-path.
#
# The per-user Baserow API token is a SECRET. Its ciphertext lives in the EDABLO
# control-plane base (Baserow app 271, table `baserow_user_tokens` = 939) which
# is operator-only — a tenant can NEVER open it. Decryption additionally needs
# BASEROW_TOKEN_KEY (.env). So even an operator-visible row is useless without
# the key. NEVER plaintext, NEVER a tracked file (see CLAUDE.md incident).
#
# Writes go through the admin JWT (_br_j); reads of the token (on the write-path)
# go straight to Postgres to stay cheap — same split tenant_manager uses.

import os
import time
import json as _json
import secrets as _secrets
import hashlib as _hashlib
import re as _re
import urllib.request as _ureq
import urllib.error as _uerr

from . import crypto

# ── Control-plane token store (T53-S1; scripts/t53_s1_user_token_store.py) ──
# T2340: ids from control_plane (ours: table 939, field_11727 ...; a self-hosted
# installation: whatever its own Baserow assigned at first run).
from . import control_plane as _cp
_TOK_TBL = _cp.table("user_tokens")
_TOK_TBL_ID = _cp.table_id("user_tokens")
_TOK_REF      = _cp.field("user_tokens", "ref")              # text [primary]: "<tenant_id>:<user_key>"
_TOK_TENANT   = _cp.field("user_tokens", "tenant_id")        # text: owning tenant
_TOK_USERKEY  = _cp.field("user_tokens", "user_key")         # text: user's lowercased email (join to tenant user)
_TOK_ENC      = _cp.field("user_tokens", "token_enc")        # long_text: Fernet ciphertext of the API token
_TOK_BR_USER  = _cp.field("user_tokens", "baserow_user_id")  # number: auth_user id of the minted account
_TOK_WS       = _cp.field("user_tokens", "workspace_id")     # number: workspace the token is scoped to
_TOK_BR_EMAIL = _cp.field("user_tokens", "baserow_email")    # text: the Baserow account email
_TOK_ACTIVE   = _cp.field("user_tokens", "active")           # boolean: is this token current
_TOK_UPDATED  = _cp.field("user_tokens", "updated_at")       # number: last write, epoch seconds
_TOK_TOKID    = _cp.field("user_tokens", "baserow_token_id") # number: Baserow's own token id (T1766)

# ⚠ WHAT THE TOKEN ID DOES AND DOES NOT BUY, measured 2026-09-19 (T1766).
# Minting returns (key, token_id) and this module used to throw the id away, so
# a write identity could be neither re-scoped nor revoked -- T1763 had to reset
# 22 people's Baserow passwords to widen a scope, and left 22 superseded tokens
# alive because nothing could address them.
#
# The id is stored now, and that ends the "we cannot even NAME it" half. The
# other half does NOT follow, and the ticket assumed it did: Baserow's token
# API is strictly PER OWNER. Measured against the live instance --
#     GET /api/database/tokens/65/  with the ADMIN jwt
#       -> 404 ERROR_TOKEN_DOES_NOT_EXIST
#     GET /api/database/tokens/     with the ADMIN jwt
#       -> 200, exactly ONE token: the operator's own
# -- so PATCH (re-scope) and DELETE (revoke) still need the OWNER's JWT, which
# the panel obtains by rotating that account's Baserow password and logging in.
#
# ⚠ AND THAT IS CHEAPER THAN IT SOUNDS, which is worth saying because the first
# write-up of this got the WEIGHT wrong even with the facts right. These are
# PANEL-MANAGED identities: the Baserow password is ephemeral and is never the
# person's panel password (see the provisioning note above), nobody logs into
# Baserow as them, and T1763 rotated 22 of them with no effect on any human. So
# the owner-JWT requirement costs an internal rotation inside a script -- not a
# password reset somebody has to be told about.
#
# What the id buys, precisely: the token becomes ADDRESSABLE, so a scope change
# is a PATCH instead of a re-mint. The person keeps the key they already have,
# nothing holding it breaks, and no second credential is created to age. It
# also makes an out-of-band action possible at all, because you finally know
# WHICH token is which.



def _norm(s) -> str:
    return (s or "").strip().lower()


def _ref(tenant_id, user_key) -> str:
    return f"{_norm(tenant_id)}:{_norm(user_key)}"


def _pg():
    from .pg import pg_connect
    return pg_connect()


def _find_row_id(tenant_id, user_key):
    """Control-plane row id for (tenant, user), or None. PG direct."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT id FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_REF} = %s ORDER BY id LIMIT 1",
            (_ref(tenant_id, user_key),),
        )
        r = cur.fetchone()
        cur.close()
        return r[0] if r else None
    finally:
        conn.close()


def store_token(tenant_id, user_key, token_plain, *,
                baserow_user_id=None, workspace_id=None, baserow_email=None,
                baserow_token_id=None) -> bool:
    """Encrypt + upsert a user's Baserow API token. Marks the row active.
    Idempotent per (tenant, user). Raises crypto.CryptoKeyMissing if the key is
    absent (we never persist a token in plaintext)."""
    from .baserow_admin import _br_j
    tid, uk = _norm(tenant_id), _norm(user_key)
    enc = crypto.encrypt(token_plain)        # fail-closed
    payload = {
        _TOK_REF: _ref(tid, uk),
        _TOK_TENANT: tid,
        _TOK_USERKEY: uk,
        _TOK_ENC: enc,
        _TOK_ACTIVE: True,
        _TOK_UPDATED: int(time.time()),
    }
    if baserow_user_id is not None:
        payload[_TOK_BR_USER] = int(baserow_user_id)
    if workspace_id is not None:
        payload[_TOK_WS] = int(workspace_id)
    if baserow_email is not None:
        payload[_TOK_BR_EMAIL] = _norm(baserow_email)
    if baserow_token_id is not None:
        payload[_TOK_TOKID] = int(baserow_token_id)
    rid = _find_row_id(tid, uk)
    if rid is None:
        _br_j(f"/api/database/rows/table/{_TOK_TBL_ID}/", "POST", payload)
    else:
        _br_j(f"/api/database/rows/table/{_TOK_TBL_ID}/{rid}/", "PATCH", payload)
    return True


def get_token(tenant_id, user_key):
    """Decrypted Baserow API token for (tenant, user), or None if no ACTIVE token.
    PG direct (this runs on the write-path — keep it cheap). Raises
    crypto.CryptoError if a stored ciphertext can't be decrypted."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT {_TOK_ENC} FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_ACTIVE} = true AND {_TOK_REF} = %s "
            f"ORDER BY id DESC LIMIT 1",
            (_ref(tenant_id, user_key),),
        )
        r = cur.fetchone()
        cur.close()
    finally:
        conn.close()
    if not r or not r[0]:
        return None
    return crypto.decrypt(r[0])


def has_token(tenant_id, user_key) -> bool:
    """True if an ACTIVE token exists (no decryption)."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT 1 FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_ACTIVE} = true AND {_TOK_REF} = %s LIMIT 1",
            (_ref(tenant_id, user_key),),
        )
        ok = cur.fetchone() is not None
        cur.close()
        return ok
    finally:
        conn.close()


def revoke_token(tenant_id, user_key) -> bool:
    """Mark a user's token inactive (rotation / re-mint path). Keeps the row for audit."""
    from .baserow_admin import _br_j
    rid = _find_row_id(tenant_id, user_key)
    if rid is None:
        return False
    _br_j(f"/api/database/rows/table/{_TOK_TBL_ID}/{rid}/", "PATCH",
          {_TOK_ACTIVE: False, _TOK_UPDATED: int(time.time())})
    return True


# ─────────────────────────────────────────────────────────────────────────
# T53-S2: provision a per-user Baserow WRITE identity.
#
# Recipe proven 2026-06-19 against the live instance:
#   1. create account   POST  /api/admin/users/     {name,username,password}  (T1784)
#   2. login (get JWT)   POST  /api/user/token-auth/ {email,password}
#   3. workspace member  SQL   core_workspaceuser (...,'MEMBER')  (Baserow honours it)
#   4. mint token (JWT)  POST  /api/database/tokens/ {name,workspace}
#   5. scope token       PATCH /api/database/tokens/{id}/ {permissions: per-database}
#   -> token reads+writes ONLY the tenant's app; denied control-plane + other tenants.
#
# Account/token/JWT calls go through the PUBLIC Baserow URL; the internal IP does
# NOT serve token-auth endpoints (admin/schema ops keep using _br_j = internal).
# The generated Baserow password is ephemeral (never the user's panel password)
# and is NOT stored — re-mint/rotation goes through an admin reset (future).
#
# T1784: step 1 used to be the PUBLIC signup `POST /api/user/`, which is why the
# instance had to keep `allow_new_signups=true` for the whole internet. Accounts
# are now created with the admin JWT through `POST /api/admin/users/` -- staff-only,
# no licence gate, and per Baserow's own docstring it "works even if new signups
# are disabled" (core/admin/users/handler.py, 2.3.4). Signups can therefore be
# switched off at the instance without stopping tenant provisioning.
# ─────────────────────────────────────────────────────────────────────────


def _create_account(email, name, password):
    """Create a Baserow account with the admin JWT. Returns its id, or None when
    an account with that email already exists (active or deactivated -- Baserow
    answers USER_ADMIN_ALREADY_EXISTS for both). Any other failure raises
    RuntimeError, like the signup path did."""
    from fastapi import HTTPException
    from .baserow_admin import _br_j
    try:
        resp = _br_j("/api/admin/users/", "POST",
                     {"name": name, "username": email, "password": password})
    except HTTPException as e:
        if "USER_ADMIN_ALREADY_EXISTS" in str(e.detail):
            return None
        # T2159: the whole Baserow answer, not 160 chars of it -- the 400 that blocked
        # writes on wingtip (2026-10-24) was cut before it said WHICH field failed.
        raise RuntimeError(f"Baserow account creation failed: {str(e.detail)[:600]}") from e
    uid = resp.get("id") if isinstance(resp, dict) else None
    return uid or _auth_user_id(email)

# T1347: the registry's table/field ids live in tenant_manager ("one place",
# as its own comment promises); these were a second copy of the same values.
from .tenant_manager import _T_TBL as _REG_TBL, _T_ID as _REG_TENANT, _T_WORKSPACE as _REG_WORKSPACE   # noqa: E402


def _pub_base() -> str:
    """T2434: the INTERNAL container URL, like every other server-side Baserow
    call. The note above ("the internal IP does NOT serve token-auth") predates
    br_host_headers (T1347): with the public Host header it does -- measured
    2026-12-17 on production, POST /api/user/token-auth/ internal -> 401
    ERROR_INVALID_CREDENTIALS for an unknown account, i.e. the real endpoint.
    The public URL took the ephemeral account password out through DNS, TLS and
    Caddy and back in for no reason."""
    from .baserow_net import _br_internal_url
    return _br_internal_url().rstrip("/")


def _call(method, path, body=None, jwt=None, token=None, timeout=30):
    """Raw HTTP to Baserow (internal URL, public Host). Returns (status, bytes); no answer
    raises OSError."""
    from .baserow_net import br_host_headers
    h = br_host_headers(**{"Content-Type": "application/json"})
    if jwt:
        h["Authorization"] = "JWT " + jwt
    if token:
        h["Authorization"] = "Token " + token
    data = _json.dumps(body).encode("utf-8") if body is not None else None
    req = _ureq.Request(_pub_base() + path, data=data, headers=h, method=method)
    try:
        with _ureq.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except _uerr.HTTPError as e:
        return e.code, e.read()


def _pub(method, path, body=None, jwt=None, token=None):
    """The same with (status, parsed|text) and -1 when there was no answer."""
    try:
        code, raw = _call(method, path, body, jwt, token)
        if code >= 300:
            return code, raw[:300].decode("utf-8", "replace")
        return code, (_json.loads(raw) if raw else {})
    except (OSError, ValueError) as e:  # T1300: URLError/socket/timeouts are OSError, a non-JSON body is ValueError
        # raw-error-ok: an internal result; no route sends it out (T2513)
        return -1, str(e)[:160]


def _auth_user_id(email):
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM auth_user WHERE lower(email)=%s ORDER BY id LIMIT 1",
                    (_norm(email),))
        r = cur.fetchone()
        cur.close()
        return r[0] if r else None
    finally:
        conn.close()


def _is_staff_or_super(uid) -> bool:
    """True if the Baserow account is staff or superuser — i.e. the admin account
    that backs the admin JWT. Provisioning must NEVER reset such an account."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT (is_staff OR is_superuser) FROM auth_user WHERE id=%s", (int(uid),))
        r = cur.fetchone()
        cur.close()
        return bool(r and r[0])
    finally:
        conn.close()


def _set_password(uid, password_plain):
    """Set a Baserow account's password directly (Django pbkdf2_sha256, 1M iters —
    matches Baserow's hasher; check_password reads the iterations from the stored
    string so this verifies regardless of Baserow's current default). Used to re-mint
    a token for an account that already exists in Baserow (the Baserow token API can
    only mint for the AUTHENTICATED user, so we must be able to log in as them). The
    caller MUST guard against staff/superuser accounts before calling this."""
    import hashlib as _hl, base64 as _b64
    salt = _secrets.token_hex(12)                       # hex only -> no '$', Django-safe
    dk = _hl.pbkdf2_hmac("sha256", password_plain.encode("utf-8"),
                         salt.encode("ascii"), 1_000_000)
    enc = _b64.b64encode(dk).decode("ascii").strip()
    pwhash = f"pbkdf2_sha256$1000000${salt}${enc}"
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE auth_user SET password=%s WHERE id=%s", (pwhash, int(uid)))
        conn.commit()
        cur.close()
    finally:
        conn.close()


def _set_name(uid, name):
    """Set a Baserow account's display name (auth_user.first_name — this is what
    Baserow renders in the created-by / last-modified-by columns). Baserow keeps the
    whole name in first_name. No-op if name is empty so we never blank an existing
    name. Lets the modifier show as the panel user's real name, not the email prefix."""
    nm = (name or "").strip()[:_BR_NAME_MAX]   # T2159: auth_user.first_name is varchar(150)
    if not nm:
        return
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE auth_user SET first_name=%s WHERE id=%s", (nm, int(uid)))
        conn.commit()
        cur.close()
    finally:
        conn.close()


def ensure_workspace_member(user_id, workspace_id, permissions="MEMBER") -> bool:
    """Idempotently make a Baserow user a MEMBER of a workspace (core_workspaceuser).
    Returns True if a row was inserted, False if membership already existed."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM core_workspaceuser WHERE user_id=%s AND workspace_id=%s",
                    (int(user_id), int(workspace_id)))
        if cur.fetchone():
            cur.close()
            return False
        cur.execute('INSERT INTO core_workspaceuser '
                    '("order",workspace_id,user_id,created_on,updated_on,permissions) '
                    'VALUES (1,%s,%s,now(),now(),%s)',
                    (int(workspace_id), int(user_id), permissions))
        conn.commit()
        cur.close()
        return True
    finally:
        conn.close()


def login_jwt(email, password):
    code, resp = _pub("POST", "/api/user/token-auth/", {"email": email, "password": password})
    if code == 200 and isinstance(resp, dict) and resp.get("access_token"):
        return resp["access_token"]
    raise RuntimeError(f"Baserow login failed ({code}): {str(resp)[:160]}")


def mint_scoped_token(jwt, workspace_id, database_id=None, name="panel-user"):
    """Mint a Baserow API token AS the logged-in user, scoped to the tenant's
    WORKSPACE. Returns (token_key, token_id).

    T1763 (the maintainer, 2026-09-19): the scope used to be ONE database --
    `[["database", id]]`, the app the tenant happened to have when the account was
    provisioned -- and nothing widened it afterwards. Every path that gives a
    tenant a SECOND base (Add database, connect existing, the T30 clone, the
    T38-S5 attach) left every existing token behind, so the new base was read-only
    for everybody including the owner, with Baserow answering
    ERROR_NO_PERMISSION_TO_TABLE. Measured on test-t1739 before this change: a row
    POST into table 1234 (database 320, added later) came back 401 wrapped as 502,
    while the identical POST into table 1235 (database 319, the primary) returned
    200 -- the ONLY difference being which base the table sits in.

    ⚠ The narrowing was DELIBERATE and its old comment said so ("defense-in-depth
    on top of the per-tenant workspace boundary"). Removing it is therefore a
    decision, not a cleanup, and the decision is the maintainer's: the boundary that
    protects anything is workspace = TENANT (T53). A split *inside* one tenant
    defends against nothing -- the same person may open both bases in the panel --
    while costing a whole class of silent breakage nobody discovers until they
    write a row.

    `database_id` is kept in the signature and deliberately IGNORED: every caller
    passes it, and a parameter removed here would be a second, unrelated edit in
    four call sites during a security change. It goes when somebody prunes it on
    purpose.
    """
    code, tok = _pub("POST", "/api/database/tokens/",
                     {"name": name, "workspace": int(workspace_id)}, jwt=jwt)
    if code != 200 or not isinstance(tok, dict) or not tok.get("key"):
        raise RuntimeError(f"token mint failed ({code}): {str(tok)[:160]}")
    # `True` = every database in the workspace this token belongs to, including
    # the ones added after the mint. That last clause is the entire fix.
    pcode, pbody = _pub("PATCH", f"/api/database/tokens/{tok['id']}/",
                        {"permissions": {"create": True, "read": True, "update": True, "delete": True}},
                        jwt=jwt)
    if pcode != 200:
        # T2434: the scope is not optional. A token whose PATCH failed keeps
        # Baserow's default scope, and storing it would hand the person a key
        # nobody chose. Delete it (best effort) and fail the provision instead.
        try:
            delete_baserow_token(jwt, tok["id"])
        except RuntimeError as e:
            print(f"[T2434] could not delete unscoped token {tok['id']}: {e}", flush=True)
        raise RuntimeError(f"token scope failed ({pcode}): {str(pbody)[:160]}")
    return tok["key"], tok["id"]


def get_token_id(tenant_id, user_key):
    """Baserow's own id for a user's stored token, or None (T1766).

    None means one of two different things and the caller usually cares which:
    there is no token row at all, or the row predates this column and was never
    backfilled. Both end the same way -- you cannot address the token -- so this
    returns None for both and the backfill script names the unmatched rows out
    loud rather than leaving them to be discovered.
    """
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT {_TOK_TOKID} FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_ACTIVE} = true AND {_TOK_REF} = %s "
            f"ORDER BY id DESC LIMIT 1",
            (_ref(tenant_id, user_key),),
        )
        r = cur.fetchone()
        cur.close()
        return int(r[0]) if r and r[0] is not None else None
    finally:
        conn.close()


def rescope_token(jwt, token_id, permissions=None):
    """Widen or narrow an EXISTING token in place, instead of minting a new one.

    ⚠ `jwt` MUST be the token OWNER's. Baserow's token API is per-owner and an
    admin JWT gets 404 ERROR_TOKEN_DOES_NOT_EXIST on somebody else's token
    (measured, see the note at the top of this module). Getting that JWT means
    rotating the account's ephemeral Baserow password -- an internal step on a
    panel-managed identity, not something a person experiences. What this
    removes is the RE-MINT: the key already in use stays valid, so nothing
    holding it breaks and no second credential is created to age.

    Default permissions are the T1763 scope: the whole workspace, including
    databases added later.
    """
    perms = permissions or {"create": True, "read": True, "update": True, "delete": True}
    code, body = _pub("PATCH", f"/api/database/tokens/{int(token_id)}/",
                      {"permissions": perms}, jwt=jwt)
    if code != 200:
        raise RuntimeError(f"re-scope of token {token_id} failed ({code}): {str(body)[:160]}")
    return True


def delete_baserow_token(jwt, token_id):
    """Delete a token in Baserow. Same owner-JWT rule as rescope_token.

    T2434: this used to be a SECOND `revoke_token`, defined below the store's
    revoke_token(tenant_id, user_key) and so replacing it for every caller.
    baserow_client's dead-token self-heal calls revoke_token(tenant, login): it
    hit this one, failed on int(login), and the dead token stayed `active`, so the
    re-provision that follows returned early and the retry failed again.

    NOT called from anywhere in the panel, deliberately. Revoking is an
    irreversible write on a live credential, and the 22 superseded tokens this
    was built for are the maintainer's decision, not a cleanup a script should take on
    its own initiative (T1766). The path exists so that the decision, when it
    is made, is a one-liner rather than another migration.
    """
    code, body = _pub("DELETE", f"/api/database/tokens/{int(token_id)}/", jwt=jwt)
    if code not in (200, 204):
        raise RuntimeError(f"revoke of token {token_id} failed ({code}): {str(body)[:160]}")
    return True


def tenant_workspace_id(tenant_id):
    """A tenant's Baserow workspace id from the registry (field_11751), or None."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT {_REG_WORKSPACE} FROM {_REG_TBL} "
                    f"WHERE NOT trashed AND {_REG_TENANT}=%s ORDER BY id LIMIT 1",
                    (_norm(tenant_id),))
        r = cur.fetchone()
        cur.close()
        return int(r[0]) if r and r[0] is not None else None
    finally:
        conn.close()


# T2159: what Baserow's admin "create user" accepts (Django EmailValidator, the
# common case): an ASCII dot-atom local part and a dotted ASCII domain with a
# letters TLD. The panel accepts more (`x@y.z` with any non-space characters), so
# a login like `łukasz@example.org` or `ola@katering` became a person who could sign
# in but never write. Such a login gets a deterministic stand-in address instead.
_BR_EMAIL_RE = _re.compile(
    r"^[-!#$%&'*+/=?^_`{}|~0-9a-z]+(\.[-!#$%&'*+/=?^_`{}|~0-9a-z]+)*"
    r"@((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})$")
_BR_EMAIL_MAX = 254
_BR_NAME_MAX = 150            # Baserow first_name
_BR_TOKEN_NAME_MAX = 100      # Baserow Token.name
# Technical Baserow accounts get an address under this domain; nothing is ever sent to it.
ACCOUNT_DOMAIN = (os.environ.get("EDABLO_ACCOUNT_DOMAIN") or "edablo.invalid").strip().lower()
USER_ALIAS_DOMAIN = "users." + ACCOUNT_DOMAIN   # NOT bots.*: those are filtered as bots


def baserow_account_email(tenant_id, login) -> str:
    """The Baserow account email for a panel login: ALWAYS a deterministic,
    immutable address derived from tenant + login (T2434).

    Until T2434 it was the login itself whenever Baserow would take it (T2159
    used the stand-in only for logins Baserow refuses). But a panel login is
    unique per TENANT and a Baserow account is global, so the second company to
    add jan@example.org found "already exists", adopted the FIRST company's
    account, reset its password, renamed it and added it to its own workspace:
    one Baserow identity in two companies. The tenant in the address makes that
    collision impossible for every account created from now on. Accounts made
    before keep working through the token store (baserow_user_id); moving them
    is a migration, not this function's business."""
    e = _norm(login)
    digest = _hashlib.sha256(f"{_norm(tenant_id)}:{e}".encode("utf-8")).hexdigest()[:16]
    return f"user.{_norm(tenant_id)}.{digest}@{USER_ALIAS_DOMAIN}"


def legacy_account_email(login):
    """The pre-T2434 account address (the bare login), or None when Baserow
    would never have taken it. Read-only use: finding a person's OLD account."""
    e = _norm(login)
    return e if len(e) <= _BR_EMAIL_MAX and _BR_EMAIL_RE.match(e) else None


def _email_of(uid):
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT lower(email) FROM auth_user WHERE id=%s", (int(uid),))
        r = cur.fetchone()
        cur.close()
        return r[0] if r else None
    finally:
        conn.close()


def _workspaces_of(uid):
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT workspace_id FROM core_workspaceuser WHERE user_id=%s",
                    (int(uid),))
        out = {int(r[0]) for r in cur.fetchall()}
        cur.close()
        return out
    finally:
        conn.close()


def _stored_identity(tenant_id, user_key):
    """(baserow_user_id, baserow_email) recorded for (tenant, user) in the token
    store, active or not, newest first; (None, None) when there is none."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT {_TOK_BR_USER}, {_TOK_BR_EMAIL} FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_REF} = %s AND {_TOK_BR_USER} IS NOT NULL "
            f"ORDER BY id DESC LIMIT 1",
            (_ref(tenant_id, user_key),))
        r = cur.fetchone()
        cur.close()
        return (int(r[0]), r[1]) if r else (None, None)
    finally:
        conn.close()


def baserow_user_id(tenant_id, login):
    """The auth_user id of THIS tenant's write identity for `login`, or None.

    Read from the token store, never by e-mail: the same e-mail can be a person
    in several companies (T2434), and since T2434 a new account's address is not
    the login at all. Replaces `_auth_user_id(login)` at the call sites that want
    "my own Baserow account" (router_auth /me, router_recordform currentUser)."""
    uid, _email = _stored_identity(tenant_id, login)
    if uid:
        return uid
    # A row stored before T1766 may lack the id: the bare-login account, but only
    # when it actually is a member of THIS tenant's workspace.
    legacy = legacy_account_email(login)
    luid = _auth_user_id(legacy) if legacy else None
    ws = tenant_workspace_id(tenant_id) if luid else None
    if luid and ws and int(ws) in _workspaces_of(luid):
        return luid
    return None


from .scoped_cache import ScopedTTLCache   # noqa: E402 -- T2443: a cache that knows snapshots

_LOGIN_IDS_TTL = 60
_login_ids_cache = ScopedTTLCache("baserow_identity.login_ids", _LOGIN_IDS_TTL)   # (tenant, login) -> ids
_logins_cache = ScopedTTLCache("baserow_identity.logins", _LOGIN_IDS_TTL)         # tenant -> {uid: login}


def account_ids_for_login(tenant_id, login):
    """Every Baserow account THIS tenant has recorded for a panel login (T2434).

    A filter value "{{currentUser.email}}" or a typed login used to find the
    person only by auth_user e-mail -- and a write identity made since T2434
    lives at user.<tenant>.<hash>@users.example.com, so that lookup came back
    empty. All accounts the token store ever recorded for (tenant, login) are
    returned, so a row written by an older account of the same person still
    matches; plus the bare-login account when it is a member here (pre-T1766
    rows). Never another tenant's account: the key is the tenant's own ref."""
    key = (_norm(tenant_id), _norm(login))
    if "@" not in key[1]:
        return frozenset()
    hit = _login_ids_cache.get(key)
    if hit is not None:
        return hit
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT DISTINCT {_TOK_BR_USER} FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_REF} = %s AND {_TOK_BR_USER} IS NOT NULL",
            (_ref(key[0], key[1]),))
        ids = {int(r[0]) for r in cur.fetchall()}
        cur.close()
    finally:
        conn.close()
    legacy = baserow_user_id(key[0], key[1]) if not ids else None
    if legacy:
        ids.add(int(legacy))
    out = frozenset(ids)
    _login_ids_cache.put(key, out)
    return out


def panel_logins_by_uid(tenant_id):
    """{baserow_user_id: panel login} for one tenant's write identities, so a
    collaborator list can show the person's login instead of the stand-in
    address (T2434). Cached _LOGIN_IDS_TTL seconds: a table read asks per request."""
    hit = _logins_cache.get(_norm(tenant_id))
    if hit is not None:
        return hit
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT {_TOK_BR_USER}, {_TOK_USERKEY} FROM {_TOK_TBL} "
            f"WHERE NOT trashed AND {_TOK_TENANT} = %s AND {_TOK_BR_USER} IS NOT NULL "
            f"ORDER BY id",
            (_norm(tenant_id),))
        out = {int(u): k for u, k in cur.fetchall() if k}
        cur.close()
        _logins_cache.put(_norm(tenant_id), out)
        return out
    finally:
        conn.close()


def _may_adopt(uid, workspace_id):
    """An existing account may be re-keyed for this tenant only when it is not
    an admin and belongs to no workspace other than this tenant's."""
    if _is_staff_or_super(uid):
        return False
    return _workspaces_of(uid) <= {int(workspace_id)}


def provision_write_identity(tenant_id, user_email, workspace_id, app_id, name=None):
    """Full T53-S2 recipe for one user. Idempotent: returns None early if the user
    already has an active token. Creates the Baserow account, makes it a member of
    the tenant workspace, mints a token scoped to the tenant app, and stores the
    ciphertext. Raises RuntimeError on hard failure (caller decides whether to fail
    the request or fall back to lazy provisioning at first write)."""
    email = _norm(user_email)
    if has_token(tenant_id, email):
        return None
    pw = _secrets.token_urlsafe(30)
    # T2159: the panel login is the identity KEY; the Baserow account email is only
    # where the account lives. T2434: that address now carries the tenant, so two
    # companies with the same login never meet in one Baserow account.
    br_email = baserow_account_email(tenant_id, email)
    disp = (name or email.split("@")[0])[:_BR_NAME_MAX]
    # A re-provision (dead or rotated token) keeps the account this tenant
    # already has -- found through the token store, never by e-mail -- as long
    # as nobody else shares it. A pre-T2434 account that sits in another
    # company's workspace too is LEFT ALONE: no password reset, no rename, no new
    # membership; this tenant gets its own account instead.
    uid = None
    old_uid, old_email = _stored_identity(tenant_id, email)
    if old_uid and _may_adopt(old_uid, workspace_id):
        live_email = _email_of(old_uid)   # the address it logs in with today
        if live_email:
            uid, br_email = old_uid, live_email
            _set_password(uid, pw)
    if uid is None:
        uid = _create_account(br_email, disp, pw)
        if uid is None:
            # The tenant-scoped address exists: an earlier provision for THIS
            # tenant+login created it and failed before storing the token. Adopt
            # it only under the same rule -- never an admin, never shared.
            uid = _auth_user_id(br_email)
            if not uid:
                raise RuntimeError(f"Baserow account {br_email} exists but has no auth_user row")
            if not _may_adopt(uid, workspace_id):
                raise RuntimeError(
                    f"{br_email} is an admin account or belongs to another workspace; "
                    "refusing to take it over")
            _set_password(uid, pw)
    if not uid:
        raise RuntimeError("Baserow signup returned no user id")
    ensure_workspace_member(uid, workspace_id)
    jwt = login_jwt(br_email, pw)
    key, tokid = mint_scoped_token(jwt, workspace_id, app_id,
                                   name=f"panel:{tenant_id}:{email}"[:_BR_TOKEN_NAME_MAX])
    # T1766: the id is KEPT. It used to be `key, _tokid` -- one discarded
    # integer, and everything that could not be done afterwards followed from it.
    store_token(tenant_id, email, key, baserow_user_id=uid,
                workspace_id=workspace_id, baserow_email=br_email,
                baserow_token_id=tokid)
    # Make Baserow show the panel user's real name (not the email prefix) as the
    # created/last-modified-by. Runs for both fresh and re-minted (orphan) accounts.
    _set_name(uid, name)
    return uid


# ─────────────────────────────────────────────────────────────────────────
# T206: automation BOT identities.
#
# Baserow-native automation workflows execute their row writes as the
# local_baserow integration's `authorized_user` (verified in Baserow 2.3.1
# service_types.py: `user=service.integration.authorized_user`), NOT via API
# tokens. So a bot identity is just a Baserow ACCOUNT -- no token, no secret,
# no store row. One bot per workflow: first_name mirrors the workflow name
# (that is exactly what created-by / last-modified-by columns render), the
# email is deterministic and IMMUTABLE (identity anchor = tenant + DRAFT
# workflow id; renames touch only first_name). Publish clones survive because
# the integration exporter maps authorized_user by username and the bot is a
# workspace member. Bots never log in: the signup password is ephemeral and
# discarded.
# ─────────────────────────────────────────────────────────────────────────

BOT_EMAIL_DOMAIN = "bots." + ACCOUNT_DOMAIN


def automation_bot_email(tenant_id, wf_id) -> str:
    """Deterministic, immutable bot-account email for one automation workflow.
    Keyed by the DRAFT workflow id (stable across publishes -- publish clones)."""
    return f"bot.{_norm(tenant_id)}.wf{int(wf_id)}@{BOT_EMAIL_DOMAIN}"


def _set_active(uid, active):
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE auth_user SET is_active=%s WHERE id=%s",
                    (bool(active), int(uid)))
        conn.commit()
        cur.close()
    finally:
        conn.close()


def _account_name(name):
    """Baserow refuses a new account whose name is over 60 characters (T2593: an automation with
    a longer name could not save a single step). _set_name writes the full name afterwards."""
    return (name or "").strip()[:60].strip() or "Automation"


def ensure_automation_bot(tenant_id, workspace_id, wf_id, name):
    """Find-or-create the bot ACCOUNT for one automation workflow; returns its
    auth_user id. Idempotent: reactivates a previously deactivated bot (covers
    delete -> restore), refreshes first_name to the current workflow name, and
    guarantees tenant-workspace membership. Never mints a token."""
    email = automation_bot_email(tenant_id, wf_id)
    uid = _auth_user_id(email)
    if uid is None:
        pw = _secrets.token_urlsafe(30)      # ephemeral, discarded
        uid = (_create_account(email, _account_name(name), pw)
               or _auth_user_id(email))
    if not uid:
        raise RuntimeError(f"bot account {email} has no auth_user row")
    _set_active(uid, True)
    ensure_workspace_member(uid, workspace_id)
    _set_name(uid, name)
    return int(uid)


def n8n_bot_email(tenant_id, slug=None) -> str:
    """Deterministic, immutable owner-account email for a panel-minted API token.
    T97/T206 era: ONE shared bot per tenant (no slug). T251 (multi-token): each
    token gets its OWN bot keyed by a slug of the token name, so created_by /
    last_modified_by show WHICH service wrote the row. Slug omitted -> legacy
    shared-bot address (kept so pre-T251 tokens resolve unchanged)."""
    base = f"bot.{_norm(tenant_id)}.n8n"
    if slug:
        base += f".{slug}"
    return f"{base}@{BOT_EMAIL_DOMAIN}"


def n8n_token_slug(name) -> str:
    """Token name -> email-safe slug (identity anchor for the token's bot).
    Lowercase alnum runs joined by '-', capped at 24 chars, 'svc' fallback.
    Token names are unique per tenant (router guard) -> slugs collide only if
    two names differ solely by punctuation; the router treats that as taken."""
    import re as _re
    s = "-".join(_re.findall(r"[a-z0-9]+", _norm(name)))[:24].strip("-")
    return s or "svc"


def ensure_n8n_bot(tenant_id, workspace_id, name="Automation (n8n)", slug=None):
    """Find-or-create the bot ACCOUNT that OWNS a panel-minted API token. Rows
    written through n8n's native Baserow node authenticate as the token's owner,
    so pointing the token at this account makes created_by / last_modified_by
    read the TOKEN's name (i.e. the service) instead of the Baserow admin the
    panel mints under. Mirrors ensure_automation_bot (T21) but keyed by the n8n
    email (+ per-token slug since T251); never mints a token (router_tokens owns
    that)."""
    email = n8n_bot_email(tenant_id, slug)
    uid = _auth_user_id(email)
    if uid is None:
        pw = _secrets.token_urlsafe(30)      # ephemeral, discarded
        uid = (_create_account(email, _account_name(name), pw)
               or _auth_user_id(email))
    if not uid:
        raise RuntimeError(f"n8n bot account {email} has no auth_user row")
    _set_active(uid, True)
    ensure_workspace_member(uid, workspace_id)
    _set_name(uid, name)
    return int(uid)


def deactivate_n8n_bot(tenant_id, slug) -> bool:
    """Deactivate the per-token bot after its token is revoked (T251). Slugged
    bots are 1:1 with tokens, so no reference counting; the legacy shared bot
    (slug=None addresses) is never touched from here. Best-effort semantics:
    False when the account does not exist. Refuses staff/superusers (paranoia --
    a slugged bot address should never be one)."""
    if not slug:
        return False
    uid = _auth_user_id(n8n_bot_email(tenant_id, slug))
    if not uid or _is_staff_or_super(uid):
        return False
    _set_active(uid, False)
    return True


from .baserow_token_perms import (   # noqa: F401 -- re-export, see that module
    reassign_token_owner,
    get_token_permissions,
    get_workspace_token_permissions,
    _scope_rows,
    get_token_scopes,
    get_workspace_token_scopes,
    set_token_permissions,
    delete_token,
    _TOKEN_OPS,
)


def deactivate_automation_bot(tenant_id, wf_id) -> bool:
    """Kill-switch on automation delete: is_active=false. The account is KEPT so
    created-by keeps rendering on historical rows; a later restore reactivates
    through ensure_automation_bot."""
    uid = _auth_user_id(automation_bot_email(tenant_id, wf_id))
    if uid is None:
        return False
    _set_active(uid, False)
    return True
