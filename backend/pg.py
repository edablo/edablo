# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pg.py
# Single source of truth for the Baserow PostgreSQL connection.
#
# Resolves the postgres_baserow container IP dynamically via docker inspect,
# caches it for the process lifetime, and falls back to one known-good IP if
# inspect fails.
#
# Connections are served from a process-wide psycopg2 ThreadedConnectionPool
# (FastAPI runs sync handlers in a threadpool, so the pool must be the threaded
# variant). The pool is hidden behind the UNCHANGED pg_connect()/conn.close()
# API: callers still write `conn = pg_connect(); ...; conn.close()` and need no
# changes. pg_connect() hands back a thin proxy whose .close() returns the
# physical connection to the pool (after a rollback) instead of really closing.
#
# Correctness invariant (multi-tenant snapshot isolation):
#   A pooled connection may have been left with ANY search_path by its previous
#   user (e.g. a snapshot schema). search_path is therefore set EXPLICITLY on
#   EVERY checkout -- the active snapshot schema when one is in scope for the
#   request, otherwise RESET to the role/database default (identical to a brand
#   new connection). State from a previous use is NEVER trusted. This checkout
#   round-trip doubles as a liveness probe: if it fails, the connection is
#   evicted and (on network errors) the pool is rebuilt against a freshly
#   inspected container IP.
#
# Callers that pass _apply_snapshot=False (snapshot_manager DDL on live) or any
# override other than connect_timeout bypass the pool and get a dedicated,
# directly-opened connection that really closes -- preserving the exact previous
# behaviour for those special paths.
import os
import sys
import threading
import time
import subprocess
import psycopg2
from psycopg2 import pool as _pgpool
from psycopg2.pool import PoolError
PgError = psycopg2.Error   # T1300: the one name callers narrow to for "the database refused" (no per-file psycopg2 import)

_FALLBACK_IP = "postgres"   # the compose service; PG_HOST overrides
_DOCKER_HOST_CACHE: dict = {}  # container name -> resolved IP (process lifetime)

# Pool sizing (overridable via env without a code change).
# T131: default MAX raised 10->20. Root cause of GlitchTip EDABLO-BACKEND-Q
# (503 "pool exhausted", 15 concurrent /api/stat hits in a 357ms window): pages
# with many StatTile widgets poll every 20s: get_meta/get_stat_multi/StatTile
# fetches sit far under the pool for a request each, but a burst across many
# distinct table_ids (the per-table _INFLIGHT dedup in router_stat.py doesn't
# help across tables) can transiently need more than 10 connections at once.
# 20 (x2 per process: LIVE + DEV each run their own pool) stays well under
# postgres_baserow's default max_connections=100 headroom.
_POOL_MIN = int(os.environ.get("PG_POOL_MIN", "2"))
_POOL_MAX = int(os.environ.get("PG_POOL_MAX", "20"))
# T311: how long a checkout may WAIT for a free slot before giving up with 503,
# and how often it re-tries while waiting. A checkout is normally held for
# milliseconds, so a few seconds covers any realistic burst; past that the pool
# is genuinely saturated and a fast, clear error beats an unbounded hang.
_POOL_WAIT_MS    = int(os.environ.get("PG_POOL_WAIT_MS", "3000"))
# connect_timeout for the pool's physical connects. Per-call connect_timeout
# overrides only govern the initial TCP connect, which for pooled connections
# happens once at fill time, so they are folded into this single value.
_POOL_CONNECT_TIMEOUT = int(os.environ.get("PG_POOL_CONNECT_TIMEOUT", "10"))

_POOL = None
_POOL_LOCK = threading.Lock()
# T2404: callers waiting for a free connection sleep on this instead of polling
# every 20 ms; every connection coming back (or a pool swap) wakes one of them.
_POOL_FREED = threading.Condition()


def _pool_freed_notify():
    with _POOL_FREED:
        _POOL_FREED.notify()

# ── Pool saturation telemetry (T218 S0) ──────────────────────────────────────
# Process-wide counters surfaced in /api/health ("pool") and summarised by
# edablo-info. GlitchTip only sees the checkout FAILURES (the 503s); the
# high-water mark also records how close bursts get to PG_POOL_MAX *without*
# failing -- the early-warning signal the T218 S2 PgBouncer decision needs.
# Pooled checkouts only: _direct_connect (health probe, snapshot DDL) is not
# pool traffic and deliberately stays uncounted.
_STATS_LOCK = threading.Lock()
_STATS = {
    "in_use": 0,             # pooled connections currently checked out
    "high_water": 0,         # max concurrent in_use since process start
    "checkouts": 0,          # successful checkouts since process start
    "exhausted": 0,          # checkout failures (pool empty -> 503) since start
    "waited": 0,             # T311: checkouts that had to queue for a free slot
    "wait_ms_max": 0,        # T311: longest queue wait observed (ms)
    "last_exhausted": None,  # epoch seconds of the most recent failure
}
# T810: every counter below is process-lifetime, so a restart silently resets
# them. Publishing the start time lets a reader tell "peak 1" meaning a quiet
# day from "peak 1" meaning the process came up ten minutes ago.
_POOL_STARTED = time.time()
# T2021: the two lifetime MAXIMA above cannot be differenced -- a high_water of
# 9 at 07:00 says nothing about the hour since. The telemetry dump
# (telemetry_dump.py) needs "the peak of THIS period", so the maxima are kept a
# second time and reset by pg_pool_take_period(). Counters (waited, exhausted,
# checkouts) need no twin: the dump differences them itself.
_PERIOD = {"high_water": 0, "wait_ms_max": 0}

_EXHAUSTED_LOG_EVERY = 10.0  # min seconds between "pool exhausted" stderr lines
_last_exhausted_log = 0.0


def _stats_checkout_ok():
    with _STATS_LOCK:
        _STATS["checkouts"] += 1
        _STATS["in_use"] += 1
        if _STATS["in_use"] > _STATS["high_water"]:
            _STATS["high_water"] = _STATS["in_use"]
        if _STATS["in_use"] > _PERIOD["high_water"]:
            _PERIOD["high_water"] = _STATS["in_use"]


def _stats_release():
    with _STATS_LOCK:
        if _STATS["in_use"] > 0:
            _STATS["in_use"] -= 1


# T311: a checkout that had to queue for a free slot (pool momentarily full but
# not saturated). Counted separately from "exhausted" so edablo-info/health can
# tell healthy back-pressure apart from real failures.
def _stats_waited(ms: float):
    with _STATS_LOCK:
        _STATS["waited"] += 1
        if ms > _STATS["wait_ms_max"]:
            _STATS["wait_ms_max"] = int(ms)
        if ms > _PERIOD["wait_ms_max"]:
            _PERIOD["wait_ms_max"] = int(ms)


def _stats_exhausted():
    global _last_exhausted_log
    with _STATS_LOCK:
        _STATS["exhausted"] += 1
        _STATS["last_exhausted"] = int(time.time())
        n, hw = _STATS["exhausted"], _STATS["high_water"]
    now = time.time()
    if now - _last_exhausted_log >= _EXHAUSTED_LOG_EVERY:
        # Throttled: a burst produces many failures in one window and would
        # spam the journal. The running counter in the line means throttling
        # never loses information.
        _last_exhausted_log = now
        print(f"[pg] pool exhausted: fail #{n} (max={_POOL_MAX}, high-water={hw})",
              file=sys.stderr, flush=True)



# T1565: the database refused a query -- say so, without handing the query over.
DB_REFUSED = ("The database could not run this request \u2014 a filter or view "
              "setting may not be supported for one of its fields. The full "
              "error is in the server log.")


def refuse_db(where, exc, **ctx):
    """Turn a database failure into a 502 that names the cause and nothing else.

    The shape it replaces was `raise HTTPException(502, str(e))`, which handed
    the client the driver's message -- and psycopg2 quotes the statement:
        cannot cast type interval to numeric
        LINE 1: ...FROM "database_table_1216" t WHERE NOT trash...
    That is the query and the table name leaving the server because a filter
    would not compile (T1565, found while verifying T1423). Table names are
    derivable from the API, so this is not a breach; it is implementation detail
    crossing a boundary it has no reason to cross, and a user being shown a
    Postgres error instead of a sentence.

    Same division of labour as permissions_common.refuse_unreadable (T1422): the
    SERVER keeps everything -- statement, table, driver text, all of it through
    swallow(), so the failure stays diagnosable and raises a tracker issue -- and
    the CLIENT is told the one thing it can act on. An HTTPException already on
    its way out is re-raised untouched: a 403 or a 429 from a deeper gate is a
    real answer about this caller and must not be relabelled "database refused".

    Both imports are deferred on purpose. pg.py is the data leaf; it has no
    business importing the web framework at module scope, and observability
    should not become a load-order dependency of the connection pool.
    """
    from fastapi import HTTPException
    if isinstance(exc, HTTPException):
        raise exc
    from .observability.swallow import swallow
    swallow(where, error=str(exc)[:500], **ctx)
    raise HTTPException(status_code=502, detail=DB_REFUSED)


def pg_pool_stats():
    """Snapshot of the pool telemetry for /api/health. Counters only -- no
    data, no identifiers -- so exposure on the unauthenticated health endpoint
    is safe."""
    with _STATS_LOCK:
        s = dict(_STATS)
    s["max"] = _POOL_MAX
    s["since"] = int(_POOL_STARTED)
    ts = s.pop("last_exhausted")
    s["last_exhausted"] = (
        time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts)) if ts else None)
    return s

def pg_pool_take_period():
    """T2021: lifetime counters plus the period maxima since the previous call,
    then reset those maxima. ONE caller (telemetry_dump); a second one would
    steal its peaks. The period high-water restarts from the connections still
    checked out, so a period that begins mid-burst does not read as idle."""
    with _STATS_LOCK:
        s = {k: _STATS[k] for k in ("checkouts", "waited", "exhausted", "in_use")}
        s["high_water"] = _PERIOD["high_water"]
        s["wait_ms_max"] = _PERIOD["wait_ms_max"]
        _PERIOD["high_water"] = _STATS["in_use"]
        _PERIOD["wait_ms_max"] = 0
    s["max"] = _POOL_MAX
    s["since"] = int(_POOL_STARTED)
    return s


# Override keys that still allow the pooled path (they only affect the initial
# physical connect, which the pool performs once at fill time).
_POOLABLE_OVERRIDE_KEYS = frozenset({"connect_timeout"})

# Substrings that mark an error as a transport/network failure (stale container
# IP, PG restart) rather than an application error.
_NETWORK_ERR_HINTS = (
    "no route to host", "connection refused", "server closed",
    "terminating connection", "could not connect", "connection reset",
    "bad connection", "ssl connection has been closed", "ssl syscall",
)


def docker_host(container: str, fallback: str) -> str:
    """Return a docker container's network IP (cached per container name).

    Generic docker-inspect resolver (AUD-12): the pattern pg_host() used,
    generalised so router_baserow._br_internal_url stops duplicating it.
    """
    cached = _DOCKER_HOST_CACHE.get(container)
    if cached:
        return cached
    try:
        r = subprocess.run(
            ["docker", "inspect", "-f",
             "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
             container],
            capture_output=True, text=True, timeout=5,
        )
        host = r.stdout.strip() or fallback
    except Exception:
        host = fallback
    _DOCKER_HOST_CACHE[container] = host
    return host


def docker_host_invalidate(container: str):
    """Flush one container's cached IP so the next docker_host() re-resolves
    it (self-heal after a container restart changed the IP)."""
    _DOCKER_HOST_CACHE.pop(container, None)


def pg_host():
    """Host of the Baserow PostgreSQL. `PG_HOST` in the environment wins (T2340:
    a self-hosted installation reaches its database by compose service name, and
    there is no docker socket inside the panel's container to inspect). Unset --
    our servers -- it is the postgres_baserow container IP, resolved through
    docker inspect and cached, exactly as before."""
    env = (os.environ.get("PG_HOST") or "").strip()
    if env:
        return env
    return docker_host("postgres_baserow", _FALLBACK_IP)


def pg_port() -> int:
    """`PG_PORT`, default 5432 (T2340). One reader, so the liveness probe in
    permissions_fields and the pool cannot disagree about the port."""
    try:
        return int((os.environ.get("PG_PORT") or "").strip() or 5432)
    except ValueError:
        return 5432


def pg_password() -> str:
    """`PG_PASS`, or -- when that is empty -- the contents of `PG_PASS_FILE` (T2451:
    the self-hosted package keeps the panel's database password in a file the service
    db-setup makes, so it never sits in .env next to the superuser's). One reader, so
    `docker compose exec panel python3 ...`, which skips the image's entrypoint, still
    connects. Missing or unreadable file = empty, and Postgres says why."""
    pw = os.environ.get("PG_PASS", "")
    path = (os.environ.get("PG_PASS_FILE") or "").strip()
    if pw or not path:
        return pw
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError as e:
        print(f"[pg] PG_PASS_FILE {path} cannot be read: {e.strerror or e}", file=sys.stderr, flush=True)
        return ""


def pg_conf(**overrides):
    """psycopg2 connection kwargs for the Baserow DB."""
    conf = dict(
        host=pg_host(),
        port=pg_port(),
        dbname=(os.environ.get("PG_DB") or "").strip() or "baserow",
        user=os.environ.get("PG_USER", "baserowuser"),
        password=pg_password(),
    )
    conf.update(overrides)
    return conf


def _build_pool():
    """Create the ThreadedConnectionPool bound to the current container IP."""
    return _pgpool.ThreadedConnectionPool(
        _POOL_MIN, _POOL_MAX,
        **pg_conf(connect_timeout=_POOL_CONNECT_TIMEOUT),
    )


def _get_pool():
    """Lazily build (once) and return the process-wide pool."""
    global _POOL
    pool = _POOL
    if pool is not None:
        return pool
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = _build_pool()
        return _POOL


def pg_invalidate():
    """Flush the cached container IP and tear down the pool so the next connect
    rebuilds everything against a fresh docker inspect. Called when the
    postgres_baserow container IP may have changed (network errors)."""
    global _POOL
    docker_host_invalidate("postgres_baserow")
    # T2404: swap under the lock, and close ONLY the idle connections. closeall()
    # also closed the ones other requests were running a query on
    # (InterfaceError: connection already closed). Those are closed when their
    # request returns them: _PooledConnection.close() sees a retired pool.
    with _POOL_LOCK:
        pool = _POOL
        _POOL = None
    if pool is not None:
        try:
            with pool._lock:
                idle, pool._pool = list(pool._pool), []
            for c in idle:
                try:
                    c.close()
                except Exception:
                    pass   # silent-ok: an idle connection that will not close is already gone
        except Exception:
            pass   # silent-ok: retiring an already torn-down pool
    _pool_freed_notify()


def _active_snapshot_schema():
    """The snapshot schema in scope for this request, or None for live."""
    from .snapshot_ctx import get_snapshot_schema
    return get_snapshot_schema()


def _apply_snapshot_search_path(conn):
    """If a snapshot schema is active for this request, redirect unqualified
    table references to it via SET search_path. Schema-qualified refs (e.g.
    panel.audit_log) are unaffected. Used by the direct (non-pooled) path."""
    schema = _active_snapshot_schema()
    if schema:
        try:
            from psycopg2 import sql as _sql
            with conn.cursor() as cur:
                cur.execute(_sql.SQL("SET search_path TO {}, public").format(
                    _sql.Identifier(schema)))
            conn.commit()
        except Exception:
            conn.close()      # T2443: refuse; live rows must not pass for the snapshot's
            raise
    return conn


def _set_checkout_search_path(conn, schema):
    """Set search_path on a freshly checked-out pooled connection. With a
    snapshot active -> the snapshot schema (+ public); otherwise RESET to the
    role/database default so the connection is indistinguishable from a brand
    new one. Always committed so it survives later transaction rollbacks.
    Raises on a dead connection (doubles as the liveness probe)."""
    conn.rollback()            # clear any stray transaction (local no-op if idle)
    conn.autocommit = False    # ensure transactional mode regardless of prior use
    with conn.cursor() as cur:
        if schema:
            from psycopg2 import sql as _sql
            cur.execute(_sql.SQL("SET search_path TO {}, public").format(
                _sql.Identifier(schema)))
        else:
            cur.execute("RESET search_path")
    conn.commit()


class _PooledConnection:
    """Thin proxy over a pooled psycopg2 connection.

    Delegates every attribute to the real connection EXCEPT close(), which
    rolls back and returns the connection to its originating pool (or hard
    closes it if the pool is gone or the connection is broken). Supports
    `with conn:` transaction semantics by delegating to the underlying
    connection (which, like psycopg2, does NOT close on context exit)."""
    __slots__ = ("_conn", "_pool", "_returned")

    def __init__(self, conn, pool):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_pool", pool)
        object.__setattr__(self, "_returned", False)

    def close(self):
        if object.__getattribute__(self, "_returned"):
            return
        object.__setattr__(self, "_returned", True)
        _stats_release()   # T218 S0: exactly once per proxy (guarded above)
        conn = object.__getattribute__(self, "_conn")
        pool = object.__getattribute__(self, "_pool")
        broken = True
        try:
            broken = bool(conn.closed)
            if not broken:
                conn.rollback()   # never hand a dirty/half-txn conn back
        except Exception:
            broken = True
        try:
            if pool is not _POOL:
                broken = True   # T2404: a retired pool (pg_invalidate) keeps nothing
            pool.putconn(conn, close=broken)
            _pool_freed_notify()
        except Exception:
            # pool already torn down (pg_invalidate) or refused the conn:
            # make sure the physical connection is not leaked.
            try:
                conn.close()
            except Exception:
                pass

    def __enter__(self):
        object.__getattribute__(self, "_conn").__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        return object.__getattribute__(self, "_conn").__exit__(exc_type, exc, tb)

    def __getattr__(self, name):
        # reached only for names not found via __slots__/class; delegate.
        return getattr(object.__getattribute__(self, "_conn"), name)

    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_conn"), name, value)


def _direct_connect(_apply_snapshot=True, **overrides):
    """Open a dedicated (non-pooled) connection with the original retry-on-
    stale-IP behaviour. Used for DDL/admin (snapshot_manager) and any caller
    passing non-poolable overrides. Its .close() really closes."""
    try:
        conn = psycopg2.connect(**pg_conf(**overrides))
    except psycopg2.OperationalError as e:
        if any(s in str(e).lower() for s in ("no route to host", "connection refused")):
            pg_invalidate()
            conn = psycopg2.connect(**pg_conf(**overrides))
        else:
            raise
    return _apply_snapshot_search_path(conn) if _apply_snapshot else conn


def pg_connect(_apply_snapshot=True, **overrides):
    """Return a database connection (pooled by default).

    Drop-in replacement for psycopg2.connect across the app: callers do
    `conn = pg_connect(); ...; conn.close()`. close() returns the connection to
    the pool. search_path is set on every checkout (snapshot schema or RESET to
    default) so a recycled connection never leaks another request's schema
    scope.

    Bypasses the pool (dedicated connection, real close) when _apply_snapshot is
    False (snapshot_manager DDL on live) or when an override other than
    connect_timeout is supplied.
    """
    if (not _apply_snapshot) or any(k not in _POOLABLE_OVERRIDE_KEYS for k in overrides):
        return _direct_connect(_apply_snapshot=_apply_snapshot, **overrides)

    schema = _active_snapshot_schema()
    last_err = None
    for _attempt in range(2):
        try:
            pool = _get_pool()
        except psycopg2.OperationalError as e:
            # pool build failed (DB unreachable / stale IP) -> rebuild once
            last_err = e
            pg_invalidate()
            continue
        try:
            raw = pool.getconn()
        except PoolError:
            # T311: bounded WAIT, then fail. Fail-fast made sense while a frozen
            # event loop serialized everything -- the pool was never the queue.
            # After T299/T299b moved the blocking handlers into the threadpool,
            # up to ~40 of them run at once against 12 connections, so a normal
            # burst turned into a 503 storm on endpoints that had nothing to do
            # with the burst (the maintainer 2026-07-30: notifications/data/aggregate 503
            # while a link picker was busy). A checkout is held for milliseconds,
            # so a short wait absorbs the whole burst and callers merely queue.
            # /api/health is itself a pooled sync handler -- under fail-fast it
            # 503'd during bursts and lit the "Reconnecting" overlay; it now
            # waits and answers inside its 5s probe window.
            raw = None
            _deadline = time.monotonic() + (_POOL_WAIT_MS / 1000.0)
            _t0 = time.monotonic()
            while raw is None and time.monotonic() < _deadline:
                with _POOL_FREED:
                    _POOL_FREED.wait(timeout=max(0.0, min(0.25, _deadline - time.monotonic())))
                try:
                    pool = _get_pool()   # may have been rebuilt while we waited
                    raw = pool.getconn()
                except PoolError:
                    raw = None
            if raw is None:
                _stats_exhausted()   # T218 S0 -- genuine exhaustion, not a blip
                try:
                    from fastapi import HTTPException
                    raise HTTPException(
                        status_code=503,
                        detail="Database is busy (connection pool exhausted). Please retry.",
                    )
                except ImportError:
                    raise RuntimeError("PostgreSQL connection pool exhausted")
            _stats_waited((time.monotonic() - _t0) * 1000.0)
        # T229: count the slot as in use the moment the physical connection
        # LEAVES the pool, not after preparation. _set_checkout_search_path
        # costs two round-trips, and during a burst several threads sit inside
        # that window at once -- counting after it made high_water blind to
        # exactly the bursts that exhaust the pool (2026-07-25: max=6, a real
        # checkout failure, reported high-water only 3). Every path below
        # releases it again: the proxy's close(), or the error paths here.
        _stats_checkout_ok()
        try:
            if raw is None or raw.closed:
                raise psycopg2.OperationalError("pooled connection is closed")
            _set_checkout_search_path(raw, schema)
            return _PooledConnection(raw, pool)
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
            last_err = e
            _stats_release()   # T229: never returned as a proxy -> release here
            # evict the dead connection from the pool (frees its slot)
            try:
                pool.putconn(raw, close=True)
            except Exception:
                pass
            if any(h in str(e).lower() for h in _NETWORK_ERR_HINTS):
                # container IP likely changed / PG restarted -> rebuild pool
                pg_invalidate()
            continue
        except Exception:
            # non-network failure while preparing the connection: return it and
            # re-raise (do not silently retry an application error).
            _stats_release()   # T229: never returned as a proxy -> release here
            try:
                pool.putconn(raw, close=True)
            except Exception:
                pass
            raise

    raise last_err if last_err is not None else psycopg2.OperationalError(
        "PostgreSQL pool checkout failed")
