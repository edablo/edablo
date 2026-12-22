#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_history_snapshot_collision_t2446.py -- T2446.
#
# The rotational pre-write copies are named <epoch_ms>.json. Two writes inside
# one millisecond used to get the SAME name, so the second copy overwrote the
# first and the history lost a step (the red CI of test_template_apply_rev_t2438
# "D. ... with a .history copy"). Time is FROZEN here -- no sleep -- so the
# collision is certain, not a 1-in-15 accident.
#   A. page-config _backup_prev, 3 calls at one frozen ms -> 3 distinct snapshots
#   B. sidebar _backup_prev, same
#   C. template apply's sidebar write (app_template_apply._write_sidebar), same
#   D. names stay <digits>.json, sorted newest-first by name = newest-first by time
#   E. the .meta.json sidecar lands next to ITS snapshot (not a neighbour's)
#
#   python3 backend/scripts/test_history_snapshot_collision_t2446.py
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import router_pageconfig as rp  # noqa: E402
from backend import router_sidebar as rs  # noqa: E402
from backend import app_template_apply as ata  # noqa: E402
from backend import provenance  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


FROZEN = 1_800_000_000.123
time.time = lambda: FROZEN   # every module reads time.time() through the module object
BASE = int(FROZEN * 1000)
TMP = tempfile.mkdtemp(prefix="t2446_")


def snaps(d):
    return sorted(e for e in os.listdir(d) if e.endswith(".json") and not e.endswith(".meta.json")) if os.path.isdir(d) else []


def well_formed(names):
    return all(n[:-5].isdigit() for n in names)


# A. page-config
pc = os.path.join(TMP, "pc"); os.makedirs(pc)
f = os.path.join(pc, "x_p.json")
for i in range(3):
    with open(f, "w") as fh:
        json.dump({"v": i}, fh)
    rp._backup_prev(f, "x_p")
a = snaps(os.path.join(pc, ".history", "x_p"))
check("A. page-config: 3 writes at one ms -> 3 snapshots", len(a) == 3)
check("A. first keeps the plain epoch_ms name", f"{BASE}.json" in a)
vals = sorted(json.load(open(os.path.join(pc, ".history", "x_p", n)))["v"] for n in a)
check("A. all three states preserved (0,1,2)", vals == [0, 1, 2])
check("D. names are <digits>.json", well_formed(a))
check("D. name order = time order", [json.load(open(os.path.join(pc, ".history", "x_p", n)))["v"] for n in a] == [0, 1, 2])

# B. sidebar
sb = os.path.join(TMP, "sb"); os.makedirs(sb)
g = os.path.join(sb, "full_config.json")
for i in range(3):
    with open(g, "w") as fh:
        json.dump({"v": i}, fh)
    rs._backup_prev(g)
b = snaps(os.path.join(sb, ".history"))
check("B. sidebar: 3 writes at one ms -> 3 snapshots", len(b) == 3 and well_formed(b))

# C. template-apply sidebar write
tp = os.path.join(TMP, "tp"); os.makedirs(tp)
ata._sidebar_path = lambda tenant_id: os.path.join(tp, "full_config.json")
state = None
for i in range(3):
    doc = {"sections": [], "n": i}
    ata._write_sidebar("sandbox", doc, state)
    state = json.load(open(os.path.join(tp, "full_config.json")))
c = snaps(os.path.join(tp, ".history"))
check("C. template apply: writes with a stored state at one ms -> 2 snapshots", len(c) == 2 and well_formed(c))

# E. sidecar next to its own snapshot
provenance.get_provenance = lambda: {"origin": "ai"}
sc = os.path.join(TMP, "sc"); os.makedirs(sc)
h = os.path.join(sc, "x_q.json")
for i in range(2):
    with open(h, "w") as fh:
        json.dump({"v": i}, fh)
    rp._backup_prev(h, "x_q", actor="u%d" % i)
hd = os.path.join(sc, ".history", "x_q")
metas = sorted(e for e in os.listdir(hd) if e.endswith(".meta.json"))
check("E. two snapshots, two sidecars", len(snaps(hd)) == 2 and len(metas) == 2)
check("E. each sidecar named after its snapshot", all(m[:-10] + ".json" in snaps(hd) for m in metas))

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'OK' if not FAILS else 'FAILED'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
