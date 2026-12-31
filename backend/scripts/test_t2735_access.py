#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2735: small rules of reach, forms, history and copies. Stubs only, no database.

    python3 backend/scripts/test_t2735_access.py
"""
import inspect
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2735-")

from fastapi import HTTPException                       # noqa: E402

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def group(fn):
    """One broken group must not hide the others."""
    print(fn.__name__)
    try:
        fn()
    except Exception as e:   # noqa: BLE001
        print("  FAIL %s: %s: %s" % (fn.__name__, type(e).__name__, e))
        FAILS.append(fn.__name__)


def code(fn, *a, **k):
    try:
        fn(*a, **k)
        return 200
    except HTTPException as e:
        return e.status_code


def who(*roles):
    return {"tenant_id": "tst", "session": {"login": "x@x"}, "user": {"roles": list(roles)}}


def page_views():
    from backend.occurrences import occurrences_from_config as occ
    w = {"id": "w", "type": "data", "_v": 2, "shared": {"tableId": 7}, "views": [{"viewId": "v", "type": "table"}]}

    def cfg(**perms):
        return {"_v": 3, "views": [dict({"id": "p", "sections": [{"id": "s", "header": {}, "body": {
            "kind": "composer", "layout": [w]}}]}, **perms)]}
    check("an open view", len(occ(cfg(), 7, {"role1"})), 1)
    check("a view of another role", len(occ(cfg(visibleTo=["role2"]), 7, {"role1"})), 0)
    check("a view of this role", len(occ(cfg(visibleTo=["role1"]), 7, {"role1"})), 1)
    check("an owner-only view", len(occ(cfg(ownerOnly=True), 7, {"role1"})), 0)
    check("...for the owner", len(occ(cfg(ownerOnly=True), 7, {"owner"})), 1)


def lookup_days():
    import re
    from backend.filters_sql import _build_where_from_br_filters as build

    class Cur:
        def execute(self, sql, params=()):
            self.r = ("array",)

        def fetchone(self):
            return self.r
    rows = [(201, "Days", "lookupfield")]
    for op, val in (("has_date_equal", "2024-05-01|2024-05-01"), ("has_date_before", "2024-05-01|2024-05-01"),
                    ("has_date_within", "2024-05-01|2024-05-31")):
        sql, _p = build(Cur(), 9, json.dumps({"filter_type": "AND", "groups": [], "filters": [
            {"field": "field_201", "type": op, "value": val}]}), rows)
        check(op + ": compiles", bool(sql))
        check(op + ": no cast of a cell", "::date" not in sql)
        m = re.search(r"~ '([^']+)'", sql)
        ok = [bool(re.search(m.group(1), v)) for v in ("2024-05-01", "2024-05-01T10:00:00Z", "2024-x", "2024-99-99", "2024-05-011")]
        check(op + ": only days are compared", ok, [True, True, False, False, False])


def card_order():
    from backend import manual_order_gate as G
    G._require_widget_op = lambda *a, **k: None
    G.unrestricted = lambda cur: False
    G._fields = lambda tid: [("field_1", "Name", "textfield")]
    G.blocked_cols_for_request = G.edit_blocked_cols_for_request = lambda cur, tid: set()

    def linked(**tc):
        return {"id": "w", "type": "linked", "config": {"envelope": {"views": [{"viewId": "v", "typeConfig": tc}]}}}
    on = dict(manualOrderEnabled=True, manualOrderKind="native")
    for name, ws, want in (("a card list without the switch", [linked()], 403),
                           ("...with it", [linked(**on)], 200),
                           ("...in one of two layouts", [linked(), linked(**on)], 200),
                           ("...closed for the role", [linked(manualOrderPerms={"visibleTo": ["role2"]}, **on)], 403)):
        G.resolve_op_context = lambda *a, _w=ws, **k: ("record", _w)
        check(name, code(G.require_move, who("role1"), None, "w", 7, 8), want)
    G.edit_blocked_cols_for_request = lambda cur, tid: {"field_1"}
    G.resolve_op_context = lambda *a, **k: ("record", [linked(**on)])
    check("a role that may edit nothing in the row", code(G.require_move, who("role1"), None, "w", 7, 8), 403)


def caches():
    from backend import atomic_json as AJ, card_scope as CS, table_reach as TR
    box = tempfile.mkdtemp(prefix="t2735c-")
    for sub in ("field_meta", "record_layouts"):
        TR._cache.put(("k",), {1})
        CS._cache.put(("k",), {1: []})
        os.makedirs(os.path.join(box, sub), exist_ok=True)
        AJ.write_json_atomic(os.path.join(box, sub, "1.json"), {})
        check(sub + " saved: both answers are asked again", (len(TR._cache), len(CS._cache)), (0, 0))


def row_keys():
    from backend import validate as V
    judged = []
    from backend import file_cell_guard as FG
    V.is_machine_rows = lambda *a: False
    V.locked_value_titles = lambda *a: set()
    V.pg_connect = lambda *a, **k: type("C", (), {"cursor": lambda s: None, "close": lambda s: None})()
    V._load_schema = lambda *a: {n: {"id": i, "model": "filefield"} for i, n in enumerate(("__scan", "Id", "Plan"))}
    V.size_limits_check = lambda *a, **k: {}
    FG.check = lambda cur, tid, rid, ten, c, files, payload: judged.extend(sorted(files)) or {}
    V.validate_write(5, {"__scan": [{"name": "a"}], "Id": [{"name": "b"}], "Plan": []}, "tst", 1, current=who("role1"))
    check("every file column is judged, whatever its title", judged, ["Id", "Plan", "__scan"])
    judged.clear()
    V.validate_write(5, {"Id": 12, "id": "12", "order": "1.5", "__before_id": 3}, "tst", 1, current=who("role1"))
    check("a row number is no field", judged, [])


def history():
    from backend import row_history as RH
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def entry(i, src):
        return {"id": "%s%d" % (src, i), "ts": t0 + timedelta(seconds=60 * i + (1 if src == "h" else 0)),
                "action": "update", "changes": {"field_1": {"old": i, "new": i + 1}}}
    n = 5000
    a, h = [entry(i, "a") for i in range(n)], [entry(i, "h") for i in range(n)]
    h.append(dict(entry(0, "h"), id="own", ts=t0 + timedelta(seconds=30)))
    t = time.process_time()
    out = RH.merge(a, h)
    spent = time.process_time() - t
    check("doubles go, the one with no twin stays", (len(out), any(e["id"] == "own" for e in out)), (n + 1, True))
    check("two long histories merge at once (%.2f s)" % spent, spent < 0.7)


def form_rules():
    from backend.public_form_visibility import _rules_payload

    def leaf(fid):
        return {"field": fid, "operator": "equal", "value": "x"}
    out = _rules_payload({"fieldIdByName": {"A": "field_1", "B": "field_2"}, "visibleWhen": {
        "A": {"logicalOperator": "and", "conditions": [leaf("field_2"), leaf("field_9")]},
        "B": {"logicalOperator": "and", "conditions": [leaf("field_9")]}}})["visibleWhen"]
    check("only conditions the visitor can meet are sent", out,
          {"A": {"logicalOperator": "and", "conditions": [leaf("field_2")]}})
    check("a field list has none", _rules_payload(None)["visibleWhen"], {})


def shown_as_select():
    from backend.row_scope_options import gone_options
    rows = [(5, "State", "formulafield"), (6, "Note", "textfield")]

    def gone(value, op="neq", shown=None, field="field_5"):
        return gone_options(None, [{"field": field, "operator": op, "value": value}], rows, shown)
    shown = {5: {"YES", "NO"}}
    check("a negated rule on an option it has", gone("NO", shown=shown), [])
    check("...on a renamed one", gone("Old", shown=shown), ["field_5=Old"])
    check("...in a list", gone("YES,Old", "nanyof", shown), ["field_5=Old"])
    check("a positive one only narrows", gone("Old", "eq", shown), [])
    check("a formula shown as text", gone("Old"), [])


def picker_field():
    from backend import add_linked_gate as G
    G.require_table_in_tenant = lambda *a: None
    G._field_meta_fields = lambda *a: {"field_3": {"allowAddLinked": True}}
    G.can_add_on_field = lambda *a: True
    G.field_edit_blocked_cols = lambda *a: set()
    G.placement_allows = lambda *a: True
    G.field_type, G.link_meta = lambda cur, fid: (10, "link_row"), lambda cur, fid: (20, 1, 2, True)
    from backend import pg
    pg.pg_connect = lambda *a, **k: type("C", (), {"cursor": lambda s: None, "close": lambda s: None})()
    via = {"tableId": 10, "fieldId": 3}
    G.blocked_cols_for_request = lambda cur, tid: set()
    check("a link field the role sees", G.add_linked_allowed(who("role1"), 20, "tst", via, None), True)
    G.blocked_cols_for_request = lambda cur, tid: {"field_3"}
    check("a link field it does not", G.add_linked_allowed(who("role1"), 20, "tst", via, None), False)


def twin_titles():
    from backend.filter_field_gate import filter_field_cols, reject_blocked_filter_fields as gate
    rows = [(1, "Rate", "numberfield"), (2, "Rate ", "numberfield"), (3, "Name", "textfield")]

    def tree(name):
        return {"filter_type": "AND", "filters": [{"field": name, "type": "gt", "value": "1"}]}
    check("two titles that differ by a space both count", filter_field_cols(tree("Rate "), rows), {"field_1", "field_2"})
    check("...so the gate asks about both", code(gate, tree("Rate "), rows, {"field_1"}), 403)
    check("...a title of its own is one field", filter_field_cols(tree("Name"), rows), {"field_3"})
    check("...and passes", code(gate, tree("Name"), rows, {"field_1"}), 200)


def step_address():
    from backend.automation_url_guard import StepUrlRefused, check_step_url, url_prefix

    def refused(formula):
        try:
            check_step_url({"formula": formula, "mode": "advanced"}, resolve=lambda h: ["93.184.216.34"])
            return False
        except StepUrlRefused:
            return True
    check("an escaped quote is a quote", url_prefix({"formula": r"'https://a.pl/?q=\'x\''"}), ("https://a.pl/?q='x'", True))
    check("an ordinary address", refused("'https://example.com/a'"), False)
    check("...before a slash", refused(r"'https://example.com\/a'"), True)
    check("a backslash in the address", refused("'https://example.com\\\\@x.pl/a'"), True)


def key_scope():
    from backend import audit, baserow_identity as BI, platform_tables as PT, router_tokens as RT, token_scope_sync as TS
    lock = type("K", (), {"__enter__": lambda s: s, "__exit__": lambda s, *a: False, "execute": lambda s, *a: None,
                          "fetchone": lambda s: (True,)})
    TS.pg_connect = lambda **k: type("L", (), {"cursor": lambda s: lock(), "close": lambda s: None})()
    TS._registered_all_tables = lambda: [("tst", 1, 2, "k")]
    TS._still_all_tables = lambda t: True
    RT._tenant_table_ids = lambda t: {5, 6}
    PT.hidden_table_ids = lambda t: set()
    audit.log_change = lambda *a, **k: None
    BI.get_workspace_token_scopes = lambda ws: {1: {"read": [5], "update": [5]}}
    first = {"read": True, "update": True, "create": False, "delete": False}
    for name, second, want in (("unchanged meanwhile", first, 1), ("saved meanwhile", dict(first, update=False), 0)):
        answers, written = [first, second], []
        BI.get_workspace_token_permissions = lambda ws: {1: answers.pop(0) if len(answers) > 1 else answers[0]}
        BI.set_token_permissions = lambda *a: written.append(a)
        TS.sync_once()
        check("a key " + name, len(written), want)


def database_copies():
    from backend import clone_access as CA, provision_limits as PL, router_provision as RP, tenant_manager as TM
    tables = {1: [(11, "Orders"), (12, "Prices"), (13, "Staff"), (14, "Notes")],
              2: [(21, "Orders"), (22, "Prices"), (23, "Staff"), (24, "Notes")]}
    closed = []
    CA._tables = lambda app: tables[app]
    CA.table_access.load = lambda t: {12: ["role2"]}
    CA.row_scope_store.rules_for_table = lambda t, tid: {"role1": {}} if tid == 13 else {}
    CA._field_meta_fields = lambda tid, t: {"field_1": {"roleAccess": ["role2"]}} if tid == 14 else {"field_1": {"color": "red"}}
    CA.table_access.set_table_roles = lambda ten, tid, roles, actor=None: closed.append((tid, roles))
    CA.close_copies("tst", 1, 2)
    check("tables with settings start with the owner", closed, [(22, ["owner"]), (23, ["owner"]), (24, ["owner"])])

    # T2741: two tables of one name, one of them restricted (first or last), and a restricted pair
    tables.update({3: [(31, "Prices"), (12, "Prices"), (32, "Free"), (33, "Free")],
                   4: [(41, "Prices"), (42, "Prices"), (43, "Free"), (44, "Free")],
                   5: [(12, "Prices"), (31, "Prices")], 6: [(61, "Prices"), (62, "Prices")]})
    for src, dst, want in ((3, 4, [41, 42]), (5, 6, [61, 62])):
        closed.clear()
        CA.close_copies("tst", src, dst)
        check("a namesake does not open a restricted copy", [t for t, _r in closed], want)

    def broken(*a, **k):
        raise OSError("full")
    CA.table_access.set_table_roles = broken
    check("no settings, no copy", code(CA.close_copies, "tst", 1, 2), 503)

    seen = []
    job = {"type": "duplicate_application", "state": "finished", "original_application": {"id": 1},
           "duplicated_application": {"id": 2, "name": "x"}}
    RP._br_job = lambda i: job
    RP.tenant_app_ids = lambda t: [1]
    RP.tenant_max_databases = lambda t: 5
    RP.app_assigned_tenant = lambda a: None
    RP.app_is_database = lambda *a: True
    RP.baserow_identity.tenant_workspace_id = lambda t: 9
    RP.base_slots.attach = lambda *a: seen.append("attach") or True
    CA.close_copies = lambda *a: seen.append("close")
    TM.is_management_tenant, TM.get_tenant = lambda t: t == "ops", lambda t: {"baserow_app_id": 1}
    check("a finished copy is attached", code(RP.clone_status, 1, who("owner")), 200)
    check("...after its settings", seen, ["close", "attach"])
    RP._br_j = lambda *a, **k: {"id": 5}
    req = type("R", (), {"source_app_id": 1})
    answers = [code(RP.clone_database, req, who("owner")) for _ in range(11)]
    check("ten copies a day", answers, [200] * 10 + [429])
    ops = dict(who("owner"), tenant_id="ops")
    check("the control base is not duplicated", code(RP.clone_database, req, ops), 403)
    check("...nor attached", code(RP.clone_status, 1, ops), 403)

    check("ten invitations to one address an hour",
          [code(PL.require_invite, "tst", "A@example.org") for _ in range(11)], [200] * 10 + [429])
    check("...another address is not held up", code(PL.require_invite, "tst", "b@example.org"), 200)
    check("both invitation routes ask", all("require_invite(" in inspect.getsource(f) for f in (RP.new_invite, RP.provision_user)))


def field_copy():
    from backend import access_audit as AA, tenant_paths as TP
    AA.log_change = lambda *a, **k: None
    path = os.path.join(TP.field_meta_dir("tst"), "7.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"fields": {"field_1": {"roleAccess": ["role2"], "editRoles": ["role2"], "allowAddOptions": True},
                              "field_2": {"allowAddOptions": True}}}, f)
    AA.copy_field_roles("tst", 7, 1, 3)
    AA.copy_field_roles("tst", 7, 2, 4)
    with open(path, encoding="utf-8") as f:
        fields = json.load(f)["fields"]
    check("a copy keeps who reads and edits", fields.get("field_3"), {"roleAccess": ["role2"], "editRoles": ["role2"]})
    check("nothing to keep, nothing written", "field_4" in fields, False)
    from backend import router_rawdata_fields as RF
    src = inspect.getsource(RF.duplicate_raw_field)
    check("the settings come before the values", 0 < src.find("copy_field_roles(") < src.find("UPDATE \""))


def upload_waits():
    from backend import router_public_upload as U
    src = inspect.getsource(U.upload_for_public_form)
    for name in ("_load_link", "_login_gate", "_attachment_fields"):
        check(name + " leaves the event loop free", "run_in_threadpool(%s," % name in src)


def plan_link():
    from backend import pg, plan_limits as pl, platform_tables as PT, schema_lookup as SL
    PT.is_registry = PT.is_history = lambda *a: False
    PT._is_named = lambda tid, ten, name: name == PT.PLANS_TABLE_NAME
    pg.pg_connect = lambda *a, **k: type("C", (), {"cursor": lambda s: None, "close": lambda s: None})()
    SL.link_meta = lambda cur, fid: (1, 2, 777, True) if fid == pl._fid(pl.T_PLAN) else None
    check("the other side of the plan link", code(PT.refuse_registry_schema_change, 9, "ops", 777), 403)
    check("the operator's own field", code(PT.refuse_registry_schema_change, 9, "ops", 778), 200)


for g in (page_views, lookup_days, card_order, caches, row_keys, history, form_rules, shown_as_select, picker_field,
          twin_titles, step_address, key_scope, database_copies, field_copy, upload_waits, plan_link):
    group(g)
print("\n%s" % ("FAILED: %d" % len(FAILS) if FAILS else "all passed"))
sys.exit(1 if FAILS else 0)
