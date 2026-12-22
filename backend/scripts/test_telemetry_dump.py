#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_telemetry_dump: the periodic JSONL dump writes INCREMENTS (T2021).

The daily report sums lines, so the contract is: each line carries only what
happened since the previous one, maxima are this period's own, a second line
over a quiet period reads zero (not the first line again), retention deletes
only this env's old files, and a failed write never raises.

Pure stdlib; drives dev_stats.req_start/req_end directly and writes into a
temporary directory via $EDABLO_TELEMETRY_DIR.

    python3 backend/scripts/test_telemetry_dump.py
"""
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TMP = tempfile.mkdtemp(prefix="t2021_")
os.environ["EDABLO_TELEMETRY_DIR"] = TMP
os.environ["PANEL_ENV"] = "live"
import backend.dev_stats as ds          # noqa: E402
import backend.telemetry_dump as td     # noqa: E402

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append(f"{label}: got {got!r}, want {want!r}")


def hit(tenant, path, status, n=1):
    for _ in range(n):
        t0 = ds.req_start(tenant)
        ds.req_end(tenant, "GET", path, status, t0)


def lines():
    out = []
    for name in sorted(os.listdir(TMP)):
        with open(os.path.join(TMP, name)) as f:
            out += [json.loads(x) for x in f]
    return out


# Period 1: 3x 200 + 1x 500 on northwind, 2x 404 on "-".
hit("northwind", "/api/rows/12", 200, 3)
hit("northwind", "/api/boom", 500)
hit("-", "/nope", 404, 2)
path = td.write_once()
check("write returns a path", bool(path and path.startswith(TMP)), True)
check("file name", os.path.basename(path or ""), "live-" + time.strftime("%Y%m%d") + ".jsonl")
l1 = lines()[-1]
check("first.first", l1["first"], True)
check("first.requests", l1["requests"], 6)
check("first.s2xx/s4xx/s5xx", (l1["s2xx"], l1["s4xx"], l1["s5xx"]), (3, 2, 1))
check("first.errors_n", l1["errors_n"], 3)
check("endpoint normalised", any(e["path"] == "GET /api/rows/:n" and e["count"] == 3
                                 for e in l1["slow_endpoints"]), True)
ten = {t["tenant"]: t for t in l1["tenants"]}
check("tenant northwind", (ten["northwind"]["total"], ten["northwind"]["e5"]), (4, 1))
check("tenant -", (ten["-"]["total"], ten["-"]["e4"]), (2, 2))
check("in_flight_hw", l1["in_flight_hw"], 1)
check("rps_max sees the last, still-open second", l1["rps_max"] >= 1, True)
check("latency.n", l1["latency"]["n"], 6)
check("since is process start", l1["since"], round(ds._STARTED, 3))
check("pool present", isinstance(l1["pool"], dict), True)

# Period 2: quiet -> zeros, not a repeat of period 1.
time.sleep(0.01)
td.write_once()
l2 = lines()[-1]
check("second.first", l2["first"], False)
check("second.requests", l2["requests"], 0)
check("second.errors", (l2["errors_n"], l2["errors"]), (0, []))
check("second.tenants", l2["tenants"], [])
check("second.slow", l2["slow_endpoints"], [])
check("second.latency.n", l2["latency"]["n"], 0)
check("second.rps_max not carried over", l2["rps_max"], 0)
check("second.pool increments non-negative",
      all(l2["pool"][k] >= 0 for k in ("checkouts", "waited", "exhausted")), True)

# Period 3: one more request is counted once.
hit("northwind", "/api/rows/9", 200)
td.write_once()
check("third.requests", lines()[-1]["requests"], 1)

# Retention: an old live- file goes, an old dev- file and a non-dated file stay.
for name in ("live-20000101.jsonl", "dev-20000101.jsonl", "live-notes.jsonl"):
    open(os.path.join(TMP, name), "w").close()
td._STATE["pruned_day"] = None
td.write_once()
left = set(os.listdir(TMP))
check("old live pruned", "live-20000101.jsonl" in left, False)
check("old dev kept (other process owns it)", "dev-20000101.jsonl" in left, True)
check("undated kept", "live-notes.jsonl" in left, True)

# A write failure is logged, not raised, and recovers.
os.environ["EDABLO_TELEMETRY_DIR"] = os.path.join(TMP, "live-20000101.jsonl", "x")
open(os.path.join(TMP, "live-20000101.jsonl"), "w").close()   # a FILE where a dir must be
check("failed write returns None", td.write_once(), None)
check("failed flag", td._STATE["failed"], True)
os.environ["EDABLO_TELEMETRY_DIR"] = TMP
check("recovers", bool(td.write_once()), True)
check("flag cleared", td._STATE["failed"], False)

# The final (shutdown) line is written once; nothing after it.
check("final writes", bool(td.write_once(final=True)), True)
check("after final: no-op", td.write_once(), None)
check("second final: no-op", td.write_once(final=True), None)

shutil.rmtree(TMP, ignore_errors=True)
if FAILS:
    print("test_telemetry_dump: FAIL")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("test_telemetry_dump: OK")
