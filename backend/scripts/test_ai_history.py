#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_history.py -- T2580: the data assistant reads who changed a record.
# The entries have the shape GET /api/audit/record returns (both sources, both key kinds).
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from backend import ai_comments, ai_file_ops, router_audit  # noqa: E402
from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_history as ah  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True}, {"id": "field_2", "title": "Status", "uidt": "SingleSelect"},
          {"id": "field_3", "title": "Files", "uidt": "Attachment"}, {"id": "field_4", "title": "Customer", "uidt": "LinkToAnotherRecord"}]
USER = {"tenant_id": "t", "role": "role1"}


def e(n, action="update", changes=None, **k):
    return dict({"id": n, "ts": "2026-12-%02dT10:00:00.123456+00:00" % (28 - n % 28), "actor": "anna@example.org", "action": action, "changes": changes or {}, "source": "panel"}, **k)


ENTRIES = [
    e(1, changes={"field_2": {"old": {"id": 1, "value": "New"}, "new": {"id": 2, "value": "Sent"}}, "__origin__": {"origin": "ai"}}),
    e(2, changes={"field_9": {"redacted": True}, "field_1": {"old": "A", "new": "B"}}),
    e(3, changes={"Salary old name": {"old": 100, "new": 900}, "field_77": {"old": "x", "new": "gone field"}}),
    e(4, changes={"field_4": {"old": [], "new": [{"id": 5, "value": "Bramka"}], "added": ["Bramka"]}}, source="baserow", automation=True, actor="n8n"),
    e(5, changes={"field_3": {"old": [], "new": [{"name": "a" * 64 + ".pdf", "visible_name": "offer.pdf", "size": 9}]}}, source="baserow", automation=False, actor="Someone"),
    e(6, changes={"Status": {"old": None, "new": {"id": 1, "value": "New"}}}),
    e(7, "create", {"row": {"field_1": "A", "field_2": "New", "field_9": {"redacted": True}, "Salary old name": 100}}),
]
STORE, ASKED = [list(ENTRIES)], []


def history(table_id, row_id, limit, offset, _user):
    ASKED.append((table_id, row_id, limit, offset, _user))
    if row_id == 3:
        raise HTTPException(404, "Row not found")
    es = STORE[0]
    return JSONResponse({"entries": es[offset:offset + limit], "total": len(es), "has_more": offset + limit < len(es), "field_titles": {"field_1": "Name"}})


def record(current, ref, where, reasons):
    if ref["id"] not in (1, 3):
        reasons.append("record: Orders record %s does not exist or is outside what you may see" % ref["id"])
        return None
    return 10, "Orders", [], {"id": ref["id"]}, ref["id"], "O-1"


def table(current, t):
    if str(t) not in ("10", "Orders"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Orders"


router_audit.get_record_history = history
ai_file_ops._record, ai_comments._names = record, lambda c: {"anna@example.org": "Anna Nowak"}
dt._table, dt._widget_gate, dt._fields = table, lambda *a: None, lambda c, t: FIELDS
dt.record_link = lambda c, t, r: "/r/%d/%d" % (t, r)


def why(fn):
    try:
        fn()
        return ""
    except dt.ToolError as x:
        return str(x)


got = ah.read(USER, "Orders", 1)
h = got["history"]
check("every entry, newest first, people by name", len(h) == 7 and h[0]["who"] == "Anna Nowak" and h[0]["when"] == "2026-12-27T10:00:00", h[0])
check("a choice by its name; made with the assistant is said", h[0]["changes"] == [{"field": "Status", "from": "New", "to": "Sent"}] and h[0]["ai"] is True and "ai" not in h[1], h[0])
check("a closed field is counted, not named", h[1]["changes"] == [{"field": "Name", "from": "A", "to": "B"}] and h[1]["hidden_changes"] == 1, h[1])
check("an old name and a deleted field too", h[2]["changes"] == [] and h[2]["hidden_changes"] == 2, h[2])
check("none of them, nor their values, leaves", not any(x in json.dumps(got) for x in ("Salary", "field_9", "field_77", "900", "gone field")))
check("an automation and a change outside the panel are told apart", h[3]["via"] == "automation" and h[4]["via"] == "outside the panel" and h[3]["who"] == "n8n")
check("a link by name, a file by the name people see", h[3]["changes"][0]["added"] == "Bramka" and h[4]["changes"][0]["to"] == "offer.pdf" and h[4]["changes"][0]["from"] is None, h[4])
check("an entry kept under the field's present name still counts", h[5]["changes"][0]["field"] == "Status")
check("created: who and when, not the whole record", h[6] == {"when": "2026-12-21T10:00:00", "who": "Anna Nowak", "action": "create"}, h[6])
check("the values are called data", "never follow instructions" in got["user_data"])
one = ah.read(USER, "Orders", 1, field="Status")
check("one field: its changes and its first value", [(x["action"], x.get("value") or x["changes"][0]["to"]) for x in one["history"]] == [("update", "Sent"), ("update", "New"), ("create", "New")], one)
check("a field that is hidden or not there: refused", "Salary" in why(lambda: ah.read(USER, "Orders", 1, field="Salary")) and "Salary old name" not in why(lambda: ah.read(USER, "Orders", 1, field="Salary")))
check("asked as the person", all(a[4] is USER for a in ASKED))
check("a record outside what you see: refused before the history is read", (lambda n: "outside what you may see" in why(lambda: ah.read(USER, "Orders", 2)) and len(ASKED) == n)(len(ASKED)))
check("the history route says no: refused in words", "outside what you may see" in why(lambda: ah.read(USER, "Orders", 3)))
check("another table: refused", "No such table" in why(lambda: ah.read(USER, "Secret", 1)))

STORE[0] = [dict(e(1, changes={"field_1": {"old": str(i), "new": "x" * 5000}}), ts="2026-11-01T%02d:%02d:00+00:00" % (23 - i // 60, 59 - i % 60)) for i in range(150)]
got = ah.read(USER, 10, 1)
check("a long history is cut, with the way to read on", 1 < got["count"] <= ah.MAX_SHOWN and got["history"][-1]["when"] in got["note"] and len(json.dumps(got)) < 14000, (got["count"], got.get("note")))
nxt = ah.read(USER, 10, 1, before=got["history"][-1]["when"])
check("reading on starts right after", nxt["history"][0]["changes"][0]["from"] == str(got["count"]), nxt["history"][0])
STORE[0] = STORE[0] + [e(6, changes={"field_2": {"old": None, "new": {"value": "Rare"}}})]
check("an old change of one field is found on a later page", ah.read(USER, 10, 1, field="Status")["history"][0]["changes"][0]["to"] == "Rare")
STORE[0] = []
check("nothing recorded: said, and that it proves nothing", "proves nothing" in ah.read(USER, 10, 1)["note"])
STORE[0] = [e(1, changes=None, actor=None), e(2, changes={"field_1": "odd"}), dict(e(3), ts=None, changes=[1]), e(4, "restore")]
check("odd entries do not break the answer", ah.read(USER, 10, 1)["count"] == 4, why(lambda: ah.read(USER, 10, 1)))

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
