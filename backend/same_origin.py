# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2693: a write made with the sign-in cookie comes from a page of this workspace.

A browser says where a request comes from (Sec-Fetch-Site; older ones send
Origin). A request that carries no session cookie is not looked at: tokens,
webhooks and public links authenticate by what they send. Sign-in is looked at
without a cookie too: it hands one out. A client that is not
a browser sends neither header and is not affected."""
import json
from urllib.parse import urlsplit

from .session_cookie import COOKIE
from .tenant_context import host_name, request_host

_SAFE = frozenset({"GET", "HEAD", "OPTIONS"})
_OWN = frozenset({"same-origin", "none"})
_SIGN_IN = frozenset({"/api/auth/login", "/api/auth/login/2fa"})


def from_elsewhere(method, headers, asked, path=""):
    """`headers` = {lower-case name: value}, `asked` = request_host(). True when the write must be refused."""
    if method in _SAFE or (path not in _SIGN_IN and (COOKIE + "=") not in headers.get("cookie", "")):
        return False
    site = headers.get("sec-fetch-site", "").strip().lower()
    if site:
        return site not in _OWN
    origin = headers.get("origin", "").strip()
    if not origin:
        return False
    return not asked or host_name(urlsplit(origin).netloc) != asked


class SameOriginWrites:
    """Pure-ASGI."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            headers = {}
            for k, v in scope.get("headers") or []:
                k, v = k.decode("latin-1").lower(), v.decode("latin-1")
                headers[k] = headers[k] + "; " + v if k == "cookie" and k in headers else v
            if from_elsewhere(scope.get("method", "GET"), headers, request_host(scope), scope.get("path", "")):
                body = json.dumps({"detail": "This request did not come from the panel."}).encode()
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]})
                await send({"type": "http.response.body", "body": body})
                return
        return await self.app(scope, receive, send)
