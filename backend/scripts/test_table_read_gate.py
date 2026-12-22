#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- row_access.require_table_read asks all three questions, in order.
    python3 backend/scripts/test_table_read_gate.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import row_access as RA
except ImportError as e:
    skip_import("test_table_read_gate", e)

FAILS = []
asked = []


def stub(tenant=True, widget=True, reach=True):
    def t(tid, tenant_id):
        asked.append(("tenant", tid, tenant_id))
        if not tenant:
            raise HTTPException(404, "t")

    def w(current, page, wid):
        asked.append(("widget", page, wid))
        return widget

    def r(current, tid):
        asked.append(("reach", tid))
        if not reach:
            raise HTTPException(403, "r")
    RA.require_table_in_tenant, RA.is_widget_accessible, RA.require_table_reachable = t, w, r


def run(**kw):
    asked.clear()
    stub(**kw)
    try:
        got = RA.require_table_read({"tenant_id": "a", "user": {"roles": ["role1"]}}, "7", "p", "w")
    except HTTPException as e:
        got = e.status_code
    return got, [a[0] for a in asked]


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- %r" % (got,)))
    if got != want:
        FAILS.append(name)


check("allowed: the table id as a number", run(), (7, ["tenant", "widget", "reach"]))
check("another workspace's table", run(tenant=False), (404, ["tenant"]))
check("somebody else's widget", run(widget=False), (403, ["tenant", "widget"]))
check("no page leads to the table", run(reach=False), (403, ["tenant", "widget", "reach"]))

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
