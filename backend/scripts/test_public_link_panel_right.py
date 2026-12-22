#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2437 p3 (Gemini audit part 22): minting a public link needs the panel right.

Before: POST /api/public-links asked only "table reachable, fields visible and not
read-only". A role seeing a table read-only (no editRoles, so no field counts as
read-only) could mint a CREATE or UPDATE link and write through it as a stranger.

Now router_public_links._panel_offers_link answers from the real page configs:
some widget of THIS table on a page the caller's roles open must have
allowPublicLink on and grant it (allowPublicLinkPerms); a create link also needs
an add action granted on it (allowAddRow / allowCreateRecord, fallback allowAdd).

Real occurrences / widget_op_allowed / gate_roles / page normalisation; the
sidebar and page configs are files in a temp directory.
Run: python3 backend/scripts/test_public_link_panel_right.py
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402
from backend import router_public_links as R  # noqa: E402
from backend import tenant_paths as TP  # noqa: E402
from backend import table_reach as TR  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


TMP = tempfile.mkdtemp(prefix="t2437pl_")
SIDEBAR, PAGES = os.path.join(TMP, "sidebar"), os.path.join(TMP, "pages")
os.makedirs(SIDEBAR)
os.makedirs(PAGES)
TP.sidebar_config_dir = lambda tenant, ns="live": SIDEBAR
TP.page_configs_dir = lambda tenant, ns="live": PAGES


def write_world(widgets_by_page, page_visible=None):
    page_visible = page_visible or {}
    subs = [{"id": pid, "label": pid, "visibleTo": page_visible.get(pid, [])}
            for pid in widgets_by_page]
    with open(os.path.join(SIDEBAR, "full_config.json"), "w") as f:
        json.dump({"sections": [{"id": "s", "label": "S", "subs": subs}]}, f)
    for pid, widgets in widgets_by_page.items():
        with open(os.path.join(PAGES, pid + ".json"), "w") as f:
            json.dump({"widgets": widgets}, f)


def flat(tid, **cfg):
    return {"id": "w%d" % tid, "type": "table", "config": {"tableId": tid, **cfg}}


def enveloped(tid, typecfg):
    return {"id": "e%d" % tid, "type": "data", "shared": {"tableId": tid},
            "views": [{"viewId": "v1", "type": "table", "typeConfig": {}},
                      {"viewId": "v2", "type": "table", "typeConfig": typecfg}]}


ROLE1 = {"tenant_id": "t", "session": {"login": "tech@x", "view_as": None},
         "user": {"roles": ["role1"], "role": "role1"}, "role": "role1"}
MULTI = {"tenant_id": "t", "session": {"login": "multi@x", "view_as": None},
         "user": {"roles": ["role1", "role2"], "role": "role1"}, "role": "role1"}
OWNER = {"tenant_id": "t", "session": {"login": "boss@x", "view_as": None},
         "user": {"roles": ["owner"], "role": "owner"}, "role": "owner"}


def offers(cur, tid, mode):
    return R._panel_offers_link(cur, tid, mode)


print("-- a read-only table: no widget offers the link")
write_world({"p1": [flat(10)]})
check("update link refused", offers(ROLE1, 10, "update"), False)
check("create link refused", offers(ROLE1, 10, "create"), False)
TR.unrestricted = lambda cur: "owner" in cur["user"]["roles"]
try:
    R._require_panel_link_right(ROLE1, 10, "create")
    check("mint answers 403", "passed", 403)
except HTTPException as e:
    check("mint answers 403 with a readable reason", (e.status_code, "public links" in e.detail), (403, True))
check("owner is not narrowed (designer = co-owner, T2416)",
      R._require_panel_link_right(OWNER, 10, "create"), None)

print("-- the widget offers the link")
write_world({"p1": [flat(10, allowPublicLink=True)]})
check("update link allowed", offers(ROLE1, 10, "update"), True)
check("create link needs an add action too", offers(ROLE1, 10, "create"), False)
write_world({"p1": [flat(10, allowPublicLink=True, allowAddRow=True)]})
check("create allowed with allowAddRow", offers(ROLE1, 10, "create"), True)
write_world({"p1": [flat(10, allowPublicLink=True, allowAddRow=True,
                         allowAddRowPerms={"visibleTo": ["role2"]})]})
check("create refused when allowAddRowPerms excludes the role", offers(ROLE1, 10, "create"), False)
check("...multi-role user holding role2 passes", offers(MULTI, 10, "create"), True)
write_world({"p1": [flat(10, allowPublicLink=True, allowAdd=True, addFormId="f1",
                         allowAddPerms={"visibleTo": ["role2"]})]})
check("legacy allowAdd + shared allowAddPerms honoured", offers(ROLE1, 10, "create"), False)
write_world({"p1": [flat(10, allowPublicLink=True, allowPublicLinkPerms={"visibleTo": ["role2"]})]})
check("allowPublicLinkPerms excluding the role refuses", offers(ROLE1, 10, "update"), False)
check("...and lets role2 in", offers(MULTI, 10, "update"), True)

print("-- the widget must be about THIS table, on a page the role opens")
write_world({"p1": [flat(11, allowPublicLink=True, allowAddRow=True)]})
check("a link right on another table grants nothing here", offers(ROLE1, 10, "update"), False)
write_world({"p1": [flat(10, allowPublicLink=True)]}, page_visible={"p1": ["role2"]})
check("a page the role cannot open grants nothing", offers(ROLE1, 10, "update"), False)
write_world({"p1": [flat(10, allowPublicLink=True, visibleTo=["role2"])]})
check("a widget the role cannot see grants nothing", offers(ROLE1, 10, "update"), False)

print("-- enveloped widget: any view of it counts")
write_world({"p1": [enveloped(10, {"allowPublicLink": True, "allowCreateRecord": True})]})
check("toggle in the second view is found", offers(ROLE1, 10, "create"), True)

print("-- no sidebar at all")
os.remove(os.path.join(SIDEBAR, "full_config.json"))
check("nothing is offered", offers(ROLE1, 10, "update"), False)

shutil.rmtree(TMP, ignore_errors=True)
if FAILED:
    print(f"\n{len(FAILED)} FAILED")
    sys.exit(1)
print("\nall ok")
