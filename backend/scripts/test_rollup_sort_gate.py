#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T709: the server side of a sorted "join text" rollup. Baserow is asked whether it can
sort (never guessed); a new order is refused where it cannot; a sort field somebody may
not see is neither accepted from them nor named to them, and it blocks the rollup itself
like any other source of a formula. No database, no Baserow: both are stubbed."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from skip_policy import skip_env  # noqa: E402
try:
    from fastapi import HTTPException  # noqa: E402
    from backend import permissions_fields as pf, rollup_schema as rs, router_rawdata_fields as rt  # noqa: E402
except ImportError as e:
    skip_env("backend not importable: %s" % e)

FAILS = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  -> %r" % (got,)))
    if not ok:
        FAILS.append(name)


HOST, LINKED = 10, 20
HOST_FIELDS = [{"id": 1, "table_id": HOST, "name": "Invoices", "type": "link_row", "link_row_table_id": LINKED}]
LINKED_FIELDS = [{"id": 2, "table_id": LINKED, "name": "Title", "type": "text"},
                 {"id": 3, "table_id": LINKED, "name": "Margin", "type": "number"},
                 {"id": 4, "table_id": LINKED, "name": "Date", "type": "date"}]
CALLS, ANSWER = [], {}
# what the official 2.4.1 answers, measured 2026-12-22
NO_FUNCTION = {"code": "backend_generic", "params": {
    "message": "Error with formula: edablo_sort_version is not a valid function."}}


def baserow(path, method="GET", body=None, **kw):
    CALLS.append((method, path, body))
    if path.endswith("/type/"):
        if ANSWER["probe"] == 200:
            return {"formula_type": "text"}
        raise HTTPException(ANSWER["probe"], ANSWER.get("detail", NO_FUNCTION))
    if method == "GET":
        return HOST_FIELDS if "/table/%d/" % HOST in path else LINKED_FIELDS
    return {"id": 99, "table_id": HOST, "type": "formula", "formula_type": "text", **(body or {})}


def probe(code):
    ANSWER["probe"] = code
    rs._SUPPORT._data.clear()
    return rs.sort_supported(HOST)


rs._br_j = rt._br_j = baserow

# ── detection ──
check("patched Baserow answers the probe", probe(200) is True)
check("the probe goes to the read-only type endpoint",
      CALLS[-1] == ("POST", "/api/database/formula/10/type/",
                    {"name": "edablo sort probe", "formula": "edablo_sort_version()"}), CALLS[-1])
n = len(CALLS)
rs.sort_supported(HOST)
check("the answer is kept for a while", len(CALLS) == n)
check("unpatched Baserow: unknown function", probe(422) is False)
ANSWER["detail"] = {"code": "backend_generic", "params": {"message": "The request could not be processed."}}
check("another refusal is not a no either", probe(422) is None)
del ANSWER["detail"]
check("no answer is not a no", probe(502) is None)
n = len(CALLS)
rs.sort_supported(HOST)
check("no answer is asked again", len(CALLS) == n + 1)
check("the reasons differ", rs.sort_support(HOST)["reason"] == rs.NOT_CHECKED
      and (probe(422), rs.sort_support(HOST)["reason"])[1] == rs.NOT_SUPPORTED)

# ── the endpoints, with a designer who may not see Margin ──
tmp = tempfile.mkdtemp()
rt.conditional_rollups_dir = lambda tenant=None: tmp
rt._require_schema_edit = lambda u: None
rt.require_table_in_tenant = lambda *a: None
rt._require_field_in_table = lambda *a: None
rt.refuse_registry_schema_change = lambda *a: None   # T2688, tested in test_t2688_workspace_bounds
rt._schema_audit = lambda *a: None
rt.invalidate_schema_cache = lambda *a, **k: None
rt._cr.target_outside = lambda *a: False
rs.pg_connect = lambda *a, **k: type("Conn", (), {"cursor": lambda s: None, "close": lambda s: None})()
rs._homes = lambda cur, ids: {f["id"]: (f["table_id"], 1) for f in HOST_FIELDS + LINKED_FIELDS if f["id"] in ids}
rs.blocked_cols_for_request = lambda u, t: {"field_3"} if u["role"] == "designer" and t == LINKED else set()
OWNER, DESIGNER = {"role": "owner", "tenant_id": "t"}, {"role": "designer", "tenant_id": "t"}
PATH = os.path.join(tmp, "%d.json" % HOST)


def put(user, sort, **kw):
    e = {"rollupId": "cr_1", "fieldId": "field_9", "name": "Titles", "kind": "rollup", "agg": "join",
         "linkFieldId": "field_1", "targetFieldId": "field_2", "sort": sort, **kw}
    CALLS.clear()
    return json.loads(rt.put_conditional_rollups(HOST, {"rollups": [e]}, user).body)


def stored():
    return json.load(open(PATH, encoding="utf-8"))["rollups"]


def written():
    return [c for c in CALLS if c[0] in ("PATCH", "POST") and not c[1].endswith("/type/")]


MARGIN, DATE = {"fieldId": "field_3", "dir": "desc"}, {"fieldId": "field_4", "dir": "asc"}

probe(422)
res = put(OWNER, [DATE], fieldId=None)
check("unpatched: a new order is refused", res["status"][0]["error"] == rs.NOT_SUPPORTED, res)
check("unpatched: nothing written", not written() and stored() == [], (written(), stored()))
res = put(OWNER, [DATE], fieldId=None)
check("unpatched: refused the second time too", res["status"][0]["error"] == rs.NOT_SUPPORTED, res)
res = put(OWNER, [])
check("unpatched: join without an order is saved", res["status"][0]["error"] is None and len(written()) == 1, res)
probe(502)
check("no answer: a new order is refused", put(OWNER, [DATE])["status"][0]["error"] == rs.NOT_CHECKED)
check("a refusal keeps the entry that was there", "sort" not in stored()[0], stored())

probe(200)
res = put(DESIGNER, [MARGIN])
check("designer: a field they may not see is refused as key", res["status"][0]["error"] == rs.HIDDEN_KEY, res)
check("designer: ... and named nowhere", "Margin" not in json.dumps(res), res)
check("designer: refused again, not taken for an old order",
      put(DESIGNER, [MARGIN])["status"][0]["error"] == rs.HIDDEN_KEY)
put(DESIGNER, [MARGIN], linkFieldId="field_8")
check("designer: no way round through another link", put(DESIGNER, [MARGIN])["status"][0]["error"] == rs.HIDDEN_KEY)
res = put(OWNER, [MARGIN, DATE])
check("owner: saved", res["status"][0]["error"] is None and stored()[0]["sort"] == [MARGIN, DATE], res)
check("owner: every key goes through the link of the value",
      written()[0][2]["formula"].count("lookup('Invoices', 'Margin')") == 2, written())
got = json.loads(rt.get_conditional_rollups(HOST, DESIGNER).body)
check("designer: the order is there, the field is marked hidden",
      got["rollups"][0]["sort"] == [{**MARGIN, "hidden": True}, DATE], got)
check("designer: neither name nor formula", got["status"][0]["formula"] is None and "Margin" not in json.dumps(got), got)
res = put(DESIGNER, got["rollups"][0]["sort"], separator="; ")
check("designer: may change the rest, the order stays",
      res["status"][0]["error"] is None and stored()[0]["sort"] == [MARGIN, DATE]
      and stored()[0]["separator"] == "; ", (res, stored()))
probe(422)
check("a Baserow that lost the patch: the saved order does not block other changes",
      put(OWNER, [MARGIN, DATE], separator=", ")["status"][0]["error"] is None)
check("... but a changed order does", put(OWNER, [DATE])["status"][0]["error"] == rs.NOT_SUPPORTED)

# ── reading: the key blocks the rollup ──
pf._dependency_graph = lambda: ({9: {2, 3, 1}}, {1: HOST, 9: HOST, 2: LINKED, 3: LINKED}, {HOST: [1, 9], LINKED: [2, 3]})
META = {HOST: {}, LINKED: {"field_3": {"roleAccess": ["role3"]}}}
pf._field_meta_fields = lambda t, tenant=None: META.get(int(t), {})
from backend import table_access  # noqa: E402
table_access.hidden_tables = lambda *a, **k: set()
check("a role without the key does not get the rollup", pf.field_role_blocked_cols(HOST, {"role1"}, "t") == {"field_9"})
check("a role with the key does", pf.field_role_blocked_cols(HOST, {"role3"}, "t") == set())

print("\nall ok" if not FAILS else "\n%d FAILED" % len(FAILS))
sys.exit(1 if FAILS else 0)
