#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2718_public.py -- sign-in and the public routes: whose limit is whose.

Run: python3 backend/scripts/test_t2718_public.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException                        # noqa: E402
from backend import attempt_guard as AG                  # noqa: E402
from backend import same_origin as SO                    # noqa: E402
from backend import router_public_form as PF             # noqa: E402
from backend import router_public_upload as PU           # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


# sign-in from another site, without any cookie
for path in ("/api/auth/login", "/api/auth/login/2fa"):
    got = SO.from_elsewhere("POST", {"sec-fetch-site": "cross-site"}, "a.test", path)
    check("another site cannot post " + path, got)
    check("... the panel can", not SO.from_elsewhere("POST", {"sec-fetch-site": "same-origin"}, "a.test", path))
    check("... and so can a script", not SO.from_elsewhere("POST", {}, "a.test", path))
check("another route without a cookie is not looked at",
      not SO.from_elsewhere("POST", {"sec-fetch-site": "cross-site"}, "a.test", "/api/public-form/x"))


# parallel attempts
def run(n, fails):
    g = AG.AttemptGuard("t", 5, 60, 60, 900)
    seen = {"checked": 0, "refused": 0}

    def one():
        with g.attempt("k") as wait:
            if wait:
                seen["refused"] += 1
                return
            seen["checked"] += 1
            time.sleep(0.02)
            g.fail("k") if fails else g.passed("k")

    ts = [threading.Thread(target=one) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return seen


got = run(30, True)
check("thirty guesses at once get five tries", got == {"checked": 5, "refused": 25}, got)
got = run(30, False)
check("thirty right sign-ins at once all pass", got == {"checked": 30, "refused": 0}, got)


class Req:
    def __init__(self):
        self.cookies, self.headers = {}, {}


short = AG.account_key(Req(), "t", "A@x.test")
check("an ordinary login is counted as before", short == "t:a@x.test", short)
check("a very long one is kept short", len(AG.account_key(Req(), "t", "a" * 60000)) < 100)

# a link of a suspended company
PF._link_active = lambda link: True
PF.tenant_id_from_host = lambda h: None
PF.request_host = lambda r: "x"
for tenant, want in (({"active": True}, None), (None, 404)):
    PF.get_tenant = lambda t: tenant
    try:
        PF._guard_public({"tenant_id": "t"}, None)
        got = None
    except HTTPException as e:
        got = e.status_code
    check("public link, company %s" % ("active" if tenant else "suspended"), got == want, got)

# one visitor does not use up the upload places of the others
PU.ip_key = lambda request: request
mine = sum(1 for _ in range(100) if PU._rate_ok("tok", "1.1.1.1"))
check("one visitor keeps their own share", mine == PU._RATE_MAX, mine)
check("another visitor still attaches a file", PU._rate_ok("tok", "2.2.2.2"))

if FAILS:
    print(f"FAIL test_t2718_public: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_t2718_public")
