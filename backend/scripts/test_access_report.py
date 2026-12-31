#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2562: who sees a table, a page or a widget, and the reason when a role does not.
No server, no database: real gates over a throwaway folder; only the catalogue is stubbed.

  python3 backend/scripts/test_access_report.py
"""
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp()
os.makedirs(os.path.join(TMP, "northwind"))
os.environ["PANEL_DATA_DIR"] = TMP
os.environ.pop("PANEL_LIVE_DATA_DIR", None)
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                                                  # noqa: E402
from backend import access_report as ar, permissions_fields as pf                  # noqa: E402
from backend import table_access as ta, table_reach as tr, tenant_users            # noqa: E402
from backend import router_ai_access as rb, schema_lookup, pg                      # noqa: E402
from backend import row_scope_store                                                # noqa: E402
from backend.tenant_paths import (NS_DRAFT, NS_LIVE, page_configs_dir,             # noqa: E402
                                  sidebar_config_dir)

T = "northwind"
fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + ((" -- %s" % (detail,)) if not cond else ""))
    if not cond:
        fails.append(label)


class _Conn:
    def cursor(self):
        return self

    def close(self):
        pass


pg.pg_connect = lambda *a, **k: _Conn()
ar._tenant_table_names = lambda t: {7: "Tools", 8: "Repairs", 9: "Salaries", 10: "Loose"}
schema_lookup.field_catalog = lambda cur, t, every=False: [(71, "Name", "textfield"), (72, "Price", "numberfield")]
pf._table_fields_and_links = lambda t: []
pf._dependency_graph = lambda: ({}, {}, {})
META = {}
pf._field_meta_fields = lambda t, tenant=None: META.get(int(t), {})
tr._hop_tables = lambda cur, base: set()
ROLES = {"owner": {"label": "Owner", "active": True}, "role1": {"label": "Office", "active": True, "order": 1},
         "role2": {"label": "Driver", "active": True, "order": 2}, "role3": {"label": "Gone", "active": False, "order": 3}}
ar.ts.load_tenant_roles = lambda t: ROLES
PEOPLE = [{"active": True, "roles": ["owner"], "email": "o@example.com", "name": "Olga Owner"},
          {"active": True, "roles": ["role1", "role2"], "email": "a@example.com", "name": "Anna Office"},
          {"active": False, "roles": ["role2"], "email": "x@example.com", "name": "Xavier"}]
tenant_users.list_tenant_users = lambda t: PEOPLE


def grid(wid, table, **perm):
    return {"id": wid, "type": "data", "shared": {"tableId": table, "permissions": perm}, "views": []}


def page(pid, *widgets, ns=(NS_DRAFT, NS_LIVE), header=None, view=None):
    for n in ns:
        with open(os.path.join(page_configs_dir(T, n), pid + ".json"), "w", encoding="utf-8") as f:
            json.dump({"_v": 3, "views": [{"id": "v", "name": "Main", **(view or {}), "sections": [
                {"id": "s", "header": header or {}, "body": {"kind": "composer", "layout": list(widgets)}}]}]}, f)
    tr.invalidate_access_caches()


def menu(*subs, ns=(NS_DRAFT, NS_LIVE), **sec):
    for n in ns:
        with open(os.path.join(sidebar_config_dir(T, n), "full_config.json"), "w", encoding="utf-8") as f:
            json.dump({"sections": [{"id": "m", "label": "Work", **sec,
                                     "subs": [dict(s, url="/" + s["id"]) for s in subs]}]}, f)
    tr._SIDEBAR.clear()
    tr.invalidate_access_caches()


def row(rep, role):
    return next(a for a in rep["access"] if a["role"] == role)


# 1. table
page("tools", grid("w1", 7), grid("w2", 9))
menu({"id": "tools", "label": "Tools page"})
ta.set_table_roles(T, 9, ["owner"])
ta.set_table_roles(T, 8, ["role1"])
r = ar.report(T, table=7)
check("an open table on an open page: both roles see it, with the page named",
      [(a["role"], a["sees"], a["pages"]) for a in r["access"]] == [("role1", True, ["Tools page"]), ("role2", True, ["Tools page"])], r)
check("an inactive role is not judged", len(r["access"]) == 2)
r = ar.report(T, table=9)
check("owner-only table: the reason, and where it is empty",
      row(r, "role2") == {"role": "role2", "name": "Driver", "sees": False,
                          "reason": "the table is open to the owner only", "emptyOn": ["Tools page"]}, r)
check("... and it is a mismatch with the page",
      r["mismatches"] == [{"page": "tools", "pageName": "Tools page", "tableId": 9, "table": "Salaries",
                           "rolesWithoutAccess": ["Office", "Driver"]}], r["mismatches"])
r = ar.report(T, table=8)
check("a table for Office: Driver reads the role by name",
      row(r, "role2")["reason"] == 'the table is open only to "Office"', r)
check("... and Office, whom it is open to, has no page with it",
      not row(r, "role1")["sees"] and "on no page" in row(r, "role1")["reason"], r)
page("repairs", grid("w3", 8), ns=(NS_DRAFT,))
menu({"id": "tools", "label": "Tools page"}, {"id": "repairs", "label": "Repairs page"}, ns=(NS_DRAFT,))
r = ar.report(T, table=8, role="Office")
check("the page exists in the draft only", len(r["access"]) == 1 and not row(r, "role1")["sees"]
      and "not published yet" in row(r, "role1")["reason"] and row(r, "role1")["afterPublish"] == ["Repairs page"], r)
META[7] = {"field_72": {"roleAccess": ["role1"]}}
real_rules = row_scope_store.rules_for_table
row_scope_store.rules_for_table = lambda t, tid: {"role2": {"conditions": [1]}}
r = ar.report(T, table=7)
check("a hidden field and a row rule are named for the role they bind",
      row(r, "role2").get("hiddenFields") == ["Price"] and "row rule" in row(r, "role2")["rows"][0]
      and "hiddenFields" not in row(r, "role1") and "rows" not in row(r, "role1"), r)
row_scope_store.rules_for_table = real_rules
META.clear()

# 2. page
menu({"id": "tools", "label": "Tools page", "visibleTo": ["role1"]})
r = ar.report(T, page="tools")
check("a page for Office", row(r, "role1") == {"role": "role1", "name": "Office", "sees": True}
      and row(r, "role2")["reason"] == 'the page is only for "Office"', r)
menu({"id": "tools", "label": "Tools page"}, ownerOnly=True)
check("a menu section for the owner", row(ar.report(T, page="tools"), "role1")["reason"]
      == 'the menu section "Work" is for the owner only')
menu({"id": "tools", "label": "Tools page"}, ns=(NS_DRAFT,))
r = row(ar.report(T, page="tools"), "role1")
check("what Publish will open is said apart from now", not r["sees"] and r["afterPublish"] == {"sees": True}, r)
menu({"id": "tools", "label": "Tools page"})
check("a draft-only page is not published", "not published yet" in row(ar.report(T, page="repairs"), "role1")["reason"])

# 3. widget
page("tools", grid("w1", 7, visibleTo=["role1"]), grid("w2", 9))
r = ar.report(T, page="tools", widget="w1")
check("a widget for Office", row(r, "role1")["sees"] and row(r, "role2")["reason"] == 'the widget is only for "Office"', r)
r = ar.report(T, page="tools", widget="w2")
check("a widget over a closed table", not row(r, "role1")["sees"]
      and 'the table is open to the owner only ("Salaries")' in row(r, "role1")["reason"], r)
page("tools", grid("w1", 7), header={"title": "Costs", "ownerOnly": True})
check("a section for the owner", row(ar.report(T, page="tools", widget="w1"), "role1")["reason"]
      == 'the section "Costs" is for the owner only')
page("tools", grid("w1", 7), view={"visibleTo": ["role2"]})
check("a page tab for Driver", row(ar.report(T, page="tools", widget="w1"), "role1")["reason"]
      == 'the page tab "Main" is only for "Driver"')

# 4. role and overview
page("tools", grid("w1", 7), grid("w2", 9))
r = ar.report(T, role="driver")
check("one role: its pages and every table with a verdict",
      [(t["name"], t["sees"]) for t in r["tables"]] == [("Loose", False), ("Repairs", False), ("Salaries", False), ("Tools", True)], r["tables"])
r = ar.report(T)
check("roles with the number of active people",
      [(x["name"], x["people"]) for x in r["roles"]] == [("Owner", 1), ("Office", 1), ("Driver", 1)], r["roles"])
dump = json.dumps([ar.report(T), ar.report(T, table=9), ar.report(T, role="role1"), ar.report(T, page="tools")])
check("no name and no e-mail of a person leaves", not [p for p in PEOPLE if p["email"] in dump or p["name"] in dump])
tenant_users.list_tenant_users = lambda t: []
check("people unavailable: unknown, not zero", ar.report(T)["roles"][0]["people"] is None)
for kw in ({"table": 555}, {"page": "nope"}, {"page": "../../x"}, {"page": "tools", "widget": "zz"}, {"role": "Gone"}):
    try:
        ar.report(T, **kw)
        check("unknown %s is refused" % kw, False)
    except ar.NotFound:
        check("unknown %s is refused" % kw, True)


# 5. the route: owner only
def call(roles, **flags):
    try:
        rb.access(table=None, page="", widget="", role="", current={
            "tenant_id": T, "user": {"roles": roles, **flags}, "session": {"login": "p@example.com", "pat": "abc"}})
        return 200
    except HTTPException as exc:
        return exc.status_code


check("the owner reads it", call(["owner"], designer=True) == 200)
check("a designer who is not the owner is refused", call(["role1"], designer=True) == 403)
check("a team member is refused", call(["role1"]) == 403)

print("\n%s" % ("FAILED: %d" % len(fails) if fails else "all passed"))
sys.exit(1 if fails else 0)
