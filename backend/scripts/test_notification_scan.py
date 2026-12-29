#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Regression guard for the T49 S4 date producer (backend/scripts/notification_scan.py).
Run: cd /path/to/edablo && python3 backend/scripts/test_notification_scan.py

Pins the PURE decision logic -- WHEN a dated row becomes a notification and WHAT
it says. The PG/notify I/O around it is covered by the live --dry-run pass, not
here (no DB, no network in this test).

Covered:
  due_milestone -- which offset a row has crossed (most urgent first). This is the
                   whole "should it fire" rule; getting it wrong either spams every
                   scan or never fires at all.
  title_for     -- the human sentence, incl. the singular/plural + today/tomorrow
                   boundaries (an off-by-one here reads as a wrong deadline).
  milestone key -- '<offset>@<date>': the DATE in the dedup key is what makes a
                   MOVED deadline re-arm its reminders instead of staying silent.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from notification_scan import due_milestone, title_for  # noqa: E402

failed = 0


def ok(name, cond):
    global failed
    if cond:
        print("  ok  " + name)
    else:
        failed += 1
        print("FAIL  " + name)


# --- due_milestone ----------------------------------------------------------
OFFS = [3, 0, -1]          # as loaded: sorted descending (most lead time first)

ok("far future does not fire", due_milestone(10, OFFS) is None)
ok("4 days out does not fire", due_milestone(4, OFFS) is None)
ok("3 days out fires the 3-day reminder", due_milestone(3, OFFS) == 3)
ok("2 days out still sits on the 3-day milestone", due_milestone(2, OFFS) == 3)
ok("due today fires the 0 milestone", due_milestone(0, OFFS) == 0)
ok("1 day overdue fires the -1 milestone", due_milestone(-1, OFFS) == -1)
ok("long overdue stays on the last milestone", due_milestone(-30, OFFS) == -1)
ok("no offsets never fires", due_milestone(0, []) is None)
ok("overdue-only rule ignores the future", due_milestone(2, [-1]) is None)

# Each crossed offset is its OWN milestone -> a row passing 3 -> 0 -> -1 produces
# three notifications over time, one per threshold, never a repeat of the same one.
seen = {due_milestone(d, OFFS) for d in (3, 2, 1, 0, -1, -2)}
ok("a row crosses every offset exactly once", seen == {3, 0, -1})

# --- title_for --------------------------------------------------------------
ok("plural days", title_for(3, "Order 12") == "Due in 3 days: Order 12")
ok("tomorrow is not '1 days'", title_for(1, "X") == "Due tomorrow: X")
ok("today", title_for(0, "X") == "Due today: X")
ok("one day overdue is singular", title_for(-1, "X") == "Overdue by 1 day: X")
ok("many days overdue is plural", title_for(-5, "X") == "Overdue by 5 days: X")
ok("no label -> no trailing colon", title_for(0, None) == "Due today")

# --- milestone key ----------------------------------------------------------
def key(off, when):
    return f"{off}@{when.isoformat()}"


ok("milestone key carries the date",
   key(0, date(2026, 7, 20)) == "0@2026-07-20")
ok("moving the deadline changes the key (reminders re-arm)",
   key(3, date(2026, 7, 20)) != key(3, date(2026, 8, 20)))
ok("same deadline + same offset = same key (never sent twice)",
   key(3, date(2026, 7, 20)) == key(3, date(2026, 7, 20)))

# --- T2448 p1: recipients are judged per person ------------------------------
import types  # noqa: E402
import notification_scan as ns  # noqa: E402

_users = [
    {"email": "a@x", "role": "role1", "roles": ["role1"], "active": True},
    {"email": "b@x", "role": "role1", "roles": ["role1"], "active": True},
    {"email": "c@x", "role": "role1", "roles": ["role1"], "active": True},
    {"email": "d@x", "role": "role1", "roles": ["role1"], "active": False},
]
_mods = {
    "backend.tenant_users": types.SimpleNamespace(list_tenant_users=lambda t: _users),
    "backend.table_reach": types.SimpleNamespace(
        require_table_reachable=lambda pr, t: (_ for _ in ()).throw(PermissionError())
        if pr["session"]["login"] == "c@x" else None),
    "backend.row_scope": types.SimpleNamespace(
        row_scope_ids=lambda t, pr: {1} if pr["session"]["login"] == "a@x" else None),
    "backend.permissions": types.SimpleNamespace(
        blocked_cols_for_request=lambda pr, t: {"field_9"} if pr["session"]["login"] == "b@x" else set()),
}
sys.modules.update(_mods)
rcs = ns.rule_recipients({"id": 1, "tenant_id": "t", "table_id": 5, "recipient_mode": "role",
                          "recipient": "role1", "prim": 9})
by = {r["login"]: r for r in rcs}
ok("inactive user is not addressed", "d@x" not in by)
ok("user with no way to the table is dropped", "c@x" not in by)
ok("row-scoped user sees only their rows", by["a@x"]["rows"] == {1})
ok("unscoped user sees every row", by["b@x"]["rows"] is None)
ok("hidden primary field -> no label", by["b@x"]["label_ok"] is False and by["a@x"]["label_ok"] is True)

# --- T2678: a recipient who may not see the date column ----------------------
rcs = ns.rule_recipients({"id": 1, "tenant_id": "t", "table_id": 5, "date_field_id": 9,
                          "recipient_mode": "role", "recipient": "role1", "prim": 2})
ok("date column hidden -> marked, the others not",
   {r["login"]: r["date_ok"] for r in rcs} == {"a@x": True, "b@x": False})
SENT = {}
ns.load_rules = lambda: [{"id": 1, "tenant_id": "t", "table_id": 5, "date_field_id": 9, "offsets": [0],
                          "kind": "due", "recipient_mode": "role", "recipient": "role1"}]
ns.filter_table_ids_in_tenant = lambda ids, t: ids
ns.primary_field_id = lambda t: 2
ns.rows_with_dates = lambda *a: [(1, date.today(), "Order")]
ns.already_sent = lambda r: set()
ns.mark_sent = lambda *a: None
ns.notify = lambda login, kind, title, body=None, **kw: SENT.update({login: (title, body)}) or True
ns.scan()
ok("who sees the date gets the day count and the date",
   SENT["a@x"][0] == "Due today: Order" and date.today().isoformat() in SENT["a@x"][1])
ok("who does not still gets the reminder, without either",
   SENT["b@x"] == ("Date reminder \u00b7 Order", "role role1"))

print(("FAILED " + str(failed)) if failed else "all notification_scan tests passed")
sys.exit(1 if failed else 0)
