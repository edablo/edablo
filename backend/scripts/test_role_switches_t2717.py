#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: Export off, PDF roles of a record card's linked widget, section rules by role.

  python3 backend/scripts/test_role_switches_t2717.py
"""
import os, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from backend import router_export as E, router_pdf as P, section_rules as S  # noqa: E402

FAIL = []


def ok(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        FAIL.append(label)


ok("export off", E._export_off({"config": {"allowExport": False}}))
ok("export default on", not E._export_off({"config": {}}))
ok("one view keeps it", not E._export_off({"views": [{"typeConfig": {"allowExport": False}}, {"typeConfig": {}}]}))
w = {"config": {"envelope": {"views": [{"id": "v1", "typeConfig": {"pdf": {"visibleTo": ["role1"]}}}]}}}
user = {"role": "role2", "roles": ["role2"], "tenant_id": "t"}
ok("PDF roles of an envelope view", not P._pdf_export_allowed(user, w))
spaces, receives = S._served_to(user)
ok("section rules: live only", len(spaces) == 1)
ok("section rules: not a section of other roles", not receives({"visibleTo": ["role1"]}) and receives({}))
from backend import permissions as Q  # noqa: E402
w = {"config": {"filters": [{"field": "field_1", "_fieldLabel": "Margin"}, {"field": "field_2", "_fieldLabel": "Name"}]}}
Q._strip_cols_from_widget(w, {"field_1"})
ok("no title of a hidden field in a filter", [c.get("_fieldLabel") for c in w["config"]["filters"]] == [None, "Name"])
sys.exit(1 if FAIL else 0)
