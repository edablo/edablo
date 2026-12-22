#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2409: mail cap counts recipients, known-host only for the proxy, one 401 text, formula limits."""
import os
import sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend import formula_eval as F, router_automation_email as E, router_installation as RI  # noqa: E402
from backend.formula_eval import FormulaError  # noqa: E402

passed = failed = 0


def check(name, ok):
    global passed, failed
    passed += bool(ok); failed += not ok
    print(("PASS " if ok else "FAIL ") + name)


def raises(fn):
    try:
        fn()
    except FormulaError:
        return True
    except Exception as e:   # noqa: BLE001
        print("  wrong exception", type(e).__name__, e)
    return False


# mail cap per recipient
E._sent.clear()
check("20 recipients use 20", E._over_cap("t", 20) == 40)
check("another 20", E._over_cap("t", 20) == 20)
check("another 20 -> 60 reached", E._over_cap("t", 20) == 0)
check("one more refused", E._over_cap("t", 1) == -1)
check("a call that would pass the cap uses nothing", (E._sent.clear() or E._over_cap("u", 50)) == 10 and E._over_cap("u", 11) == -1 and E._over_cap("u", 10) == 0)
check("other tenant unaffected", E._over_cap("w", 1) == 59)
src = open(os.path.join(ROOT, "backend", "router_automation_email.py")).read()
check("no per-IP limit on the route", "_rate_limit(request)" not in src)

# T2396: a demo tenant's made-up recipients are recorded, not handed to the relay
# Real domains are put together here: the public copy of this file has every e-mail address
# rewritten to example.org, which IS a simulated one (T2454).
REAL, LOOKALIKE = "@".join(("b", "firma.de")), "@".join(("a", "notexample.com"))
check("demo tenant, .example: simulated", E._simulated("demo-rental", "a.b@northfield.example"))
check("demo tenant, example.com: simulated", E._simulated("demo-rental", "a@Example.com"))
check("demo tenant, real domain: delivered", not E._simulated("demo-rental", REAL))
check("demo tenant, look-alike domain: delivered", not E._simulated("demo-rental", LOOKALIKE))
check("client tenant, .example: unchanged", not E._simulated("northwind", "a@northfield.example"))


class _MailReq:
    headers = {}
    client = type("C", (), {"host": "127.0.0.1"})()


handed, logged, kept = [], [], (E._verify_automation_key, E.mailer.deliver, E.log_change)
E._verify_automation_key = lambda request, scope: {"id": 1, "tenant_id": "demo-rental", "created_by": "x"}
E.mailer.deliver = lambda addr, subject, **k: (handed.append(addr), (E.mailer.DELIVERED, ""))[1]
E.log_change = lambda *a, **k: logged.append(a[3])
out = E.automation_email(_MailReq(), {"to": "a@firm.example, " + REAL, "subject": "s", "body": "b"})
check("mixed recipients: only the real one reaches the relay", handed == [REAL])
check("the answer and the audit say what was simulated",
      out["sent"] == 1 and out["simulated"] == 1 and logged[0]["simulated"] == ["a@firm.example"])
E._verify_automation_key, E.mailer.deliver, E.log_change = kept

# known-host
class Req:
    def __init__(self, host, hdr=None):
        self.headers = hdr or {}
        self.client = type("C", (), {"host": host})()
check("proxy direct: inside", RI._from_inside(Req("172.18.0.3")))
check("loopback: inside", RI._from_inside(Req("127.0.0.1")))
check("relayed request (X-Forwarded-For): outside", not RI._from_inside(Req("172.18.0.3", {"x-forwarded-for": "8.8.8.8"})))
check("public peer: outside", not RI._from_inside(Req("8.8.8.8")))

# machine_auth: one 401 text
ma = open(os.path.join(ROOT, "backend", "machine_auth.py")).read()
check("no 'not enabled' text", 'detail="Admin API is not enabled"' not in ma)

# formulas
for v in ("inf", "nan", "1e999", "-Infinity"):
    check(f"_to_num({v!r}) refused", raises(lambda v=v: F._to_num(v)))
check("_to_num('12.5')", F._to_num("12.5") == 12.5)
check("aware minus naive works", F._f_date_diff(["day", "2020-01-01T00:00:00Z", F._f_today([])]) > 0)
check("bad date_diff input is FormulaError", raises(lambda: F._f_date_diff(["day", "zzz", "2020-01-01"])))
check("datetime_format capped", raises(lambda: F._f_datetime_format(["2020-01-01", "%c" * 5000])))
check("left huge", raises(lambda: F._f_left(["a", 1e308])))
check("right huge", raises(lambda: F._f_right(["a", 1e308])))
check("left normal", F._f_left(["abc", 2]) == "ab")
print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
