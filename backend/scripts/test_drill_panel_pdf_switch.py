#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_drill_panel_pdf_switch.py -- T1929.

The drill panel's own header printer (ListPanel -> /api/pdf/drill) gets a
designer switch, listTable.allowPanelPdf (default ON) + allowPanelPdfPerms.
OFF must be a RULE, not just a hidden icon: build_drill_documents refuses.
listTable lives on the flat config for a stat tile and on the active view's
typeConfig for a chart (InterfacePage.patchDrillHostConfig).

    python3 backend/scripts/test_drill_panel_pdf_switch.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import pdf_render
except Exception as exc:                                  # pragma: no cover
    skip_import("test_drill_panel_pdf_switch", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


OWNER = {"roles": ["owner"], "role": "owner"}
TECH = {"roles": ["role1"], "role": "role1"}
allowed = pdf_render.drill_panel_pdf_allowed

stat = lambda lt: {"id": "w1", "type": "stat", "config": ({"listTable": lt} if lt is not None else {})}
chart = lambda lt: {"id": "w2", "type": "data", "config": {},
                    "views": [{"viewId": "v1", "type": "chart", "typeConfig": {"listTable": lt}}]}

check("stat: no listTable -> allowed (every existing drill unchanged)", allowed(TECH, stat(None)))
check("stat: listTable without the key -> allowed", allowed(TECH, stat({"rowHeight": 0})))
check("stat: allowPanelPdf true -> allowed", allowed(TECH, stat({"allowPanelPdf": True})))
check("stat: allowPanelPdf false -> refused", not allowed(TECH, stat({"allowPanelPdf": False})))
check("stat: allowPanelPdf false -> refused for the owner too", not allowed(OWNER, stat({"allowPanelPdf": False})))
check("chart: allowPanelPdf false on the view -> refused", not allowed(TECH, chart({"allowPanelPdf": False}), {"viewId": "v1"}))
check("chart: key absent on the view -> allowed", allowed(TECH, chart({}), {"viewId": "v1"}))
check("perms: ownerOnly refuses a role1 viewer", not allowed(TECH, stat({"allowPanelPdfPerms": {"ownerOnly": True}})))
check("perms: ownerOnly lets the owner through", allowed(OWNER, stat({"allowPanelPdfPerms": {"ownerOnly": True}})))

# build_drill_documents refuses before rendering anything
orig = (pdf_render._find_page_widget, pdf_render._perm_is_widget_accessible)
pdf_render._find_page_widget = lambda cfg, wid: stat({"allowPanelPdf": False})
pdf_render._perm_is_widget_accessible = lambda *a, **k: True
try:
    pdf_render.build_drill_documents({}, "pg", "w1", "123", TECH, states={})
    check("build_drill_documents refuses when OFF", False, "no exception")
except ValueError as e:
    check("build_drill_documents refuses when OFF (400 message)", "turned off" in str(e), e)
finally:
    pdf_render._find_page_widget, pdf_render._perm_is_widget_accessible = orig

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
