#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2696 -- what one request may ask for is bounded. Pure checks, no database."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException                               # noqa: E402
from backend import filters_user, router_baserow, router_export, router_stat, stat_filter_gate   # noqa: E402
from backend import file_cell_guard                             # noqa: E402

FAIL = 0


def chk(label, cond, detail=""):
    global FAIL
    FAIL += 0 if cond else 1
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  " + str(detail)))


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return None


# a large page size is a whole-table read
slot = router_baserow._take_full_load_slot(2**31 - 1, None, "")
chk("a huge limit takes a full-load slot", slot is not None)
if slot:
    slot.release()
chk("a normal page takes none", router_baserow._take_full_load_slot(200, None, "") is None)

# one cache entry per table id
loaded = []
router_stat._fetch_all_pg = lambda t: loaded.append(t) or [{"Id": 1}]
router_stat._ROW_CACHE.clear()
for spelling in ("860", "0860", "00860", "8_60", " 860"):
    router_stat._fetch_all(spelling)
chk("every spelling of a table id shares one cache entry", loaded == ["860"] and len(router_stat._ROW_CACHE) == 1, loaded)

# a sort column counts once, the first level decides
matrix = [["b"], ["a"], ["c"]]
models = ["textfield"]
spec = [{"fieldId": "field_1", "desc": False}] * 1000 + [{"fieldId": "field_1", "desc": True}]
calls = []
real_sorted = sorted
router_export.sorted = lambda *a, **k: calls.append(1) or real_sorted(*a, **k)
order = router_export._apply_sort([0, 1, 2], spec + [{"fieldId": "nr"}] * 1000, {1: 0}, models, matrix)
del router_export.sorted
chk("repeated sort levels are sorted once each", len(calls) <= 2, len(calls))


# a person filter
class Cur:
    def __init__(self):
        self.runs = 0

    def execute(self, *a):
        self.runs += 1

    def fetchall(self):
        return [(7,)]


cur = Cur()
ids = filters_user.user_ids(cur, 1, None, ",".join("p%d" % i for i in range(150)))
chk("many names are one lookup", cur.runs == 1 and ids == [7], (cur.runs, ids))
chk("too many names are refused",
    status(lambda: filters_user.user_ids(Cur(), 1, None, ",".join("p%d" % i for i in range(5000)))) == 400)

# a stat tile's tree
big = {"conditions": [{"field": "a", "operator": "eq", "value": "1"}] * 501}
ok = {"conditions": [{"field": "a", "operator": "eq", "value": "1"}] * 500}
chk("a stat filter past the condition limit is refused",
    status(lambda: stat_filter_gate.stat_filters(json.dumps(big), "")) == 400)
chk("... also per source", status(lambda: stat_filter_gate.source_filters({"filters": json.dumps(big)})) == 400)
chk("... nested groups count", status(lambda: stat_filter_gate.source_filters(
    {"filters": {"conditions": [{"type": "group", "conditions": big["conditions"]}]}})) == 400)
chk("500 conditions are fine", status(lambda: stat_filter_gate.stat_filters(json.dumps(ok), "")) is None)

# unknown file names
searched = []
file_cell_guard.readable_names = lambda cur, t, c, names, first_table=None: searched.append(set(names)) or set()
me = {"session": {"login": "a"}}
file_cell_guard._searched(None, "t", me, {"n%d" % i for i in range(201)}, 1)
chk("too many unknown names are not searched for", not searched)
file_cell_guard._searched(None, "t", me, {"x"}, 1)
file_cell_guard._searched(None, "t", me, {"x"}, 1)
chk("a name is searched once per request", len(searched) == 1, searched)

sys.exit(1 if FAIL else 0)
