#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2512 (R3-05-01) -- a copy of a record leaves empty what the person may not see
or may not edit. The maintainer's decision 2026-12-22; one record and many; owner copies all.

Measured on the old code: the copy carried a hidden price, a locked status and
every hidden file. Offline: Baserow and the permission readers are replaced.
Run: python3 backend/scripts/test_t2512_row_copy.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


def attempt(name, fn):
    """Run one block; an exception in it is a FAIL of that block, not of the file."""
    try:
        fn()
    except Exception as e:   # noqa: BLE001
        FAIL.append(f"{name}: {type(e).__name__}: {str(e)[:200]}")

import json   # noqa: E402

from fastapi import HTTPException   # noqa: E402
from backend import permissions as P   # noqa: E402
from backend import router_baserow_write as W   # noqa: E402

try:
    from backend import row_copy as RC
except ImportError:   # the old code: nothing to patch, the assertions go red
    RC = None

FIELDS = [{"id": 1, "name": "Name", "type": "text"}, {"id": 2, "name": "Price", "type": "number"},
          {"id": 3, "name": "Status", "type": "text"}, {"id": 4, "name": "Docs", "type": "file"},
          {"id": 5, "name": "Note", "type": "text"}, {"id": 6, "name": "Photo", "type": "file"},
          {"id": 7, "name": "Done", "type": "boolean"}]
ROW = {"id": 11, "order": "1.0", "Name": "Saw", "Price": "900", "Status": "Approved",
       "Docs": [{"name": "secret.pdf"}], "Note": "n", "Photo": [{"name": "photo.jpg"}], "Done": False}
OWNER = {"tenant_id": "t", "user": {"roles": ["owner"], "role": "owner"}}
TECH = {"tenant_id": "t", "user": {"roles": ["role1"], "role": "role1"}}

WIDGET_HIDDEN, BLOCKED, LOCKED, META = set(), set(), set(), {}
SENT, COPIED, READS = [], [], []


def rules(widget=(), blocked=(), locked=(), required=()):
    for s, v in ((WIDGET_HIDDEN, widget), (BLOCKED, blocked), (LOCKED, locked)):
        s.clear(); s.update(v)
    META.clear(); META.update({c: {"required": True} for c in required})
    SENT.clear(); COPIED.clear(); READS.clear()


def br_read(path):
    READS.append(path)
    return FIELDS if "/fields/table/" in path else dict(ROW)


def br_as_user(current, path, method, body, **kw):
    SENT.append(body)
    if "items" in body:
        return {"items": [{"id": 100 + i, **p} for i, p in enumerate(body["items"])]}
    return {"id": 100, **body}


class _Slot:
    def __enter__(self): return self
    def __exit__(self, *a): return False


for name in ("require_table_in_tenant", "_require_table_reach", "_require_widget_access", "_require_widget_op",
             "_require_rows_in_scope", "_bulk_guard", "log_change"):
    setattr(W, name, lambda *a, **k: None)
W._field_title_to_col = lambda tid: {}
W.rekey_changes = lambda r, m: r
W.heavy_write_slot = lambda *a, **k: _Slot()
W._br_read, W._br_as_user = br_read, br_as_user
W._copy_baserow_file = lambda x: (COPIED.append(x["name"]), {"name": "copy-" + x["name"]})[1]
W.validate_write = lambda *a, **k: {}
W._strip_blocked_row = lambda cur, tid, r, p=None, w=None: r
P._field_meta_fields = lambda tid, tenant=None: META
if RC:
    RC.unrestricted = lambda cur: "owner" in cur["user"]["roles"]
    RC.hidden_cols_for_request = lambda cur, p, w: set(WIDGET_HIDDEN)
    RC.blocked_cols_for_request = lambda cur, t: set(BLOCKED)
    RC.edit_blocked_cols_for_request = lambda cur, t: set(LOCKED)


def one(cur):
    try:
        return 200, json.loads(W.duplicate_table_row("9", 11, pageId="p", widgetId="w", recordTableId=None, current=cur).body)
    except HTTPException as e:
        return e.status_code, e.detail


def many(cur, ids=(11, 12), mode=None):
    try:
        r = W.bulk_duplicate_table_rows("9", {"ids": list(ids), **({"mode": mode} if mode else {})},
                                        pageId="p", widgetId="w", recordTableId=None, current=cur)
        return 200, (json.loads(r.body) if hasattr(r, "body") else r)
    except HTTPException as e:
        return e.status_code, e.detail


def payloads():
    return [p for b in SENT for p in (b["items"] if "items" in b else [b])]


# T2577: what the assistant's card says before a copy is made
rules(widget={"field_5"}, blocked={"field_2", "field_4"}, locked={"field_3"})
check("copy_check: names the field it leaves empty, never one the role does not see; writes nothing",
      RC.copy_check(TECH, 9, 11, "p", "w") == (["Status"], {}) and not SENT and not COPIED, (SENT, COPIED))
check("copy_check: CONTROL nothing is left empty for the owner", RC.copy_check(OWNER, 9, 11, "p", "w") == ([], {}))

for label, run in (("one record", one), ("many", many)):
    rules(widget={"field_5"}, blocked={"field_2", "field_4"}, locked={"field_3"})
    code, _out = run(TECH)
    got = payloads()
    check(f"{label}: the copy is made", code == 200 and got, (code, _out))
    check(f"{label}: a field hidden from the role stays empty", all("Price" not in p for p in got), got)
    check(f"{label}: a field the role may not edit stays empty", all("Status" not in p for p in got), got)
    check(f"{label}: a column the widget hides stays empty", all("Note" not in p for p in got), got)
    check(f"{label}: a hidden file is not copied at all", "secret.pdf" not in COPIED and all("Docs" not in p for p in got), COPIED)
    check(f"{label}: CONTROL the rest is copied, files too",
          all(p.get("Name") == "Saw" and p.get("Photo") for p in got) and "photo.jpg" in COPIED, got)

    rules(widget={"field_5"}, blocked={"field_2", "field_4"}, locked={"field_3"}, required={"field_3"})
    run(OWNER)
    check(f"{label}: CONTROL the owner copies everything",
          all({"Name", "Price", "Status", "Docs", "Note", "Photo"} <= set(p) for p in payloads()) and payloads(), payloads())

    rules(locked={"field_3"}, required={"field_3"})
    code, detail = run(TECH)
    check(f"{label}: a required field that would be left empty is a 422 with its name",
          code == 422 and "Status" in str(detail) and "required" in str(detail), (code, detail))
    check(f"{label}: ...and nothing was written or copied", not SENT and not COPIED, (SENT, COPIED))

    rules(blocked={"field_2"}, required={"field_2"})
    code, detail = run(TECH)
    check(f"{label}: a HIDDEN required field is refused without its name",
          code == 422 and "Price" not in str(detail) and "required" in str(detail), (code, detail))

    rules(locked={"field_7"}, required={"field_7"})
    code, detail = run(TECH)
    check(f"{label}: CONTROL a required field empty in the source does not stop the copy", code == 200, (code, detail))

# The background job: the same rules, made before the job starts.
rules(blocked={"field_2"}, locked={"field_3"})
JOBS = []
_spawn = W._spawn_write_job
W._spawn_write_job = lambda kind, tid, cur, total, payload, runner, p=None, w=None: JOBS.append(runner) or {"job_id": 1}
many(TECH, mode="async")
rules()          # the rules change after the request was accepted
if JOBS:
    JOBS[0](lambda n: None, lambda: False)
check("background copy: the rules of the request apply",
      payloads() and all("Price" not in p and "Status" not in p for p in payloads()), payloads())
W._spawn_write_job = _spawn

# T2516: a copy refused by the entry rules (a required value empty in the source) is
# a 422 with a sentence, not a 502 with the raw dict. A real Baserow failure stays 502.
_validate, _write = W.validate_write, W._br_as_user
W.validate_write = lambda tid, p, *a, **k: {"Name": {"code": "required", "params": {}}} if p.get("Name") == "" else {}
ROW["Name"] = ""
rules()
code, detail = many(TECH)
check("T2516 many: an empty required value is a 422 sentence",
      code == 422 and '"Name" is required' in str(detail) and "{" not in str(detail), (code, detail))
check("T2516 many: ...and nothing was written", not SENT, SENT)
code, detail = one(TECH)
check("T2516 one record: 422 naming the field", code == 422 and "Name" in str(detail), (code, detail))
rules(blocked={"field_1"}, required={"field_1"})
code, detail = many(TECH)
check("T2516 a field the role does not see is never named", "Name" not in str(detail if code != 200 else detail.get("errors")), (code, detail))
rules()
JOBS.clear()
W._spawn_write_job = lambda kind, tid, cur, total, payload, runner, p=None, w=None: JOBS.append(runner) or {"job_id": 1}
many(TECH, mode="async")
errs = JOBS[0](lambda n: None, lambda: False)[0]["errors"] if JOBS else []
check("T2516 background copy: the job carries the sentence",
      errs and all('"Name" is required' in e["error"] and "{" not in e["error"] for e in errs), errs)
W._spawn_write_job = _spawn
W.validate_write = _validate
ROW["Name"] = "Saw"


def _down(*a, **k):
    raise HTTPException(502, "Baserow 500: boom")


W._br_as_user = _down
rules()
code, detail = many(TECH)
check("T2516 CONTROL a real Baserow failure stays 502", code == 502, (code, detail))
W._br_as_user = _write

# Rules that will not read refuse; they are never read as "nothing is restricted".
rules()
if RC:
    def _boom(*a, **k):
        raise RuntimeError("field_meta unreadable")
    RC.blocked_cols_for_request = _boom
code, detail = one(TECH)
check("unreadable rules refuse the copy (503)", code == 503 and not SENT, (code, detail))


print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL  " + f)
sys.exit(1 if FAIL else 0)
