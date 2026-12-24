#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1224 regression: every path that issues the session cookie must set Secure,
# HttpOnly and SameSite=Lax -- and there must be exactly ONE place that decides.
#
# Why the second half matters as much as the first: before this ticket the
# cookie was written in three handlers with the attribute list copy-pasted, and
# the audit that found the missing Secure flag named only ONE of them. A fix
# that trusted that line number would have shipped a panel where password login
# was hardened and the 2FA paths were not -- leaving the users who protected
# themselves best as the only ones exposed. So this test also fails if a fourth
# set_cookie call appears outside the shared module.
#
# Headless & network-free. Auto-discovered by edablo-build-ok.
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, ROOT)
from backend import session_cookie as sc  # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


class FakeResponse:
    def __init__(self):
        self.set_kw = None
        self.del_kw = None
        self.set_names = []
        self.del_names = []

    def set_cookie(self, **kw):
        self.set_kw = kw
        self.set_names.append(kw.get("key"))

    def delete_cookie(self, **kw):
        self.del_kw = kw
        self.del_names.append(kw.get("key"))


# ── the setter carries all three flags ───────────────────────────
r = FakeResponse()
sc.set_session_cookie(r, "tok")
check("Secure is set", r.set_kw.get("secure") is True)
check("HttpOnly is set", r.set_kw.get("httponly") is True)
check("SameSite is lax", r.set_kw.get("samesite") == "lax")
check("path is /", r.set_kw.get("path") == "/")
check("only the current name is written (T2572)", r.set_names == [sc.COOKIE])
if sc.OLD_COOKIE != sc.COOKIE:   # the published copy has one name only
    check("signing in deletes a left-over cookie of the earlier name", r.del_names == [sc.OLD_COOKIE])
    check("that deletion is Secure and on the same path",
          r.del_kw.get("secure") is True and r.del_kw.get("path") == "/")
_old, sc.OLD_COOKIE = sc.OLD_COOKIE, sc.COOKIE
r4 = FakeResponse()
sc.set_session_cookie(r4, "tok")
check("with one name for both, signing in does not delete what it wrote",
      r4.set_names == [sc.COOKIE] and r4.del_names == [])
sc.OLD_COOKIE = _old

# ── remember-me only changes lifetime, never the flags ───────────
r2 = FakeResponse()
sc.set_session_cookie(r2, "tok", remember=True)
check("remember=True gives the 30-day lifetime", r2.set_kw.get("max_age") == 2592000)
check("remember=False gives the 8-hour lifetime", r.set_kw.get("max_age") == 28800)
check("remember does not weaken Secure", r2.set_kw.get("secure") is True)

# ── logout clears with matching attributes ───────────────────────
r3 = FakeResponse()
sc.clear_session_cookie(r3)
check("delete uses the same path", r3.del_kw.get("path") == "/")
check("both names are deleted", set(r3.del_names) == {sc.COOKIE, sc.OLD_COOKIE})
check("delete is marked Secure too", r3.del_kw.get("secure") is True)

# ── nobody writes the cookie behind the module's back ────────────
# The whole point of the shared module: a new handler that hand-rolls
# set_cookie would silently reintroduce the drift this ticket removed.
stray = []
bdir = os.path.join(ROOT, "backend")
for name in sorted(os.listdir(bdir)):
    if not name.endswith(".py") or name == "session_cookie.py":
        continue
    with open(os.path.join(bdir, name), encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh, 1):
            if re.search(r"\.(set|delete)_cookie\s*\(", line):
                stray.append("%s:%d" % (name, i))
check("no set_cookie/delete_cookie outside session_cookie.py (found: %s)"
      % (", ".join(stray) or "none"), not stray)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all session-cookie flag checks passed")
