#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_bulk_failure_status.py -- regression guard for T1292.

A bulk write that Baserow REFUSED used to leave this endpoint as 502, the same
status a dead gateway produces. The client acts on that difference: 502/503/504
mean "we do not know whether it landed", so it keeps the optimistic value and
tells the user the server is still saving, while a 4xx means "it did not land",
which rolls the cells back and says so (useTableData._writeOutcomeUncertain).

Measured 2026-08-31: clearing a `rating` cell with null -- panel validation lets
it through, Baserow rejects it with 422 "This field may not be null" -- reported
"Still saving on the server" about a write that was refused outright. The maintainer's
requirement is the opposite: a save error must come back as a save error.

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_bulk_failure_status.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.router_baserow_write import _bulk_failure_status as st
except Exception as e:                                  # noqa: BLE001
    skip_import("test_bulk_failure_status", e)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


# A refusal keeps its own status: the client must roll back and say so.
check("422 validation refusal stays 422", st([{"status": 422, "error": "x"}]) == 422)
check("403 permission refusal stays 403", st([{"status": 403, "error": "x"}]) == 403)
check("404 stays 404", st([{"status": 404, "error": "x"}]) == 404)
check("400 stays 400", st([{"status": 400, "error": "x"}]) == 400)

# Anything that does NOT prove the write was rejected must stay 502, because the
# client is right to treat it as "outcome unknown" and keep the value on screen.
check("a Baserow 500 reads as 502", st([{"status": 500, "error": "x"}]) == 502)
check("a Baserow 502 reads as 502", st([{"status": 502, "error": "x"}]) == 502)
check("504 reads as 502", st([{"status": 504, "error": "x"}]) == 502)
check("no status at all -> 502", st([{"error": "connection reset"}]) == 502)
check("status None -> 502", st([{"status": None, "error": "x"}]) == 502)
check("non-int status -> 502", st([{"status": "422", "error": "x"}]) == 502)
check("empty error list -> 502", st([]) == 502)
check("None entry -> 502", st([None]) == 502)

# The FIRST failure decides, matching the detail message the endpoint sends.
check("the first error decides",
      st([{"status": 422, "error": "a"}, {"status": 500, "error": "b"}]) == 422)

print()
if FAILS:
    print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("test_bulk_failure_status: all checks passed")
