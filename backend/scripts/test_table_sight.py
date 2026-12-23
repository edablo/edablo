#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2561: who is told about a closed table. No server, no database, a throwaway folder.
  1. which tables a widget SHOWS (its sources, not the links it names)
  2. every kind of widget over a closed table is marked, a half-open one is not
  3. the draft pages of a Publish and the roles that will not see a table on them

  python3 backend/scripts/test_table_sight.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from backend import permissions, table_sight as ts                          # noqa: E402
from backend.widget_tables import widget_tables                             # noqa: E402

fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + ((" -- %s" % (detail,)) if not cond else ""))
    if not cond:
        fails.append(label)


grid = {"id": "w1", "type": "data", "config": {"title": "T"}, "shared": {"tableId": "7"},
        "views": [{"typeConfig": {"columns": {}, "linkRowTableId": 9}}]}
tile = {"id": "w2", "type": "stat", "config": {"tableId": 8, "multiAgg": {"sources": {"A": {"tableId": "7"}, "B": {"tableId": 8}}}}}
alerts = {"id": "w3", "type": "alerts", "config": {"rules": [{"tableId": 7}, {"tableId": ""}]}}
activity = {"id": "w4", "type": "activity", "config": {"tableIds": ["7"]}}
md = {"id": "w5", "type": "master_detail", "config": {"envelope": {"shared": {"tableId": 7}, "views": [{"typeConfig": {}}]}}}
chart = {"id": "w6", "type": "chart", "config": {"tableId": 7}}
text = {"id": "w7", "type": "text", "config": {"title": "hello"}}

# 1
check("a grid shows its table, not its link column", widget_tables(grid) == {7}, widget_tables(grid))
check("a tile over several tables shows them all", widget_tables(tile) == {7, 8}, widget_tables(tile))
check("alert rules, activity, list with details, chart",
      [widget_tables(w) for w in (alerts, activity, md, chart)] == [{7}] * 4)
check("a text, a broken id and no widget show none",
      [widget_tables(w) for w in (text, {"config": {"tableId": "$table:x"}}, None)] == [set()] * 3)

# 2
permissions.hidden_tables = lambda roles, tenant: {7}
permissions.field_role_blocked_cols = lambda t, r, tenant=None: set()
permissions.masked_link_cols = lambda t, r, tenant=None: set()
kinds = [grid, tile, alerts, activity, md, chart, text]


def marks(roles):
    cfg = {"views": [{"layout": json.loads(json.dumps(kinds))}]}
    out = permissions.strip_hidden_columns_for_role(cfg, roles, "acme")
    return [w["id"] for w in out["views"][0]["layout"] if w.get("noTableAccess")]


check("every kind over a closed table is marked; the half-open tile and the text are not",
      marks({"role1"}) == ["w1", "w3", "w4", "w5", "w6"], marks({"role1"}))
check("CONTROL: the owner's page carries no mark", marks({"owner"}) == [])

# 3
tmp = tempfile.mkdtemp()
RULES, MENU = {7: ["owner"], 8: ["role1"]}, {}
ts.access_rules = lambda t: RULES
ts.load_tenant_roles = lambda t: {"owner": {"label": "Owner", "active": True},
                                  "role1": {"label": "Office", "active": True, "order": 1},
                                  "role2": {"label": "Driver", "active": True, "order": 2},
                                  "role3": {"label": "Gone", "active": False, "order": 3}}
ts.sidebar_config = lambda t, ns="live": MENU.get(ns)
ts.page_configs_dir = lambda t, ns="live": os.path.join(tmp, ns)
for ns in ("draft", "live"):
    os.makedirs(os.path.join(tmp, ns))


def page(ns, pid, *widgets, **header):
    with open(os.path.join(tmp, ns, pid + ".json"), "w", encoding="utf-8") as f:
        json.dump({"_v": 3, "views": [{"id": "v", "sections": [
            {"id": "s", "header": header, "body": {"kind": "composer", "layout": list(widgets)}}]}]}, f)


def menu(ns, *subs):
    MENU[ns] = {"sections": [{"subs": [dict(s, url="/" + s["id"]) for s in subs]}]}


def found():
    return {p["id"]: {t["id"]: t["missing"] for t in p["tables"]} for p in ts.closed_in_draft("acme", lambda s: s.upper())}


chart8 = {"id": "w8", "type": "chart", "config": {"tableId": 8}}
page("draft", "a", grid, chart8)
menu("draft", {"id": "a"})
menu("live")
check("a new page for everyone: owner-only table, and one for Office only",
      found() == {"a": {7: ["role1", "role2"], 8: ["role2"]}}, found())
check("the entry says who sees the table now",
      ts.closed_in_draft("acme", str.upper)[0]["tables"][1] == {"id": 8, "allowed": ["role1"], "missing": ["role2"]})
menu("draft", {"id": "a", "hidden": True})
check("a page hidden in the menu counts as open", set(found()) == {"a"})
menu("draft", {"id": "a", "ownerOnly": True})
check("a page for the owner only warns about nothing", found() == {})
menu("draft", {"id": "a", "visibleTo": ["role1"]})
check("a page for Office: only the owner-only table", found() == {"a": {7: ["role1"]}}, found())
menu("draft", {"id": "a"})
page("draft", "a", grid, visibleTo=["role2"])
check("a section for Driver", found() == {"a": {7: ["role2"]}}, found())
page("draft", "a", dict(grid, shared={"tableId": 7, "permissions": {"ownerOnly": True}}))
check("a widget for the owner only", found() == {})

page("draft", "a", grid)
page("live", "a", grid)
menu("live", {"id": "a"})
check("a page this Publish does not touch is not listed", found() == {})
menu("live", {"id": "a", "visibleTo": ["role1"]})
check("the same page opened to one more role is", set(found()) == {"a"})
RULES = {}
check("CONTROL: no limited table, nothing to say", found() == {})

RULES = {7: ["owner"]}
menu("draft", {"id": "a", "visibleTo": ["role2"]})
got = ts.page_sight("acme", "a")
check("the widget setup: who opens the page, which tables are limited",
      got == {"pageRoles": ["role2"], "tables": {"7": ["owner"]},
              "roleLabels": {"owner": "Owner", "role1": "Office", "role2": "Driver"}}, got)
check("a page not in the menu yet: every role", ts.page_sight("acme", "new")["pageRoles"] == ["role1", "role2"])

print("\n%s" % ("FAILED: %d" % len(fails) if fails else "all passed"))
sys.exit(1 if fails else 0)
