#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2673 -- every row write asks the same question about the records it links, and the
login column of the People table belongs to the owner and designers.

Offline: Postgres is a small fake that holds two tables, one link field and the stored
links; the write routes run for real and Baserow records what it was sent.
  python3 backend/scripts/test_link_check.py
"""
import contextlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import (people_map as PM, permissions_fields as PF, row_copy as RC,   # noqa: E402
                     router_baserow_write as W, table_reach as TR, validate as V)
from backend import link_targets as LT                  # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if extra is None else "  [%s]" % (extra,)))


JOBS, CLIENTS = 10, 20
FIELDS = [(1, "Name", "textfield"), (2, "Client", "linkrowfield"), (3, "Login", "emailfield"),
          (4, "Reviewer", "linkrowfield")]
ALIVE = {1, 2, 3, 4, 5}           # clients that exist
SEEN = {1, 2, 3}                  # ... that the row rule shows to role1
OFFERED = {1, 2}                  # ... that the picker offers
STORED = {(7, 2): {4}}            # record 7 already links client 4, out of role1's sight
LOGIN = {7: "anna@example.org"}
QUERIES, SENT = [], []


class Cur:
    rows = []

    def __enter__(self): return self
    def __exit__(self, *a): return False

    def execute(self, sql, params=None):
        QUERIES.append(sql)
        self.rows = []
        if "database_relation" in sql:
            self.rows = [(i,) for i in STORED.get((params[0], int(re.search(r"relation_(\d+)", sql)[1]) - 900), ())]
        elif '"field_3"' in sql:
            self.rows = [(LOGIN[params[0]],)] if params[0] in LOGIN else []
        elif "database_table_20" in sql:
            ids = set(params[0]) & ALIVE
            if "AND RULE" in sql:
                ids &= SEEN
            if "AND PICK" in sql:
                ids &= OFFERED
            self.rows = [(i,) for i in ids]

    def fetchall(self): return self.rows
    def fetchone(self): return self.rows[0] if self.rows else None


class Conn:
    def cursor(self): return Cur()
    def close(self): pass


LT.pg_connect = V.pg_connect = W._pg = Conn
LT.field_catalog = lambda cur, tid: FIELDS
LT.link_meta_many = lambda cur, ids: {f: (CLIENTS, 900 + f, None, True) for f in ids}
LT.row_scope_id_clause = lambda cur, tid, cu: ("", []) if TR.unrestricted(cu) else (" AND RULE", [])
SCOPE_CALLS = []


def _scope(cur, cu, tid, fid, **kw):
    SCOPE_CALLS.append(kw)
    return CLIENTS, 1, " AND PICK", []


LT._picker_scope = _scope
V._load_schema = lambda cur, tid, tenant=None: {
    n: {"id": i, "model": m, "primary": i == 1, "required": False, "link_target": CLIENTS if m == "linkrowfield" else None}
    for i, n, m in FIELDS}
V.is_machine_rows = lambda *a: False
V.locked_value_titles = lambda *a: set()
V._transition_errors = lambda *a, **k: {}
import backend.timer_person as TP                       # noqa: E402
TP._named = lambda tenant: ({}, False)

MAP = {"tableId": JOBS, "emailField": "field_3"}
PM.identity_map = lambda tenant: MAP
WORKER = {"tenant_id": "t", "session": {"login": "w@x"}, "user": {"roles": ["role1"], "role": "role1"}}
OWNER = {"tenant_id": "t", "session": {"login": "o@x"}, "user": {"roles": ["owner"], "role": "owner"}}
TR.unrestricted = LT.unrestricted = RC.unrestricted = lambda cu: bool(cu) and cu["user"]["role"] == "owner"
PF._field_meta_fields = lambda t, tenant=None: {}
PF.gate_roles = lambda cu: {"owner"} if cu is OWNER else {"role1"}

for name in ("require_table_in_tenant", "_require_table_reach", "_require_widget_access", "_require_widget_op",
             "_require_rows_in_scope", "_refuse_unknown_keys", "_reject_hidden_write", "_bulk_guard", "_make_room",
             "log_change", "_ai_prov_clear", "_apply_create_defaults"):
    setattr(W, name, lambda *a, **k: None)
W._perm_gate_roles = lambda cu: {"role1"}
W._schema_maps = lambda tid: ({n: "x" for _i, n, _m in FIELDS}, {i: n for i, n, _m in FIELDS})
W._field_title_to_col = lambda tid: {n: "field_%d" % i for i, n, _m in FIELDS}
W._strip_blocked_row = lambda cu, tid, row, p, w: row
W._pg_rows_raw = lambda tid, ids: {}
W._exact.with_junctions = lambda tid, norm, olds, t2c, cu: olds
W._bulk_patch_after_hooks = lambda *a, **k: None
W.heavy_write_slot = lambda *a, **k: contextlib.nullcontext()
W._orders_rows = W._imports_links = lambda *a, **k: False
SOURCE = {"id": 7, "Name": "a job", "Client": [{"id": 1, "value": "A"}, {"id": 4, "value": "D"}], "Login": ""}
W._br_read = lambda path: ([{"id": i, "name": n, "type": "link_row" if m == "linkrowfield" else "text"} for i, n, m in FIELDS]
                           if "/fields/" in path else dict(SOURCE))


from backend import notify_assignee, router_ai_fill     # noqa: E402
notify_assignee.notify_assignment_changes = lambda *a, **k: None      # side jobs, each with a database of its own
router_ai_fill.spawn_recompute = router_ai_fill.spawn_recompute_many = lambda *a, **k: None
from backend import router_baserow as RB                # noqa: E402
RB.get_table_data = lambda **k: type("R", (), {"body": '{"list": []}'})()


def _baserow(cu, url, method, body=None, timeout=None):
    SENT.append(body)
    if "batch" in url:
        return {"items": [{"id": 100 + i, **x} for i, x in enumerate(body["items"])]}
    return {"id": 7, **(body or {})}


W._br_as_user = _baserow
W._bulk._br_as_user = _baserow


def run(fn, *a, **k):
    SENT.clear()
    QUERIES.clear()
    SCOPE_CALLS.clear()
    try:
        return 200, fn(*a, **k)
    except HTTPException as e:
        return e.status_code, e.detail


def update(body, who=WORKER, **k): return run(W.update_row_core, JOBS, 7, body, who, **k)
def create(body, who=WORKER, **k): return run(W.create_row_core, JOBS, body, who, **k)
def bulk(items, who=WORKER):
    return run(W.bulk_patch_table_rows, str(JOBS), {"items": items}, None, None, None, who)
def rows(items, who=WORKER): return run(W._run_bulk_create, JOBS, items, who)


def refused(got, title="Client"):
    st, d = got
    return st == 422 and (d.get("errors") or d).get(title, {}).get("code") == "linked_not_found" and not SENT


# ── ordinary use ─────────────────────────────────────────────────────────────
check("update: an offered record is linked", update({"Client": [1, 2]})[0] == 200 and SENT == [{"Client": [1, 2]}], SENT)
check("update: a record with an old link is saved again", update({"Client": [4]})[0] == 200 and SENT == [{"Client": [4]}], SENT)
check("update: an old link stays when a new one is added", update({"Client": [4, 1]})[0] == 200 and SENT == [{"Client": [4, 1]}], SENT)
check("update: the panel's own shape", update({"Client": [{"id": 1, "value": "A"}]})[0] == 200 and SENT == [{"Client": [1]}], SENT)
check("update: a number as text, and one bare number", update({"Client": ["2"], "Reviewer": 1})[0] == 200
      and SENT == [{"Client": [2], "Reviewer": [1]}], SENT)
check("update: a link is emptied", update({"Client": []})[0] == 200 and SENT == [{"Client": []}], SENT)
check("update: without a link nothing is asked", update({"Name": "x"})[0] == 200
      and not any("table_20" in q or "relation" in q for q in QUERIES), QUERIES)
check("create: an offered record", create({"Name": "n", "Client": [1]})[0] == 200 and len(SENT) == 1)
check("bulk edit: offered records", bulk([{"id": 7, "Client": [1]}, {"id": 8, "Client": [2]}])[0] == 200 and len(SENT) == 1)
check("owner: any record that exists", update({"Client": [5]}, OWNER)[0] == 200 and create({"Name": "n", "Client": [5]}, OWNER)[0] == 200)

# ── the same answer on every way in ──────────────────────────────────────────
for what, rid in (("out of the role's sight", 5), ("not offered by the picker", 3), ("not there", 99)):
    check("update: a record %s" % what, refused(update({"Client": [1, rid]})))
    check("create: a record %s" % what, refused(create({"Name": "n", "Client": [rid]})))
    check("bulk edit: a record %s" % what, refused(bulk([{"id": 7, "Client": [1]}, {"id": 8, "Client": [rid]}])))
    st, (created, failures, _s, _u) = rows([{"Name": "a", "Client": [1]}, {"Name": "b", "Client": [rid]}])
    check("import: a record %s is that row's failure" % what, len(created) == 1 and [f["index"] for f in failures] == [1], failures)
check("bulk edit: record 8 has no old link to 4", refused(bulk([{"id": 8, "Client": [4]}])))
check("owner: a record that does not exist", refused(update({"Client": [99]}, OWNER)))

for bad in (["Smith"], "Smith", [{"value": "Smith"}], [True], [1.5], [{"id": "abc"}], [1, "Smith"]):
    check("a link names records by number: %r" % (bad,), refused(update({"Client": bad}, OWNER)), SENT)

# ── values of the server ─────────────────────────────────────────────────────
check("a stored setting is written as it is", update({"Client": [5]}, links=LT.SERVER)[0] == 200)
check("a public form: its author answers", create({"Name": "n", "Client": [5]}, write_gate=lambda *a: None)[0] == 200)
W._apply_create_defaults = lambda tid, tenant, payload, names: payload.setdefault("Client", [5])
check("a default of the table", create({"Name": "n"})[0] == 200 and SENT[0]["Client"] == [5], SENT)
W._apply_create_defaults = lambda *a, **k: None


def field(fid, **cfg): return {"type": "field", "config": {"fieldId": "field_%d" % fid, **cfg}}


form = lambda w, own=(): LT.LinkCheck.for_form(WORKER, JOBS, "fm", w, True, own)   # noqa: E731
check("form: a locked value", create({"Name": "n", "Client": [5]}, links=form({"a": field(2, locked=True)}))[0] == 200)
check("form: the parent record or the signed-in person", create({"Name": "n", "Client": [5]}, links=form({"a": field(2)}, {"Client"}))[0] == 200)
check("form: a field filled in by hand", refused(create({"Name": "n", "Client": [5]}, links=form({"a": field(2)}))))
check("form: a person field filled in by hand", refused(create({"Name": "n", "Client": [5]}, links=form(
    {"a": field(2, locked=True, defaultMode="dynamic", dynamicSource="currentUser")}))))
create({"Name": "n", "Client": [1]}, links=form({"a": field(2)}))
check("form: the form's own picker filter is asked, with what is being saved", SCOPE_CALLS and SCOPE_CALLS[0]["formId"] == "fm"
      and SCOPE_CALLS[0]["recordWidgetId"] == "a" and SCOPE_CALLS[0]["draft"] == 1
      and SCOPE_CALLS[0]["ctx"] == {"field_1": "n", "field_2": '[{"id": 1}]'}, SCOPE_CALLS)

# ── a copy ───────────────────────────────────────────────────────────────────
dup = lambda who: run(W.duplicate_table_row, str(JOBS), 7, None, None, None, who)   # noqa: E731
check("copy: links the person sees", dup(WORKER)[0] == 200 and SENT[0]["Client"] == [1], SENT)
check("copy: the owner copies all", dup(OWNER)[0] == 200 and SENT[0]["Client"] == [1, 4], SENT)
st, (out, errs, ids, _s) = run(W._run_bulk_duplicate, JOBS, [7], WORKER, rules=RC.CopyRules())
check("copy of many: the same", not errs and SENT[0]["items"][0]["Client"] == [1], (errs, SENT))

# ── 200 records ask a handful of questions ───────────────────────────────────
bulk([{"id": i, "Client": [1]} for i in range(100, 300)])
asked = [q for q in QUERIES if "AND RULE" in q or "relation" in q]
check("200 records with one target: one look", len(asked) <= 2 and len(SCOPE_CALLS) == 1, (len(asked), len(SCOPE_CALLS)))

# ── the login column of the People table ─────────────────────────────────────
ro = lambda got: got[0] == 422 and got[1].get("Login", {}).get("code") == "read_only" and not SENT   # noqa: E731
check("login: a worker does not change it", ro(update({"Login": "boss@example.org"})))
check("login: a worker does not empty it", ro(update({"Login": ""})))
check("login: a worker does not set it on a new record", ro(create({"Name": "n", "Login": "boss@example.org"})))
check("login: bulk edit", bulk([{"id": 7, "Login": "boss@example.org"}])[0] == 422 and not SENT)
check("login: import", rows([{"Name": "n", "Login": "boss@example.org"}])[1][0] == [])
check("login: nobody signed in", "Login" in V.validate_write(JOBS, {"Name": "n", "Login": "b@example.org"}, "t"))
check("login: the same value again", update({"Name": "x", "Login": "anna@example.org"})[0] == 200)
check("login: a new record without it", create({"Name": "n", "Login": ""})[0] == 200)
check("login: the owner", update({"Login": "boss@example.org"}, OWNER)[0] == 200 and create({"Name": "n", "Login": "b@example.org"}, OWNER)[0] == 200)
check("login: read-only for the role, like any such field", PF.edit_blocked_cols_for_request(WORKER, JOBS) == {"field_3"}
      and PF.edit_blocked_cols_for_request(OWNER, JOBS) == set() and PF.edit_blocked_cols_for_request(WORKER, 11) == set())
MAP = {}
check("login: no People table, an ordinary column", update({"Login": "boss@example.org"})[0] == 200)

# ── who is who, after a write ────────────────────────────────────────────────
from backend import baserow_client as BC                # noqa: E402
PM._cache.put(("t", "anna@example.org", 10), ("found", 7))
PM._cache.put(("u", "jan@example.org", 11), ("found", 3))
BC._acting_login, BC.baserow_identity.get_token = (lambda cu: "w@x"), (lambda *a: "tok")
BC._br_user_write = lambda *a, **k: {}
BC._br_as_user(WORKER, "/api/database/rows/table/12/5/?user_field_names=true", "PATCH", {})
check("people: another table leaves the answers alone", len(PM._cache) == 2)
BC._br_as_user(WORKER, "/api/database/rows/table/10/batch/?user_field_names=true", "PATCH", {})
check("people: a write to the table looks people up again", PM._cache.get(("t", "anna@example.org", 10)) is None
      and PM._cache.get(("u", "jan@example.org", 11)) is not None)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
