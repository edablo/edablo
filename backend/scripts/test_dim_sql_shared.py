#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1483: the pivot and the chart resolve a dimension through ONE function.
#
# They were twins by construction (resolve -> SQL -> format) and the type
# dispatch was written out in both, with the date bucket expression duplicated
# character for character. Two copies of a rule means every fix has to be made
# twice, and the audit found places where it had been made once.
#
# So the load-bearing assertion here is IDENTITY, not equality: both routers
# must reach the same function object. An equality test would keep passing
# after someone re-inlines a copy that happens to agree today.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend import dim_sql as DS                      # noqa: E402
from backend import router_chart as RC                 # noqa: E402
from backend import router_pivot as RP                 # noqa: E402

FAILS = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("  " + str(detail) if not cond else ""))
    if not cond:
        FAILS.append(label)


check("chart and pivot resolve dimensions through the SAME function object",
      RC._dim_sql is DS.dim_sql and RP._dim_sql is DS.dim_sql)
check("the dimension constants have ONE definition",
      RC._DATE_MODELS is DS._DATE_MODELS and RC._DATE_FMT is DS._DATE_FMT)


class Cur:
    def execute(self, *a, **k):
        raise AssertionError("no link dimension in these cases -> no cursor use")


FMODEL = {1: "singlelinetextfield", 2: "singleselectfield", 3: "datefield",
          4: "createdonfield", 5: "lastmodifiedfield", 6: "numberfield"}


def call(fid, bucket="month"):
    return DS.dim_sql(Cur(), {}, 900, fid, FMODEL, bucket, "j", "lt", "x")


# --- characterisation: the SQL these produce is the SQL they produced before -
expr, kind, join, ltid = call(2)
check("single select -> raw column, kind 'select', no join",
      (expr, kind, join, ltid) == ('t."field_2"', "select", "", None))

expr, kind, join, ltid = call(6)
check("a plain column speaks for itself -> kind 'raw'",
      (expr, kind, join, ltid) == ('t."field_6"', "raw", "", None))

for fid, name in ((3, "datefield"), (4, "createdonfield"), (5, "lastmodifiedfield")):
    expr, kind, _j, _l = call(fid)
    check("%s buckets through to_char(date_trunc(...))" % name,
          expr == ("to_char(date_trunc('month', t.\"field_%d\"), 'YYYY-MM')" % fid)
          and kind == "date", expr)

WANT = {"day": "YYYY-MM-DD", "week": "YYYY-MM-DD", "month": "YYYY-MM", "year": "YYYY"}
for bucket, fmt in WANT.items():
    expr, _k, _j, _l = call(3, bucket)
    check("bucket %-5s -> format %s" % (bucket, fmt),
          expr == "to_char(date_trunc('%s', t.\"field_3\"), '%s')" % (bucket, fmt), expr)

# --- T2396: a formula that RETURNS a date is a date; any other formula stays raw ---
class FCur:
    def __init__(self, ftype):
        self.ftype = ftype

    def execute(self, sql, params):
        assert "database_formulafield" in sql and params == (7,), (sql, params)

    def fetchone(self):
        return (self.ftype,) if self.ftype else None


for model in ("formulafield", "rollupfield", "lookupfield"):
    for ftype, want in (("date", "date"), ("number", "raw"), ("array", "raw"), (None, "raw")):
        expr, kind, _j, _l = DS.dim_sql(FCur(ftype), {}, 900, 7, {7: model}, "month", "j", "lt", "x")
        check("%s returning %s -> %s" % (model, ftype, want),
              kind == want and ("date_trunc('month'" in expr) == (want == "date"), (expr, kind))

# The chart's GROUP dimension is deliberately NOT routed through this function:
# it excludes multi-select/collaborator/file, and it does NOT bucket dates --
# a date group there stays a raw column. Routing it here would silently start
# bucketing, which is a behaviour change, and T1483 is a no-behaviour-change
# refactor. This asserts the difference is still real, so nobody "tidies" it.
check("chart keeps its own group rules (dates NOT bucketed there)",
      "datefield" not in RC._GROUP_UNSUPPORTED)

print()
if FAILS:
    print("%d FAILED:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all T1483 shared-dimension assertions passed")
