#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_osv_review_dates.py -- T1797.

A BASELINE ENTRY WITHOUT A DATE IS PERMANENT BY CONSTRUCTION. The scan is green
for exactly as long as an id sits on the list, so the measure of risk stops
growing while the risk does not -- and a verdict like "Ubuntu backported this"
is a statement about a package VERSION, which moves.

What is pinned here is the part that would rot quietly:

  1. A REGEN IS NOT A REVIEW. If --regen restamped every entry, the date would
     record the last time somebody ran a script, which is worse than no date:
     it would read as diligence.
  2. A NEW entry gets today, because it genuinely was just looked at -- and it
     says so, rather than arriving dateless and invisible.
  3. --reviewed REFUSES an unknown id. A command that succeeds while changing
     nothing would let a typo record "I re-checked this".
  4. AGE NEVER FAILS THE RUN. A gate red on a calendar blocks every session for
     something no commit caused (T1665). The age is carried on the OK line
     instead, where it cannot be read past.

No network: the parsing and rewriting are what can regress, and they are pure.

Run: python3 backend/scripts/test_osv_review_dates.py
"""
import datetime
import importlib.util
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GATE = os.path.join(ROOT, "backend", "scripts", "check_osv.py")

spec = importlib.util.spec_from_file_location("check_osv", GATE)
osv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(osv)

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  => " + str(detail)[:300]))
    if not cond:
        FAILS.append(name)


# ---- the date vocabulary ---------------------------------------------------
check("a review date is read out of a note",
      osv.review_date("reviewed:2026-09-06  cryptography: OPEN.") == datetime.date(2026, 9, 6))
check("a note with no date reads as None (not as today)",
      osv.review_date("cryptography: OPEN.") is None)
check("a malformed date reads as None rather than crashing the scan",
      osv.review_date("reviewed:2026-13-99  x") is None)
check("an empty note is safe", osv.review_date("") is None and osv.review_date(None) is None)

# ---- a regen keeps the date, and dates only what is new --------------------
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "osv_baseline.txt")
    osv.write_baseline(path, ["GHSA-old"], notes={"GHSA-old": "reviewed:2020-01-01  verdict."},
                       today=datetime.date(2026, 9, 20))
    notes = osv.read_notes(path)
    check("1. a regen does NOT restamp an entry that has a date",
          osv.review_date(notes["GHSA-old"]) == datetime.date(2020, 1, 1), notes)
    check("...and it keeps the verdict beside it",
          "verdict." in notes["GHSA-old"], notes)

    osv.write_baseline(path, ["GHSA-old", "GHSA-new"], notes=notes,
                       today=datetime.date(2026, 9, 20))
    notes = osv.read_notes(path)
    check("2. an entry arriving with NO note is stamped today",
          osv.review_date(notes["GHSA-new"]) == datetime.date(2026, 9, 20), notes)
    check("...and says outright that nobody has ruled on it yet",
          "NEW" in notes["GHSA-new"], notes["GHSA-new"])
    check("...while the old entry still holds its own date",
          osv.review_date(notes["GHSA-old"]) == datetime.date(2020, 1, 1), notes)
    check("the ids survive a regen as ids",
          osv.read_baseline(path) == {"GHSA-old", "GHSA-new"}, osv.read_baseline(path))

# ---- --reviewed refuses what it cannot stamp -------------------------------
r = subprocess.run([sys.executable, GATE, "--root", ROOT, "--reviewed", "GHSA-does-not-exist"],
                   capture_output=True, text=True)
check("3. --reviewed REFUSES an id that is not on the list", r.returncode == 2, r.returncode)
check("...and says nothing was stamped", "Nothing was stamped" in r.stdout, r.stdout[:200])
before = open(os.path.join(ROOT, "backend", "scripts", "osv_baseline.txt"), encoding="utf-8").read()
check("...and CONTROL: the file on disk is untouched by the refusal",
      before == open(os.path.join(ROOT, "backend", "scripts", "osv_baseline.txt"),
                     encoding="utf-8").read())

# ---- every shipped entry carries a date ------------------------------------
live = osv.read_notes(os.path.join(ROOT, "backend", "scripts", "osv_baseline.txt"))
missing = sorted(k for k, v in live.items() if osv.review_date(v) is None)
check("every entry in the shipped baseline carries a review date",
      not missing, missing)
check("...and none of them is dated in the future (a date nobody could have earned)",
      all(osv.review_date(v) <= datetime.date.today() for v in live.values()), "")

# ---- the threshold is a real number, and age is not a failure --------------
check("4. the staleness threshold is a quarter, not a decoration",
      30 <= osv.STALE_DAYS <= 180, osv.STALE_DAYS)
src = open(GATE, encoding="utf-8").read()
tail = src[src.index("if not hits:"):]
check("...and the stale branch lives on the OK path, so it cannot fail the run",
      "older than %d days" in tail and "return 0" in tail, "")
check("...and says so where a reader will see it",
      "a calendar must not turn the " in src and "branch red for every session" in src,
      "the sentence wraps across two source lines; assert on both halves")

print()
if FAILS:
    print("FAILED %d:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("osv review dates OK")
