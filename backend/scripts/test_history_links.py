#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_history_links.py -- T2472.
#
# The record history showed "Emma Clarke -> 52": a panel write stores the new
# side of a link as bare ids. Both endpoints are driven here with a fake PG, one
# change written by the panel and one written by Baserow directly.
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import router_audit as RA                      # noqa: E402

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


T0 = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
NAMES = {46: "Anna Lewis", 51: "Emma Clarke", 52: "Jonas Weber", 77: "Out Of Scope"}   # 99 is deleted

# the panel's own entry: old as read, new as sent
PANEL = (1, T0, "adviser@x", "update", {"field_10": {"old": [{"id": 51, "value": "Emma Clarke"}], "new": [52]}}, "panel")
# old names stored for rows the caller may not (or can no longer) see
STALE = (2, T0 - timedelta(hours=1), "adviser@x", "update",
         {"field_10": {"old": [{"id": 99, "value": "Deleted Person"}], "new": [77]}}, "panel")
# written straight to Baserow
DIRECT = (900, T0 - timedelta(hours=2), "n8n automation", "update_rows", {"field_10": [46]}, {"field_10": [52]},
          {"field_10": {"type": "link_row", "linked_rows": {"46": {"value": "Anna Lewis"}}}})

SCOPE = {"sql": ""}


class Cur:
    def execute(self, sql, params=None):
        if "FROM panel.audit_log" in sql:
            if "COUNT(*)" in sql:
                self.rows = [(2,)]
            elif "table_id, row_id FROM" in sql:
                self.rows = [r + (5, 1) for r in (PANEL, STALE)]
            else:
                self.rows = [PANEL, STALE]
        elif "database_rowhistory" in sql:
            self.rows = [DIRECT]
        elif "django_content_type" in sql:                       # T2508: which fields are selects
            self.rows = [(i,) for i in params[0] if i in (20, 21)]
        elif "database_selectoption" in sql:
            self.rows = [(20, 701, "Red", "red", 1), (21, 801, "New", "", 1), (21, 802, "Old", "", 2)]
        elif "database_field" in sql and "table_id = ANY" in sql:
            self.rows = [(5, 10, "Adviser")]
        elif "database_field" in sql:
            self.rows = [(10, "Adviser")]
        elif '"database_table_6"' in sql:
            hidden = {99} | ({77} if SCOPE["sql"] else set())
            self.rows = [(i, NAMES[i]) for i in params[0] if i in NAMES and i not in hidden]
        else:
            raise AssertionError(sql)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass

    def rollback(self):
        pass


BLOCKED = {}
RA.pg_connect = lambda **k: Conn()
RA.require_table_in_tenant = RA.require_table_reachable = lambda *a: None
RA._require_rows_in_scope = lambda *a: None
RA.purge_old = lambda *a, **k: None
RA.blocked_cols_for_request = lambda user, tid: BLOCKED.get(int(tid), set())
RA._stream_scope = lambda user, ids: (ids, {})
try:
    from backend import history_links as HL
    HL.link_meta_many = lambda cur, ids: {10: (6, 1, None, True)} if 10 in ids else {}
    HL._link_display_col = lambda cur, t, f, fm: ("field_20", False)
    HL._field_meta_fields = lambda *a: {}
    HL.blocked_cols_for_request = lambda user, tid: BLOCKED.get(int(tid), set())
    HL.row_scope_id_clause = lambda cur, tid, current: (SCOPE["sql"], [])
except ImportError:
    print("  (no backend.history_links)")

USER = {"tenant_id": "sandbox", "role": "role1", "roles": ["role1"]}


def record():
    r = RA.get_record_history(table_id=5, row_id=1, limit=30, offset=0, _user=USER)
    return {e["id"]: e["changes"].get("field_10") for e in json.loads(r.body)["entries"]}


def stream():
    r = RA.get_tables_activity(ids="5", since=None, limit=30, offset=0, _user=USER)
    return {e["id"]: e["changes"].get("field_10") for e in json.loads(r.body)["entries"]}


def vals(cell, side):
    return [x["value"] if isinstance(x, dict) else x for x in cell[side]]


print("card history")
SCOPE["sql"] = " AND id IN (scope)"
h = record()
check("panel write: old name", vals(h[1], "old"), ["Emma Clarke"])
check("panel write: new name", vals(h[1], "new"), ["Jonas Weber"])
check("deleted row: the stored name does not come back", vals(h[2], "old"), ["#99"])
check("row outside the boundary is not named", vals(h[2], "new"), ["#77"])
check("direct Baserow write: old and new", (vals(h["h900"], "old"), vals(h["h900"], "new")),
      (["Anna Lewis"], ["Jonas Weber"]))
check("direct Baserow write: added/removed", (h["h900"]["added"], h["h900"]["removed"]),
      (["Jonas Weber"], ["Anna Lewis"]))

print("activity widget")
s = stream()
check("stream: new name", vals(s[1], "new"), ["Jonas Weber"])
check("stream: hidden rows stay unnamed", (vals(s[2], "old"), vals(s[2], "new")), (["#99"], ["#77"]))

print("label column hidden from the role")
BLOCKED[6] = {"field_20"}
h = record()
check("no name at all", (vals(h[1], "old"), vals(h[1], "new")), (["#51"], ["#52"]))

print("link column itself hidden")
BLOCKED.clear()
BLOCKED[5] = {"field_10"}
check("card: redacted", record()[1], {"redacted": True})
check("stream: redacted", stream()[1], {"redacted": True})

print("options of a deleted record (T2508)")
from backend.history_links import name_links   # noqa: E402
BLOCKED.clear()
E = [{"changes": {"row": {"field_20": 701, "field_21": [801, 999], "field_30": 701, "field_10": []}}},
     {"changes": {"field_20": {"old": 701, "new": {"id": 702, "value": "Kept"}}, "field_21": {"redacted": True}}}]
name_links(Cur(), {"tenant_id": "x", "roles": []}, {5: E})
R, U = E[0]["changes"]["row"], E[1]["changes"]
check("single select: its name", R["field_20"], {"id": 701, "value": "Red"})
check("multiple select: names, a deleted one says so", [i["value"] for i in R["field_21"]], ["New", "(deleted option)"])
check("a number field with the same number stays a number", R["field_30"], 701)
check("a change: number named, a stored name kept", (U["field_20"]["old"]["value"], U["field_20"]["new"]["value"]), ("Red", "Kept"))
check("a hidden value stays hidden", U["field_21"], {"redacted": True})

print("\n%d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
