#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_stat_endpoint_call_signature.py -- T797 / class guard.

THE TRAP, THREE TIMES NOW. router_stat.get_stat is a DECORATED FastAPI endpoint:

    hostTable: str = Query(None)

An in-process caller that leaves an argument out does NOT get None -- it gets the
`Query(None)` DEFAULT OBJECT, which is truthy. So

    if hostTable and hostRow and linkField:
        require_table_in_tenant(hostTable, ...)   # int(Query) -> TypeError

fires for every direct caller. Hit by the pivot export (T1111), by the section
stat rule (T1076), and -- measured on beta 2026-08-25 -- by _render_stat, where
the except turned it into the placeholder "Value unavailable" on EVERY printed
stat tile, on every print route (page, section, widget, drill), while the screen
showed the number perfectly.

This test does not re-check one call site; it checks the CLASS for the file that
kept re-committing it. It drives the pdf_render entry points with a get_stat
stub that refuses any argument still carrying a FastAPI params object, and fails
if one arrives -- so the next person who adds a parameter to get_stat, or a
fourth in-process call, hears about it here instead of in a blank PDF.

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_stat_endpoint_call_signature.py
"""

import os
import sys
import json

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402  -- T1507

try:
    from backend import pdf_render
    from backend import router_stat
    from fastapi import params as _fastapi_params
except Exception as exc:                                  # pragma: no cover
    # T1507: one skip policy for the whole suite. A blanket skip here answered
    # "nothing to see" in green when the module was simply broken -- and
    # edablo-build-ok read that as a pass after every deploy.
    skip_import("test_stat_endpoint_call_signature", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  [" + str(detail) + "]") if detail else ""))


import inspect
SIG = [p for p in inspect.signature(__import__("backend.router_stat", fromlist=["x"]).get_stat).parameters
       if p != "current"]


class _Body:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode()


leaked = {}


def _strict_get_stat(**kw):
    """Stand-in for the endpoint.

    The check is OMISSION, not a bad value: a Query default never appears in the
    caller's kwargs -- it materialises INSIDE the real function for whatever the
    caller left out. So the stub compares what it received against the endpoint's
    real signature, and anything missing is the bug. (Stubbing and then looking
    for Param objects in kw passes whether or not the fix is present -- measured,
    and it is exactly the shape of test that proves nothing.)
    """
    missing = [p for p in SIG if p not in kw]
    if missing:
        leaked["missing"] = missing
    bad = {k: type(v).__name__ for k, v in kw.items()
           if isinstance(v, _fastapi_params.Param)}
    if bad:
        leaked["fastapi_defaults"] = bad
    return _Body({"value": 42, "fieldMeta": None})


def _drive_render_stat():
    leaked.clear()
    orig = router_stat.get_stat
    router_stat.get_stat = _strict_get_stat
    try:
        w = {"id": "w1", "type": "stat", "config": {"title": "T", "tableId": "938"}}
        state = {"kind": "stat", "mode": "single",
                 "query": {"tableId": "938", "aggregation": "count_records",
                           "field": "", "where": "", "filters": ""}}
        return pdf_render._render_stat(w, state, {"tenant_id": "t"}, "p1")
    finally:
        router_stat.get_stat = orig


html = _drive_render_stat()
check("_render_stat supplies EVERY parameter of get_stat, none left to its default",
      not leaked, str(leaked))
check("_render_stat renders the value instead of the 'unavailable' placeholder",
      "Value unavailable" not in (html or ""), (html or "")[:120])

# The endpoint's own signature is the thing that makes this fragile: if a new
# parameter appears, the callers above must learn about it.
check("get_stat still has the three record-scope parameters this guards",
      all(p in SIG for p in ("hostTable", "hostRow", "linkField")), SIG)

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
raise SystemExit(1 if FAIL else 0)
