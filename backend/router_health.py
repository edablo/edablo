# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_health.py
# Health check endpoint - tests psycopg2 DB connectivity
# GET /api/health -> 200 {ok: true, build: "<ver>"} | 503

from contextlib import closing
import os, json, time, subprocess, threading
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from . import pg_headroom   # T1008
from .pg import pg_connect, pg_pool_stats
from .limits import RateLimiter, ip_key   # T2443
from .version import APP_VERSION

router = APIRouter()


def _compute_build_version():
    """A version string that changes whenever the frontend is rebuilt. Computed
    ONCE at process start (each service restart = a fresh process) from the newest
    built .js mtime in this serving tree's dist; falls back to process start time.
    Clients capture this on load and reload themselves when it changes (= a publish
    /deploy landed), so users never have to manually refresh."""
    epoch = 0
    try:
        assets = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist", "assets")
        if os.path.isdir(assets):
            js = [f for f in os.listdir(assets) if f.endswith(".js")]
            if js:
                epoch = int(max(os.path.getmtime(os.path.join(assets, f)) for f in js))
    except Exception:
        pass
    # T69: a new build of the code rebuilds JS -> the .js mtime above bumps the version.
    # Per-tenant interface Publish (draft->live) does NOT rebuild JS and is picked
    # up on the client's next config fetch, so it needs no global version bump here.
    return str(epoch) if epoch else str(int(time.time()))


_BUILD_VERSION = _compute_build_version()


def _compute_commit():
    """Short SHA of HEAD in THIS serving tree, captured ONCE at process start
    (each service restart = a fresh process, and deploy/publish restarts the
    service). Shown read-only in Settings -> About so a client can screenshot it
    for support; the operator reads from it
    exactly which build that client is running. Best-effort: '' if git missing.
    T2342: the Docker image has no .git; its build writes the sha to EDABLO_COMMIT."""
    baked = (os.environ.get("EDABLO_COMMIT") or "").strip()
    if baked:
        return baked[:9]
    try:
        root = os.path.join(os.path.dirname(__file__), "..")
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root, capture_output=True, text=True, timeout=5,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return ""


_COMMIT = _compute_commit()


def _compute_channel():
    """Which release channel THIS process serves (T84). The DEV serving tree runs
    with PANEL_ENV=dev on :8083 (the BETA build); the LIVE serving tree runs with
    PANEL_ENV=live on :8082 (the STABLE build). A client flips channel via the
    `edablo_channel` cookie, which Caddy reads to pick the upstream — but the cookie
    only says what was REQUESTED. PANEL_ENV says what actually ANSWERED, so the
    client can show an honest "you're on BETA" indicator (and never lie when Caddy
    didn't route, e.g. on an apex/non-tenant host). Static per process."""
    return "beta" if os.environ.get("PANEL_ENV") == "dev" else "live"


_CHANNEL = _compute_channel()


def _read_global_force():
    """Whether the most recent update asked for a forced refresh.
    Read PER REQUEST (NOT cached at process start) from _runtime/force_refresh.json
    in this tree's data root (runtime state lives OUTSIDE the code tree -- audit
    2026-07-17, the follow-up promised in .gitignore); an update script may
    write {"forced": true} there. Missing or corrupt -> False (the gentle pill path)."""
    try:
        from .tenant_paths import DATA_ROOT
        p = os.path.join(DATA_ROOT, "_runtime", "force_refresh.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return bool(json.load(f).get("forced"))
    except Exception:
        pass
    return False


def _read_iface_meta(tenant_id):
    """(epoch, forced) for the resolved tenant's most recent interface Publish,
    from its per-tenant .publish_meta.json. (None, False) when absent. Lets a
    tenant's OWN live clients detect a republish (epoch bump) and whether it was
    forced -- per tenant, so one tenant's publish never reloads another's."""
    if not tenant_id:
        return None, False
    try:
        from .tenant_paths import interface_publish_meta_path
        p = interface_publish_meta_path(tenant_id)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                m = json.load(f)
            return m.get("epoch"), bool(m.get("forced"))
    except Exception:
        pass
    return None, False


def _mem_stats():
    """Process RSS/swap in MB from /proc/self/status, or None. T984: the
    2026-08-10 hang was invisible in-app until pmap -- glibc arenas ratcheted
    RSS to 1.9G while every existing signal looked healthy. Counters only
    (same exposure rule as the pool block); best-effort, never fails the
    health check."""
    try:
        vals = {}
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith(("VmRSS:", "VmSwap:")):
                    vals[line.split(":")[0]] = int(line.split()[1])  # kB
        return {"rss_mb": vals.get("VmRSS", 0) // 1024,
                "swap_mb": vals.get("VmSwap", 0) // 1024}
    except Exception:
        return None


def _is_operator(current) -> bool:
    """Owner or developer -- the two already shown the deploy/diagnostic surface.
    Capability, never "is this the owner" alone (INSTRUKCJA: developer vs designer
    is a first-class concept), and it must not raise: a health check that 500s
    because a permission read hiccupped has turned a monitor into an outage."""
    try:
        from .permissions import can_develop
        if can_develop(current):
            return True
    # silent-ok: a permission read that hiccups must narrow the answer, never fail the health check
    except Exception:
        pass
    try:
        return (current.get("user") or {}).get("role") == "owner"
    # silent-ok: same -- an unreadable session means "not an operator", not an outage
    except Exception:
        return False


def _optional_user(request: Request):
    """Session user or None -- never raises. This endpoint must answer an
    ANONYMOUS caller (the reconnect overlay Caddy serves has no session at all),
    so identity is READ here, never required."""
    try:
        from .deps import get_current_user
        return get_current_user(request)
    # silent-ok: no session (401) is the ORDINARY case here -- this endpoint must answer an anonymous caller
    except Exception:
        return None


# T1798: the policy as ONE statement rather than two `if`s around a dict.
# Written as "which keys may this caller see" so the tiers can be read -- and
# TESTED -- without a database, a session or a running app. The route builds the
# whole answer and hands it through this; a field added to the answer and not to
# a tier is therefore invisible by default, which is the safe direction for a
# surface this ticket exists to narrow.
_ALWAYS = frozenset({"ok", "db"})
# T1993: `maintenance` / `baserow` drive the read-only banner. Signed-in only: the
# anonymous Caddy reconnect page reads the status code alone, and a user who is
# not signed in has nothing to save.
# T2341: `version` is the released semver (Settings > About). Signed-in like
# `build`: it is what a user quotes to support, and what an installer compares
# with the release notes; anonymous callers still learn nothing.
_SIGNED_IN = frozenset({"build", "channel", "force", "iface_epoch", "iface_force",
                        "maintenance", "baserow", "version"})
_OPERATOR = frozenset({"commit", "host", "host_tenant", "pool", "mem"})


def _visible_keys(inside: bool, signed_in: bool, operator: bool) -> frozenset:
    """Which keys of the health answer this caller may see. See the route's
    docstring for WHY each tier holds what it holds."""
    keys = set(_ALWAYS)
    if inside or signed_in:
        keys |= _SIGNED_IN
    if inside or operator:
        keys |= _OPERATOR
    return frozenset(keys)


def _compute_local_addrs():
    """Every address THIS machine answers on, read once at process start.

    ⚠ MEASURED, NOT ASSUMED -- and the first version of this door was wrong
    because it was assumed. The panel binds 172.18.0.1:8083, so a request from
    the host to that address looked like it would arrive with peer 172.18.0.1;
    `ip route get 172.18.0.1` even prints `src 172.18.0.1`. It does not. Measured
    on production 2026-09-20 through the [health-miss] log, the peer is the
    machine's PUBLIC address -- so an allowlist of "loopback and
    the bridge" closed the door on exactly the callers it was written to let in
    (edablo-info and the smoke build-span read), and the positive control caught
    it the same hour.
    So the rule is the honest one: a peer that is an address of THIS MACHINE did
    not come from outside. Spoofing one is not a way in either -- a TCP handshake
    from a forged source never completes, because the SYN-ACK goes to whoever
    really owns that address.
    One subprocess at import, the same cost and style as `_COMMIT` above. An
    empty result leaves loopback only, which fails CLOSED."""
    addrs = {"127.0.0.1", "::1"}
    for fam in ("-4", "-6"):
        try:
            out = subprocess.run(["ip", "-o", fam, "addr", "show"],
                                 capture_output=True, text=True, timeout=5)
            if out.returncode != 0:
                continue
            for line in out.stdout.splitlines():
                parts = line.split()
                if len(parts) > 3 and parts[2] in ("inet", "inet6"):
                    addrs.add(parts[3].split("/")[0])
        # silent-ok: an address list we could not read leaves loopback, i.e. fails closed
        except Exception:
            continue
    return frozenset(addrs)


_LOCAL_ADDRS = _compute_local_addrs()


def _from_inside(request: Request) -> bool:
    """True when the request did NOT come through the edge.

    Caddy's reverse_proxy APPENDS the peer address to X-Forwarded-For on every
    request it proxies (attempt_guard.client_ip documents the same fact from the
    other side), so a request carrying NO such header did not pass through it --
    it hit the process port directly. After T1785 only Caddy (172.18.0.5) and the
    host itself can reach that port at all, so this is a narrow door; the peer
    check -- is this one of MY OWN addresses -- is the second lock rather than the
    only one. See `_compute_local_addrs` for why it asks about the machine's
    addresses and not about the bind address: the two are not the same, and
    assuming they were closed this door on its first day.

    ⚠ Deliberately NOT a trust decision about a header's CONTENT. A caller can ADD
    an X-Forwarded-For and lose access; it cannot REMOVE the one Caddy adds. So
    the header can only make this answer more restrictive, which is the safe
    direction -- and it is why this reads presence, not value."""
    if request.headers.get("x-forwarded-for"):
        return False
    peer = request.client.host if request.client else ""
    return bool(peer) and (peer in _LOCAL_ADDRS or peer.startswith("127."))


# T2442 (audit, anonymous DoS): GET /api/health used to open ONE direct, unpooled
# PostgreSQL connection per call, so ~100 parallel anonymous requests exhausted
# max_connections for every tenant. Two brakes, both here:
#   1. the DB probe is CACHED and SINGLE-FLIGHT -- however many callers arrive,
#      at most one `SELECT 1` runs at a time and its answer is reused. A healthy
#      answer lives _OK_TTL_S, a failure only _FAIL_TTL_S, so a database that goes
#      down is reported within ~1-2 s (plus the 3 s connect timeout of the probe
#      that notices) and one that comes back is seen at once.
#   2. a per-IP rate limit, generous on purpose: the reconnect overlay polls every
#      1.5 s and every open tab every 15 s, and a whole office can sit behind one
#      address. A request from INSIDE this machine (monitoring, edablo-info,
#      deploy scripts, smoke) is never limited.
_OK_TTL_S = 3.0
_FAIL_TTL_S = 1.0
_probe_lock = threading.Lock()
_probe_state = {"at": 0.0, "ok": False}


def _db_probe_cached() -> bool:
    """True when PostgreSQL answered a recent `SELECT 1`. Never raises."""
    def fresh():
        age = time.monotonic() - _probe_state["at"]
        return _probe_state["at"] and age < (_OK_TTL_S if _probe_state["ok"] else _FAIL_TTL_S)
    if fresh():
        return _probe_state["ok"]
    # Single flight: the first caller probes, the rest wait for ITS answer instead
    # of opening a connection each. Bounded wait -- a stuck probe (3 s connect
    # timeout) must not hold the whole threadpool.
    if not _probe_lock.acquire(timeout=6):
        return _probe_state["ok"] if fresh() else False
    try:
        if fresh():
            return _probe_state["ok"]
        try:
            # T131: dedicated (non-pooled) connection, see the route below.
            with closing(pg_connect(_apply_snapshot=False, connect_timeout=3)) as conn:
                conn.cursor().execute("SELECT 1")
                pg_headroom.sample(conn)   # T1008: throttled, never raises
            ok = True
        except Exception as e:
            pg_headroom.note_failure(e)
            ok = False
        _probe_state["ok"], _probe_state["at"] = ok, time.monotonic()
        return ok
    finally:
        _probe_lock.release()


_RL_WINDOW_S = 60.0
_HEALTH_RL_MAX = 300   # ~5/s per address
_MISS_RL_MAX = 30
_rl = RateLimiter("health", _HEALTH_RL_MAX, _RL_WINDOW_S)   # T2443: limits.py; key = (bucket, ip)


def _rate_limited(request: Request, bucket: str, limit: int) -> bool:
    """True when this caller has used up its window. Callers from inside the
    machine are exempt (see above); the address is attempt_guard.client_ip, the
    hop Caddy wrote -- not the first X-Forwarded-For entry, which is client input."""
    if _from_inside(request):
        return False
    return _rl.take((bucket, ip_key(request)), limit) < 0


@router.get("/api/health")
def health_check(request: Request):
    """Tests database connectivity. Used by frontend offline detection. Also
    echoes the request Host and the tenant it resolves to (T54-S1 observability
    for subdomain routing) — best-effort, never affects the health status.

    ⚠ T1798 (audit P-14): THE ANSWER IS TIERED, and the tiers come from measuring
    who reads which field -- not from a rule of thumb.

      ANONYMOUS, any source      ok, db
        The reconnect overlay Caddy serves reads the STATUS CODE and nothing
        else, so narrowing the body cannot break it -- and it is the one caller
        that has no session by definition.

      ANY SIGNED-IN SESSION      + build, channel, force, iface_epoch, iface_force
        Not a courtesy tier. DbHealthContext reloads the page when `build` moves
        and shows the BETA pill from `channel`, for EVERY user -- gating those to
        owners would stop ordinary users picking up a publish, which is a worse
        outcome than the exposure. `build` is an mtime epoch and `channel` is
        beta/live: neither says which patch is in.

      OWNER/DEVELOPER, or FROM INSIDE   + commit, host, host_tenant, pool, mem
        Exactly what the audit named: the short SHA says WHICH version runs (i.e.
        whether a security fix has landed) and the pool/memory counters help
        somebody plan against availability rather than against data. Our own
        diagnostics read these -- `edablo-info` and the smoke run's build-span
        check -- and both moved to the inside door in this same commit, so
        neither goes blind.
    """
    if _rate_limited(request, "health", _HEALTH_RL_MAX):
        raise HTTPException(status_code=429, detail="Too many requests.",
                            headers={"Retry-After": "10"})
    host = ""
    host_tenant = None
    try:
        from .tenant_context import request_host, tenant_id_from_host
        host = request_host(request)
        host_tenant = tenant_id_from_host(host)
    except Exception:
        pass
    try:
        # T131 + T2442: the probe uses a dedicated (non-pooled) connection so a
        # saturated app pool cannot flip the "DB offline" overlay on a healthy
        # database -- and is cached + single-flight (see _db_probe_cached) so an
        # anonymous burst cannot turn that into one connection per request.
        if not _db_probe_cached():
            raise RuntimeError("db_unavailable")
        iface_epoch, iface_force = _read_iface_meta(host_tenant)
        # T218 S0: pool saturation telemetry (counters only, no data). This
        # endpoint itself uses a NON-pooled connection (T131 above), so the
        # numbers are never skewed by health probes. Best-effort -- telemetry
        # must never fail a healthy DB check.
        try:
            pool_stats = pg_pool_stats()
        except Exception:
            pool_stats = None
        inside = _from_inside(request)
        # Not asked when the answer cannot change: a request from inside already
        # sees everything, and resolving a session costs a lookup.
        user = None if inside else _optional_user(request)
        allowed = _visible_keys(inside, user is not None,
                                bool(user) and _is_operator(user))
        # T1993: probed only for a caller allowed to see it -- the probe is cached
        # and single-flight, but an anonymous poller has no reason to wake it.
        from . import maintenance as _maint
        maint = _maint.state()
        br = None
        if "baserow" in allowed:
            try:
                br = "ok" if _maint.baserow_ok() else "down"
            # silent-ok: the banner probe must never fail the health check
            except Exception:
                br = None
        full = {"ok": True, "db": "connected", "build": _BUILD_VERSION,
                "version": APP_VERSION,
                "maintenance": maint, "baserow": br,
                "commit": _COMMIT, "host": host, "host_tenant": host_tenant,
                "channel": _CHANNEL,
                "force": _read_global_force(),
                "iface_epoch": iface_epoch, "iface_force": iface_force,
                "pool": pool_stats, "mem": _mem_stats()}
        return {k: v for k, v in full.items() if k in allowed}
    except Exception:
        return _unavailable(request)


def _unavailable(request: Request) -> JSONResponse:
    """503, plus `channel` for whoever may see it on a 200 (T1008). The channel is
    a constant of this process and needs no database, but it used to travel only
    on a healthy answer -- so during an outage the BETA indicator went dark and the
    tab looked like LIVE. An unreadable session simply gets no channel."""
    body = {"detail": "db_unavailable"}
    inside = _from_inside(request)
    if "channel" in _visible_keys(inside, not inside and _optional_user(request) is not None, False):
        body["channel"] = _CHANNEL
    return JSONResponse(status_code=503, content=body)


@router.get("/api/version")
def version(request: Request):
    """T2341: which version of EDABLO this is, and where its database stands.

      ANY SIGNED-IN SESSION            version
      OWNER/DEVELOPER, or FROM INSIDE  + commit, mode, schema {current, latest,
                                         pending, recorded}
      ... in EDABLO_MODE=single          + update {latest} or null (T2343)
    Anonymous -> 401: the same rule as /api/health (T1798) -- a version number
    tells an outsider which fixes are in. `schema` is None when the database
    could not be asked; the answer is still 200 (this is not a health check)."""
    inside = _from_inside(request)
    user = None if inside else _optional_user(request)
    if not inside and user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    out = {"version": APP_VERSION}
    if inside or _is_operator(user):
        from . import edablo_mode, migrations
        out.update({"commit": _COMMIT, "mode": edablo_mode.mode(),
                    "schema": migrations.report()})
        if edablo_mode.is_self_hosted():   # T2343: a self-hosted owner is told about a newer image
            from . import update_check
            out["update"] = update_check.status()
    return out


def _plain(value, limit):
    """T2718: a value from the request as one piece of one log line."""
    return "".join(c if c.isprintable() else " " for c in str(value)[:limit])


@router.post("/api/health/miss")
async def health_miss(request: Request):
    """T986: client beacon fired by DbHealthContext on the offline transition
    (reason: timeout / network / http_NNN) and on recovery (offline_ms). No
    auth ON PURPOSE: it fires exactly when the client's session/network may be
    broken, and sendBeacon cannot set headers. Log-only -- clamped, nothing
    stored, never errors -- so the exposure is one journal line, same class as
    /api/health itself. The '[health-miss]' trail turns 'the Reconnecting
    overlay shows very often' into timestamps + reasons, separating client-link
    blips (nothing else reaches the server in that window) from server faults."""
    if _rate_limited(request, "miss", _MISS_RL_MAX):
        return {"ok": True}      # log-only beacon: drop silently, never error the client
    reason, ms = "?", None
    proto, conn, attempts = "", "", None
    try:
        # T2442: anonymous, so the body is capped on arrival (a beacon is < 512 B).
        from .router_files import capped_body
        raw = await capped_body(request, 4096)
        if raw:
            d = json.loads(raw[:512].decode("utf-8", "replace"))
            if isinstance(d, dict):
                reason = _plain(d.get("reason") or "?", 32)
                v = d.get("offline_ms")
                if isinstance(v, (int, float)):
                    ms = int(v)
                proto = _plain(d.get("proto") or "", 16)
                conn = _plain(d.get("conn") or "", 16)
                a = d.get("attempts")
                if isinstance(a, (int, float)):
                    attempts = int(a)
    except Exception:
        pass
    # T1424: the hop Caddy appended, not the first entry. This is a log line, not
    # a limiter, but the class is the same -- reading [0] let the reporter choose
    # the address that lands in the offline log, i.e. poison it with someone
    # else's. (X-Real-IP is no better here: the Caddyfile sets it only for n8n
    # and the rustdesk blocks, so on a panel host it arrives unfiltered.)
    from .attempt_guard import client_ip
    ip = (client_ip(request) or "?")[:48]
    extra = ""
    if proto or conn or attempts is not None:
        extra = f" proto={proto or '?'} conn={conn or '?'} attempts={attempts if attempts is not None else '-'}"
    print(f"[health-miss] reason={reason} offline_ms={ms if ms is not None else '-'} ip={ip}{extra}", flush=True)
    return {"ok": True}
