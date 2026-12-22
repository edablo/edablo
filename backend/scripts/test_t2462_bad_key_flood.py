#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2462 R2-39: wrong automation keys past the limit never reach the key table
(second Gemini audit, 2026-12-18). No database: fakes in memory.

Run: python3 backend/scripts/test_t2462_bad_key_flood.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2462_never_written.json"))

from fastapi import HTTPException  # noqa: E402

FAILED = []


def check(name, got, want):
    print(("  ok  " if got == want else "  FAIL ") + name + ("" if got == want else ": got %r, want %r" % (got, want)))
    if got != want:
        FAILED.append(name)


def call(fn, *a, **k):
    try:
        res = fn(*a, **k)
        return 200, res
    except HTTPException as e:
        return e.status_code, e.detail

print("R2-39 wrong automation keys")
from backend import router_automation_email as E  # noqa: E402
from backend import router_automation_keys as K  # noqa: E402

LOOKUPS, LISTED = [], []
GOOD = "edablok_good"


class Req:
    def __init__(self, key):
        self.headers = {"x-automation-key": key}
        self.client = type("C", (), {"host": "203.0.113.9"})()


def verify(request, scope="mint"):
    LOOKUPS.append(request.headers["x-automation-key"])
    if request.headers["x-automation-key"] != GOOD:
        raise HTTPException(401, "Invalid automation key.")
    return {"tenant_id": "sandbox", "id": 1, "created_by": "o"}


def digests(scope):
    LISTED.append(scope)
    return {K._key_sha(GOOD)}


E._verify_automation_key = verify
K._load_key_digests = digests
E._BAD_KEY.clear()
for i in range(20):
    call(E.automation_email, Req("bad%d" % i), {})
check("CONTROL the first 20 wrong keys are looked up", len(LOOKUPS), 20)
codes = {call(E.automation_email, Req("more%d" % i), {})[0] for i in range(200)}
check("past the limit -> 429", codes, {429})
check("...without one lookup each", len(LOOKUPS), 20)
check("...the key list was read once, not per request", len(LISTED), 1)
check("a VALID key from the same shared address still passes (422 = it reached the body)",
      call(E.automation_email, Req(GOOD), {})[0], 422)

print("FAILED: %d" % len(FAILED) if FAILED else "all ok")
sys.exit(1 if FAILED else 0)
