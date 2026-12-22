#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_self_designer_guard.py
# T1881 -- an owner cannot take the Designer capability away from THEMSELVES.
# Pure stubs: every Baserow/PG/session call is replaced, so this runs anywhere.
#   python3 backend/scripts/test_self_designer_guard.py
# 1. Self, currently designer, designer=false        -> 409, nothing written.
# 2. Self, currently designer, keeps designer         -> written (no false refusal).
# 3. Self, NOT designer yet, grants it to themselves  -> written (T63: how an owner gets it).
# 4. Another user, designer=false                     -> written (regression: owner manages others).
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException
from backend import router_provision as rp

fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + (("  -- " + detail) if detail and not cond else ""))
    if not cond:
        fails.append(label)


SELF = "owner@acme.test"
OTHER = "tech@acme.test"
FMAP = {"designer": "field_d", "developer": "field_v"}


def _current(designer):
    return {"tenant_id": "acme", "session": {"login": SELF},
            "user": {"designer": designer, "developer": False}}


def run(target, actor_designer, want_designer):
    writes = []
    saved = [(rp, n, getattr(rp, n)) for n in
             ("_require_owner_for_user", "_br_j", "invalidate_tenant_cache",
              "refresh_session_capabilities", "is_dev_tenant")]
    try:
        rp._require_owner_for_user = lambda cur, email: (
            {"row_id": 7, "email": email, "tenant_id": "acme"}, 850, FMAP)
        rp._br_j = lambda url, method=None, body=None: writes.append(body)
        rp.invalidate_tenant_cache = lambda: None
        rp.refresh_session_capabilities = lambda *a, **k: None
        rp.is_dev_tenant = lambda tid: False
        req = rp.UserCapabilitiesRequest(email=target, designer=want_designer, developer=False)
        try:
            rp.update_user_capabilities(req, current=_current(actor_designer))
            return None, writes
        except HTTPException as e:
            return e.status_code, writes
    finally:
        for owner, attr, val in saved:
            setattr(owner, attr, val)


code, w = run(SELF, True, False)
check("self-removal of Designer is refused with 409", code == 409, "code=%r" % code)
check("a refused self-removal writes nothing", w == [], "writes=%r" % w)

code, w = run(SELF.upper(), True, False)
check("the self match ignores email case", code == 409, "code=%r" % code)

code, w = run(SELF, True, True)
check("self keeping Designer is written", code is None and w == [{"field_d": True, "field_v": False}],
      "code=%r writes=%r" % (code, w))

code, w = run(SELF, False, True)
check("self GRANTING Designer is still allowed", code is None and w and w[0]["field_d"] is True,
      "code=%r writes=%r" % (code, w))

code, w = run(OTHER, True, False)
check("removing Designer from ANOTHER user still works", code is None and w and w[0]["field_d"] is False,
      "code=%r writes=%r" % (code, w))

print("FAIL: %d" % len(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
