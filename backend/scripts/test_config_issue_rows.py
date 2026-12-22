#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Regression guard for the two T1280 decisions in the Health Center `config` domain.
Run: cd /path/to/edablo && python3 backend/scripts/test_config_issue_rows.py

Both are PURE on purpose -- they were inline conditions until T1280, which is why
neither could be pinned. No DB, no network here; the live pass is the scan itself.

Why these two and not the scan: the `config` domain shipped in T1277 and the maintainer hit
both defects the same week. A row on a DELETED TABLE could not be opened (its own
"open this table" answered API 404) and could not be repaired -- four of nine rows
on northwind were exactly that. And a saved Raw Data view has NO page path, so it
rendered as the bare view name: "All records", three times over, which answers
"what" and never "where".
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.health_scan import _usage_is_reachable, _config_row_title   # noqa: E402

fails = 0


def check(label, got, want):
    global fails
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + label + ("" if ok else "  got=%r want=%r" % (got, want)))
    if not ok:
        fails += 1


LIVE = {859, 868}

# --- reachability ---------------------------------------------------------
check("a usage on a live table is reachable",
      _usage_is_reachable({"table_id": 859}, LIVE), True)
check("a usage on a DELETED table is not -- the place is gone",
      _usage_is_reachable({"table_id": 929}, LIVE), False)
check("a string table id resolves like the int it is",
      _usage_is_reachable({"table_id": "859"}, LIVE), True)
# A page-scoped usage carries no table: it is reached by its page id, so dropping
# it for "no table" would silently hide the one row that IS navigable.
check("no table at all stays -- a page reference is reached by its page",
      _usage_is_reachable({"table_id": None}, LIVE), True)
check("garbage where a table id should be is not reachable",
      _usage_is_reachable({"table_id": "nope"}, LIVE), False)

# --- the title ------------------------------------------------------------
# T1281: a location is a path INSIDE one item, so on its own it cannot separate
# two items holding the same section and widget names. Measured on northwind: two
# record layouts of table 859 produced two rows reading identically, each needing
# its own repair. The item is named first.
check("the item is named before the path inside it",
      _config_row_title({"label": "Test"}, ["Rozliczenia > Table"]),
      u"Test › Rozliczenia > Table")
check("and the FIRST path is the one used",
      _config_row_title({"label": "L"}, ["first", "second"]), u"L › first")
check("no item label -> the bare path, never 'None > path'",
      _config_row_title({}, ["View > Section > Widget"]), "View > Section > Widget")
check("a path that already starts with the item is not said twice",
      _config_row_title({"label": "Test"}, ["Test > Widget"]), "Test > Widget")
check("a view with no path names its table -- this is the 'All records' fix",
      _config_row_title({"label": "All records", "table_name": "Baza uzytkownikow"}, []),
      u"Baza uzytkownikow › All records")
check("the separator is the same one the page paths use",
      u"›" in _config_row_title({"label": "v", "table_name": "t"}, []), True)
check("no table name -> the bare label, never 'None > label'",
      _config_row_title({"label": "All records", "table_name": None}, []), "All records")
check("nothing to say -> None, so the caller falls back to the id",
      _config_row_title({}, []), None)

# --- T1282: which copy is broken decides WHAT TO DO ------------------------
# The scan unions draft and live, so a row can describe a setting the Designer no
# longer holds. Sending that reader into the Designer is wrong: the place is
# already correct, and only Publish applies the repair. Reproduced end to end on
# sandbox (break -> publish -> fix the draft) before this test was written.
from backend.health_scan import _config_issue   # noqa: E402

def _row(namespaces):
    return _config_issue({"namespaces": namespaces, "label": "L", "table_id": 1,
                          "locations": ["Sec > Widget"]},
                         "field_1", "page", "pg_x", ["Sort"], "Sec > Widget",
                         lambda _t: None)["detail"]

check("broken in both copies -> repair it in the Designer",
      _row(["draft", "live"])["fix_by"], "design")
check("broken only in the draft -> still the Designer; users never saw it",
      _row(["draft"])["fix_by"], "design")
check("broken ONLY in the published copy -> the action is Publish, not Designer",
      _row(["live"])["fix_by"], "publish")
check("no namespace known -> Designer, never a publish nobody asked for",
      _row([])["fix_by"], "design")
check("and the namespaces travel to the client, not just the verdict",
      _row(["live"])["namespaces"], ["live"])

# The seam itself. _index_dirs_ns LABELS what _index_dirs returns; it must never
# be the other way round. Getting that backwards produced infinite recursion --
# and `swallow` turned it into an EMPTY index, so the Health Center reported
# "0 problems" and I nearly relayed that as "everything is fixed". A crash that
# reads as good news is the worst shape a bug can take, so it gets a guard.
import backend.dependencies as _D          # noqa: E402

_calls = []
_real = _D._index_dirs
try:
    _D._index_dirs = lambda t, sub: (_calls.append(sub) or ["/tmp/fake-" + sub])
    got = _D._index_dirs_ns("t", "page_configs")
    check("_index_dirs_ns labels whatever the seam returned",
          [d for d, _ns in got], ["/tmp/fake-page_configs"])
    check("and an unlabelled dir counts as BOTH copies, never as neither",
          sorted(got[0][1]), ["draft", "live"])
finally:
    _D._index_dirs = _real

check("the seam does not call back into its own labeller (infinite recursion)",
      len(_real("t", "page_configs")) >= 1, True)

print("PASS -- 0 failed" if not fails else "FAIL -- %d failed" % fails)
sys.exit(1 if fails else 0)
