#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_bulk_create_outcome (T2605): a batch create is sent again row by row only when
it was clearly refused. With an unknown outcome every row is sent at most once and the
rows are reported as unknown.

The transport is a fake behind urlopen, so the real status mapping is part of the test.
No network, no database.

    python3 backend/scripts/test_bulk_create_outcome.py
"""
import contextlib
import io
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from fastapi import HTTPException
    from backend import baserow_client as bc
    from backend import bulk_outcome
    from backend import router_baserow_write as w
except Exception as e:                                  # noqa: BLE001
    skip_import("test_bulk_create_outcome", e)

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def http_error(code, body):
    return urllib.error.HTTPError("http://x", code, "x", {}, io.BytesIO(body.encode()))


class Table:
    """Stores what it is sent. `batch` / `single` decide the answer: None = normal,
    otherwise (stores_first, exception factory)."""

    def __init__(self, batch=None, single=None):
        self.rows, self.batch, self.single, self.calls = [], batch, single, []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data)
        is_batch = "/batch/" in req.full_url
        self.calls.append("batch" if is_batch else "row")
        items = body["items"] if is_batch else [body]
        rule = (self.batch if is_batch else self.single)
        answer = rule(items, self.calls) if rule else None
        if answer is None or answer[0]:
            first = len(self.rows) + 1
            self.rows += [i["Name"] for i in items]
            made = [{"id": first + k} for k in range(len(items))]
        if answer is not None:
            raise answer[1]
        out = json.dumps({"items": made} if is_batch else made[0]).encode()
        return type("R", (), {"read": lambda s: out})()


STUBS = {
    (w, "_schema_maps"): lambda tid: ({"Name": "SingleLineText"}, {}),
    (w, "_field_title_to_col"): lambda tid: {},
    (w, "_apply_create_defaults"): lambda *a, **k: None,
    (w, "validate_write"): lambda tid, p, *a, **k: {"Name": "bad"} if p.get("Name") == "invalid" else None,
    (w, "_perm_gate_roles"): lambda c: [],
    (w, "log_change"): lambda *a, **k: None,
    (w, "heavy_write_slot"): lambda *a, **k: contextlib.nullcontext(),
    (bc.baserow_identity, "get_token"): lambda *a: "tok",
    (bc.maintenance, "guard_write"): lambda m: None,
    (bc.time, "sleep"): lambda s: None,
    (bc, "log_rejected_write"): lambda *a, **k: None,
}
USER = {"tenant_id": "t", "session": {"login": "a@example.com"}}


def run(table, names):
    saved = {k: getattr(*k) for k in STUBS}
    real = bc.urllib.request.urlopen
    try:
        for (mod, name), fn in STUBS.items():
            setattr(mod, name, fn)
        bc.urllib.request.urlopen = table
        return w._run_bulk_create(1, [{"Name": n} for n in names], USER)
    finally:
        bc.urllib.request.urlopen = real
        for (mod, name), fn in saved.items():
            setattr(mod, name, fn)


def always(stores, make):
    return lambda items, calls: (stores, make())


names = ["a", "b", "c"]
print("a normal batch")
t = Table()
created, failures, stopped, _ = run(t, names)
check("three rows, one call, nothing reported", (t.rows, created, failures, t.calls) == (names, [1, 2, 3], [], ["batch"]))

print("stored, then no usable answer")
UNKNOWN = {
    "504 from the gateway": lambda: http_error(504, "gateway timeout"),
    "502 with an empty body": lambda: http_error(502, ""),
    "503": lambda: http_error(503, "busy"),
    "500": lambda: http_error(500, "oops"),
    "408": lambda: http_error(408, ""),
    "read timeout": lambda: TimeoutError("The read operation timed out"),
    "dropped connection": lambda: ConnectionResetError("reset"),
}
for label, make in UNKNOWN.items():
    t = Table(batch=always(True, make))
    created, failures, stopped, _ = run(t, names)
    check(f"{label}: stored rows = sent rows, one call", t.rows == names and t.calls == ["batch"], (t.rows, t.calls))
    check(f"{label}: every row reported as unknown",
          [f["index"] for f in failures if f.get("unknown")] == [0, 1, 2] and created == [], failures)

print("the run stops at the unknown batch")
size = w._BR_BATCH_MAX
many = ["r%d" % i for i in range(size * 2 + 5)]
many[1] = "invalid"
t = Table(batch=lambda items, calls: (True, http_error(504, "")) if len(calls) == 2 else None)
created, failures, _, _ = run(t, many)
unknown = [f["index"] for f in failures if f.get("unknown")]
not_sent = [f["index"] for f in failures if f.get("not_sent")]
check("first batch created, second unknown, third not sent",
      len(created) == size - 1 and unknown == list(range(size, size * 2)) and not_sent == list(range(size * 2, len(many))))
check("the earlier validation failure is kept, unknown rows come first",
      failures[0].get("unknown") and [f["index"] for f in failures if not f.get("unknown") and not f.get("not_sent")] == [1])
check("every row is accounted for exactly once", len(created) + len(failures) == len(many))
check("counts", bulk_outcome.outcome_counts(failures) == {"unknown": size, "not_sent": 5})

print("a clear refusal still goes row by row")
BAD = '{"error":"ERROR_REQUEST_BODY_VALIDATION","detail":{"Name":[{"error":"no"}]}}'
OTHER = '{"error":"ERROR_INVALID_SELECT_OPTION_VALUES","detail":"x"}'
for label, code, body in (("422 from a field check", 400, BAD), ("another 400, which the panel shows as 502", 400, OTHER),
                          ("413", 413, "too large")):
    refuse = lambda items, calls, c=code, b=body: (False, http_error(c, b)) if any(i["Name"] == "b" for i in items) else None
    t = Table(batch=refuse, single=refuse)
    created, failures, _, _ = run(t, names)
    check(f"{label}: the good rows are in, the bad one is named",
          t.rows == ["a", "c"] and [f["index"] for f in failures] == [1] and not bulk_outcome.outcome_counts(failures)["unknown"], (t.rows, failures))

print("an unknown outcome inside the row-by-row pass")
t = Table(batch=lambda items, calls: (False, http_error(400, BAD)),
          single=lambda items, calls: (True, TimeoutError("timed out")) if items[0]["Name"] == "b" else None)
created, failures, _, _ = run(t, names)
check("stops there: a created, b unknown, c not sent",
      t.rows == ["a", "b"] and created == [1] and [(f["index"], bool(f.get("unknown"))) for f in failures] == [(1, True), (2, False)], failures)

print("write_refused")
check("4xx yes; 408, 5xx and other errors no",
      [bc.write_refused(HTTPException(c)) for c in (400, 403, 422, 423, 408, 500, 502, 503, 504)] ==
      [True] * 4 + [False] * 5 and not bc.write_refused(ValueError("x")))

if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_bulk_create_outcome: all checks passed")
