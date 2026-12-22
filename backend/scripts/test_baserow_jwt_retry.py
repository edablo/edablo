#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_baserow_jwt_retry: a Baserow restart is a retry, a bad credential is an error.

Guards T683. The bug it locks down: `docker restart baserow` puts the internal
Caddy up immediately but gunicorn tens of seconds later, so POST
/api/user/token-auth/ answers 502 for a while. The old code wrapped every
failure in "Baserow JWT auth failed" and the WS loop logged it at ERROR, which
LoggingIntegration turns into a GlitchTip event -- 13 of them for what was just
a restart (issue 49). What must stay true:

  * a transient 5xx / refused connection is retried with a backoff, and a later
    success returns the token as if nothing happened;
  * a 401/403 is NOT retried -- a real auth failure must not hide behind 17 s of
    waiting;
  * exhausted retries still raise, so a genuine outage is not swallowed;
  * request-path callers (retry_transient=False) never wait.

Pure stdlib: urlopen, time.sleep and the lazily imported router module are all
stubbed, so there is no live Baserow, no DB and no app config involved.
"""
import json
import logging
import os
import sys
import types
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# baserow_admin imports backend.router_baserow lazily, only to resolve the
# internal URL. Stub it before the import so nothing real gets pulled in.
_fake_router = types.ModuleType("backend.router_baserow")
_fake_router._br_internal_url = lambda: "http://baserow.invalid"
sys.modules["backend.router_baserow"] = _fake_router

from backend import baserow_admin as ba  # noqa: E402


class _Resp:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode()

    def read(self):
        return self._payload


def _http_error(code):
    return urllib.error.HTTPError("http://baserow.invalid", code, "boom", {}, None)


def _refused():
    return urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))


class _Recorder(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)

    def levels(self):
        return [r.levelname for r in self.records]


def run_case(name, outcomes, retry_transient=True):
    """Feed `outcomes` to consecutive logins: an exception is raised, a dict is
    returned as the response body. Returns (result, error, calls, sleeps, log levels)."""
    calls = {"n": 0}
    sleeps = []

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        outcome = outcomes[min(calls["n"] - 1, len(outcomes) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return _Resp(outcome)

    recorder = _Recorder()
    ba.log.addHandler(recorder)
    real_urlopen, real_sleep = ba.urllib.request.urlopen, ba.time.sleep
    ba.urllib.request.urlopen = fake_urlopen
    ba.time.sleep = lambda s: sleeps.append(s)
    ba._ADMIN_JWT.update({"token": None, "exp": 0.0})
    result = error = None
    try:
        result = ba.get_admin_jwt(force_refresh=True, retry_transient=retry_transient)
    except Exception as exc:
        error = exc
    finally:
        ba.urllib.request.urlopen = real_urlopen
        ba.time.sleep = real_sleep
        ba.log.removeHandler(recorder)
    return result, error, calls["n"], sleeps, recorder.levels()


failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)


# 1. Two transient 502s, then Baserow is up: the caller never learns about it.
result, error, calls, sleeps, levels = run_case(
    "restart then recovery", [_http_error(502), _http_error(502), {"token": "jwt-ok"}])
check(result == "jwt-ok", f"restart+recovery: expected the token, got {result!r} / {error!r}")
check(calls == 3, f"restart+recovery: expected 3 attempts, got {calls}")
check(sleeps == [2, 5], f"restart+recovery: expected backoff [2, 5], got {sleeps}")
check("ERROR" not in levels, f"restart+recovery: must not log ERROR (GlitchTip event), got {levels}")

# 2. Connection refused counts as transient too (gunicorn not listening yet).
result, error, calls, sleeps, levels = run_case(
    "refused then recovery", [_refused(), {"token": "jwt-ok"}])
check(result == "jwt-ok", f"refused+recovery: expected the token, got {result!r} / {error!r}")
check(calls == 2, f"refused+recovery: expected 2 attempts, got {calls}")

# 3. Baserow never comes back: exhausted retries must still raise.
result, error, calls, sleeps, levels = run_case("outage", [_http_error(503)])
check(isinstance(error, ba.BaserowJwtUnavailable),
      f"outage: expected BaserowJwtUnavailable, got {error!r}")
check(calls == len(ba._JWT_RETRY_DELAYS) + 1,
      f"outage: expected {len(ba._JWT_RETRY_DELAYS) + 1} attempts, got {calls}")

# 4. A rejected credential is not a restart: fail on the first try, no waiting.
result, error, calls, sleeps, levels = run_case("bad credentials", [_http_error(401)])
check(isinstance(error, ba.BaserowJwtRejected),
      f"bad credentials: expected BaserowJwtRejected, got {error!r}")
check(calls == 1, f"bad credentials: expected 1 attempt, got {calls}")
check(sleeps == [], f"bad credentials: must not back off, slept {sleeps}")

# 5. Request-path callers opt out of waiting entirely.
result, error, calls, sleeps, levels = run_case(
    "no retry requested", [_http_error(502)], retry_transient=False)
check(isinstance(error, ba.BaserowJwtUnavailable),
      f"no-retry: expected BaserowJwtUnavailable, got {error!r}")
check(calls == 1, f"no-retry: expected 1 attempt, got {calls}")
check(sleeps == [], f"no-retry: must not sleep, slept {sleeps}")

if failures:
    for f in failures:
        print(f"FAIL {f}")
    print(f"test_baserow_jwt_retry: {len(failures)} failure(s).")
    sys.exit(1)
print("test_baserow_jwt_retry: OK (5 cases)")
