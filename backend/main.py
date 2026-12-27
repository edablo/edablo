# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/main.py — FastAPI EDABLO
# Run: uvicorn backend.main:app --port <PANEL_PORT> --host 0.0.0.0

import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, HTMLResponse

# T2340 (epic T719): first-run bootstrap of a self-hosted installation. It MUST
# stay above every other backend import: in EDABLO_MODE=single the control-plane
# ids are read from the database (backend/control_plane.py) and the modules below
# freeze them at import, so the map has to exist -- and on the very first start,
# be CREATED -- before any of them loads. Unset / multi (our servers): returns at
# once, reads nothing, the ids are the built-in constants.
# T2341: the same call also applies pending schema migrations (backend/migrations.py).
# A start that cannot finish them EXITS here with the reason as the last lines of
# the log -- no traceback, and no half-started panel.
from .bootstrap import start as _ensure_installation
from .legacy_names import OldHeaderNames
from .access_log import install as _install_access_log
_install_access_log()   # T2605: before anything can answer a request
_ensure_installation()

from .router_auth    import router as auth_router
from .router_twofa   import router as twofa_router   # T33: TOTP two-factor auth
from .router_menu import router as menu_router
from .router_system  import router as system_router
from .router_thumbnail import router as thumbnail_router
from .router_cad import router as cad_router
from .router_geo import router as geo_router   # T829: Location field geocoding proxy
from .router_map_tiles import router as map_tiles_router   # T2282: satellite tiles proxy (Google Map Tiles)
from .router_calc import router as calc_router   # T1310: What-if calculator evaluator
from .router_codes import router as codes_router   # T1530: QR generator (the Scanner's other half)
from .router_timeline import router as timeline_router   # T1319: timeline dependency shift
from .router_sidebar    import router as sidebar_router
from .router_pageconfig import router as pageconfig_router
from .router_baserow     import router as baserow_router
from .router_baserow_schema import router as baserow_schema_router  # T214 split: tables/fields/options/workspace-users
from .router_baserow_write  import router as baserow_write_router   # T214 split: row PATCH/create/duplicate/delete/bulk-*
from .router_jobs           import router as jobs_router            # T1116 S3: background write progress
from .router_links       import router as links_router
from .router_trash_api   import router as trash_router
from .router_files       import router as files_router
from .router_stat            import router as stat_router
from .router_webhook         import router as webhook_router
from .router_health          import router as health_router
from .router_search          import router as search_router
from .router_aggregate       import router as agg_router
from .router_chart           import router as chart_router
from .router_pivot           import router as pivot_router
from .router_actions         import router as actions_router
from .router_provision      import router as provision_router
from .router_recordlayout    import router as recordlayout_router
from .router_recordform      import router as recordform_router
from .router_manualorder    import router as manualorder_router
from .router_snapshot         import router as snapshot_router
from .router_copies           import router as copies_router
from .router_copy_uploads     import router as copy_uploads_router
from .router_recovery         import router as recovery_router, snapshot_structure_router, GATE as _RECOVERY
from .router_customers        import router as customers_router
from .router_help            import router as help_router
from .body_limit             import BodyLimitMiddleware   # T2443
from .router_docs            import router as docs_router
from .router_ai              import router as ai_router
from .router_usage           import router as usage_router     # T723 S8 /api/usage (owner: own plan + used of allotted)
from .router_ai_operator     import router as ai_operator_router   # T1755 /api/ai/operator
from .router_builder         import router as builder_router       # T2069 /api/builder (strict AI-config check, writes nothing)
from .router_ai_builder      import router as ai_builder_router    # T2072 /api/ai-builder (proposal store; executes nothing)
from .router_ai_access       import router as ai_access_router     # T2562 /api/ai-builder/access (who sees what and why not; owner)
from .router_ai_package      import router as ai_package_router    # T2519 /api/ai-builder/.../resolve + /drop (a whole small app in one proposal)
from .ai_chat_files          import router as ai_chat_files_router   # T2578
from .router_ai_chat         import router as ai_chat_router       # T2107 /api/ai-builder/assistant (in-panel assistant)
from .router_rawdata         import router as rawdata_router
from .router_rawwebhooks     import router as rawwebhooks_router
from .router_audit           import router as audit_router
from .router_interface_publish import router as interface_publish_router
from .router_interface_versions import router as interface_versions_router
from .router_roles           import router as roles_router
from .image_proxy            import router as image_proxy_router   # T2385
from .router_row_scope       import router as row_scope_router   # T1744 row-visibility rules (owner-only)
from .router_table_access    import router as table_access_router   # T2139 table-level role visibility (owner-only)
from .router_notif_rules    import router as notif_rules_router  # T1745 due-date rules (owner-only)
from .router_config_integrity import router as config_integrity_router
from .router_issues import router as issues_router
from .router_automations     import router as automations_router
from .router_notifications   import router as notifications_router
from .router_ui_prefs        import router as ui_prefs_router   # T1526: per-user UI settings
from .router_comments        import router as comments_router
from .router_comment_send    import router as comment_send_router
from .router_import_presets  import router as import_presets_router
from .router_export          import router as export_router
from .router_pdf             import router as pdf_router
from .router_tokens          import router as tokens_router
from .router_integrations    import router as integrations_router   # T2357: self-hosted only
from .router_installation    import router as installation_router   # T2358: self-hosted only
from .router_templates       import router as templates_router
from .router_public_form     import router as public_form_router
from .router_newsletter      import router as newsletter_router
from .router_public_links    import router as public_links_router
from .router_public_upload   import router as public_upload_router
from .router_incoming_webhook import router as incoming_webhook_router
from .router_automation_keys import router as automation_keys_router
from .router_automation_email import router as automation_email_router
from .router_dev_stats       import router as dev_stats_router
from .baserow_ws             import start_baserow_ws_loop

# ── Error telemetry (T60-S2) ─────────────────────────────────────────────────
# init_sentry() MUST be called before app = FastAPI() so the SDK can patch
# Starlette routing at class level.  No-op if GLITCHTIP_BACKEND_DSN is absent.
from .observability.sentry_backend import SentryTagMiddleware as _SentryTagMW, init_sentry
_sentry_on = init_sentry()

# ⚠ `openapi_url=None` BELONGS WITH THE OTHER TWO, and for six months it was missing.
# `docs_url`/`redoc_url` turn off the two HTML viewers; `openapi_url` is what serves the
# SCHEMA those viewers read, so without it the viewers were gone and the content they
# display stayed public. Measured 2026-09-20 (external audit, P-13): GET /openapi.json
# answered 200 on example.com AND dev.example.com -- 254 paths and 73 schemas, including
# the administrative and recovery routes, handed to anyone who asks. It gives no access
# by itself; it removes the reconnaissance step in front of looking for one.
# Nothing in the repo fetches it: the single hit for "openapi" outside this line is an
# exclusion list in backend/scripts/test_route_prefixes.py, which only gets shorter.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, title="edablo")

from . import error_answers   # T2444, T2585: unreadable rules = 503, malformed input = 422
error_answers.install(app)

# T2338 (epic T719): installation mode. Unset = `multi` = today's platform; an
# unknown value refuses to boot instead of guessing (backend/edablo_mode.py).
from fastapi import Depends as _Depends
from .edablo_mode import (require_multi as _require_multi, require_single as _require_single,
                          require_platform as _require_platform, validate_at_startup as _validate_mode)
_validate_mode()
# T2339: single only -- a non-numeric AI_MONTHLY_LIMIT_USD refuses to boot rather
# than silently meaning "no cap" (backend/ai_budget.py).
from .ai_budget import validate_at_startup as _validate_ai_limit
_validate_ai_limit()
# T2343: single only -- ask the registry about a newer release right after a start,
# so the banner does not wait for the second page load. Background, fail-quiet.
from .edablo_mode import is_self_hosted as _is_self_hosted
if _is_self_hosted():
    from .update_check import refresh_in_background as _update_check
    _update_check()
# Platform-only routers: in EDABLO_MODE=single they answer 404 (hidden in the UI
# AND refused here, never just a missing button). The routes stay REGISTERED in
# both modes, so the route table -- and test_route_parity -- is mode-independent.
_MULTI_ONLY = [_Depends(_require_multi)]
_SINGLE_ONLY = [_Depends(_require_single)]   # T2357: the mirror, 404 on our servers
# T2358: what assumes OUR servers (code-lab, backlog, Recovery from our backups) is refused
# in every self-hosted installation; _MULTI_ONLY (Customers, Usage) only where there is ONE company.
_PLATFORM_ONLY = [_Depends(_require_platform)]


def _snapshot_access(scope, schema):
    """T2429: may THIS request browse `schema`? Runs in the threadpool (it
    reads the session and the registry). Returns "ok", "forbidden" or None.

    None = the header is ignored and the request runs on live data, exactly as
    for a schema that does not exist: no session, or a snapshot that is not of
    the caller's tenant (so another tenant's snapshot name is no oracle -- no
    423, no 403). "forbidden" = a real snapshot of the caller's own tenant, but
    the caller may not open snapshots: owner or the designer capability
    (can_admin_workspace, the gate of the Snapshots page itself), and the owner
    alone for a Recovery sandbox (the Recovery page is owner-only).

    The principal is the one every endpoint gets (deps.get_current_user): host
    authority, live-account check, PAT allowlist and 2FA policy included, with
    the REAL role (View-As never opens a snapshot)."""
    from .snapshot_manager import snapshot_info, SNAPSHOT_SCHEMA_RE
    if not SNAPSHOT_SCHEMA_RE.match(schema):
        return None
    from starlette.requests import Request
    from fastapi import HTTPException
    from .deps import get_current_user
    try:
        current = get_current_user(Request(scope))
    except HTTPException:
        return None
    info = snapshot_info(schema, current.get("tenant_id"))
    if info is None:
        return None
    from .permissions import can_admin_workspace, effective_role
    if info["kind"] == "recovery":
        allowed = effective_role(current) == "owner"
    else:
        allowed = can_admin_workspace(current)
    return "ok" if allowed else "forbidden"


class _SnapshotMiddleware:
    """Pure-ASGI middleware for read-only snapshot browsing.

    When the client sends a valid X-EDABLO-Snapshot header, the active snapshot
    schema is stored in a contextvar (read by pg.pg_connect to redirect reads)
    and any mutating request is rejected with 423 -- snapshots are strictly
    read-only. /api/snapshots/* always runs against live. Implemented as pure
    ASGI (not BaseHTTPMiddleware) so the contextvar reliably propagates to the
    threadpool that runs sync endpoints.

    T2429: "valid" used to mean "some tenant has a ready snapshot by that name"
    -- any logged-in user of any tenant could read any tenant's frozen rows and
    metadata by sending the name. Now the snapshot must be of the caller's own
    tenant and the caller must be allowed to open it (_snapshot_access).
    """
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        raw = headers.get(b"x-edablo-snapshot")
        schema = raw.decode("latin-1") if raw else None
        path = scope.get("path", "")
        token = None
        if schema and not (path.startswith("/api/snapshots") or path.startswith("/api/recovery")):
            from starlette.concurrency import run_in_threadpool
            verdict = await run_in_threadpool(_snapshot_access, scope, schema)
            if verdict == "forbidden":
                resp = JSONResponse(
                    {"detail": "Browsing snapshots requires the owner or the designer capability. Exit snapshot to continue."},
                    status_code=403,
                )
                return await resp(scope, receive, send)
            if verdict == "ok":
                if scope.get("method", "GET") not in ("GET", "HEAD", "OPTIONS"):
                    resp = JSONResponse(
                        {"detail": "Snapshot mode is read-only. Exit snapshot to make changes."},
                        status_code=423,
                    )
                    return await resp(scope, receive, send)
                from .snapshot_ctx import set_snapshot_schema
                token = set_snapshot_schema(schema)
        try:
            await self.app(scope, receive, send)
        finally:
            if token is not None:
                from .snapshot_ctx import reset_snapshot_schema
                reset_snapshot_schema(token)


app.add_middleware(_SnapshotMiddleware)


# T84-S5: how a request reaches a different DATA tree per channel.
_PANEL_ENV = os.environ.get("PANEL_ENV", "")


class _BetaChannelMiddleware:
    """Pure-ASGI middleware: on the BETA build, mirror LIVE's per-tenant config.

    The beta build is this dev-serving process (PANEL_ENV=dev, :8083) reached on a
    real tenant host via the `edablo_channel=beta` cookie (Caddy routes it here,
    T84-S0). Such a request should see the tenant's LIVE interface layouts/config
    (page_configs, sidebar, record layouts/forms, field_meta, raw_views,
    tenant_settings, avatars), not this tree's own stale copy — beta differs from
    LIVE only in the code engine. We detect a beta request as "DEV build + host
    resolves to a registered tenant" (acme.example.com etc.); the apex resolves to NO
    tenant and keeps this tree's DATA_ROOT; NOTE (T48): dev.example.com DOES
    resolve to tenant `sandbox` in the registry, so the sandbox host also
    reads LIVE-root config through this override. When matched, set the data-root override to LIVE_DATA_ROOT for the
    request (read by tenant_paths._active_data_root). No-op on the LIVE build
    (PANEL_ENV!=dev) and when no LIVE data root is configured. Pure ASGI so the
    contextvar propagates to the sync threadpool (same reason as _SnapshotMiddleware)."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or _PANEL_ENV != "dev":
            return await self.app(scope, receive, send)
        token = None
        try:
            from .tenant_paths import LIVE_DATA_ROOT
            if LIVE_DATA_ROOT:
                from .tenant_context import request_host, tenant_id_from_host
                if tenant_id_from_host(request_host(scope)):   # registered tenant host => beta request
                    from .channel_ctx import set_data_root_override
                    token = set_data_root_override(LIVE_DATA_ROOT)
        except Exception:
            token = None
        try:
            await self.app(scope, receive, send)
        finally:
            if token is not None:
                from .channel_ctx import reset_data_root_override
                reset_data_root_override(token)


app.add_middleware(_BetaChannelMiddleware)


class _ProvenanceMiddleware:
    """T2071: parse the X-Edablo-Origin* headers ONCE into a request contextvar.

    The Proposal contract makes the client execute an AI feature's approved ops
    over ordinary routes, so by the time a route runs the request is a human
    click as far as the audit writers can tell. The client therefore sends the
    provenance (origin=ai, feature, connector instance, prompt HASH, proposal
    id) as headers on every op call, and audit.log_change /
    rawdata_common._schema_audit fold what this middleware parsed into the row
    they were writing anyway. No header -> None -> rows exactly as before.
    Pure ASGI for the same reason as the two above: the contextvar must reach
    the sync threadpool the endpoint runs in. See backend/provenance.py."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        token = None
        try:
            from .provenance import from_headers, set_provenance
            prov = from_headers(scope.get("headers") or [])
            if prov:
                token = set_provenance(prov)
        except Exception:
            token = None
        try:
            await self.app(scope, receive, send)
        finally:
            if token is not None:
                from .provenance import reset_provenance
                reset_provenance(token)


app.add_middleware(_ProvenanceMiddleware)

# SentryTagMiddleware sets a per-request contextvar (request_id) that
# _before_send reads when capturing an error event.  Added only when SDK is on.
if _sentry_on:
    app.add_middleware(_SentryTagMW)


# ── T989: dev-stats request telemetry ────────────────────────────────────────
from . import dev_stats as _dev_stats


class _DevStatsMiddleware:
    """Pure-ASGI request telemetry for the developer stats widget
    (/panel/dev-stats, dev_stats.py). Labels every request with its tenant
    (tenant_id_from_host, the same host source the beta/unknown-host middlewares
    read), so per-client stats exist from day one. /api/sse/* long-lived streams
    are tracked as an open-stream gauge, never as latency samples. RAM only —
    counting a request costs a dict update under a lock, nothing else.

    Onion position: added BEFORE _UnknownHostMiddleware in code => INSIDE it at
    runtime, so garbage-subdomain requests it 404s (T104) are never counted; the
    timing below therefore spans snapshot/beta/sentry middleware + routing + the
    handler, i.e. the whole app's own work."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        _dev_stats.ensure_loop_monitor()
        try:
            from .tenant_context import request_host, tenant_id_from_host
            tenant = tenant_id_from_host(request_host(scope)) or "-"
        except Exception:
            tenant = "-"
        path = scope.get("path", "") or ""
        method = scope.get("method", "") or ""
        # The widget polls every 2s while its window is open (T989 S6 made that
        # window stay open for as long as you work), so counting its own poll
        # would mean the longer you watch, the more you measure the watching:
        # a permanent ~0.5 req/s floor and a self-portrait in "slow endpoints".
        if path == "/panel/dev-stats":
            return await self.app(scope, receive, send)
        if _dev_stats.is_stream(path):
            _dev_stats.stream_start(tenant)
            try:
                return await self.app(scope, receive, send)
            finally:
                _dev_stats.stream_end(tenant)
        holder = {"status": 0}

        async def _send(message):
            if message.get("type") == "http.response.start":
                holder["status"] = message.get("status", 0)
            await send(message)

        t0 = _dev_stats.req_start(tenant)
        try:
            await self.app(scope, receive, _send)
        except Exception as e:
            _dev_stats.req_end(tenant, method, path, 500, t0, note=repr(e)[:300])
            raise
        _dev_stats.req_end(tenant, method, path, holder["status"], t0)


app.add_middleware(_DevStatsMiddleware)


# T104: reject "unknown workspace" hosts BEFORE any other middleware/routing. The
# DNS wildcard + wildcard cert make *.example.com resolve for ANY label; unresolved
# labels used to fall back to the default tenant (fail-open), so the app answered
# on unlimited hostnames -- every garbage subdomain reached the default tenant's
# login (northwind). Reject any *.<root> label that is neither a system host (www/dev)
# nor a registered tenant with a plain 404. Apex / localhost / server address / legacy
# aliases are not reachable via the wildcard catch-all -> stay allowed; an empty or
# unreadable registry fails OPEN (see tenant_context.is_known_host). Added last =>
# outermost => runs first, short-circuiting before snapshot/beta/routing.
_UNKNOWN_HOST_BODY = (
    b'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
    b'<meta name="viewport" content="width=device-width,initial-scale=1">'
    b'<title>edablo</title><style>*{box-sizing:border-box;margin:0;padding:0}'
    b'body{min-height:100vh;display:flex;align-items:center;justify-content:center;'
    b'background:#f9fafb;font-family:system-ui,sans-serif}.wrap{text-align:center;'
    b'padding:56px 48px;background:#fff;border-radius:20px;'
    b'box-shadow:0 4px 24px rgba(0,0,0,.07);max-width:420px;width:90%}'
    b'.logo{display:inline-flex;align-items:center;justify-content:center;width:56px;'
    b'height:56px;background:#f47c20;border-radius:14px;color:#fff;font-size:1.6rem;'
    b'font-weight:700;margin-bottom:28px}.title{font-size:1.35rem;font-weight:700;'
    b'color:#111827;margin-bottom:10px}.sub{font-size:.9rem;color:#6b7280;'
    b'line-height:1.6}.sub a{color:#f47c20;text-decoration:none;font-weight:600}'
    b'</style></head><body><div class="wrap"><div class="logo">e</div>'
    b'<div class="title">Unknown workspace</div><div class="sub">'
    b"This address doesn't match any workspace.<br>"
    b'Check the address for typos.</div></div></body></html>'
)


class _UnknownHostMiddleware:
    """Pure-ASGI: 404 any request whose Host is an unknown workspace (T104). See the
    _UNKNOWN_HOST_BODY comment above. Fails open on any error so host classification
    can never take the app down."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        try:
            from .tenant_context import is_known_host, request_host
            known = is_known_host(request_host(scope))
        except Exception:
            known = True   # fail open: classification must never break serving
        if not known:
            await send({
                "type": "http.response.start",
                "status": 404,
                "headers": [
                    (b"content-type", b"text/html; charset=utf-8"),
                    (b"cache-control", b"no-store"),
                ],
            })
            await send({"type": "http.response.body", "body": _UNKNOWN_HOST_BODY})
            return
        return await self.app(scope, receive, send)


app.add_middleware(BodyLimitMiddleware)   # T2443: before any route parses a body
app.add_middleware(_UnknownHostMiddleware)

# ── Response compression (2026-07-03, switch-hang root cause) ─────────────
# Raw Data phase-1 for BOM (4298 rows x 25 fields) = 12.6 MB of UNCOMPRESSED
# JSON on the wire — nothing on the path compressed (no encode in Caddy, no
# GZipMiddleware here). Datacenter-local tests never noticed; over a real
# client link 12.6 MB = 5-25s of skeleton per table, and a full wide-table
# load (phase-1 + col-fill batches) = tens of MB — the reported "table hangs
# / loads 15-20s". Field-title-keyed row JSON gzips ~10x. compresslevel=6 =
# near-max ratio at a fraction of level-9 CPU. /api/sse/* is EXCLUDED: gzip
# would buffer event chunks and break live streaming (Caddy proxies SSE with
# flush_interval -1 for the same reason). Registered AFTER the other
# middlewares -> outermost -> compresses every response incl. static assets.
from starlette.middleware.gzip import GZipMiddleware as _GZipMW


class _SelectiveGZip(_GZipMW):
    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").startswith(("/api/sse", "/api/copies/")):   # T2436: encrypted, and Range needs real lengths
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


app.add_middleware(_SelectiveGZip, minimum_size=2048, compresslevel=6)
app.add_middleware(OldHeaderNames)   # T2568: LAST, so every reader sees the new names

# ── Routery API ────────────────────────────────────────────────
app.include_router(auth_router,    prefix="/api/auth")
app.include_router(twofa_router,   prefix="/api/auth")   # T33: /2fa/* + /login/2fa
app.include_router(menu_router, prefix="/api")
app.include_router(system_router)
app.include_router(dev_stats_router, dependencies=_PLATFORM_ONLY)        # T989: /panel/dev-stats (Topbar telemetry widget)
app.include_router(thumbnail_router, prefix="/api")
app.include_router(cad_router,       prefix="/api")   # T2321: /api/cad/derivative (server-side GLB of a large STEP)
app.include_router(geo_router,       prefix="/api")   # T829: /api/geo/* (Nominatim proxy)
app.include_router(map_tiles_router, prefix="/api")   # T2282: /api/map/* (satellite tiles, key stays server-side)
app.include_router(ui_prefs_router)   # T1526: /api/ui-prefs (own row only; prefix on the router)
app.include_router(calc_router,      prefix="/api")   # T1310: /api/calc/eval
app.include_router(codes_router,     prefix="/api")   # T1530: /api/codes/qr
app.include_router(timeline_router)                     # T1319: /api/baserow/tables/{id}/timeline-shift (bar + its dependency ladder, one undo step)
app.include_router(sidebar_router)
app.include_router(pageconfig_router)
app.include_router(baserow_router)
app.include_router(baserow_schema_router)   # T214: /api/baserow schema surface
app.include_router(baserow_write_router)    # T214: /api/baserow row writes
app.include_router(jobs_router)             # T1116 S3: /api/jobs/* background write progress
app.include_router(links_router)
app.include_router(trash_router)
app.include_router(files_router)
app.include_router(stat_router)
app.include_router(webhook_router)
app.include_router(health_router)
app.include_router(search_router)
app.include_router(agg_router)
app.include_router(chart_router)
app.include_router(pivot_router)
app.include_router(actions_router)
app.include_router(provision_router, prefix="/api/provision")
app.include_router(recordlayout_router)
app.include_router(recordform_router)
app.include_router(manualorder_router)            # T195 /api/manual-orders (designer-gated PUT, per-table manual row order)
app.include_router(snapshot_router)
app.include_router(copy_uploads_router)          # T2436 /api/copy-uploads (owner-only: put a copy back)
app.include_router(copies_router)                # T2436 /api/copies (owner-only: the whole company, encrypted)
# T2356: multi only -- Recovery restores from our host's backup machinery, which the
# self-hosted image does not carry (selfhosted/README.md: backup.sh / restore.sh).
app.include_router(recovery_router, dependencies=_RECOVERY)   # T71 /api/recovery (owner-only self-service restore)
app.include_router(snapshot_structure_router)     # T1069 structure compare/restore of a SNAPSHOT: both modes
app.include_router(customers_router, dependencies=_MULTI_ONLY)              # T83 /api/customers (EDABLO-owner-only roster, no business data)
app.include_router(help_router)
app.include_router(docs_router)
app.include_router(ai_router)
app.include_router(usage_router, dependencies=_MULTI_ONLY)                  # T723 S8 /api/usage (owner-only, own tenant's counters)
app.include_router(ai_operator_router)            # T1755 Operator v0: sentence -> view proposal (end users, not only designers)
app.include_router(builder_router)                # T2069 AI Builder A: validate a config against the builder contract
app.include_router(ai_builder_router)             # T2072 AI Builder D: proposals proposed/applied/undone + model reads
app.include_router(ai_access_router)
app.include_router(ai_package_router)             # T2519: names -> ids while a package is applied; take a part out
app.include_router(ai_chat_files_router)          # T2578 a file attached in the assistant's chat
app.include_router(ai_chat_router)                # T2107 AI Builder G2: assistant chat (SSE), threads, status
app.include_router(rawdata_router)
app.include_router(rawwebhooks_router)            # T28 /api/raw/*/webhooks (owner-only classic Baserow webhooks proxy)
app.include_router(audit_router)
app.include_router(interface_publish_router)
app.include_router(interface_versions_router)   # T59 /api/interface/versions (designer-gated)
app.include_router(image_proxy_router, prefix="/api")   # T2385 /api/image-domains, /api/image-proxy
app.include_router(roles_router, prefix="/api")   # T65 /api/roles (GET any-auth, PUT owner)
app.include_router(row_scope_router)              # T1744 /api/row-scope (owner-only: the per-(table,role) ROW boundary)
app.include_router(table_access_router)           # T2139 /api/table-access (owner-only: who may see a whole table)
app.include_router(notif_rules_router)            # T1745 /api/notif-rules (owner-only: what the due-date scan watches)
app.include_router(config_integrity_router)       # T68 /api/config/integrity (owner-only)
app.include_router(issues_router)                 # T235 /api/issues (tenant-wide health scan: summary browse-gated, detail owner-only)
app.include_router(automations_router)            # T21 /api/automations (owner-only, Baserow passthrough)
app.include_router(notifications_router)          # T49 /api/notifications (per-user in-app notifications)
app.include_router(comments_router)               # T36 /api/comments (record comments + @mentions)
app.include_router(comment_send_router)           # T2585 /api/comments/preview + /send (programs)
app.include_router(import_presets_router)         # T72 /api/import-presets (Excel-import mapping presets, designer-gated)
app.include_router(export_router)                 # T27 /api/export/table (CSV / XLSX / PDF of the current view)
app.include_router(pdf_router)                    # T45 /api/pdf/page (print the LAYOUT: page/section -> Gotenberg)
app.include_router(tokens_router)                 # T97 /api/tokens (owner-only self-service Baserow API tokens -> n8n)
app.include_router(integrations_router, dependencies=_SINGLE_ONLY)          # T2357 /api/integrations (owner-only, self-hosted only: 404 on our servers)
app.include_router(installation_router, dependencies=_SINGLE_ONLY)          # T2358 /api/installation (one company or many; 404 on our servers)
app.include_router(incoming_webhook_router, dependencies=_SINGLE_ONLY)     # T2504 /api/webhooks/{uid} (no sign-in: an automation's HTTP trigger; self-hosted only)
app.include_router(templates_router)               # T1542 /api/templates (page templates + apply; designer-gated, refuses a mapping the template's field types do not match)
app.include_router(public_form_router)            # T831 /api/public-form (token-only) + the designer preview
app.include_router(public_links_router)           # T2370 /api/public-links -- the SIGNED-IN, role-gated half (mint / list / revoke / fields)
app.include_router(public_upload_router)          # T1533 /api/public-form/{token}/upload -- token-authorised, NOT the role-gated /api/upload-file
app.include_router(newsletter_router, dependencies=_PLATFORM_ONLY)   # T2641 /newsletter/* (our website; 404 until it is set up)
app.include_router(automation_keys_router)        # T852 /api/automation-keys + /api/automation/public-links -- the MACHINE surface, split out T1533
app.include_router(automation_email_router)     # T1746: /api/automations/email -- mail from an automation, through the EDABLO mail client

# ── Baserow WebSocket real-time ─────────────────────────────
@app.on_event("startup")
async def sweep_abandoned_write_jobs():
    """T1116 S8: a deploy is precisely the event that abandons a batch write --
    the worker thread dies with the old process while its job row still says
    'running'. Nothing else called the sweep, which meant an interrupted write
    would have stayed 'running' forever: the pill spinning with no end and the
    no-silent-failure guarantee quietly never firing, since a job that never
    reaches a terminal state is never reported.

    Heartbeat age decides, not startup itself -- DEV and LIVE share the panel
    schema and must not reap each other's live work (see write_jobs.sweep_stale).
    """
    try:
        from .write_jobs import sweep_stale, purge_old
        swept = sweep_stale()
        if swept:
            print(f"[T1116] marked {len(swept)} abandoned write job(s) interrupted: {swept}")
        shrunk, purged = purge_old(force=True)
        if shrunk or purged:
            print(f"[T1116] job retention: shrank {shrunk}, purged {purged}")
    except Exception as e:
        print(f"[T1116] startup sweep skipped: {e}")


@app.on_event("startup")
async def retain_audit_log():
    """T1146: panel.audit_log retention -- strip old delete/create snapshots,
    then drop rows past PURGE_AFTER_MONTHS. force=True because the hourly rate
    limit lives per process, and a process that just started has never run it.

    Startup is a caller that always exists (the S1/KL-305 lesson: a sweeper with
    no caller sweeps nothing); /api/audit/record is the other one. DEV and LIVE
    share the panel schema, so either channel may do the work -- unlike the write
    job sweep this is safe, because the table is append-only history, not live
    state belonging to one process.
    """
    try:
        from .audit import purge_old
        shrunk, purged = purge_old(force=True)
        if shrunk or purged:
            print(f"[T1146] audit retention: shrank {shrunk}, purged {purged}")
    except Exception as e:
        print(f"[T1146] audit retention skipped: {e}")
    # T2072: panel.ai_proposals keeps the audit log's horizon (PURGE_AFTER_MONTHS).
    from .ai_proposals import purge_old as _purge_proposals
    gone = _purge_proposals()
    if gone:
        print(f"[T2072] ai_proposals retention: purged {gone}")
    # T2107: assistant conversations keep the same horizon.
    from .ai_chat import purge_old as _purge_chats
    gone = _purge_chats()
    if gone:
        print(f"[T2107] ai_chat retention: purged {gone} threads")
    from .ai_chat_files import purge_old as _purge_chat_files   # T2578
    _purge_chat_files()


@app.on_event("startup")
async def start_realtime():
    """Uruchamia pętlę WebSocket do Baserow w tle."""
    import asyncio
    asyncio.create_task(start_baserow_ws_loop())


@app.on_event("startup")
async def start_token_scope_sync():
    """T2434: "All tables" Baserow keys take in a new table (never a hidden one).
    Both processes; an advisory lock lets one do each round."""
    import asyncio
    from .token_scope_sync import start_loop
    asyncio.create_task(start_loop())


# ── T2021: periodic telemetry dump (BOTH processes) ────────────
@app.on_event("startup")
async def start_telemetry_dump():
    """One JSONL line every 5 min with this process's dev-stats increments, so
    a daily report can read LIVE traffic without a session (telemetry_dump.py).
    Unlike the snapshot scheduler below this runs in LIVE AND DEV: each process
    measures only itself and writes only its own <env>- file."""
    from . import telemetry_dump
    telemetry_dump.start()


@app.on_event("shutdown")
def flush_telemetry_dump():
    from . import telemetry_dump
    telemetry_dump.flush_on_shutdown()


# ── T31.2: auto-snapshot scheduler (LIVE process only) ─────────
@app.on_event("startup")
async def start_auto_snapshots():
    """Hourly/daily/weekly auto-snapshots + retention (panel.snapshot_schedule).
    Registered ONLY in the LIVE process: both channels share one PG, a single
    scheduler suffices, and the sweep's advisory lock covers any overlap anyway.
    AUTO_SNAPSHOT_FORCE=1 lets a DEV build run it for testing."""
    if os.environ.get("PANEL_ENV", "live") == "dev" \
            and os.environ.get("AUTO_SNAPSHOT_FORCE") != "1":
        return
    import asyncio
    from .auto_snapshot import start_auto_snapshot_loop
    asyncio.create_task(start_auto_snapshot_loop())


@app.on_event("startup")
async def start_daily_copies():       # T2436
    import asyncio
    from . import copy_daily
    asyncio.create_task(copy_daily.loop())


@app.on_event("startup")
async def start_newsletter_sweep():       # T2641: addresses nobody confirmed
    import asyncio
    from . import newsletter
    asyncio.create_task(newsletter.loop())


# ── Statyczne zasoby Vite ──────────────────────────────────────
_HERE = os.path.dirname(os.path.abspath(__file__))
_DIST = os.path.join(_HERE, "..", "frontend", "dist")
_ASSETS = os.path.join(_DIST, "assets")


class _ImmutableStaticFiles(StaticFiles):
    # Everything Vite emits under /panel/assets carries a content hash in its
    # filename (index-<hash>.js, occt-import-js-<hash>.wasm, ...), so every build
    # changes the URL -- safe to cache hard + immutable. Starlette's StaticFiles
    # sets only etag/last-modified by default, which left the 7.6 MB occt WASM
    # doing a conditional round-trip on every CAD-viewer open (T222).
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


if os.path.isdir(_ASSETS):
    app.mount("/panel/assets", _ImmutableStaticFiles(directory=_ASSETS), name="assets")


# ── Build-in-progress page ────────────────────────────────────
# _BUILD_FLAG is kept for reference/back-compat; the liveness check goes through
# build_flag.is_building(), which additionally expires an orphaned flag (see module).
#
# The SPA routes do not consult that flag: what is left below is the LAST-RESORT answer
# to a genuinely missing dist (first build on a fresh tree). /panel/build-status reads
# the flag, and build_flag's staleness guard keeps an orphaned one from mattering.
_ENV = os.environ.get("PANEL_ENV", "live")
_BUILD_FLAG = f"/tmp/panel_{_ENV}_building"

_BUILDING_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <script>
    function checkReady() {
      fetch('/panel/build-status')
        .then(function(r){ return r.json(); })
        .then(function(d){ if (!d.building) { location.reload(); } else { setTimeout(checkReady, 2000); } })
        .catch(function(){ setTimeout(checkReady, 2000); });
    }
    setTimeout(checkReady, 3000);
  </script>
  <title>Building… — edablo</title>
  <style>
    *{margin:0;padding:0;box-sizing:border-box}
    body{min-height:100vh;display:flex;flex-direction:column;align-items:center;
         justify-content:center;background:#f8fafc;
         font-family:system-ui,-apple-system,sans-serif;color:#1e293b}
    .logo{width:48px;height:48px;background:#f47c20;border-radius:12px;
          display:flex;align-items:center;justify-content:center;margin-bottom:24px}
    .logo svg{width:28px;height:28px;fill:white}
    h1{font-size:20px;font-weight:600;margin-bottom:8px}
    p{font-size:14px;color:#64748b;margin-bottom:32px}
    .spinner{width:32px;height:32px;border:3px solid #e2e8f0;
             border-top-color:#f47c20;border-radius:50%;
             animation:spin .8s linear infinite}
    @keyframes spin{to{transform:rotate(360deg)}}
    small{margin-top:24px;font-size:12px;color:#94a3b8}
  </style>
</head>
<body>
  <div class="logo">
    <svg viewBox="0 0 24 24"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>
  </div>
  <h1>Build in progress</h1>
  <p>edablo is being updated. This takes about 15–30 seconds.</p>
  <div class="spinner"></div>
  <small>Page will refresh automatically.</small>
</body>
</html>"""

# -- Icons / manifest: BEFORE the catch-all SPA route ----------
# Vite copies frontend/public/* to dist/; they are served directly.
def _static(filename: str, media_type: str):
    path = os.path.join(_DIST, filename)
    if os.path.exists(path):
        return FileResponse(path, media_type=media_type)
    return JSONResponse({"error": f"File not found: {filename}"}, status_code=404)

@app.get("/favicon.ico",                include_in_schema=False)
def favicon():                          return _static("icon-32.png",          "image/png")

# T1230: the pre-paint boot code (viewport, theme, radius, font, display), moved
# out of index.html so the document carries no inline script and CSP can enforce
# `script-src 'self'`. It needs an explicit route: only /panel/assets/* is
# mounted, and everything else under /panel/* falls through to index.html -- so
# without this the browser fetches text/html, refuses to execute it under strict
# MIME checking, and the page paints unthemed. That is exactly how it failed the
# post-deploy smoke the first time.
@app.get("/panel/prepaint.js",          include_in_schema=False)
def prepaint():                         return _static("prepaint.js",          "application/javascript")

@app.get("/panel/manifest.json",        include_in_schema=False)
def manifest():                         return _static("manifest.json",        "application/manifest+json")

@app.get("/panel/icon-32.png",          include_in_schema=False)
def icon_32():                          return _static("icon-32.png",          "image/png")

@app.get("/panel/icon-192.png",         include_in_schema=False)
def icon_192():                         return _static("icon-192.png",         "image/png")

@app.get("/panel/icon-512.png",         include_in_schema=False)
def icon_512():                         return _static("icon-512.png",         "image/png")

@app.get("/panel/apple-touch-icon.png", include_in_schema=False)
def apple_touch():                      return _static("apple-touch-icon.png", "image/png")


# ── Generyczny serwer plików root-dist (rename-safe) ───────────
# Serwuje dowolny statyczny plik z dist/ (png/svg/ico/webmanifest/txt)
# leżący BEZPOŚREDNIO w dist/ (bez podkatalogów). PRZED catch-all SPA,
# żeby nowe ikony PWA nie wymagały dopisywania osobnego route na każdy plik.
_STATIC_EXT = {
    ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon",
    ".json": "application/json", ".webmanifest": "application/manifest+json",
    ".txt": "text/plain", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif",
    ".woff2": "font/woff2", ".woff": "font/woff",
}

# -- Fonty UI (T211) -- /panel/fonts/<plik>.woff2 z dist/fonts --------
# Osobny route: root_static lapie tylko POJEDYNCZY segment, a fonts/ lezy
# poziom nizej, wiec zadania o fonty spadaly do SPA catch-all i przegladarka
# dostawala index.html jako "font" (cichy fallback na kroj systemowy).
# Whitelist rozszerzen + zakaz separatorow = brak path traversalu.
_FONT_EXT = {".woff2": "font/woff2", ".woff": "font/woff"}

@app.get("/panel/fonts/{filename}", include_in_schema=False)
def font_static(filename: str):
    ext = os.path.splitext(filename)[1].lower()
    if ext in _FONT_EXT and "/" not in filename and ".." not in filename:
        path = os.path.join(_DIST, "fonts", filename)
        if os.path.exists(path):
            # Nazwy plikow sa stale (nie-hashowane): 30 dni cache, bez immutable;
            # przy podmianie kroju zmieniamy nazwe pliku.
            return FileResponse(path, media_type=_FONT_EXT[ext],
                                headers={"Cache-Control": "public, max-age=2592000"})
    return HTMLResponse("Not found", status_code=404)


@app.get("/panel/{filename}", include_in_schema=False)
def root_static(filename: str):
    ext = os.path.splitext(filename)[1].lower()
    if ext in _STATIC_EXT and "/" not in filename:
        path = os.path.join(_DIST, filename)
        if os.path.exists(path):
            return FileResponse(path, media_type=_STATIC_EXT[ext])
    # nie statyczny plik → SPA (np. /panel/<page>)
    index = os.path.join(_DIST, "index.html")
    if os.path.exists(index):
        return FileResponse(index, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    return HTMLResponse(_BUILDING_HTML)


# ── T831: short public-form link ───────────────────────────────
@app.get("/f/{token}", include_in_schema=False)
def public_form_short(token: str):
    """Pretty share URL: /f/<token> -> the SPA route /panel/f/<token>. The token
    is an opaque urlsafe path segment; the SPA (PublicFormPage) does the rest."""
    return RedirectResponse(f"/panel/f/{token}", status_code=302)


# ── Redirecty dla root ─────────────────────────────────────────
@app.get("/")
def root_redirect():
    # No hardcoded landing slug: the SPA's FirstPageRedirect (App.jsx) sends the
    # user to their first menu page. Apex "/" only lands under the router
    # basename; the client router then resolves the real page.
    return RedirectResponse("/panel/", status_code=302)


@app.get("/panel")
@app.get("/panel/")
def panel_root():
    # Serve the SPA shell so React Router (basename=/panel) + FirstPageRedirect
    # pick the landing page from the tenant menu -- never a fixed slug.
    index = os.path.join(_DIST, "index.html")
    if os.path.exists(index):
        return FileResponse(index, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    return HTMLResponse(_BUILDING_HTML)


# ── SPA catch-all: serwuje index.html dla każdej ścieżki /panel/* ─
@app.get("/panel/{full_path:path}")
def spa(full_path: str):
    """
    React Router obsługuje nawigację po stronie klienta.
    Każde żądanie GET do /panel/* zwraca index.html (oprócz /panel/assets/*).
    """
    index = os.path.join(_DIST, "index.html")
    if os.path.exists(index):
        return FileResponse(index, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    return HTMLResponse(_BUILDING_HTML)


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PANEL_PORT", "8083"))
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port, reload=False)
