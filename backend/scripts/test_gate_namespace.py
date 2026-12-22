#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_gate_namespace.py -- T2232.

View-As reads the DRAFT interface (state/interfaceView.js, T67); the data gates
used to judge its reads by the LIVE pages. northwind, 2026-11-16: "Realizacja test"
had its list ownerOnly in live and open in the draft -- the owner previewing
Produkcja on the draft got 403 on every read of the list.

Pins:
  1. permissions_common.gate_namespace: the draft ONLY for a designer whose
     browser sends the read-draft flag; an end user with the flag stays live.
  2. widget_scope.panel_boundary judges a designer's View-As by the DRAFT pages
     and menu, and everybody else (the same role, no flag) by the LIVE ones.
  3. permissions.is_widget_accessible: the same split for a named widget.
  4. table_reach.reachable_tables (pages part): the same split.

Run: python3 backend/scripts/test_gate_namespace.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend import permissions_common as PC  # noqa: E402
from backend import permissions as P  # noqa: E402
from backend import widget_scope as WS  # noqa: E402
from backend import table_reach as TR  # noqa: E402
from backend import tenant_paths as TP  # noqa: E402
from backend import widget_boundary as WB  # noqa: E402
from backend.tenant_paths import NS_DRAFT, NS_LIVE  # noqa: E402

FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  => " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        FAILS.append(name)


TENANT = "t2232test"
tmp = tempfile.mkdtemp(prefix="t2232ns_")


def _dir(ns, sub):
    return os.path.join(tmp, "draft" if ns == NS_DRAFT else "live", sub)


for ns in (NS_LIVE, NS_DRAFT):
    for sub in ("page_configs", "record_layouts", "sidebar_config"):
        os.makedirs(_dir(ns, sub), exist_ok=True)


def dump(ns, rel, obj):
    with open(os.path.join(_dir(ns, ""), rel), "w") as f:
        json.dump(obj, f)


def page(owner_only):
    return {"pageId": "pg_rt", "_v": 3, "views": [{"id": "v0", "sections": [{
        "id": "s0", "header": {}, "body": {"kind": "composer", "layout": [{
            "id": "w_md", "type": "master_detail",
            "config": {"ownerOnly": owner_only, "visibleTo": [],
                       "envelope": {"_v": 2, "type": "data",
                                    "shared": {"databaseId": "baserow", "tableId": "857", "permissions": {}},
                                    "views": [{"viewId": "default", "type": "list"}]}}}]}}]}]}


MENU = {"sections": [{"id": "p", "label": "Projekty", "subs": [{"id": "pg_rt", "url": "/pg_rt"}]}]}
for ns in (NS_LIVE, NS_DRAFT):
    dump(ns, "sidebar_config/full_config.json", MENU)
dump(NS_LIVE, "page_configs/pg_rt.json", page(True))     # live: owner only
dump(NS_DRAFT, "page_configs/pg_rt.json", page(False))   # draft: everybody

for m in (TP, TR, PC):
    m.page_configs_dir = lambda t, ns=NS_LIVE: _dir(ns, "page_configs")
for m in (TP, TR):
    m.sidebar_config_dir = lambda t, ns=NS_LIVE: _dir(ns, "sidebar_config")
    m.record_layouts_dir = lambda t, ns=NS_LIVE: _dir(ns, "record_layouts")
WB.panel_enforced = lambda tenant: True
TR.hidden_for = lambda current: set()
WS._card_entries = lambda current, tid: []
TR._hop_tables = lambda current, base: set()


def user(roles, view_as=None, draft=False, designer=False):
    sess = {"login": "jan@example.com"}
    if view_as is not None:
        sess["view_as"] = view_as
    u = {"tenant_id": TENANT, "user": {"roles": roles, "name": "Jan", "email": "jan@example.com"},
         "session": sess}
    if designer:
        u["user"]["designer"] = True
    if draft:
        u[PC.READ_DRAFT_KEY] = True
    return u


# The owner designs through the Designer capability (T63: owner implies none).
OWNER_AS1_DRAFT = user(["owner"], view_as=["role1"], draft=True, designer=True)
OWNER_AS1_LIVE = user(["owner"], view_as=["role1"], designer=True)
ROLE1 = user(["role1"])
ROLE1_FLAG = user(["role1"], draft=True)

# 1 -- the namespace
check("owner-designer in View-As, browser on the draft -> draft", PC.gate_namespace(OWNER_AS1_DRAFT) == NS_DRAFT)
check("NEG: an owner WITHOUT Designer sending the flag -> live (interface_namespace gives them live too)",
      PC.gate_namespace(user(["owner"], view_as=["role1"], draft=True)) == NS_LIVE)
check("owner in View-As on live -> live", PC.gate_namespace(OWNER_AS1_LIVE) == NS_LIVE)
check("a designer (non-owner) with the flag -> draft",
      PC.gate_namespace(user(["role1"], draft=True, designer=True)) == NS_DRAFT)
check("NEG: an end user sending the flag -> live (the header alone moves nobody)",
      PC.gate_namespace(ROLE1_FLAG) == NS_LIVE)
check("NEG: no flag -> live", PC.gate_namespace(ROLE1) == NS_LIVE and PC.gate_namespace(None) == NS_LIVE)

# 2 -- the widget boundary
check("View-As role1 on the draft: the draft opens the list -> open",
      WS.panel_boundary(OWNER_AS1_DRAFT, 857)[0] == "open", WS.panel_boundary(OWNER_AS1_DRAFT, 857))
check("View-As role1 on live: the live list is owner-only -> none",
      WS.panel_boundary(OWNER_AS1_LIVE, 857)[0] == "none", WS.panel_boundary(OWNER_AS1_LIVE, 857))
check("NEG: the real role1, even sending the flag -> none (live judges it)",
      WS.panel_boundary(ROLE1_FLAG, 857)[0] == "none", WS.panel_boundary(ROLE1_FLAG, 857))
check("the two namespaces are cached apart (live answer unchanged after a draft read)",
      WS.panel_boundary(OWNER_AS1_DRAFT, 857)[0] == "open" and WS.panel_boundary(OWNER_AS1_LIVE, 857)[0] == "none")

# 3 -- a named widget
check("is_widget_accessible: View-As role1 on the draft -> True",
      P.is_widget_accessible(OWNER_AS1_DRAFT, "pg_rt", "w_md") is True)
check("is_widget_accessible: View-As role1 on live -> False",
      P.is_widget_accessible(OWNER_AS1_LIVE, "pg_rt", "w_md") is False)
check("NEG is_widget_accessible: the real role1 with the flag -> False",
      P.is_widget_accessible(ROLE1_FLAG, "pg_rt", "w_md") is False)

# 4 -- table reach (pages part)
check("_base_tables: View-As role1 on the draft reaches 857", 857 in TR._base_tables(OWNER_AS1_DRAFT))
check("NEG _base_tables: the real role1 with the flag does not", 857 not in TR._base_tables(ROLE1_FLAG))

if FAILS:
    print("FAILED: %d -- %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("OK: test_gate_namespace -- all checks passed")
