# SPDX-License-Identifier: AGPL-3.0-or-later
"""One place that decides how the session cookie is written (T1224).

Before this module the cookie was set in THREE handlers -- password login,
the post-2FA mint, and the 2FA enable path -- each repeating the same
attribute list, and the cookie NAME was a separate literal in two files.
That is the shape a drift bug takes: Michal's audit (2026-08-27) reported the
missing `Secure` flag on one of them, and the other two would have been left
behind by a fix that trusted the report's line number.

`Secure` is the DEFAULT and stays unconditional on our hosts. Every host that
serves the panel answers plain HTTP with a 308 to HTTPS (measured 2026-08-28 for
acme.example.com, dev.example.com, edablo.com and www.example.com).

T2430: a self-hosted installation on a LAN (http://192.168.x.x:8080) has no TLS,
and a Secure cookie is silently dropped there -- the sign-in loops. COOKIE_SECURE
in the environment decides: `always` (the default, also when unset), `auto`
(Secure only when the request itself arrived over https, via the scheme or a
proxy's X-Forwarded-Proto), `never`. Our servers set nothing and keep `always`.
"""
import os

COOKIE = "edablo_session"
# The earlier name (T2568). It no longer signs anybody in and is never written; signing in
# and signing out delete one a browser still holds (T2572).
OLD_COOKIE = "edablo_session"

# 30 days with "Remember me", 8 hours without. Both were already duplicated
# per call site; they live here now for the same reason the flags do.
REMEMBER_MAX_AGE = 2592000
SESSION_MAX_AGE = 28800


def session_max_age(remember: bool) -> int:
    return REMEMBER_MAX_AGE if remember else SESSION_MAX_AGE


def cookie_secure(request=None) -> bool:
    """T2430: should the cookie carry Secure for this request? See the module note."""
    mode = (os.environ.get("COOKIE_SECURE") or "always").strip().lower()
    if mode == "never":
        return False
    if mode == "auto" and request is not None:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").split(",")[0].strip().lower()
        return proto == "https"
    return True


def set_session_cookie(response, token: str, *, remember: bool = False,
                       max_age: int = None, request=None):
    """Write the session cookie with the attributes every path must share."""
    response.set_cookie(
        key=COOKIE,
        value=token,
        max_age=session_max_age(remember) if max_age is None else max_age,
        path="/",
        httponly=True,
        samesite="lax",
        secure=cookie_secure(request),
    )
    # In the published copy both names are the same word: deleting it here would
    # take back the cookie just written, and nobody could sign in.
    if OLD_COOKIE != COOKIE:
        _delete(response, OLD_COOKIE, request)
    return response


def set_device_cookie(response, request, tenant_id, login):
    """T2691: the note of attempt_guard, written where a sign-in completes. It opens
    nothing by itself and signing out keeps it."""
    from .attempt_guard import DEVICE_MAX_AGE, device_cookie_name, new_device_note
    response.set_cookie(key=device_cookie_name(tenant_id, login),
                        value=new_device_note(request, tenant_id, login),
                        max_age=DEVICE_MAX_AGE, path="/api", httponly=True,
                        samesite="lax", secure=cookie_secure(request))


def _delete(response, name: str, request):
    response.delete_cookie(key=name, path="/", httponly=True,
                           samesite="lax", secure=cookie_secure(request))


def clear_session_cookie(response, request=None):
    """Delete it with the SAME attributes it was written with.

    Path has to match or the browser keeps a second cookie on a different
    path; the rest is kept aligned so this never drifts from the setter.
    """
    for name in dict.fromkeys((COOKIE, OLD_COOKIE)):
        _delete(response, name, request)
    return response
