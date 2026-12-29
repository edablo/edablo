#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2681: a list that offers only "Create record" adds through its form.

Pure: the widget lookup, the role predicate and the forms are stubbed.

  python3 backend/scripts/test_add_form_only_t2681.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import add_form_only as m  # noqa: E402
from backend import table_reach  # noqa: E402

FAILS = []
STATE = {"w": None, "forms": True, "owner": False, "denied": set()}
table_reach.unrestricted = lambda current: STATE["owner"]
m.resolve_op_context = lambda *a, **k: ("page", STATE["w"])
m.widget_op_allowed = lambda current, w, op, fb=None, view_id=None: op not in STATE["denied"]
m._has_form = lambda current, tid: STATE["forms"]


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def status(w, widget_id="w1", **state):
    STATE.update({"w": w, "forms": True, "owner": False, "denied": set()}, **state)
    try:
        m.refuse_blank_row({"tenant_id": "t"}, 7, "p1", widget_id)
    except HTTPException as e:
        return e.status_code
    return 200


def table(**cfg):
    return {"id": "w1", "type": "table", "config": cfg}


FORM = table(allowAddRow=False, allowCreateRecord=True)
BOTH = table(allowAddRow=True, allowCreateRecord=True)
check("a form-only list refuses a blank row", status(FORM) == 403)
check("...also in the older spelling (Add with a form)", status(table(allowAdd=True)) == 403)
check("a role that lacks Add row but has Create record is refused too",
      status(BOTH, denied={"allowAddRow"}) == 403)
check("CONTROL Add row offered: allowed", status(BOTH) == 200)
check("CONTROL a blank-row list: allowed", status(table(allowAdd=True, addFormId="none")) == 200)
check("CONTROL another kind of widget with Add: allowed", status({"id": "w1", "type": "scanner", "config": {"allowAdd": True}}) == 200)
views = {"id": "w1", "views": [{"viewId": "a", "type": "table", "typeConfig": {"allowCreateRecord": True}},
                              {"viewId": "b", "type": "kanban", "typeConfig": {"allowAdd": True}}]}
check("CONTROL another view of the widget adds rows itself: allowed", status(views) == 200)
check("CONTROL no designed form: allowed", status(FORM, forms=False) == 200)
check("CONTROL owner: allowed", status(FORM, owner=True) == 200)
check("CONTROL a request naming no widget (token): allowed", status(FORM, widget_id=None) == 200)

sys.exit(1 if FAILS else 0)
