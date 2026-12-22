#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_customer_reset_order.py -- T2435 point 3.

"Send reset link" for a customer flagged must_reset on EVERY active owner before
it knew whether the mail went out; with the mail channel down the answer was 502
and the owners were locked out with no link. Now the flag follows a delivered mail.

Run: python3 backend/scripts/test_customer_reset_order.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "backend"))

from fastapi import HTTPException  # noqa: E402
from backend import router_customers as rc  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


rc.effective_role = lambda cur: cur["role"]
rc.is_management_tenant = lambda t: t == "edablo"
rc.get_tenant = lambda t: {"name": "Sandbox"} if t == "sandbox" else None
rc.tenant_users_table = lambda t: (77, {"must_reset": "field_9"})
rc.list_tenant_users = lambda t: [
    {"row_id": 1, "email": "a@example.org", "active": True, "roles": ["owner"]},
    {"row_id": 2, "email": "b@example.org", "active": True, "roles": ["owner", "role2"]},
    {"row_id": 3, "email": "c@example.org", "active": True, "roles": ["role1"]},
]
rc.invite_tokens.create_for_row = lambda row, *a, **k: "tok%d" % row
patched = []
rc._br_j = lambda path, method=None, body=None: patched.append(path)
CUR = {"role": "owner", "tenant_id": "edablo"}
REQ = rc.SendResetRequest(tenant_id="sandbox")

print("test_customer_reset_order")
rc.mailer.send_reset_email = lambda *a, **k: False
try:
    rc.send_customer_reset_ep(REQ, CUR)
    code = 200
except HTTPException as e:
    code = e.status_code
check("mail down -> 502", code == 502, code)
check("mail down -> no owner flagged must_reset (nobody locked out)", patched == [], patched)

patched.clear()
rc.mailer.send_reset_email = lambda t, email, *a, **k: email == "a@example.org"
r = rc.send_customer_reset_ep(REQ, CUR)
check("one mail delivered -> 200 with one recipient", r["sent"] == 1, r)
check("only the owner whose mail went out is flagged",
      patched == ["/api/database/rows/table/77/1/"], patched)

if FAILS:
    print(f"FAIL test_customer_reset_order: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_customer_reset_order")
