#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2604_file_cell_owner.py -- T2604: a file cell takes only
files this workspace may read.

Two workspaces (A, B) on one fake database and one fake upstream. A row write is
accepted for a stored name that is already in the cell, that the workspace owns,
or that sits in a record the person can read; anything else is refused before the
upstream call, so nothing is stored and nothing is signed. A check that cannot be
made refuses as well.

    python3 backend/scripts/test_t2604_file_cell_owner.py
"""
import json
import os
import re
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("FILE_TOKEN_KEY", "test-key-t2604")
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from fastapi import HTTPException
    from backend import file_cell_guard as G, file_tokens as FT, validate as V
    from backend import router_baserow_write as W, router_public_form as R
    from backend import permissions_fields, row_scope, table_reach, tenant_context, tenant_manager
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_t2604_file_cell_owner", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

# ── the fake world ───────────────────────────────────────────────────────────
OWN_A   = 'aaaaaaaaaaaa_own.pdf'        # uploaded by A, in no record yet
OLD_A   = 'aaaaaaaaaaaa_old.pdf'        # in A's cell, came in before the ledger
OPEN_A  = 'aaaaaaaaaaaa_open.pdf'       # in another table of A the person reads
ROW_A   = 'aaaaaaaaaaaa_rowrule.pdf'    # in a row of A outside the person's row rule
FIELD_A = 'aaaaaaaaaaaa_field.pdf'      # in a field of A hidden from the role
TABLE_A = 'aaaaaaaaaaaa_table.pdf'      # in a table of A no page of the role shows
ONLY_B  = 'bbbbbbbbbbbb_only.pdf'       # uploaded by B, in B's record
FORM_A  = 'aaaaaaaaaaaa_form.pdf'       # uploaded through public link 7 of A
COPY_A  = 'aaaaaaaaaaaa_copy.pdf'       # made by the server for a duplicate

def f(*names): return [{"name": n, "visible_name": n} for n in names]

# table -> {row id: {field id: cell}}; tables 10-13 are A's (app 1), 20 is B's (app 2)
DB = {
    10: {1: {100: f(OLD_A)}, 2: {100: []}},
    11: {1: {110: f(OPEN_A), 111: f(FIELD_A)}, 2: {110: f(ROW_A)}},
    12: {1: {120: f(TABLE_A)}},
    20: {1: {200: f(ONLY_B)}},
}
APPS = {'A': [1], 'B': [2]}
TABLE_APP = {10: 1, 11: 1, 12: 1, 20: 2}
LEDGER = {'A': {OWN_A}, 'B': {ONLY_B}}
PUBLIC = {'7': {FORM_A}}
SCHEMA = {t: {"Files": {"id": 100 if t == 10 else 200, "model": "filefield"},
              "Name": {"id": 1, "model": "textfield"}} for t in (10, 20)}
STATE = {"ledger_down": False, "scan_down": False}
UPSTREAM, MINTED, KEPT = [], [], []

class Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None):
        self.rows = []
        m = re.match(r'SELECT ((?:"field_\d+"(?:, )?)+) FROM "database_table_(\d+)" WHERE id = %s', sql)
        if m:
            fids = [int(x) for x in re.findall(r'field_(\d+)', m.group(1))]
            row = DB[int(m.group(2))].get(params[0])
            self.rows = [tuple(json.dumps(row.get(i, [])) for i in fids)] if row else []
            return
        if "ct.model = 'filefield'" in sql:
            if STATE["scan_down"]:
                raise RuntimeError("database down")
            self.rows = sorted((t, fid) for t, rows in DB.items() if TABLE_APP[t] in params[0]
                               for fid in {k for r in rows.values() for k in r})
            return
        m = re.match(r'SELECT id, (.+) FROM "database_table_(\d+)" WHERE NOT trashed AND', sql)
        if m:
            fids = [int(x) for x in re.findall(r'field_(\d+)', m.group(1))]
            wanted = {json.loads(p)[0]["name"] for p in params}
            for rid, row in DB[int(m.group(2))].items():
                cells = [row.get(i, []) for i in fids]
                if any(x["name"] in wanted for c in cells for x in c):
                    self.rows.append((rid,) + tuple(cells))
            return
        raise AssertionError("unexpected SQL: " + sql)
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return list(self.rows)
class Conn:
    def cursor(self): return Cur()
    def close(self): pass

V.pg_connect = lambda *a, **k: Conn()
V._load_schema = lambda cur, tid, tenant=None: SCHEMA[tid]
V.is_machine_rows = lambda *a: False
V.locked_value_titles = lambda *a: set()
V._transition_errors = lambda *a: {}

def _owned(tenant, names):
    if STATE["ledger_down"]:
        raise RuntimeError("database down")
    return set(names) & LEDGER.get(str(tenant), set())
FT.owned_names = _owned
FT.register = lambda tenant, names, source: KEPT.append((tenant, set(names), source))
_mint = FT.mint
FT.mint = lambda name, tenant, ttl=None: (MINTED.append((name, tenant)), _mint(name, tenant, ttl))[1]
G.public_upload_names = lambda link, names: set(names) & PUBLIC.get(str(link), set())
tenant_manager.tenant_app_ids = lambda tenant: APPS.get(tenant, [])

def _in_tenant(tid, tenant):
    if TABLE_APP.get(int(tid)) not in APPS.get(tenant, []):
        raise HTTPException(404, "Table not found")
tenant_context.require_table_in_tenant = _in_tenant
def _reach(current, tid):
    if current.get("role") == "tech" and int(tid) == 12:
        raise HTTPException(403, "This table is not available for your role")
table_reach.require_table_reachable = _reach
permissions_fields.blocked_cols_for_request = lambda current, tid: (
    {"field_111"} if current.get("role") == "tech" and int(tid) == 11 else set())
row_scope.row_scope_ids = lambda tid, current: (
    {1} if current.get("role") == "tech" and int(tid) == 11 else None)

OWNER = {"tenant_id": "A", "role": "owner", "session": {"login": "o@a"}}
TECH  = {"tenant_id": "A", "role": "tech", "session": {"login": "t@a"}}

def judge(current, value, row=1, tid=10, tenant="A"):
    """validate_write for one file cell -> the error code, 'ok', or the HTTP status."""
    try:
        errs = V.validate_write(tid, {"Files": value}, tenant, row, roles=None, current=current)
    except HTTPException as e:
        return e.status_code
    return (errs.get("Files") or {}).get("code", "ok") if errs else "ok"

# ── the rule, through validate_write ─────────────────────────────────────────
ok("a file just uploaded by this workspace is accepted", judge(OWNER, f(OWN_A)) == "ok")
ok("a file already in the cell stays, another is added", judge(OWNER, f(OLD_A, OWN_A)) == "ok")
ok("an older file not in the ledger: kept, reordered", judge(TECH, f(OLD_A)) == "ok")
ok("a file of a record the person can read is accepted", judge(TECH, f(OPEN_A)) == "ok")
ok("a file only another workspace owns is refused", judge(OWNER, f(ONLY_B)) == G.CODE)
ok("...also next to accepted files", judge(OWNER, f(OLD_A, OWN_A, ONLY_B)) == G.CODE)
ok("...also on a new row", judge(OWNER, f(ONLY_B), row=None) == G.CODE)
ok("a name no upload produced is refused", judge(OWNER, f("zzzzzzzzzzzz_none.pdf")) == G.CODE)
ok("a file in a row outside the person's row rule is refused", judge(TECH, f(ROW_A)) == G.CODE)
ok("a file in a field hidden from the role is refused", judge(TECH, f(FIELD_A)) == G.CODE)
ok("a file in a table the role has no way to is refused", judge(TECH, f(TABLE_A)) == G.CODE)
ok("the owner reads all of these", all(judge(OWNER, f(n)) == "ok" for n in (ROW_A, FIELD_A, TABLE_A)))
ok("the other workspace keeps its own file", judge({"tenant_id": "B", "role": "owner"}, f(ONLY_B), tid=20, tenant="B") == "ok")
ok("no person and no public link: only what the cell holds",
   judge(None, f(OLD_A)) == "ok" and judge(None, f(OWN_A)) == G.CODE)
ok("an empty cell and a cleared cell pass", judge(TECH, []) == "ok" and judge(TECH, None) == "ok")

STATE["ledger_down"] = True
ok("ownership cannot be read: refused (503), not let through", judge(OWNER, f(OWN_A)) == 503)
ok("...a file already in the cell needs no ledger", judge(OWNER, f(OLD_A)) == "ok")
STATE["ledger_down"] = False
STATE["scan_down"] = True
ok("records cannot be read: refused (503)", judge(TECH, f(OPEN_A)) == 503)
STATE["scan_down"] = False

KEPT.clear()
judge(OWNER, [])
ok("a file taken out of a cell stays this workspace's (undo)", KEPT == [("A", {OLD_A}, "cell")], KEPT)
KEPT.clear()
judge(OWNER, f(ONLY_B))
ok("a refused write records nothing", KEPT == [])

# ── a public form ────────────────────────────────────────────────────────────
def public(link, value, row=1):
    tok = G.public_scope(link)
    try:
        return judge(None, value, row=row)
    finally:
        G.public_scope_end(tok)
ok("public form: a file uploaded through this link is accepted", public(7, f(FORM_A), row=None) == "ok")
ok("public form: a file already in the cell stays", public(7, f(OLD_A, FORM_A)) == "ok")
ok("public form: a file of the workspace not uploaded through the link is refused", public(7, f(OWN_A)) == G.CODE)
ok("public form: a file uploaded through another link is refused", public(8, f(FORM_A)) == G.CODE)
ok("public form: another workspace's file is refused", public(7, f(ONLY_B)) == G.CODE)
tok = G.public_scope(7)
ok("public form: the stand-in user of the write lends no rights", judge(OWNER, f(OWN_A)) == G.CODE)
G.public_scope_end(tok)
ok("...and the scope ends with the request", judge(OWNER, f(OWN_A)) == "ok")

# ── a copy the server made ───────────────────────────────────────────────────
ok("a new stored name nobody recorded is refused", judge(TECH, f(COPY_A), row=None) == G.CODE)
G.trust_server_copy({"name": COPY_A})
ok("the server's own copy for a duplicate is accepted", judge(TECH, f(COPY_A), row=None) == "ok")
G._server_made.set(None)

# ── the routes: refused before the upstream call, nothing signed ─────────────
def _upstream(current, path, method, body=None, timeout=None):
    UPSTREAM.append((method, path))
    SENT.append(body)
    if "/batch/" in path:
        return {"items": [dict(i) for i in body["items"]]}
    return {"id": 9, **(body or {})}
SENT = []
W._br_as_user = _upstream
for name in ("_refuse_unknown_keys", "_reject_hidden_write", "_require_rows_in_scope", "_require_table_reach",
             "_require_widget_access", "_bulk_guard", "_require_widget_op", "require_table_in_tenant",
             "_apply_create_defaults", "_make_room", "log_change", "log_changes_bulk", "_bulk_patch_after_hooks"):
    setattr(W, name, lambda *a, **k: None)
W._orders_rows = lambda *a, **k: False
W._schema_maps = lambda tid: ({"Files": "file", "Name": "text"}, {100: "Files", 1: "Name"})
W._field_title_to_col = lambda tid: {"Files": "field_100", "Name": "field_1"}
W._pg_rows_raw = lambda tid, ids: {}
W._exact.with_junctions = lambda tid, norm, olds, t2c, current: olds
W._strip_blocked_row = lambda current, tid, data, *a: FT.enrich_files(data, current.get("tenant_id"))
import backend.router_baserow as RB   # noqa: E402
class _Old:
    body = json.dumps({"list": [{}]})
RB.get_table_data = lambda **k: _Old()

def route(fn):
    UPSTREAM.clear(); MINTED.clear()
    try:
        out = fn()
        return 200, out
    except HTTPException as e:
        return e.status_code, e.detail
def clean(): return not UPSTREAM and not any(n == ONLY_B for n, _t in MINTED)

st, det = route(lambda: W.update_row_core(10, 1, {"Files": f(OLD_A, ONLY_B)}, OWNER))
ok("row update: 422, no upstream call, no signature", st == 422 and det["Files"]["code"] == G.CODE and clean(), (st, det, UPSTREAM))
st, det = route(lambda: W.create_row_core(10, {"Name": "x", "Files": f(ONLY_B)}, OWNER))
ok("row create: 422, no upstream call, no signature", st == 422 and clean(), (st, det, UPSTREAM))
st, det = route(lambda: W.bulk_patch_table_rows("10", {"items": [{"id": 2, "Files": f(OWN_A)}, {"id": 1, "Files": f(ONLY_B)}]},
                                                None, None, None, OWNER))
ok("bulk edit: 422 naming the row, nothing written for any row", st == 422 and det.get("row") == 1 and clean(), (st, det, UPSTREAM))
tok = G.public_scope(7)
st, det = route(lambda: W.create_row_core(10, {"Files": f(ONLY_B)}, OWNER, skip_edit_roles=True,
                                          write_gate=lambda t, keys: None))
ok("public form create: 422, no upstream call, no signature", st == 422 and clean(), (st, det, UPSTREAM))
st, det = route(lambda: R.validate_write(10, {"Files": f(ONLY_B)}, "A", 1, roles=None))
ok("public form update: refused by the same rule", st == 200 and det["Files"]["code"] == G.CODE and clean(), (st, det))
G.public_scope_end(tok)

st, out = route(lambda: W.update_row_core(10, 1, {"Files": f(OLD_A, OWN_A)}, OWNER))
ok("upload then save: written upstream and signed for this workspace",
   st == 200 and len(UPSTREAM) == 1 and all(x.get("sig") for x in out["Files"])
   and {t for _n, t in MINTED} == {"A"}, (st, out, UPSTREAM))
st, out = route(lambda: W.create_row_core(10, {"Files": f(OWN_A)}, OWNER))
ok("create with a fresh upload: written upstream", st == 200 and len(UPSTREAM) == 1, (st, out))
st, out = route(lambda: W.bulk_patch_table_rows("10", {"items": [{"id": 2, "Files": f(OWN_A)}, {"id": 1, "Files": []}]},
                                                None, None, None, OWNER))
ok("bulk edit with own files: written upstream", st == 200 and len(UPSTREAM) == 1, (st, UPSTREAM))

# ── every form a file value may be written in ────────────────────────────────
# The database service reads a file cell as a list of {name}, a list of bare
# names, or one text of names separated by commas. Each form is judged by the
# same rule and sent on as the list of {name}; anything else is refused.
def _names_sent():
    body = SENT[-1]
    row = body["items"][-1] if "items" in body else body
    return [x.get("name") if isinstance(x, dict) else x for x in row["Files"]], all(isinstance(x, dict) for x in row["Files"])
FORMS = [
    ("text with one name",  lambda n: n,                          lambda n: [n]),
    ("text with two names", lambda n: OLD_A + ", " + n,           lambda n: [OLD_A, n]),
    ("list of names",       lambda n: [OLD_A, n],                 lambda n: [OLD_A, n]),
    ("mixed list",          lambda n: [{"name": OLD_A}, n],       lambda n: [OLD_A, n]),
]
WAYS = [
    ("row update", lambda v: W.update_row_core(10, 1, {"Files": v}, OWNER)),
    ("row create", lambda v: W.create_row_core(10, {"Name": "x", "Files": v}, OWNER)),
    ("bulk edit",  lambda v: W.bulk_patch_table_rows("10", {"items": [{"id": 1, "Files": v}]}, None, None, None, OWNER)),
]
for form, make, want in FORMS:
    for way, call in WAYS:
        SENT.clear()
        st, det = route(lambda: call(make(ONLY_B)))
        ok("%s, %s, a file of another workspace: 422, no upstream call" % (form, way), st == 422 and clean(), (st, det, UPSTREAM))
        st, out = route(lambda: call(make(OWN_A)))
        ok("%s, %s, an own file: written as the list form" % (form, way),
           st == 200 and len(UPSTREAM) == 1 and _names_sent() == (want(OWN_A), True), (st, SENT[-1:] ))
    tok = G.public_scope(7)
    st, det = route(lambda: W.create_row_core(10, {"Files": make(OWN_A)}, OWNER, skip_edit_roles=True, write_gate=lambda t, keys: None))
    ok("%s, public form, a file not uploaded through the link: 422, no upstream call" % form, st == 422 and clean(), (st, det))
    good = {"Files": make(FORM_A)}   # on the record of an update link, where the older file already is
    ok("%s, public form, a file uploaded through the link: accepted, in the list form" % form,
       not R.validate_write(10, good, "A", 1, roles=None) and [x["name"] for x in good["Files"]] == want(FORM_A), good)
    upd = {"Files": make(OWN_A)}
    ok("%s, public form update: refused by the same rule" % form, (R.validate_write(10, upd, "A", 1, roles=None).get("Files") or {}).get("code") == G.CODE)
    G.public_scope_end(tok)
for label, bad in (("an object instead of a list", {"name": OWN_A}), ("a number", 5), ("a list with a number", [OWN_A, 5]),
                   ("a list item without a name", [{"visible_name": "x"}]), ("a list item with an empty name", [""]),
                   ("a list item whose name is not text", [{"name": [OWN_A]}]), ("true", True)):
    for way, call in WAYS:
        st, det = route(lambda: call(bad))
        ok("%s, %s: 422, no upstream call" % (label, way), st == 422 and clean(), (st, det, UPSTREAM))
ok("a quoted name with a comma is one name", G.as_written('"a,b.pdf", c.pdf') == ([{"name": "a,b.pdf"}, {"name": "c.pdf"}], True))
ok("an empty text clears the cell", G.as_written("") == ([], True) and judge(TECH, "") == "ok")

# ── both ways into a public write name the link first ────────────────────────
from backend import public_link_author as PLA   # noqa: E402
import contextvars   # noqa: E402
def _scope_after(fn):
    def run():
        try:
            fn()
        except HTTPException as e:   # a refusal further down; only the scope matters here
            print("  (refused %s)" % e.status_code)
        return G._public_link.get()
    return contextvars.copy_context().run(run)
PLA.log_refused_save = lambda link, exc: None
PLA.author_principal = lambda link: OWNER
table_reach.hidden_for = lambda current: set()
table_reach.unrestricted = lambda current: True
ok("public create: the author gate names the link", _scope_after(lambda: PLA.author_write_gate({"id": 7})) == "7")
import backend.tenant_users as TU   # noqa: E402
TU.get_tenant_user = lambda email, tenant: {"active": True, "role": "owner"}
ok("public update: the author wall names the link",
   _scope_after(lambda: PLA.update_author_wall({"id": 8, "created_by": "o@a", "tenant_id": "A", "table_id": 10,
                                                "editable_fields": [], "context_fields": []}, None, "gone")) == "8")
ok("...and a request that is not a public submit has no link", G._public_link.get() is None)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
