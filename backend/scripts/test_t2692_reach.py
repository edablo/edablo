#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2692: what a role reaches follows what the role is shown.

A filter dropdown, a list on a record card and a level of a tree list open a
table only through a link field the role may see; a page id is judged the way it
is opened; a linked table outside the reach gives names only and answers no
condition of the caller's own.

Throwaway data dir and replaced schema lookups, no database.

    python3 backend/scripts/test_t2692_reach.py
"""
import json, os, sys, tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
FAILED = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("  => " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


tmp = tempfile.mkdtemp()
for d in ("page_configs", "record_layouts", "sidebar_config"):
    os.makedirs(os.path.join(tmp, d))


def dump(rel, obj):
    with open(os.path.join(tmp, rel), "w") as f:
        json.dump(obj, f)


dump("sidebar_config/full_config.json", {"sections": [
    {"id": "s1", "subs": [{"id": "pg_shop", "url": "/pg_shop"}]},
    {"id": "s2", "ownerOnly": True, "subs": [{"id": "pg_prv", "url": "/pg_prv"}]}]})
# table 10: a list with a filter dropdown, and a tree list 10 -> 40 -> 41 (field 2 is hidden)
levels = {"enabled": True, "chain": [{"linkFieldId": "field_4", "tableId": 40},
                                     {"linkFieldId": "field_2", "tableId": 41},
                                     {"linkFieldId": "field_5", "tableId": 42}]}
widgets = [{"id": "w1", "type": "data", "config": {"tableId": 10, "userDropdowns": [
    {"id": "d1", "fieldId": "field_1", "linkRowTableId": 60}]}},
    {"id": "w2", "type": "data", "config": {"envelope": {"shared": {"tableId": 10},
                                                         "views": [{"typeConfig": {"levels": levels}}]}}}]
dump("page_configs/pg_shop.json", {"_v": 3, "views": [{"id": "v", "sections": [
    {"id": "s", "header": {}, "body": {"kind": "composer", "layout": widgets}}]}]})


def linked(fid, tid):
    return {"type": "linked", "config": {"fieldId": "field_%d" % fid, "envelope": {"shared": {"tableId": tid}}}}


dump("record_layouts/10.json", {"layouts": [{"layoutId": "rl_default", "sections": [
    {"id": "a", "header": {}, "body": {"widgets": {"x": linked(3, 20), "y": linked(1, 21)}}}]}]})

from backend import permissions_fields as pf
from backend import table_reach as tr
tr.page_configs_dir = lambda t, ns=None: os.path.join(tmp, "page_configs")
tr.sidebar_config_dir = lambda t, ns=None: os.path.join(tmp, "sidebar_config")
tr.record_layouts_dir = lambda t, ns=None: os.path.join(tmp, "record_layouts")
tr.can_design = lambda cur: False
HIDDEN = {10: {"field_1", "field_2", "field_3"}, 40: {"field_2"}}
pf.field_role_blocked_cols = lambda tid, roles, tenant=None, if_open=False: set(HIDDEN.get(int(tid), ()))
tr._link_hop = lambda base, roles, tenant: {30} if 10 in base else set()


def user(roles=("role1",)):
    tr._cache.clear()
    return {"tenant_id": "t", "user": {"roles": list(roles)}, "session": {}}


reach = tr.reachable_tables(user())
check("the page's own table and a visible link stay reached", {10, 30} <= reach, reach)
check("a filter dropdown opens no table of its own", 60 not in reach, reach)
check("a list on the card built on a hidden link field opens nothing", 20 not in reach and 21 not in reach, reach)
check("a tree level behind a visible link field is reached", 40 in reach, reach)
check("...and the walk ends at the first hidden one", 41 not in reach and 42 not in reach, reach)
HIDDEN.clear()
reach = tr.reachable_tables(user())
check("with nothing hidden the card lists and every level are reached", {20, 21, 40, 41, 42} <= reach, reach)

for spelling in ("pg_prv", "pg_prv.", "pg_prv~", "pg_ prv"):
    check("menu gate: page id %r is judged by its file name" % spelling, tr.nav_page_blocked(user(), spelling) is True)
check("menu gate: an open page stays open", tr.nav_page_blocked(user(), "pg_shop") is False)

from backend import widget_scope as ws
ws.panel_boundary = lambda current, tid, enforced=None: ("open", [])
check("picker: a table outside the reach gives names only", ws.picker_names_only(user(), 99) is True)
check("picker: a reached table is searched as before", ws.picker_names_only(user(), 30) is False)
check("picker: the owner is not narrowed", ws.picker_names_only(user(("owner",)), 99) is False)

from fastapi import HTTPException
from backend import link_dim_filter as ldf
from backend.filter_field_gate import filter_leaf_keys
ldf.require_table_in_tenant = lambda *a: 1
ldf.row_scope_where = lambda *a, **k: ("", [])
ldf._blocked_cols = lambda current, tid: set()
ldf.field_catalog = lambda cur, tid: [(9, "Amount", "numberfield")]
ldf.settle_me = lambda cur, tid, frag, current, fields: frag
ldf._build_where_from_br_filters = lambda *a: (" AND x", [])
FRAG = json.dumps({"filter_type": "AND", "filters": [{"field": "field_9", "type": "higher_than", "value": "5"}]})


def run(ltid, **kw):
    try:
        ldf.link_target_filter_sql(None, user(), ltid, kw.pop("frag", FRAG), "t.id", "t", **kw)
        return 200
    except HTTPException as e:
        return e.status_code


check("linked table outside the reach: the caller's own condition is refused", run(99) == 403)
check("...the designer's stored condition is answered",
      run(99, exempt=filter_leaf_keys(FRAG)) == 200)
check("...and so is a condition the server read from the settings", run(99, stored=True) == 200)
check("a reached linked table takes the caller's condition", run(30) == 200)
check("no condition: the row boundary alone, as before", run(99, frag="") == 200)

print("FAILED: %s" % FAILED if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
