#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_baserow_gateway_retry: a dropped upstream connection on a PATCH is re-sent once.

Guards T2008. The bug it locks down: GlitchTip EDABLO-BACKEND-43 -- a cell PATCH
answered `Baserow 502:` with an EMPTY body because Baserow's internal Caddy reused
a keep-alive connection gunicorn was closing (`connection reset by peer`). The user
re-sent it by hand 4 s later and it landed. What must stay true:

  * PATCH + empty 502, then success -> the caller gets the result, 2 calls;
  * PATCH + connection reset, then success -> same;
  * the re-send happens ONCE: two drops in a row still surface as 502;
  * POST is never re-sent (a second send can duplicate rows);
  * a 502 WITH a body is Baserow answering, not a drop -> no re-send;
  * the 409 deadlock retry is untouched.

Pure stdlib: urlopen, time.sleep and the maintenance guard are stubbed, so there
is no live Baserow, no DB and no app config involved.
"""
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException  # noqa: E402
from backend import baserow_client as bc  # noqa: E402


class _Resp:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode()

    def read(self):
        return self._payload


class _Body:
    def __init__(self, raw):
        self._raw = raw.encode()

    def read(self, *a):
        return self._raw

    def close(self):
        pass


def _http_error(code, body=""):
    return urllib.error.HTTPError("http://baserow.invalid", code, "boom", {}, _Body(body))


def _reset():
    return ConnectionResetError(104, "Connection reset by peer")


def _url_reset():
    return urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))


def run_case(method, outcomes):
    """Feed `outcomes` to consecutive urlopen calls: an exception is raised, a dict
    is returned as the response body. Returns (result, error, calls, sleeps)."""
    calls = {"n": 0}
    sleeps = []

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        outcome = outcomes[min(calls["n"] - 1, len(outcomes) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return _Resp(outcome)

    real_urlopen, real_sleep = bc.urllib.request.urlopen, bc.time.sleep
    real_guard = bc.maintenance.guard_write
    bc.urllib.request.urlopen = fake_urlopen
    bc.time.sleep = lambda s: sleeps.append(s)
    bc.maintenance.guard_write = lambda m: None
    result = error = None
    try:
        result = bc._br_user_write("/api/database/rows/table/1/1/", method,
                                   {"field": "v"}, "tok")
    except Exception as exc:
        error = exc
    finally:
        bc.urllib.request.urlopen = real_urlopen
        bc.time.sleep = real_sleep
        bc.maintenance.guard_write = real_guard
    return result, error, calls["n"], sleeps


def is_502(err):
    return isinstance(err, HTTPException) and err.status_code == 502


failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)


OK = {"id": 1}

# 1. The EDABLO-BACKEND-43 shape: empty 502, then the re-send lands.
r, e, n, s = run_case("PATCH", [_http_error(502), OK])
check(r == OK, f"empty 502: expected the row, got {r!r} / {e!r}")
check(n == 2, f"empty 502: expected 2 calls, got {n}")
check(s == [0.3], f"empty 502: expected one 0.3 s pause, got {s}")

# 2. urllib sees the reset itself (bare and wrapped in URLError).
for name, exc in (("reset", _reset()), ("URLError(reset)", _url_reset())):
    r, e, n, s = run_case("PATCH", [exc, OK])
    check(r == OK, f"{name}: expected the row, got {r!r} / {e!r}")
    check(n == 2, f"{name}: expected 2 calls, got {n}")

# 3. Only ONE re-send: a second drop surfaces as 502.
r, e, n, s = run_case("PATCH", [_http_error(502), _http_error(502), OK])
check(is_502(e), f"double drop: expected 502, got {r!r} / {e!r}")
check(n == 2, f"double drop: expected 2 calls, got {n}")

# 4. POST is never re-sent (duplicate-row risk).
r, e, n, s = run_case("POST", [_http_error(502), OK])
check(is_502(e), f"POST: expected 502, got {r!r} / {e!r}")
check(n == 1, f"POST: expected 1 call, got {n}")
r, e, n, s = run_case("POST", [_reset(), OK])
check(is_502(e), f"POST reset: expected 502, got {r!r} / {e!r}")
check(n == 1, f"POST reset: expected 1 call, got {n}")

# 5. A 502 with a body is an answer, not a drop.
r, e, n, s = run_case("PATCH", [_http_error(502, '{"error": "SOMETHING"}'), OK])
check(is_502(e), f"502 with body: expected 502, got {r!r} / {e!r}")
check(n == 1, f"502 with body: expected 1 call, got {n}")

# 6. Other transport errors (timeout) are not re-sent. T2316: a timeout is
#    "outcome unknown" -> 504 (test_row_write_timeout.py owns that contract).
r, e, n, s = run_case("PATCH", [TimeoutError("timed out"), OK])
check(isinstance(e, HTTPException) and e.status_code == 504, f"timeout: expected 504, got {r!r} / {e!r}")
check(n == 1, f"timeout: expected 1 call, got {n}")

# 7. The deadlock retry still works and does not consume the drop budget.
dead = '{"error": "ERROR_DATABASE_DEADLOCK"}'
r, e, n, s = run_case("PATCH", [_http_error(409, dead), _http_error(502), OK])
check(r == OK, f"deadlock+drop: expected the row, got {r!r} / {e!r}")
check(n == 3, f"deadlock+drop: expected 3 calls, got {n}")

if failures:
    for f in failures:
        print(f"FAIL {f}")
    print(f"test_baserow_gateway_retry: {len(failures)} failure(s).")
    sys.exit(1)
print("test_baserow_gateway_retry: OK (7 cases)")
