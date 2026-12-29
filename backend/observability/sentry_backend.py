# SPDX-License-Identifier: AGPL-3.0-or-later
"""GlitchTip / Sentry backend error telemetry (T60-S2).

Activation
----------
Add to .env (panel-serve-dev AND panel-dev):

    GLITCHTIP_BACKEND_DSN=https://<key>@errors.example.com/<project-id>

Create a separate GlitchTip project ("edablo-backend") at errors.example.com
and paste its DSN above.  If the var is absent → complete no-op (no Sentry
import, no overhead, no middleware added).

What is captured
----------------
- Unhandled exceptions → 5xx responses (FastApiIntegration)
- logging.ERROR calls  (LoggingIntegration; WARNING = breadcrumb only)
- Health/build-status probes filtered out in before_send

Per-event tags (added in before_send)
--------------------------------------
- request_id   short UUID fragment from SentryTagMiddleware contextvar
- tenant_id    resolved from Host header via tenant_id_from_host()
- endpoint     auto-set as transaction name by FastApiIntegration
"""
from __future__ import annotations

import contextvars
import os
import sys
import uuid

# ── Per-request ID (contextvar; propagates into threadpool via asyncio) ──────
_REQUEST_ID: contextvars.ContextVar[str] = contextvars.ContextVar(
    "sentry_request_id", default=""
)

_initialized = False


def _is_test_run() -> bool:
    """True when this process is a test: one of our ``test_*.py`` scripts, or pytest.

    T2376: a test started from a shell that had sourced ``.env`` carried the real
    DSN, and importing ``backend.main`` armed the SDK. With no PANEL_ENV set the
    event said ``environment=live``, so a deliberately provoked 503 read as an
    incident on LIVE. A server process is uvicorn and matches neither condition.
    """
    script = os.path.basename(sys.argv[0] if sys.argv else "")
    return script.startswith("test_") or "_pytest" in sys.modules


# ── Public API ───────────────────────────────────────────────────────────────

def init_sentry() -> bool:
    """Initialise Sentry SDK with GlitchTip DSN from env.

    Must be called BEFORE ``app = FastAPI(…)`` so the SDK can instrument
    Starlette routing at class-patch time.

    Returns True if initialised, False if DSN is absent or this is a test run (no-op).
    """
    global _initialized
    if _is_test_run():
        return False
    dsn = os.getenv("GLITCHTIP_BACKEND_DSN", "").strip()
    if not dsn:
        return False
    if _initialized:
        return True

    import sentry_sdk

    sentry_sdk.init(**_init_kwargs(dsn))
    _initialized = True
    return True


class SentryTagMiddleware:
    """Pure-ASGI middleware that stamps each HTTP request with a short random
    request_id stored in a contextvar.  The contextvar propagates into the
    FastAPI threadpool so ``_before_send`` can attach it to error events.
    Non-HTTP scopes (WebSocket, lifespan) pass through unchanged.
    """

    __slots__ = ("app",)

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            token = _REQUEST_ID.set(uuid.uuid4().hex[:12])
            try:
                await self.app(scope, receive, send)
            finally:
                _REQUEST_ID.reset(token)
        else:
            await self.app(scope, receive, send)


# ── Internals ────────────────────────────────────────────────────────────────

def _init_kwargs(dsn: str) -> dict:
    """The exact arguments ``init_sentry`` hands to ``sentry_sdk.init``.

    A function of its own so ``test_sentry_no_locals.py`` initialises the SDK
    with THIS configuration and not with a copy of it: a test that restates the
    arguments keeps passing after somebody edits the real ones.
    """
    import logging

    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.logging import LoggingIntegration
    from sentry_sdk.integrations.starlette import StarletteIntegration

    return dict(
        dsn=dsn,
        integrations=[
            # transaction_style="endpoint" → route pattern as transaction name
            StarletteIntegration(transaction_style="endpoint"),
            FastApiIntegration(transaction_style="endpoint"),
            # Capture logging.ERROR as Sentry event; WARNING+ as breadcrumb
            LoggingIntegration(
                level=logging.WARNING,
                event_level=logging.ERROR,
            ),
        ],
        traces_sample_rate=0,           # errors only — no performance tracing
        environment=os.getenv("PANEL_ENV", "live"),
        release=_detect_release(),
        send_default_pii=False,
        # T2147 (audit 2026-11-04, S-1). `send_default_pii=False` does NOT cover
        # frame locals: `include_local_variables` defaults to True, so every
        # `_log.exception` shipped `frames[].vars` -- and in the assistant's tool
        # loop those locals are tenant rows (`edablo_search` results) and the
        # whole transcript. A stack trace names the line; it never needs the data.
        include_local_variables=False,
        # Same reasoning for the request body: a failing PATCH carries the row.
        max_request_body_size="never",
        before_send=_before_send,
    )


def _strip_frame_vars(event: dict) -> None:
    """Remove ``vars`` from every stack frame of ``event``, in place.

    Second layer behind ``include_local_variables=False``: the option is one
    keyword an SDK upgrade or a well-meant "more context" edit can flip, and the
    cost of that flip is tenant data on a third host. Runs on every event.
    """
    stacks = []
    for exc in ((event.get("exception") or {}).get("values") or []):
        stacks.append((exc or {}).get("stacktrace"))
    for thr in ((event.get("threads") or {}).get("values") or []):
        stacks.append((thr or {}).get("stacktrace"))
    stacks.append(event.get("stacktrace"))
    for st in stacks:
        for frame in ((st or {}).get("frames") or []):
            if isinstance(frame, dict):
                frame.pop("vars", None)


def _detect_release() -> str | None:
    """Short commit SHA (12 hex chars) read from .git/HEAD.

    Returns None on any failure so SDK falls back to its own default.
    T2342: the Docker image has no .git; its build writes the sha to EDABLO_COMMIT.
    """
    baked = (os.getenv("EDABLO_COMMIT") or "").strip()
    if baked:
        return baked[:12]
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        # sentry_backend.py lives in backend/observability/ → repo root is ../..
        root = os.path.normpath(os.path.join(here, "..", ".."))
        head = open(os.path.join(root, ".git", "HEAD")).read().strip()
        if head.startswith("ref: "):
            sha = open(os.path.join(root, ".git", head[5:])).read().strip()
        else:
            sha = head  # detached HEAD
        return sha[:12] if sha else None
    except Exception:
        return None


def _before_send(event: dict, hint: dict) -> dict | None:
    """Enrich error events with request_id + tenant_id; drop health probes."""
    req = event.get("request") or {}
    url = req.get("url", "")

    # Drop high-frequency health / build-status probes — always succeed,
    # never indicate a real error worth reporting.
    if url and ("/api/health" in url or "/panel/build-status" in url):
        return None

    # T2376: "testserver" is the host starlette's TestClient invents. A one-off
    # probe script is not named test_*, so init_sentry() cannot recognise it.
    if url.startswith(("http://testserver/", "https://testserver/")):
        return None

    _strip_frame_vars(event)

    tags: dict = event.setdefault("tags", {})

    # ── request_id ──────────────────────────────────────────────────────────
    rid = _REQUEST_ID.get("")
    if rid:
        tags["request_id"] = rid

    # ── tenant_id from Host header ───────────────────────────────────────────
    # Starlette integration stores headers as a dict (string keys, capitalised
    # per HTTP/1.1 convention) or occasionally as a list of (name, value) pairs.
    raw_headers = req.get("headers") or {}
    host = ""
    if isinstance(raw_headers, dict):
        host = raw_headers.get("Host") or raw_headers.get("host") or ""
    elif isinstance(raw_headers, (list, tuple)):
        for k, v in raw_headers:
            if isinstance(k, bytes):
                k = k.decode("latin-1")
            if k.lower() == "host":
                host = v if isinstance(v, str) else v.decode("latin-1")
                break

    host = host.split(":")[0].lower()
    if host:
        try:
            # Lazy relative import — safe; all modules are loaded by call time.
            from ..tenant_context import tenant_id_from_host
            tid = tenant_id_from_host(host)
            if tid:
                tags["tenant_id"] = tid
        except Exception:
            pass  # tagging is best-effort; never block error capture

    # T2339: the Anthropic key never reaches error tracking, even when some
    # library quotes it in an exception message or a breadcrumb. Last step, so
    # nothing added above escapes it. A failure here drops the EVENT rather than
    # risk sending it unscrubbed.
    try:
        from ..ai_key import redact_deep
        from ..access_log import mask_event
        event = redact_deep(mask_event(event))
    # silent-ok: dropping an unscrubbable event IS the safe answer (no swallow: it reports via Sentry itself)
    except Exception:
        return None
    return event
