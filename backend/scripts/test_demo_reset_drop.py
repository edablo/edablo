#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2396 S8 -- demo_reset waits for a drop that outlives its request, and still fails
when the table stays or when Baserow refuses."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import demo_reset as R                              # noqa: E402
from fastapi import HTTPException                   # noqa: E402

bad = 0


def case(name, code, lists, want_error):
    """lists = the table ids Baserow still reports, one entry per poll (the last repeats)."""
    global bad
    clock = [0]
    R.time = type("T", (), {"monotonic": staticmethod(lambda: clock[0]),
                            "sleep": staticmethod(lambda s: clock.__setitem__(0, clock[0] + s))})
    left = list(lists)

    def br(path, method="GET", *_a):
        if method == "DELETE":
            if code:
                raise HTTPException(code, "x")
            return None
        return [{"id": i} for i in (left.pop(0) if len(left) > 1 else left[0])]
    R._br_j = br
    try:
        R._drop_table(1, 7, wait=30)
        got = False
    except HTTPException:
        got = True
    bad += got != want_error
    print(("ok   " if got == want_error else "FAIL ") + name)


case("a quick drop", 0, [[7]], False)
case("a slow drop that lands later", 502, [[7, 8], [8]], False)
case("a table that never goes is an error", 502, [[7, 8]], True)
case("a refusal is an error at once", 409, [[8]], True)
sys.exit(1 if bad else 0)
