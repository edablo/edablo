# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- a password on a public link.

The password is typed once, on the page of the link, and answered with a signed note
that the page sends with every later request. The note is bound to the link AND to the
stored hash: a changed password ends every note given out before. The database keeps the
bcrypt hash only, and the panel shows that there is a password, never which one.

Wrong passwords are counted for (link, address), and for the link as a whole, because
the address of a link is known to many. A visitor who is already in is not affected."""
import hashlib
import hmac
import os
import secrets
import time

from fastapi import APIRouter, Body, HTTPException, Request

from .attempt_guard import AttemptGuard
from .limits import ip_key

HEADER = "x-form-unlock"
TTL_S = 12 * 3600
MIN_LEN, MAX_BYTES = 6, 72        # bcrypt reads no more than 72 bytes
_PROCESS_KEY = secrets.token_bytes(32)      # without FILE_TOKEN_KEY the notes end with a restart

_HERE = AttemptGuard("public link password", max_fails=5, window=300, lockout=60, max_lockout=900)
_LINK = AttemptGuard("public link password/link", max_fails=100, window=3600, lockout=300, max_lockout=900)

router = APIRouter()


def clean(raw):
    """The password as it is stored (a hash); None when there is none."""
    if raw in (None, ""):
        return None
    if not isinstance(raw, str) or len(raw.strip()) < MIN_LEN:
        raise HTTPException(status_code=400, detail="The password needs at least %d characters." % MIN_LEN)
    text = raw.strip()
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="The password is too long.")
    from .tenant_users import hash_password
    return hash_password(text)


def _sign(link, until):
    base = (os.environ.get("FILE_TOKEN_KEY") or "").strip().encode("utf-8") or _PROCESS_KEY
    key = hmac.new(base, b"public-link-password-v1", hashlib.sha256).digest()
    text = "%s.%s.%s" % (link["id"], until, link["password_hash"])
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()


def _note_ok(link, note):
    until, _, mac = (note or "")[:200].partition(".")
    if not (until.isascii() and until.isdigit()) or int(until) < time.time():
        return False
    return hmac.compare_digest(mac.encode("utf-8", "replace"), _sign(link, until).encode())


def gate(link, request):
    """401 passwordRequired until the page has shown the password."""
    if link.get("password_hash") and not _note_ok(link, request.headers.get(HEADER)):
        raise HTTPException(status_code=401, detail={"passwordRequired": True})


def _wait(seconds):
    raise HTTPException(status_code=429, detail="Too many attempts. Try again in %d seconds." % seconds,
                        headers={"Retry-After": str(seconds)})


def unlock(link, address, password):
    """The note for the right password; 403 for a wrong one, 429 after too many."""
    from .tenant_users import verify_password
    here, whole = "%s|%s" % (link["id"], address), str(link["id"])
    with _HERE.attempt(here, wait_s=2) as wait, _LINK.attempt(whole, wait_s=2) as wait_all:
        if wait or wait_all:
            _wait(wait or wait_all)
        text = password.strip() if isinstance(password, str) else ""
        if not text or len(text.encode("utf-8")) > MAX_BYTES or not verify_password(text, link["password_hash"]):
            _HERE.fail(here)
            _LINK.fail(whole)
            raise HTTPException(status_code=403, detail={"wrongPassword": True})
        _HERE.passed(here)
    until = str(int(time.time()) + TTL_S)
    return "%s.%s" % (until, _sign(link, until))


@router.post("/api/public-form/{token}/unlock")
def unlock_public_form(token: str, request: Request, body: dict = Body(...)):
    from . import router_public_form as forms
    forms._rate_limit(request)
    link = forms._load_link(token)
    forms._guard_public(link, request)
    forms._signed_in(link, request)
    if not link.get("password_hash"):
        return {"unlock": ""}
    return {"unlock": unlock(link, ip_key(request), body.get("password"))}
