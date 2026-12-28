#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2693: writes made with the sign-in cookie are accepted from the workspace's own pages.

Run: python3 backend/scripts/test_same_origin_writes.py   (no database, no network)
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend.same_origin import from_elsewhere  # noqa: E402
from backend.session_cookie import COOKIE  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


ME = {"cookie": "a=1; %s=tok" % COOKIE}
ASKED = "acme.example.com"


def h(**more):
    return dict(ME, **{k.replace("_", "-"): v for k, v in more.items()})


for site in ("same-site", "cross-site"):
    check("POST from a %s page is refused" % site, from_elsewhere("POST", h(sec_fetch_site=site), ASKED))
for site in ("same-origin", "none"):
    check("POST, %s, passes" % site, not from_elsewhere("POST", h(sec_fetch_site=site), ASKED))
check("reads are not looked at", not from_elsewhere("GET", h(sec_fetch_site="cross-site"), ASKED))
check("without the session cookie nothing changes", not from_elsewhere("POST", {"sec-fetch-site": "cross-site"}, ASKED))
check("older browser: own Origin passes", not from_elsewhere("PATCH", h(origin="https://acme.example.com"), ASKED))
check("older browser: another Origin is refused", from_elsewhere("DELETE", h(origin="https://other.example.com"), ASKED))
check("a client that is not a browser passes", not from_elsewhere("POST", h(), ASKED))
with open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8") as f:
    check("the application uses it", "app.add_middleware(SameOriginWrites)" in f.read())

if FAILS:
    sys.exit(1)
print("all passed")
