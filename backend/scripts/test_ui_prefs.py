#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_ui_prefs.py -- T1526: the per-user UI preference store keeps
its ONE promise, which is isolation: a caller reads and writes their own row and
nobody else's, because (tenant_id, login) come from the SESSION and never from the
request. The DB is never touched here -- every assertion below exercises a path that
returns before pg_connect, so this runs anywhere.
    python3 backend/scripts/test_ui_prefs.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import ui_prefs
    from backend.router_ui_prefs import _me
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_ui_prefs", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    if cond:
        passed += 1; print("PASS ", label)
    else:
        failed += 1; print("FAIL ", label, '--', extra)

# 1. identity comes from the SESSION. The body is not consulted, and could not be:
#    _me sees only `current`. This is the whole isolation claim of the table.
cur = {"session": {"login": "  Owner@EXAMPLE.org "}, "tenant_id": " SANDBOX ",
       "value": {"login": "victim@example.com"}}
login, tid = _me(cur)
ok("login comes from the session and is lowercased/trimmed", login == "owner@example.org", login)
ok("tenant comes from the session and is lowercased/trimmed", tid == "sandbox", tid)
ok("a login-looking field elsewhere in the payload is ignored", "victim" not in (login or ""), login)

# 2. no session login -> no row is addressable at all, and the store says so
#    WITHOUT reaching the database (a missing identity is not a DB question).
ok("get_all with no login returns {} ", ui_prefs.get_all("sandbox", "") == {})
ok("get_all with None login returns {}", ui_prefs.get_all("sandbox", None) == {})
ok("set_pref with no login refuses", ui_prefs.set_pref("sandbox", "", "k", 1) is False)
ok("set_pref with an empty key refuses", ui_prefs.set_pref("sandbox", "a@b.c", "   ", 1) is False)

# 3. the anonymous tenant is a real tenant key (''), not a wildcard: a blank tenant
#    must not silently widen a lookup to every tenant's rows.
l2, t2 = _me({"session": {"login": "a@b.c"}, "tenant_id": ""})
ok("blank tenant resolves to None rather than a wildcard string", t2 is None, t2)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
