#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_record_form_write_table.py -- T2147 (audit 2026-11-04, S-15):
the record-form submit asks the same questions every other write route asks, and
the table it writes is tied to the context the request names.

The hole this closes. `POST /api/record-forms/{tid}/submit` ran the per-widget
OPERATION gate and nothing else: no visibility gate (`_require_widget_access`),
no reach / table-level check, and no question about whether the named widget has
anything to do with table `tid`. So a role with Add on ONE widget could name it
and create a row in any table of the tenant -- including one the table-level
setting hides from them (T2139).

What this pins:
  1. `_require_write_table`: hidden -> 403 always (bound or not); unrestricted,
     bound and reachable pass; an unreachable table passes ONLY when the named
     context is about it (the widget's own table, a form button's target, a
     pressable form button on the named section header); rules that will not
     read -> 503, never "allowed".
  2. the ROUTE calls the gates, in order, with the table bound: access -> op
     (table_id) -> write-table; the add-linked path skips the widget gates and
     still cannot reach a hidden table.
Negative controls are marked NEG / CONTROL.

    python3 backend/scripts/test_record_form_write_table.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import router_recordform as RF
    from backend import table_reach as TR
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_record_form_write_table", e)

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


def user(*roles):
    return {"tenant_id": "t_test", "user": {"roles": list(roles)}}


# ── the world, as stubs ──────────────────────────────────────────────────────
HIDDEN, REACH, UNRESTRICTED = set(), {10}, [False]
REACH_RAISES = [False]
CONTEXT = {}      # (page, widget) -> ('widget', w) | ('record', [w])
HEADERS = {}      # (page, section) -> {'config': header, '_section_header': True}

TR.hidden_for = lambda current: set(HIDDEN)
TR.unrestricted = lambda current: UNRESTRICTED[0]


def fake_reach(current):
    if REACH_RAISES[0]:
        raise OSError("full_config.json unreadable")
    return None if UNRESTRICTED[0] else set(REACH)


TR.reachable_tables = fake_reach
C._perm_resolve_op_context = lambda current, p, w, record_table_id=None: CONTEXT.get((p, w), (None, None))
C._perm_page_section_header = lambda current, p, w, draft=False: HEADERS.get((p, w))


def table_refused(u, tid, page="pg", widget="w", rec=None, bound=False):
    try:
        C._require_write_table(u, tid, page, widget, rec, bound=bound)
        return None
    except HTTPException as e:
        return e.status_code


U = user("role1")
print("[1] _require_write_table")
check("no widget named: a reachable table passes", table_refused(U, 10, page=None, widget=None), None)
check("NEG T2444: a widget that resolves to nothing -> 403, even for a reachable table", table_refused(U, 10), 403)
check("NEG: an unreachable table, context about nothing -> 403", table_refused(U, 20), 403)

CONTEXT[("pg", "w")] = ("widget", {"id": "w", "config": {"tableId": "20"}})
check("unreachable, but the named widget's own table -> passes", table_refused(U, 20), None)
check("NEG: the named widget is about ANOTHER table -> 403", table_refused(U, 21), 403)

CONTEXT[("pg", "w")] = ("widget", {"id": "w", "config": {
    "tableId": "10", "buttons": [{"action": {"kind": "form", "tableId": "30"}}]}})
check("a widget form button's target counts (write-only form)", table_refused(U, 30), None)

CONTEXT[("pg", "w")] = ("record", [{"config": {"tableId": "40"}}])
REACH.add(5)
check("record-layout widget naming the table -> passes", table_refused(U, 40, rec=5), None)
check("NEG: record-layout widget, another table -> 403", table_refused(U, 41, rec=5), 403)
REACH.discard(5)
check("NEG T2444: the widget of a card the role cannot reach -> 403", table_refused(U, 40, rec=5), 403)
CONTEXT[("pg", "w")] = ("widget", {"id": "w", "config": {"tableId": "20"}})
check("NEG T2444: a reachable table through a widget about another one -> 403", table_refused(U, 10), 403)
CONTEXT.clear()

HEADERS[("pg", "sec_a")] = {"_section_header": True, "config": {"buttons": [
    {"buttonId": "b", "action": {"kind": "form", "tableId": "50"}}]}}
check("a pressable form button on the named section header -> passes",
      table_refused(U, 50, widget="sec_a"), None)
check("NEG: that header's button targets another table -> 403",
      table_refused(U, 51, widget="sec_a"), 403)
HEADERS[("pg", "sec_a")]["config"]["buttons"][0]["roles"] = ["role2"]
check("NEG: a button the role may not press names nothing -> 403",
      table_refused(U, 50, widget="sec_a"), 403)
check("CONTROL: the listed role passes", table_refused(user("role2"), 50, widget="sec_a"), None)
HEADERS[("pg", "sec_a")]["config"]["buttons"][0] = {"buttonId": "b", "hidden": True,
                                                    "action": {"kind": "form", "tableId": "50"}}
check("NEG: a hidden button names nothing -> 403", table_refused(U, 50, widget="sec_a"), 403)
HEADERS.clear()

check("bound (add-linked: the link names the target) -> passes without reach",
      table_refused(U, 60, bound=True), None)
HIDDEN.add(60)
check("NEG: hidden for the role -> 403 even when bound", table_refused(U, 60, bound=True), 403)
HIDDEN.add(10)
check("NEG: hidden for the role -> 403 even when 'reachable'", table_refused(U, 10), 403)
HIDDEN.clear()

UNRESTRICTED[0] = True
check("unrestricted (owner / designer as themselves / token) passes anything",
      table_refused(U, 999), None)
UNRESTRICTED[0] = False

REACH_RAISES[0] = True
check("NEG fail-closed: reach will not compute -> 503, not 'allowed'", table_refused(U, 10, page=None, widget=None), 503)
REACH_RAISES[0] = False
check("CONTROL: the same request with reach readable passes", table_refused(U, 10, page=None, widget=None), None)

# ── the route ────────────────────────────────────────────────────────────────
print("[2] the route runs the gates, in order, with the table bound")
CALLS = []
VIA = [False]


class Stop(Exception):
    pass


RF.require_table_in_tenant = lambda tid, tenant: None
RF.add_linked_allowed = lambda user, tid, tenant, via, form: VIA[0]
RF._require_widget_access = lambda u, p, w: CALLS.append(("access", p, w))


def fake_op(u, p, w, ops=None, recordTableId=None, table_id=None):
    CALLS.append(("op", p, w, table_id, recordTableId, tuple(o for o, _f in ops)))


def fake_write_table(u, tid, p, w, rec=None, bound=False):
    CALLS.append(("table", tid, p, w, rec, bound))
    raise Stop()          # nothing below this line of the route is under test


RF._require_widget_op = fake_op
RF._require_write_table = fake_write_table


def submit(**q):
    del CALLS[:]
    try:
        RF.submit_record_form("861", {"formId": "f", "data": {}, "viaLink": {"x": 1}}, user=U, **q)
    except Stop:
        pass
    return list(CALLS)


got = submit(pageId="pg", widgetId="sec_a", recordTableId=None)
check("widget path: access, then op bound to the table, then the table gate",
      got, [("access", "pg", "sec_a"),
            ("op", "pg", "sec_a", 861, None, ("allowAddRow", "allowCreateRecord")),
            ("table", 861, "pg", "sec_a", None, False)])
got = submit(pageId="pg", widgetId="w", recordTableId="5")
check("record-layout context travels to both gates",
      [c for c in got if c[0] != "access"],
      [("op", "pg", "w", 861, "5", ("allowAddRow", "allowCreateRecord")),
       ("table", 861, "pg", "w", "5", False)])
VIA[0] = True
got = submit(pageId=None, widgetId=None, recordTableId=None)
check("add-linked path: no widget gates, the table gate still runs (bound=True)",
      got, [("table", 861, None, None, None, True)])
VIA[0] = False


def access_refuses(u, p, w):
    CALLS.append(("access", p, w))
    raise HTTPException(status_code=403, detail="No access to this widget")


RF._require_widget_access = access_refuses
del CALLS[:]
try:
    RF.submit_record_form("861", {"formId": "f", "data": {}}, user=U, pageId="pg", widgetId="w",
                          recordTableId=None)
    code = None
except HTTPException as e:
    code = e.status_code
check("NEG: a widget the role cannot see stops the submit before the op gate",
      (code, CALLS), (403, [("access", "pg", "w")]))

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
