#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2512 -- the smaller findings of audit R3, one block each.

R3-02-01 last login written to a literal table 850       R3-03-02 Health read foreign tables
R3-03-05 tab-count cache keys of a megabyte              R3-04-02 changes-since and hidden fields
R3-04-03 duplicate of a system table                     R3-05-02 field list without the way to the table
R3-05-03 view of another company in a convert            R3-08-02 AI marks on locked or foreign fields
R3-09-01 record PDF printed times in UTC                 R3-13-09 refused stage move logged without a company
and the login gate of a public form (a session of another company).
Offline. Run: python3 backend/scripts/test_t2512_reads.py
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

import asyncio   # noqa: E402
import datetime as dt   # noqa: E402
import json   # noqa: E402

from fastapi import HTTPException   # noqa: E402

TECH = {"tenant_id": "t", "user": {"roles": ["role1"], "role": "role1"}}


def code_of(fn, *a, **k):
    try:
        return 200, fn(*a, **k)
    except HTTPException as e:
        return e.status_code, e.detail


def _no(status, text="no"):
    def f(*a, **k):
        raise HTTPException(status_code=status, detail=text)
    return f


class Conn:
    """A connection whose cursor answers by the first matching word of the SQL."""
    def __init__(self, answers, log=None): self.answers, self.log = answers, log if log is not None else []
    def cursor(self): return self
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def commit(self): pass
    def rollback(self): pass
    def close(self): pass
    def execute(self, sql, params=None):
        self.log.append((sql, params))
        self.rows = next((r for word, r in self.answers if word in sql), [])
    def fetchall(self): return list(self.rows)
    def fetchone(self): return self.rows[0] if self.rows else None


def record_login():
    from backend import baserow_admin, tenant_users as TU
    sent = []
    baserow_admin._br_j = lambda path, *a, **k: sent.append(path)
    TU._pg_cursor = lambda: Conn([("SELECT", [(3,)])])
    TU.get_tenant = lambda t: {}
    TU._U_TBL_ID = 4242
    TU.record_login("a@b.c", "1.1.1.1", "t")
    check("last login goes to the configured users table", sent == ["/api/database/rows/table/4242/3/"], sent)


def health():
    import inspect
    from backend import health_scan as H, dependencies as D
    log = []
    H.pg_connect = lambda *a, **k: Conn([("database_table_", [(77,)]), ("FROM database_field", []), ("database_table", [(10,)])], log)
    D._get_index = lambda t: {"fields": {"field_5": [
        {"source": "layout", "table_id": tid, "table_name": "x", "label": "x", "kinds": ["Filter"], "locations": ["a"],
         "namespaces": ["draft", "live"]} for tid in (10, 666)]}}
    args = ("t", [1]) if len(inspect.signature(H._config_ref_issues).parameters) == 2 else ("t",)
    H._config_ref_issues(*args)
    lists = [(s, p) for s, p in log if "FROM database_table " in s]
    check("Health asks for the tables of this company only", lists and all("database_id = ANY" in s and p == ([1],) for s, p in lists), lists)
    check("Health never reads a table of another company", not any("database_table_666" in s for s, _p in log), [s for s, _ in log])


def tab_keys():
    from backend import router_aggregate as RA, sse
    for n in ("require_table_in_tenant", "require_table_reachable", "reject_blocked_filter_fields"):
        setattr(RA, n, lambda *a, **k: None)
    RA._perm_is_widget_accessible = lambda *a, **k: True
    RA._pg = lambda: Conn([("SELECT", [(1,)])])
    RA.field_catalog = lambda cur, tid, every=False: []
    RA._perm_field_blocked = RA._perm_hidden_cols = lambda *a, **k: set()
    RA.widget_config_filter_keys = lambda *a, **k: set()
    RA.scoped_where = lambda *a, **k: ("", [])
    sse.table_generation = lambda tid: 1
    keys = []
    real = RA._tab_count_cache.put
    RA._tab_count_cache.put = lambda k, v, *a: (keys.append(k), real(k, v, *a))
    body = lambda ids: {"pageId": "p", "widgetId": "w", "filters": {"a": "x" * 5000}, "scopeRowIds": ids}   # noqa: E731
    RA.tab_counts("10", body(list(range(1, 50001))), current=TECH)
    RA.tab_counts("10", body(list(range(1, 50000))), current=TECH)
    check("a cache key stays small whatever the scope and the filter", keys and max(len(repr(k)) for k in keys) < 1000,
          [len(repr(k)) for k in keys])
    check("CONTROL two scopes are two keys", len(set(keys)) == 2)


def changes():
    from backend import router_rawdata_usage as U
    now = dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc)
    U._require_schema_edit = U.require_table_in_tenant = lambda *a, **k: None
    U.field_catalog = lambda cur, tid, every=False: [(1, "Name", "text"), (2, "Salary", "number")]
    U._values_entered = lambda *a, **k: 3
    U.pg_connect = lambda *a, **k: Conn([("now()", [(now,)]), ("FILTER", [(1, 1)]), ("COUNT", [(5,)])])
    blocked = {"field_2"}
    U.blocked_cols_for_request = lambda cur, tid: set(blocked)
    ask = lambda f=None, since=None: json.loads(U.changes_since(10, since=since, fields=f, _user=TECH).body)   # noqa: E731
    out = ask()
    check("a hidden field is not in the field list", out["field_ids"] == [1], out)
    check("...and the answer says that there are some", out.get("hidden_fields") is True, out)
    since = "2026-12-21T00:00:00+00:00"
    check("a hidden field asked by id is 'cannot tell', not a count", ask("2", since)["rows_with_new_values"] is None, ask("2", since))
    check("CONTROL a visible field is counted", ask("1", since)["rows_with_new_values"] == 3)
    blocked.clear()
    out = ask("2", since)
    check("CONTROL nobody hidden: everything as before", out["field_ids"] == [1, 2] and out["rows_with_new_values"] == 3, out)


def duplicate_table():
    from backend import router_rawdata as R
    R._require_schema_edit = lambda *a, **k: None
    R.require_table_in_tenant = lambda *a, **k: None
    R.require_table_for_schema_edit = _no(404, "system table")
    R._br_j = _no(599, "reached Baserow")
    code, d = code_of(lambda: asyncio.run(R.duplicate_raw_table(10, _user=TECH)))
    check("a system table is refused before Baserow is asked", code == 404, (code, d))


def list_fields():
    from backend import baserow_rows_common as BRC, router_baserow_schema as S, table_reach as TR
    S.require_table_in_tenant = lambda *a, **k: None
    S._perm_hidden_cols = _no(599, "reached the fields")
    BRC._tr = TR
    TR.require_table_reachable = _no(403, "no way")
    code, d = code_of(S.list_fields, "20", current=TECH)
    check("field list of a table with no way to it -> 403", code == 403, (code, d))
    TR.require_table_reachable = lambda *a, **k: None
    code, d = code_of(S.list_fields, "20", current=TECH)
    check("CONTROL a reachable table goes on to its fields", code != 403, (code, d))


def convert():
    from backend import router_rawdata_convert as C, tenant_ids as TI
    reached = []
    C.require_table_in_tenant = lambda *a, **k: None
    C._br_j = lambda *a, **k: (reached.append(a), _no(599, "reached Baserow")())[1]
    TI.require_definition_refs = _no(404, "View not found")
    run = lambda **b: code_of(C._do_select_to_link, 10, 5, {"link_row_table_id": 20, **b}, TECH)   # noqa: E731
    code, d = run(link_row_limit_selection_view_id=99)
    check("a view of another company is refused before anything is read or saved", code == 404 and not reached, (code, d))
    code, d = run(link_row_limit_selection_view_id="x; drop")
    check("a view id that is not a number -> 422", code == 422, (code, d))
    code, d = code_of(C._do_select_to_link, 10, 5, {"link_row_table_id": "abc"}, TECH)
    check("a table id that is not a number -> 422", code == 422, (code, d))
    check("CONTROL without a view the conversion goes on", run()[0] == 599)


def ai_marks():
    from backend import ai_fill_guard as G, router_ai as AI
    AI.require_table_in_tenant = AI.require_row_access = lambda *a, **k: None
    log = []
    AI.pg_connect = lambda *a, **k: Conn([], log)
    AI.field_catalog = lambda cur, tid: [(7, "A", "text"), (8, "B", "text")]
    AI.unwritable_cols = G.unwritable_cols = lambda cur, tid, *a, **k: {"field_8"}
    ask = lambda f, op="set": code_of(AI.set_provenance, AI.ProvReq(tableId=10, rowId=1, fields=[f], op=op), current=TECH)[0]   # noqa: E731
    wrote = lambda: any("INSERT" in s or "DELETE" in s for s, _ in log)   # noqa: E731
    check("a mark on a field the role may not write -> 403", ask("field_8") == 403 and not wrote())
    check("...clearing it too", ask("field_8", "clear") == 403 and not wrote())
    check("a mark on a field of another table -> 404", ask("field_99") == 404 and not wrote())
    check("CONTROL a mark on a writable field is saved", ask("field_7") == 200 and wrote())


def pdf_zone():
    from backend import pdf_record as R
    opts = {"date_include_time": True, "date_format": "ISO", "date_time_format": "24"}

    def ctx(o):
        c = R._RecordCtx(10, 1, {"Start": "2026-12-22T09:30:00Z"}, {5: ("Start", "datefield")}, {}, None)
        c._dopts, c._nfmt, c._dur, c._dlabels, c._fmeta = {5: o}, {}, {}, {}, {}
        return c
    w = {"type": "field", "config": {"fieldId": "field_5"}}
    tok = R._PRINT_TZ.set("Europe/Warsaw")
    try:
        html = R._render_record_field(w, ctx(opts))
        check("a time in a record PDF is in the reader's zone", "10:30" in html, html[-160:])
        html = R._render_record_field(w, ctx({**opts, "date_force_timezone": "America/New_York"}))
        check("CONTROL the zone set on the field wins", "04:30" in html, html[-160:])
        html = R._render_record_field(w, ctx({**opts, "date_include_time": False}))
        check("CONTROL a date without a time does not move", "2026-12-22" in html, html[-160:])
        html = R._compose_text_widget({"type": "text", "config": {"content": "At {{field_5}}"}}, ctx(opts))
        check("a date inside a composed text too", "10:30" in str(html), str(html)[-200:])
    finally:
        R._PRINT_TZ.reset(tok)


def stage_audit():
    from backend import audit, validate as V
    rows = []
    audit.log_change = lambda action, tid, rid, ch, current=None, source=None: rows.append((action, current))
    schema = {"Etap": {"id": 1, "model": "singleselectfield", "option_labels": {1: "A", 2: "B"},
                       "transitions": [{"role": "role2", "from": "A", "to": "B"}]}}
    args = (Conn([("SELECT", [("A",)])]), 10, {"Etap": "B"}, schema, 1, ["role1"], False)
    try:
        V._transition_errors(*args, TECH)
    except TypeError:                 # the old signature
        V._transition_errors(*args)
    check("a refused stage move is logged with the person and the company", rows and rows[0][1] == TECH, rows)
    import inspect
    src = inspect.getsource(V.validate_write)
    check("without a login (public form) the company is still named", 'current or {"tenant_id": tenant_id}' in src)
    import re
    for f in ("router_baserow_write", "router_links", "router_timeline", "router_ai_fill", "ai_data_write"):
        text = open(os.path.join(ROOT, "backend", f + ".py"), encoding="utf-8").read()
        calls = [ln for ln in text.splitlines() if re.search(r"(?<!def )(?<!import )\bvalidate_write\(", ln) and "roles=" in ln]
        check(f"{f}: every checked write names who writes", calls and all("current=current" in c for c in calls), calls)


def login_gate():
    from backend import router_public_form as PF
    link = {"tenant_id": "t", "require_login": True}
    for who, want in (({"tenant_id": "t"}, 200), ({"tenant_id": "other"}, 401), ({}, 401), (None, 401)):
        PF._optional_user = lambda req, w=who: w
        check(f"public form with login, session {who} -> {want}", code_of(PF._login_gate, link, None)[0] == want)


for block in (record_login, health, tab_keys, changes, duplicate_table, list_fields, convert, ai_marks, pdf_zone, stage_audit, login_gate):
    attempt(block.__name__, block)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL  " + f)
sys.exit(1 if FAIL else 0)
