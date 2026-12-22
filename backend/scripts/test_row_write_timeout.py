#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_row_write_timeout: a row write Baserow does not answer in time is "outcome
unknown" (504), never "failed" (502), and is never re-sent.

Guards T2316 (GlitchTip 303). Measured on LIVE 2026-12-03 12:58 UTC: Baserow applied
table-860 PATCHes one at a time (~4 s each); the 7th write of a 13-row burst waited
31.6 s, we gave up at 30.0 s with `502 Baserow error: The read operation timed out`,
and Baserow committed the row 1.6 s later. What must stay true:

  * the default budget of a single write is _BR_SINGLE_WRITE_TIMEOUT (50 s), above
    the 31.6 s queue that was measured and below the 60 s client ceilings;
  * a slow answer that arrives inside the budget is the result (stubbed slow Baserow);
  * a read timeout (bare TimeoutError -- ssl's "The read operation timed out" -- and
    URLError(TimeoutError)) surfaces as 504 with "may still be applied", ONE call;
  * POST behaves the same (no re-send that could duplicate a row);
  * other exceptions keep their 502 (the T2008 drop path is untouched).

Pure stdlib: urlopen, time.sleep and the maintenance guard are stubbed.
"""
import json
import os
import socket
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


def run_case(method, outcome, latency_s=0.0, **kw):
    """One urlopen outcome. `latency_s` simulates a slow Baserow: when it exceeds
    the timeout urlopen was given, the stub raises the timeout itself, exactly as
    the socket would. Returns (result, error, calls, timeouts_seen)."""
    calls = {"n": 0}
    seen = []

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        seen.append(timeout)
        if latency_s and timeout is not None and latency_s > timeout:
            raise TimeoutError("The read operation timed out")
        if isinstance(outcome, Exception):
            raise outcome
        return _Resp(outcome)

    real = (bc.urllib.request.urlopen, bc.time.sleep, bc.maintenance.guard_write)
    bc.urllib.request.urlopen = fake_urlopen
    bc.time.sleep = lambda s: None
    bc.maintenance.guard_write = lambda m: None
    result = error = None
    try:
        result = bc._br_user_write("/api/database/rows/table/860/5478/", method,
                                   {"field": "v"}, "tok", **kw)
    except Exception as exc:
        error = exc
    finally:
        bc.urllib.request.urlopen, bc.time.sleep, bc.maintenance.guard_write = real
    return result, error, calls["n"], seen


failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def is_code(err, code):
    return isinstance(err, HTTPException) and err.status_code == code


OK = {"id": 5478}

check(bc._BR_SINGLE_WRITE_TIMEOUT == 50, "single-write budget is 50 s")
check(31.6 < bc._BR_SINGLE_WRITE_TIMEOUT < 60, "budget covers the measured 31.6 s queue and stays below the 60 s client ceiling")

# 1. The GlitchTip 303 shape: Baserow answers after 31.6 s -> now a success, not a 502.
r, e, n, seen = run_case("PATCH", OK, latency_s=31.6)
check(r == OK and e is None, f"31.6 s answer is the result (got {r!r} / {e!r})")
check(seen == [50], f"urlopen got the 50 s default (got {seen})")

# 2. Same latency with the OLD 30 s budget reproduces the incident as a timeout -> 504.
r, e, n, seen = run_case("PATCH", OK, latency_s=31.6, timeout=30)
check(is_code(e, 504), f"31.6 s answer on a 30 s budget -> 504 (got {e!r})")
check(n == 1, f"timed-out PATCH is not re-sent (calls={n})")
check(e is not None and "may still be applied" in str(getattr(e, 'detail', '')), "504 says the change may still be applied")

# 3. Both timeout shapes, PATCH and POST: 504, one call.
for method in ("PATCH", "POST", "DELETE"):
    for name, exc in (("TimeoutError", TimeoutError("The read operation timed out")),
                      ("socket.timeout", socket.timeout("timed out")),
                      ("URLError(timeout)", urllib.error.URLError(TimeoutError("timed out")))):
        r, e, n, _ = run_case(method, exc)
        check(is_code(e, 504) and n == 1, f"{method} {name} -> 504, 1 call (got {e!r}, calls={n})")

# 4. Anything else keeps its 502.
r, e, n, _ = run_case("PATCH", ValueError("boom"))
check(is_code(e, 502), f"other exception stays 502 (got {e!r})")

# 5. _br_as_user forwards the same default (signature check, no token store needed).
import inspect  # noqa: E402
check(inspect.signature(bc._br_as_user).parameters["timeout"].default == bc._BR_SINGLE_WRITE_TIMEOUT,
      "_br_as_user default timeout is the single-write budget")

if failures:
    print(f"\n{len(failures)} FAILED")
    sys.exit(1)
print("\nALL PASS")
