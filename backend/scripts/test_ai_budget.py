#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_budget.py -- T2109: monthly AI credits, 80% alert / 100% block.
#   python3 backend/scripts/test_ai_budget.py        (no database: DB seams are patched)
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402
from backend import ai_budget as b  # noqa: E402
from backend import plan_limits as pl  # noqa: E402

FAIL = 0


def check(name, cond):
    global FAIL
    print(("  ok  " if cond else "FAIL  ") + name)
    FAIL += 0 if cond else 1


check("200 credits per USD (1 credit = EUR 0.01, markup 2)", pl.CREDITS_PER_USD == 200)
check("level 0 under 80%", b.level_of(79, 100) == 0)
check("level 80 at exactly 80%", b.level_of(80, 100) == 80)
check("level 100 at the limit", b.level_of(100, 100) == 100 and b.level_of(150, 100) == 100)
check("no limit -> level 0", b.level_of(10**6, None) == 0 and b.level_of(10**6, 0) == 0)

state = {"lim": 100, "used": 0}
b.credits_limit = lambda t: state["lim"]
b.credits_used = lambda t, now=None: state["used"]

state["used"] = 50
b.check("t", "help-ask")
check("50% passes", True)
state["used"] = 85
b.check("t", "help-ask")
check("85% still passes (alert only)", True)
state["used"] = 100
try:
    b.check("t", "help-ask")
    check("100% blocks", False)
except HTTPException as e:
    check("100% blocks with 429 and a readable message", e.status_code == 429 and "credits" in e.detail)
b.check("t", "builder_mcp")
check("builder_mcp is exempt (model is the customer's)", True)
state["lim"] = None
b.check("t", "help-ask")
check("no monthly limit -> never blocks", True)
st = b.status("t")
check("status without limit has None limit/pct", st["limit"] is None and st["pct"] is None)
state["lim"] = 200
state["used"] = 170
st = b.status("t")
check("status 85% -> level 80, pct 85", st["pct"] == 85 and st["level"] == 80)

# alert fires ONCE per level
claims, sent = set(), []
b._claim = lambda t, p, l: (t, p, str(l)) not in claims and not claims.add((t, p, str(l)))
b._release = lambda t, p, l: claims.discard((t, p, str(l)))
b._owner_email = lambda t: "owner@example.com"
b._notify_operator = lambda text: sent.append(("op", text)) or True
import backend.mailer as mailer  # noqa: E402
mailer.deliver = lambda to, subj, html="", text="": (sent.append(("mail", to, subj, text)), ("delivered", ""))[1]
b._alert_budget("t")
b._alert_budget("t")
check("80% alert sent once (operator + mail)", sorted(s[0] for s in sent) == ["mail", "op"])
mail = [s for s in sent if s[0] == "mail"][0]
check("mail is English and names used/limit", "170 of 200" in mail[3] and mail[1] == "owner@example.com")
state["used"] = 200
b._alert_budget("t")
check("100% is a separate alert", len(sent) == 4)
state["used"] = 10
before = len(sent)
b._alert_budget("t")
check("below 80% sends nothing", len(sent) == before)

# transient mail failure retries the MAIL only; permanent keeps its claim
claims.clear()
sent.clear()
state["used"] = 170
mailer.deliver = lambda *a, **k: (sent.append(("mail",)), ("transient", "x"))[1]
b._alert_budget("t")
b._alert_budget("t")
check("transient mail failure: mail retried, operator told ONCE",
      [s[0] for s in sent].count("mail") == 2 and [s[0] for s in sent].count("op") == 1)
claims.clear()
sent.clear()
mailer.deliver = lambda *a, **k: (sent.append(("mail",)), ("permanent", "domain not found"))[1]
b._alert_budget("t")
b._alert_budget("t")
b._alert_budget("t")
check("permanent mail failure: one attempt, one operator message",
      [s[0] for s in sent].count("mail") == 1 and [s[0] for s in sent].count("op") == 1)

# T2435: a burst of AI calls is ONE worker thread, not a thread per call, and a
# tenant already queued is checked once for the whole burst.
import threading as _th  # noqa: E402
import time as _time  # noqa: E402
_seen, _gate = [], _th.Event()
b._alert_budget = lambda t: (_gate.wait(2), _seen.append(t))
b._alert_daily = lambda: None
_before = _th.active_count()
b.after_record("acme")                 # worker starts, blocks on the gate with acme
_time.sleep(0.05)
for _ in range(200):
    b.after_record("acme")
    b.after_record("beta")
check("200 AI calls add at most one thread", _th.active_count() - _before <= 1)
_gate.set()
for _ in range(100):
    if len(_seen) >= 3:
        break
    _time.sleep(0.02)
_time.sleep(0.05)
check("the burst is checked once per tenant, not 400 times",
      sorted(_seen) == ["acme", "acme", "beta"])

print("FAIL=%d" % FAIL)
sys.exit(1 if FAIL else 0)
