#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2430: cookie Secure switch, Help turn alternation, restore point mode, ids.
Run: python3 backend/scripts/test_t2430_misc.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import session_cookie as SC  # noqa: E402
from backend.router_help import _turns  # noqa: E402
from backend.atomic_json import write_json_atomic  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


class H(dict):
    def get(self, k, d=None):
        return dict.get(self, k.lower(), d)


class Req:
    def __init__(self, scheme="http", proto=None):
        self.headers = H({"x-forwarded-proto": proto} if proto else {})
        self.url = type("U", (), {"scheme": scheme})()


os.environ.pop("COOKIE_SECURE", None)
check("default: Secure, with or without a request", SC.cookie_secure() and SC.cookie_secure(Req()))
os.environ["COOKIE_SECURE"] = "always"
check("always: Secure on http", SC.cookie_secure(Req("http")))
os.environ["COOKIE_SECURE"] = "auto"
check("auto: http LAN -> not Secure", not SC.cookie_secure(Req("http")))
check("auto: https -> Secure", SC.cookie_secure(Req("https")))
check("auto: proxy says https -> Secure", SC.cookie_secure(Req("http", "https")))
check("auto without a request stays Secure", SC.cookie_secure())
os.environ["COOKIE_SECURE"] = "never"
check("never: not Secure", not SC.cookie_secure(Req("https")))
os.environ["COOKIE_SECURE"] = "nonsense"
check("an unknown value fails safe (Secure)", SC.cookie_secure(Req("http")))
os.environ.pop("COOKIE_SECURE")

H_ = lambda r, c: {"role": r, "content": c}
check("leading assistant dropped", _turns([H_("assistant", "x"), H_("user", "a"), H_("assistant", "b")]) == [H_("user", "a"), H_("assistant", "b")])
check("same-role neighbours merge", _turns([H_("user", "a"), H_("user", "b"), H_("assistant", "c")])[0]["content"] == "a\n\nb")
check("an unanswered trailing user turn is dropped", _turns([H_("user", "a"), H_("assistant", "b"), H_("user", "c")])[-1]["role"] == "assistant")
check("junk entries ignored", _turns([None, 3, {"role": "system", "content": "x"}]) == [])

d = tempfile.mkdtemp()
p = os.path.join(d, "x.json")
write_json_atomic(p, {"a": 1}, mode=0o600)
check("a restore-point style write is born 0600", (os.stat(p).st_mode & 0o777) == 0o600, oct(os.stat(p).st_mode))

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
