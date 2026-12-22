#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_prewarm_status.py -- T1010: the pre-warm leaves a record of its
run and Server stats reads it. Drives the job's real main() with an empty queue.

No database, no network.  Run: python3 backend/scripts/test_prewarm_status.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from backend import prewarm_status as ps  # noqa: E402
from backend import thumbnail_prewarm as tp  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(name)


s = ps.summary({"a": {"err": "file too large to render (9 > 5 bytes)"}, "b": {"err": "http 404"}, "c": {}},
               rendered=4, failed=1, waiting=2)
check("limits and damaged files are counted apart", (s["too_large"], s["broken"], s["waiting"]) == (1, 2, 2), s)

with tempfile.TemporaryDirectory() as d:
    check("no record yet is None", ps.read(d) is None)
    with open(os.path.join(d, ps.FILE), "w") as f:
        f.write("{broken")
    check("a damaged record is None", ps.read(d) is None)

    tp.CACHE_DIR, tp.FAILED_STATE = d, os.path.join(d, ".prewarm_failed.json")
    tp.fetch_registry = lambda: [ROW]
    tp.fetch_linked_attachments = lambda: []
    tp._cad.prune_orphans = lambda *a, **k: 0
    ROW = {"u": "u", "s": "h", "e": "txt", "m": "text/plain", "n": "a.txt", "z": 1}
    argv = sys.argv
    sys.argv = ["x", "--dry-run"]
    tp.main()
    check("a dry run leaves the record alone", ps.read(d) is None)
    sys.argv = ["x", "--only", "pdf"]
    tp.main()
    check("a partial run leaves the record alone", ps.read(d) is None)
    sys.argv = ["x"]
    rc = tp.main()
    sys.argv = argv
    got = ps.read(d)
    check("a full run writes it", rc == 0 and got and got["rendered"] == 0 and got["waiting"] == 0
          and got["age_s"] < 5, (rc, got))
    with open(os.path.join(d, ps.FILE)) as f:
        rec = json.load(f)
    check("counts only, no file names", all(isinstance(v, (int, float)) for v in rec.values()), rec)
    rec["ts"] -= 4 * 3600
    with open(os.path.join(d, ps.FILE), "w") as f:
        json.dump(rec, f)
    check("an old run shows its age", ps.read(d)["age_s"] >= 4 * 3600)

print("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS")
sys.exit(1 if FAILS else 0)
