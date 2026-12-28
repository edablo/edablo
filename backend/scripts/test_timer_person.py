#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_timer_person.py -- T2628: a time entry remembers who made it.

The person comes from the session, never from the request; a role that is limited to its own
entries cannot write one in somebody else's name on any route; a timer without the setting
writes exactly what it wrote before.

Real page files, real row rules, the real create and patch routes and the real validator; the
database, the row ids a rule admits and Baserow are stubbed.
    python3 backend/scripts/test_timer_person.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2628-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C, form_submitter, people_map, pg
    from backend import router_baserow_write as W, row_scope_store as store
    from backend import table_reach as TR, tenant_paths as TP, validate as V
except ImportError as e:
    skip_import("test_timer_person", e)

T, FAILS = "tst", []
TIMES, PEOPLE, JOBS = 10, 20, 30
FIELDS = {TIMES: [(1, "Note", "textfield"), (2, "Person", "linkrowfield"), (3, "Start", "textfield"),
                  (4, "Job", "linkrowfield"), (5, "Worker", "multiplecollaboratorsfield")],
          PEOPLE: [(21, "Name", "textfield"), (22, "Email", "emailfield"), (23, "Times", "linkrowfield")]}
LINKS = {2: (PEOPLE, 1, 23, True), 23: (TIMES, 1, 2, True), 4: (JOBS, 2, 31, True)}
ROW_OF = {"anna@x": 7, "ben@x": 8}                # login -> row in the people table
OWNER_OF = {101: 7, 102: 8}                       # time entry -> person


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(login, *roles):
    return {"tenant_id": T, "session": {"login": login}, "user": {"roles": list(roles), "email": login}}


ANNA, MANAGER, OWNER = who("anna@x", "role1"), who("ben@x", "role2"), who("boss@x", "owner")
GUEST = who("shared@x", "role1")                  # a shared workshop login: no row in the people table
BOTH = who("anna@x", "role1", "role2")


def timer(wid, tid=TIMES, **cfg):
    return {"id": wid, "type": "timer", "x": 0, "y": 0, "w": 8, "h": 8,
            "config": {"tableId": str(tid), "startFieldId": "field_3", "noteFieldId": "field_1", **cfg}}


def page(name, *widgets):
    path = os.path.join(TP.page_configs_dir(T, TP.NS_LIVE), name + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"_v": 3, "views": [{"id": "t", "label": "V", "sections": [
            {"id": "s" + name, "header": {}, "body": {"layout": list(widgets)}}]}]}, f)
    os.utime(path, ns=(page.n, page.n))
    page.n += 10 ** 9


page.n = 10 ** 18
WITH, PLAIN = timer("W", personFieldId="field_2"), timer("P")
COLLAB = timer("K", personFieldId="field_5")
LIST = {"id": "L", "type": "data", "shared": {"tableId": str(TIMES)}, "viewAccess": {"defaultViewId": "v0"},
        "views": [{"viewId": "v0", "type": "table", "typeConfig": {"allowAddRow": True}}]}


class _Conn:
    def cursor(self):
        return self

    def close(self):
        pass


pg.pg_connect = V.pg_connect = C._pg = W._pg = _Conn
people_map.person_of = lambda cur, t, cu: (("found", ROW_OF[cu["session"]["login"]]) if cu["session"]["login"] in ROW_OF
                                           else ("missing", None))
form_submitter.resolve_current_uid = lambda t, cu: {"anna@x": 70, "ben@x": 80}.get(cu["session"]["login"], 90)
import backend.schema_lookup as SL                # noqa: E402
SL.field_catalog = lambda cur, tid: FIELDS.get(int(tid), [])
SL.link_meta_many = V.link_meta_many = lambda cur, ids: {int(f): LINKS[int(f)] for f in ids if int(f) in LINKS}
C.field_name_map = lambda cur, tid: {n: "field_%d" % i for i, n, _m in FIELDS[int(tid)]}
V._link_missing = lambda cur, target, ids: []
V.is_machine_rows = lambda *a: False
W.LinkCheck.errors = lambda *a, **k: {}   # T2673: its own test is test_link_check.py
V.locked_value_titles = lambda *a: set()
V._transition_errors = lambda *a, **k: {}


def _schema(cur, tid, tenant=None):
    return {n: {"id": i, "model": m, "primary": i in (1, 21), "max_value": None, "neg": True, "include_time": True,
                "option_ids": set(), "option_values": set(), "option_labels": {}, "link_target": (LINKS.get(i) or [None])[0],
                "range": None, "unique": False, "required": False, "unique_loose": False, "transitions": None}
            for i, n, m in FIELDS[int(tid)]}


V._load_schema = _schema
UIDT = {"textfield": "text", "emailfield": "email", "linkrowfield": "link_row",
        "multiplecollaboratorsfield": "multiple_collaborators"}
W._schema_maps = lambda tid: ({n: UIDT[m] for _i, n, m in FIELDS[tid]}, {i: n for i, n, _m in FIELDS[tid]})
no_edit = set()
TR.nav_page_blocked = lambda cur, pid: False
TR.require_table_reachable = lambda cur, tid: None
TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None
C._perm_field_blocked = lambda cur, tid: set()
C._perm_edit_blocked = lambda cur, tid: set(no_edit)
C._perm_hidden_cols = lambda cur, p, w: set()
W.require_table_in_tenant = lambda tid, tenant: None
W._refuse_unknown_keys = W._apply_create_defaults = W._make_room = W.log_change = lambda *a, **k: None
W._strip_blocked_row = lambda cur, tid, r, p, w: r
W._field_title_to_col = lambda tid: {n: "field_%d" % i for i, n, _m in FIELDS[int(tid)]}


def _mine(tid, current):
    """The rows a rule admits: real rule store, made-up rows."""
    from backend.row_scope import rules_for_request
    if rules_for_request(current, tid)[0] == "open":
        return None
    return {r for r, p in OWNER_OF.items() if p == ROW_OF.get(current["session"]["login"])}


C._row_scope_ids = _mine
# what follows a write (history, AI marks, notices) is not the subject and would ask the database
import backend.notify_assignee as NA              # noqa: E402
import backend.router_ai_fill as AF               # noqa: E402
import backend.router_baserow as RB               # noqa: E402
NA.notify_assignment_changes = AF.spawn_recompute = lambda *a, **k: None
RB.get_table_data = lambda **k: type("R", (), {"body": b'{"list": []}'})()
W._ai_prov_fids = lambda *a: []
sent = []


def _baserow(current, url, method, body):
    sent.append((method, body))
    return {"id": 500, **body}


W._br_as_user = _baserow


def _run(fn):
    sent.clear()
    try:
        fn()
    except HTTPException as e:
        return "WRITTEN AND REFUSED" if sent else e.status_code
    return sent[0][1] if sent else "nothing written"


def add(cur, body, wid="W", pg_="pg", tid=TIMES):
    return _run(lambda: W.create_table_row(str(tid), body, pageId=pg_, widgetId=wid, recordTableId=None, current=cur))


def change(cur, row, body, wid="W", tid=TIMES):
    return _run(lambda: W.patch_table_record(str(tid), row, body, pageId="pg", widgetId=wid, recordTableId=None, current=cur))


def ids(answer, title="Person"):
    """The ids written into the person field, whatever shape they are in."""
    if not isinstance(answer, dict):
        return answer
    return [x["id"] if isinstance(x, dict) else x for x in answer.get(title, ["nobody"])]


RULE = {"logicalOperator": "and", "conditions": [{"id": "c", "type": "condition", "field": "field_2", "operator": "link_row_has",
                                                 "value": "{{currentUser}}"}]}
store.set_identity_map(T, PEOPLE, "field_22")
NEW = {"Start": "2026-12-26T08:00:00Z", "Note": "Sanding"}

print("[1] a timer without the setting: nothing changes")
page("pg", PLAIN, LIST)
store.set_rule(T, TIMES, "role1", RULE)
check("the entry is written as it was sent", add(ANNA, NEW, "P"), NEW)
check("...with a person in the request, too", ids(add(ANNA, {**NEW, "Person": [8]}, "P")), [8])
check("...and changed as before", ids(change(ANNA, 101, {"Person": [8]}, "P")), [8])

print("[2] the person comes from the session")
page("pg", WITH, PLAIN, COLLAB, LIST)
check("the signed-in person is written", add(ANNA, NEW), {**NEW, "Person": [7]})
check("a name sent along is ignored", ids(add(ANNA, {**NEW, "Person": [8]})), [7])
check("...from a manager as well", ids(add(MANAGER, {**NEW, "Person": [7]})), [8])
check("a user field takes the account", ids(add(MANAGER, {**NEW, "Worker": [{"id": 70}]}, "K"), "Worker"), [80])
no_edit.add("field_2")
check("the field may be closed for the role", ids(add(ANNA, NEW)), [7])
check("...and is, for everything but the timer", change(ANNA, 101, {"Person": [7]}), 403)
no_edit.clear()

print("[3] limited to the own entries: nobody else's name, on no route")
check("change the own entry", change(ANNA, 101, {"Note": "Oiling"}), {"Note": "Oiling"})
check("change the entry of a colleague", change(ANNA, 102, {"Note": "x"}), 404)
check("give the own entry to a colleague", change(ANNA, 101, {"Person": [8]}), 422)
check("...by name", change(ANNA, 101, {"Person": ["Ben"]}), 422)
check("...both names", change(ANNA, 101, {"Person": [7, 8]}), 422)
check("...through a widget without the setting", change(ANNA, 101, {"Person": [8]}, "P"), 422)
check("...in the user field", change(ANNA, 101, {"Worker": [{"id": 80}]}), 422)
check("the own name may stay", ids(change(ANNA, 101, {"Person": [7]})), [7])
check("a new row in a list, for a colleague", add(ANNA, {**NEW, "Person": [8]}, "L"), 422)
check("a new row in a list, for oneself", ids(add(ANNA, {**NEW, "Person": [7]}, "L")), [7])
check("from the other side of the link", change(ANNA, 7, {"Times": [101, 102]}, tid=PEOPLE, wid="L"), 422)
check("another link is not touched", ids(change(ANNA, 101, {"Job": [3]}), "Job"), [3])

print("[4] whoever may change all entries")
check("a manager changes the entry of anybody", change(MANAGER, 101, {"Note": "x"}), {"Note": "x"})
check("...and its person", ids(change(MANAGER, 101, {"Person": [8]})), [8])
check("...and from the other side", ids(change(MANAGER, 7, {"Times": [101, 102]}, tid=PEOPLE, wid="L"), "Times"), [101, 102])
check("the owner", ids(change(OWNER, 101, {"Person": [8]})), [8])
check("one open role is enough", ids(change(BOTH, 101, {"Person": [8]})), [8])

print("[5] a published page that cannot be read closes the rule, it does not lift it")
live = TP.page_configs_dir(T, TP.NS_LIVE)
broken = os.path.join(live, "pg.json")
with open(broken, encoding="utf-8") as f:
    whole = f.read()
page("other", timer("O", tid=99), LIST)              # a page that reads: the caller works through its list
damaged = {"cut in the middle": whole[:len(whole) // 2], "cut before the setting": whole[:40], "empty": "", "not a page": "[1]"}


def on_other(cur, row, body, tid=TIMES):
    return _run(lambda: W.patch_table_record(str(tid), row, body, pageId="other", widgetId="L", recordTableId=None, current=cur))


for what, text in damaged.items():
    with open(broken, "w", encoding="utf-8") as f:
        f.write(text)
    os.utime(broken, ns=(page.n, page.n))
    page.n += 10 ** 9
    check(what + ": the own entry to a colleague", on_other(ANNA, 101, {"Person": [8]}), 503)
    check("...in the user field", on_other(ANNA, 101, {"Worker": [{"id": 80}]}), 503)
    check("...from the other side of the link", on_other(ANNA, 7, {"Times": [101, 102]}, tid=PEOPLE), 503)
    check("...asked again", on_other(ANNA, 101, {"Person": [8]}), 503)
    check("...a field that holds no person is written", on_other(ANNA, 101, {"Note": "x", "Job": [3]}), {"Note": "x", "Job": [3]})
    check("...a manager works on", ids(on_other(MANAGER, 101, {"Person": [8]})), [8])
os.remove(broken)
os.symlink(os.path.join(live, "nowhere"), broken)    # there, and cannot be opened
check("a file that will not open", on_other(ANNA, 101, {"Person": [8]}), 503)
os.remove(broken)
page("pg", WITH, PLAIN, COLLAB, LIST)
check("the page reads again: the rule is back", on_other(ANNA, 101, {"Person": [8]}), 422)
check("...and the own name may stay", ids(on_other(ANNA, 101, {"Person": [7]})), [7])

print("[6] an account that is no person of the list")
check("limited to its own entries: told so, nothing is written", add(GUEST, NEW), 422)
check("the owner gets an entry without a person", add(OWNER, NEW), NEW)
check("...also when one was sent", add(OWNER, {**NEW, "Person": [7]}), NEW)
people_map.person_of = lambda cur, t, cu: ("duplicate", None)
check("two people with one address: refused", add(MANAGER, NEW), 422)

print("\n%s" % ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), "; ".join(FAILS))))
sys.exit(1 if FAILS else 0)
