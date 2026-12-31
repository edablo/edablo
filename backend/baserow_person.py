# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- a call to Baserow as the signed-in person, for routes a database token cannot reach.

Row writes use the person's database token (baserow_client._br_as_user). Baserow answers a
press of a Button field only to a signed-in USER, so this module signs the person's
panel-managed Baserow account in and keeps the session in memory.

The account's password is nobody's: people never sign in to Baserow with it
(baserow_identity). It is worked out from BASEROW_TOKEN_KEY, the key that already guards
the tokens of the same accounts, and not random, because beta and live are two processes:
with random passwords each would lock the other out."""
import hashlib
import hmac
import json
import os

from fastapi import HTTPException

from . import baserow_identity as ident
from .crypto import CryptoKeyMissing
from .scoped_cache import ScopedTTLCache

_TTL_S = 480                 # Baserow's session lives ~10 minutes
_SESSIONS = ScopedTTLCache("baserow_person.sessions", _TTL_S)     # (tenant, login) -> jwt
_NOT_YOURS = ("Your account cannot run this button yet. "
              "Please ask the workspace owner to contact edablo support.")
_DOWN = "The database does not answer. Try again in a moment."


def _password(uid):
    key = (os.environ.get("BASEROW_TOKEN_KEY") or "").strip().encode("utf-8")
    if not key:
        raise CryptoKeyMissing("BASEROW_TOKEN_KEY is not set")
    return hmac.new(key, b"baserow-person-v1:%d" % int(uid), hashlib.sha256).hexdigest()


def _login(email, password):
    """The session, None when Baserow refuses the password; 503 when it does not answer."""
    code, body = ident._pub("POST", "/api/user/token-auth/", {"email": email, "password": password})
    if code == 200 and isinstance(body, dict) and body.get("access_token"):
        return body["access_token"]
    if code == 401:
        return None
    raise HTTPException(status_code=503, detail=_DOWN)


def session_of(current, fresh=False):
    from .baserow_admin import BASEROW_ADMIN_EMAIL, get_admin_jwt
    from .baserow_client import _acting_login, _ensure_acting_token
    tenant, login = current["tenant_id"], _acting_login(current)
    if not login:
        raise HTTPException(status_code=403, detail="This needs a signed-in person")
    hit = None if fresh else _SESSIONS.get((tenant, login))
    if hit:
        return hit
    if not ident.has_token(tenant, login):
        _ensure_acting_token(tenant, login)        # makes the account on the first use
    uid = ident.baserow_user_id(tenant, login)
    email = ident._email_of(uid) if uid else None
    if not email:
        raise HTTPException(status_code=409, detail=_NOT_YOURS)
    if email == BASEROW_ADMIN_EMAIL.strip().lower():
        return get_admin_jwt(force_refresh=fresh)
    pw = _password(uid)
    jwt = _login(email, pw)
    if jwt is None:
        # Never an admin account, never one that another company uses as well.
        if not ident._may_adopt(uid, ident.tenant_workspace_id(tenant) or 0):
            raise HTTPException(status_code=409, detail=_NOT_YOURS)
        ident._set_password(uid, pw)
        jwt = _login(email, pw)
    if jwt is None:
        raise HTTPException(status_code=409, detail=_NOT_YOURS)
    _SESSIONS.put((tenant, login), jwt)
    return jwt


def _send(jwt, method, path, body, timeout):
    code, raw = ident._call(method, path, body, jwt=jwt, timeout=timeout)
    try:
        return code, json.loads(raw) if raw else {}
    except ValueError:                             # a proxy's HTML page
        return code, {}


def as_person(current, method, path, body=None, timeout=60):
    """(status, body). A session Baserow no longer takes is renewed once: it refuses it
    before it does anything, so nothing can run twice."""
    from .maintenance import guard_write
    guard_write(method)
    try:
        code, out = _send(session_of(current), method, path, body, timeout)
        if code == 401:
            code, out = _send(session_of(current, fresh=True), method, path, body, timeout)
        return code, out
    except TimeoutError:
        raise HTTPException(status_code=504, detail="The database did not answer in time. "
                                                    "Check the record before you try again.")
    except OSError:
        raise HTTPException(status_code=503, detail=_DOWN)
