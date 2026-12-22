#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_osv_baseline_notes.py -- T1428: the baseline's REASONING
must survive a --regen.

osv_baseline.txt is a list of advisory ids, and an id says nothing about whether
it is a real problem here. Twelve of the thirty-two are already fixed on this
machine by an Ubuntu backport -- the version number does not move, so OSV cannot
see it -- and four are about OpenSSL bundled in a PyPI wheel we do not use. That
verdict costs an afternoon of changelog reading per package and cannot be
recovered from the id, so a --regen that dropped the comments would quietly turn
a researched list back into "32 problems", of which half are not.

Pure python: no network, no OSV query -- read_notes/write_baseline are plain
file functions.
    python3 backend/scripts/test_osv_baseline_notes.py
"""
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    import check_osv as CO
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_osv_baseline_notes", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


d = tempfile.mkdtemp(prefix="osvbase_")
p = os.path.join(d, "osv_baseline.txt")

CO.write_baseline(p, ["GHSA-aaa", "GHSA-bbb", "PYSEC-1"],
                  notes={"GHSA-aaa": "urllib3: CLOSED by Ubuntu backport",
                         "PYSEC-1": "xlsx (npm): OPEN"})
body = open(p, encoding="utf-8").read()
ok("a note is written beside its id", "GHSA-aaa   # urllib3: CLOSED by Ubuntu backport" in body, body)
# T1797 CHANGED THIS ON PURPOSE, and the old assertion is kept next to it rather
# than deleted, because the change is the whole point of that ticket. A bare id
# was INVISIBLE: no date, so nothing could ever call it stale, so it was
# permanent by construction. An id arriving with no note now gets today's date
# and says outright that nobody has ruled on it -- it was, after all, just
# looked at. The T1428 property this test exists for is untouched: a note that
# EXISTS survives a regen, word for word.
ok("an id with no note gets a dated placeholder, not silence",
   "GHSA-bbb   # reviewed:" in body and "NEW -- no verdict recorded yet." in body, body)

notes = CO.read_notes(p)
ok("the notes read back", notes.get("GHSA-aaa") == "urllib3: CLOSED by Ubuntu backport", notes)
ok("...and the placeholder reads back as a note, so the next regen keeps its date",
   "reviewed:" in notes.get("GHSA-bbb", ""), notes)
ok("header lines are not mistaken for notes",
   not [k for k in notes if k.startswith("#") or not k], sorted(notes))

# The gate must still READ the file: comments are for people, ids are for the gate.
ok("the gate still parses every id past its comment",
   CO.read_baseline(p) == {"GHSA-aaa", "GHSA-bbb", "PYSEC-1"}, CO.read_baseline(p))

# The regression this test exists for: a regen keeps what survives, drops what went.
CO.write_baseline(p, ["GHSA-aaa", "PYSEC-1"], notes=CO.read_notes(p))
again = CO.read_notes(p)
ok("a surviving id keeps its verdict across a regen",
   again.get("GHSA-aaa") == "urllib3: CLOSED by Ubuntu backport", again)
ok("an id that has gone takes its note with it", "GHSA-bbb" not in again, again)
ok("regen is idempotent (two runs, one file)",
   open(p, encoding="utf-8").read() ==
   (CO.write_baseline(p, ["GHSA-aaa", "PYSEC-1"], notes=CO.read_notes(p))
    or open(p, encoding="utf-8").read()))

# CONTROL: with no notes at all, every id still comes back dated -- there is no
# path left that writes an entry nothing can age (T1797).
CO.write_baseline(p, ["GHSA-aaa"])
ok("CONTROL: no notes passed -> still dated, never a bare id",
   "reviewed:" in CO.read_notes(p).get("GHSA-aaa", ""), CO.read_notes(p))

# The shipped file is the thing this was done for.
real = os.path.join(_ROOT, "backend", "scripts", "osv_baseline.txt")
rnotes = CO.read_notes(real)
rids = CO.read_baseline(real)
ok("every advisory in the shipped baseline carries a reason",
   rids and set(rids) == set(rnotes), sorted(set(rids) - set(rnotes)))
ok("...and each reason names the package it is about",
   all(":" in v for v in rnotes.values()), [k for k, v in rnotes.items() if ":" not in v])

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
