#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: what a widget's own button and link controls work on.

  python3 backend/scripts/test_button_record_table.py
"""
import os, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from fastapi import HTTPException  # noqa: E402
from backend import router_actions as A, widget_context as W  # noqa: E402

FAIL = []


def ok(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        FAIL.append(label)


def refused(widget, context):
    try:
        A._require_widgets_record(widget, context)
    except HTTPException as e:
        return e.status_code == 403
    return False


table = {"id": 1, "config": {"tableId": 5}}
ok("a record of the widget's table", not refused(table, {"tableId": "5", "rowId": 7}))
ok("a record of another table", refused(table, {"tableId": 6, "rowId": 7}))
ok("a header button names no record", not refused({"id": "s", "config": {}}, {"tableId": 6}))

LINK = [("allowLink", None)]
ok("link: the widget's own table", W.bound({}, table, 5, LINK))
ok("link: the record card's linked list", W.bound({}, table, 6, LINK, 6, on_record_card=True))
ok("link: a page widget on another table", not W.bound({}, table, 6, LINK, 6))
sys.exit(1 if FAIL else 0)
