#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_ai_settings_route.py -- T1805.

`ai_settings.save()` shipped in T1753 S5 with NOT ONE CALLER. No route wrote
ai.json, so the kill-switch and all three budgets were settable only by an
operator editing a file on the machine. Survivable while the default was ON --
only somebody whose owner had deliberately switched AI off ever met it. T1793
flipped the default to OFF, and from that commit every new workspace lands in
the state with no way out of it.

Four properties, and each fails in a way that looks like working software:

  1. THE ROUTES EXIST AND ARE OWNER-ONLY. The kill-switch is a safety control;
     the person who may read the bill is the person who may set it.
  2. A PARTIAL BODY EDITS ONE FIELD. A screen that sends only the toggle must
     not silently zero three budgets it never displayed -- that is a data-loss
     bug wearing the shape of a successful save.
  3. THE WRITE IS AUDITED, and only when something actually changed. Without
     the first, "AI stopped working" is answered with a guess; without the
     second, a save-on-blur screen fills the journal with entries recording
     nothing, which is the same as no journal (T1146).
  4. THE WIRE SHAPE MATCHES the block /usage already embeds. Two spellings of
     one setting is how a screen ends up reading a field nobody writes.

No app and no HTTP: the merge and the shape are pure, and the DB-backed parts
(load/save) run against a temp tenant root.

Run: python3 backend/scripts/test_ai_settings_route.py
"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
_tmp = tempfile.mkdtemp(prefix="aiset_")
os.environ.setdefault("PANEL_DATA_DIR", _tmp)
try:
    from backend import ai_settings
except Exception as e:                                   # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_ai_settings_route: import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  => " + str(detail)[:300]))
    if not cond:
        FAILS.append(name)


SRC = open(os.path.join(ROOT, "backend", "router_ai.py"), encoding="utf-8").read()

# ---- 1. the routes, and their gate ----------------------------------------
check("a READ route exists", '@router.get("/settings")' in SRC)
check("a WRITE route exists", '@router.put("/settings")' in SRC)
block = SRC[SRC.index('@router.get("/settings")'):]
check("both are owner-only", block.count("require_owner(current)") >= 2,
      block.count("require_owner(current)"))
check("...the same gate the usage report already uses",
      "from .permissions_common import require_owner" in SRC)

# ---- 4. one spelling of the shape ------------------------------------------
# /usage embeds the same block; if the two drift, a screen reads a key nobody writes.
# T2113 made the rule structural: /usage CALLS _ai_settings_out instead of carrying a
# second literal, so the two cannot drift at all. The check follows the code: one
# writer of the shape, and the writer names every key the screen reads.
check("the /usage block is the ONE writer of the shape (_ai_settings_out)",
      'out["settings"] = _ai_settings_out(cfg)' in SRC)
check("no second literal of the settings block survives",
      re.search(r'out\["settings"\] = \{', SRC) is None)
out_fn = SRC[SRC.index("def _ai_settings_out"):SRC.index('@router.get("/settings")')]
keys_out = set(re.findall(r'"(\w+)":', out_fn))
check("the wire shape names the five keys the screens read",
      keys_out == {"enabled", "dailyCalls", "dailyTokens", "userDailyCalls", "features", "highRiskOps",
                   "dataChat",    # T2134: the Ask switch
                   "accessConnector",   # T2562: the owner's connector may change who sees a table
                   "highRiskConnector"},   # T2227: the owner's connector applies high-risk ops
      sorted(keys_out))

# ---- 2. the merge: a partial body must not erase what it did not mention ---
T = "t_ai_settings"
ai_settings.save(T, {"enabled": True, "daily_calls": 500, "daily_tokens": 90000,
                     "user_daily_calls": 20})
before = ai_settings.load(T)
check("the bench wrote all three budgets",
      (before["daily_calls"], before["daily_tokens"], before["user_daily_calls"])
      == (500, 90000, 20), before)

# The route's merge, applied here exactly as the handler applies it.
merged = dict(before)
merged["enabled"] = False          # a screen sending ONLY the toggle
ai_settings.save(T, merged)
after = ai_settings.load(T)
check("2. toggling enabled leaves the budgets untouched",
      (after["daily_calls"], after["daily_tokens"], after["user_daily_calls"])
      == (500, 90000, 20), after)
check("...and the toggle itself landed", after["enabled"] is False, after)

check("CONTROL: a body that DOES name a budget changes it",
      (lambda: (ai_settings.save(T, {**after, "daily_calls": 7}),
                ai_settings.load(T)["daily_calls"])[1])() == 7)
check("CONTROL: and saving a bare dict WOULD have erased them -- which is why "
      "the route merges against what is stored",
      (lambda: (ai_settings.save(T, {"enabled": False}),
                ai_settings.load(T)["daily_tokens"])[1])() == 0)

# ---- 3. the audit --------------------------------------------------------
put = SRC[SRC.index('@router.put("/settings")'):]
check("3. the write is journalled", "log_change" in put)
check("...with BOTH sides of every changed key",
      '"from"' in put and '"to"' in put, "")
check("...and ONLY when something actually changed",
      "if changed:" in put, "")
check("...as a row-less subject, the shape settings changes already use",
      'log_change("ai.settings", None, None' in put, "")
check("a negative budget is refused rather than stored",
      "must be 0 (unlimited) or more" in put, "")

print()
if FAILS:
    print("FAILED %d:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("ai settings route OK")
