# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- a ceiling on every request body, before anybody parses it.

FastAPI reads and parses the body BEFORE the route's dependencies run, so a
stranger could post hundreds of megabytes of JSON to any route and be told 401
afterwards; the only ceiling was the proxy's (640 MB, sized for file uploads).
Pydantic max_length does not help either: it looks at the parsed value.

The declared Content-Length is refused up front; a chunked body (none declared)
is counted while it arrives. Routes that take files count their own body against
their own, larger limit and are listed in OWN_LIMIT.

T2462 (R2-30): the larger limit used to follow from the NAME of a header, so
`Cookie: x` bought 64 MB without an account. It now takes a live session or a live
personal token. That is asked only when a body passes the small limit, so an
ordinary request costs nothing extra. The Admin API token stays on the small one.

Sizes: the largest JSON body in the LIVE log (7482 writes, 16-17.12.2026) was 119 KB.
"""
import json
import re

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from .limits import Turns

KB, MB = 1024, 1024 * 1024
SIGNED_IN = 64 * MB        # room for a large import or page config
ANONYMOUS = 2 * MB         # public form, webhooks, anything without credentials
CREDENTIALS = 64 * KB      # sign-in, reset, invite: a few short fields

# These count their own body: router_files._capped_receive / capped_body.
OWN_LIMIT = re.compile(r"^(/api/upload-file|/api/ai-builder/assistant/upload|/api/public-form/[^/]+/upload|/panel/github-hook)/?$")
# T2704: routes that need less than a signed-in body may be (500 short texts)
CEILING = {"/api/codes/qr": 6 * MB}
_AUTH = re.compile(r"^/api/auth/(?!avatar/?$)")


# T2696: bodies over the anonymous limit cost many times their size once parsed, so
# only a few are taken in at once; the rest wait before they are read. The turns are
# counted per company, and one company never holds all the places.
LARGE_BODIES = Turns("large bodies", per_key=2, total=3, wait_s=120)


def limit_for(path):
    """Bytes allowed for this request, None when the route counts for itself."""
    if OWN_LIMIT.match(path):
        return None
    if _AUTH.match(path):
        return CREDENTIALS
    return ANONYMOUS


def _signed_in_company(request):
    """The company of a live session cookie or personal token. What cannot be checked
    has none."""
    import auth as _auth
    from .deps import _cookies_str
    from .personal_tokens import live_token_company
    try:
        company = live_token_company(request)
        if company:
            return company
        return (_auth.get_session(_auth.session_token(_cookies_str(request))) or {}).get("tenant_id")
    except HTTPException:
        return None              # deny-ok: the small limit stays


def _size(n):
    return "%d MB" % (n // MB) if n >= MB else "%d KB" % (n // KB)


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        limit = limit_for(scope.get("path", ""))
        if limit is None:
            return await self.app(scope, receive, send)

        held = company = None
        ceiling = CEILING.get(scope.get("path", "").rstrip("/"), SIGNED_IN)

        async def take_turn(size):
            nonlocal held
            if held is None and size > ANONYMOUS and limit == ceiling:
                turn = LARGE_BODIES.hold(company)
                await turn.__aenter__()
                held = turn

        async def too_large(size):
            """Past the limit -- after asking, once, whether the larger one applies."""
            nonlocal limit, company
            if size > limit and limit == ANONYMOUS:
                company = await run_in_threadpool(_signed_in_company, Request(scope))
                if company:
                    limit = ceiling
            return size > limit

        declared = headers.get(b"content-length", b"")
        if declared.isdigit() and await too_large(int(declared)):
            body = json.dumps({"detail": "Request too large (limit %s)" % _size(limit)}).encode()
            await send({"type": "http.response.start", "status": 413, "headers": [
                (b"content-type", b"application/json"), (b"content-length", b"%d" % len(body)),
                (b"connection", b"close")]})
            return await send({"type": "http.response.body", "body": body})
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            if message.get("type") == "http.request":
                seen += len(message.get("body", b""))
                if await too_large(seen):
                    raise HTTPException(status_code=413, detail="Request too large (limit %s)" % _size(limit))
                await take_turn(seen)
            return message

        try:
            return await self.app(scope, counted, send)
        finally:
            if held is not None:
                await held.__aexit__(None, None, None)
