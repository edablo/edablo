#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2448 -- a mail step's key is revoked AFTER the Baserow delete worked, never before.
  python3 backend/scripts/test_automation_delete_order.py"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_automations as RA            # noqa: E402

FAILS = []
def check(n, c):
    print(("  ok   " if c else "  FAIL ") + n)
    if not c: FAILS.append(n)

ev = []
def run(delete_fails, revoke_ok=True, fn="wf", unreadable=False):
    ev.clear()
    saved = (RA._require_workspace, RA._resolve, RA._assert_wf_in_tenant, RA._collect_email_keys,
             RA._revoke_collected, RA._br_j, RA._wf_node_ids, RA.audit.log_change)
    try:
        RA._require_workspace = lambda c: None
        RA._resolve = lambda t: {"app_id": 1}
        RA._assert_wf_in_tenant = lambda w, a: None
        RA._wf_node_ids = lambda w: {7}
        RA._collect_email_keys = lambda w, node_id=None: (ev.append("read") or (None if unreadable else ["K1", "K2"]))
        def revoke(keys, t):
            ev.append("revoke"); n = len(keys or []); return (n, 0) if revoke_ok else (0, n)
        RA._revoke_collected = revoke
        def br(path, method="GET", *a, **k):
            if method == "DELETE":
                ev.append("delete")
                if delete_fails: raise HTTPException(502, "baserow down")
            return {}
        RA._br_j = br
        RA.audit.log_change = lambda *a, **k: None
        try:
            out = RA.delete_automation(5, current={"tenant_id": "t"}) if fn == "wf" else RA.delete_node(5, 7, current={"tenant_id": "t"})
            return out
        except HTTPException as e:
            return e
    finally:
        (RA._require_workspace, RA._resolve, RA._assert_wf_in_tenant, RA._collect_email_keys,
         RA._revoke_collected, RA._br_j, RA._wf_node_ids, RA.audit.log_change) = saved

for fn in ("wf", "node"):
    out = run(False, fn=fn)
    check(f"{fn}: read, delete, then revoke", ev == ["read", "delete", "revoke"] and out == {"ok": True})
    out = run(True, fn=fn)
    check(f"{fn}: a failed delete revokes NOTHING", ev == ["read", "delete"] and isinstance(out, HTTPException))
    out = run(False, revoke_ok=False, fn=fn)
    check(f"{fn}: a failed revoke is said in the answer", out.get("ok") is True and out.get("keysNotRevoked") == 2)
    out = run(False, fn=fn, unreadable=True)   # T2450
    check(f"{fn}: keys that could not be read are said in the answer", out.get("ok") is True and out.get("keysUnread") is True)
print("FAILED" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
