#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- ids and search text that come from a client.

The payload that started it: GET /api/baserow/tables/{mine}/links/{link field of
ANOTHER workspace}/options listed that workspace's records to any signed-in user.
Also: % and _ in a search box are text, and the check that keeps it that way.
    python3 backend/scripts/test_tenant_ids.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "backend", "scripts"))

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import filter_patterns as FP
    from backend import link_scope as LS
    from backend import router_links as RL
    from backend import tenant_ids as TI
    import check_security_helpers as CH
except ImportError as e:
    skip_import("test_tenant_ids", e)

FAILS = []


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def status(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return 200
    except HTTPException as exc:
        return exc.status_code


MINE, THEIRS = 10, 900                       # tables
FIELDS = {101: MINE, 901: THEIRS}            # link fields -> their table
OWNER = {"tenant_id": "mine", "session": {"login": "o@x"}, "user": {"roles": ["owner"]}}


class Cur:
    """Knows database_field only. Anything else asked of it means a gate was passed."""
    def execute(self, sql, params=()):
        if "FROM database_field WHERE id" not in sql:
            raise AssertionError("the query behind the gate ran: " + sql[:60])
        self.row = (FIELDS[params[0]],) if params[0] in FIELDS else None

    def fetchone(self):
        return self.row


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass


def only_mine(table_id, tenant_id):
    if int(table_id) != MINE:
        raise HTTPException(404, "Table not found")


TI.pg_connect = lambda *a, **k: Conn()
TI.require_table_in_tenant = only_mine

print("1. field ids")
check("own field", TI.require_field_in_table("field_101", MINE), 101)
check("a field of another table", status(TI.require_field_in_table, 901, MINE), 404)
check("an unknown field", status(TI.require_field_in_table, 5, MINE), 404)
for junk in ("", None, "field_", "1 OR 1=1", "-1", "9" * 30, "²"):
    check("not a field id: %r" % (junk,), status(TI.require_field_in_table, junk, MINE), 404)
check("field alone, own", TI.require_field_in_tenant("101", "mine"), MINE)
check("field alone, another workspace", status(TI.require_field_in_tenant, 901, "mine"), 404)
check("tables, one foreign", status(TI.require_tables_in_tenant, [MINE, THEIRS], "mine"), 404)
check("tables, own", TI.require_tables_in_tenant([str(MINE), str(MINE)], "mine"), [MINE])
check("row ids", TI.row_ids(["1", 2, "x", None], 10), [1, 2])
check("row ids above the limit", status(TI.row_ids, list(range(11)), 10), 422)
check("row ids not a list", status(TI.row_ids, {"a": 1}, 10), 422)

print("2. the link routes refuse a link field of another table (owner: no role rule helps)")
check("picker scope", status(LS.link_candidate_scope, Cur(), OWNER, MINE, 901), 404)
for name in ("require_table_in_tenant", "require_table_reachable", "_require_rows_in_scope"):
    setattr(RL, name, lambda *a, **k: None)
RL._perm_is_widget_accessible = lambda *a: True
RL._br_read = RL._br_as_user = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Baserow was called"))
m = str(MINE)
check("link-children", status(RL.link_children, m, {"rowId": 1, "linkFieldId": "field_901"}, OWNER), 404)
check("link-children-count", status(RL.link_children_count, m, {"rowIds": [1], "linkFieldId": 901}, OWNER), 404)
check("add link", status(RL.add_link, m, "901", 1, {"targetId": 1}, None, None, None, OWNER), 404)
check("remove link", status(RL.remove_link, m, "901", 1, {"targetId": 1}, None, None, None, OWNER), 404)
check("batch links", status(RL.batch_links, m, "field_901", 1, {"add": [1]}, None, None, None, OWNER), 404)

print("3. search text")
check("% and _ are text", FP.contains("50%_a\\"), "%50\\%\\_a\\\\%")
check("a lone % does not match everything", FP.contains("%%"), "%\\%\\%%")
check("cut, trimmed, no NUL", FP.search_text("  a\x00b" + "x" * 500), "ab" + "x" * 198)
check("nothing typed", FP.search_text(None), "")

print("4. the check catches a bypass")
BAD = '''
@router.get("/t/{table_id}/f/{field_id}")
def r(table_id, field_id, q):
    """an example in prose: f'%{q}%'"""
    cur.execute("x ILIKE %s", (f'%{q}%',))     # not '%' + q
@router.post("/t/{table_id}/k")
def body_one(table_id, body):
    return body.get("linkFieldId")
@router.get("/f/{field_id}")
def by_field(field_id):
    require_table_in_tenant(look_up(field_id), 1)
'''
got = CH.scan({"backend/router_x.py": BAD})
check("hand-made pattern, once", len(got.get(("like_pattern", "router_x.py"), [])), 1)
check("field never checked", [t.split()[0] for _l, t in got.get(("field_scope", "router_x.py"), [])], ["r", "body_one"])
check("one more than listed fails", CH.judge({("a", "f"): [1, 2]}, {("a", "f"): 1}), [("new", "a", "f", 2, 1)])
check("a converted one must leave the list", CH.judge({}, {("a", "f"): 1}), [("stale", "a", "f", 0, 1)])

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
