#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1430 regression: one broken link field must not empty the others.
#
# The bug was never in the failing query -- it was in what the FAILURE did to
# the connection. `pg_connect()` sets autocommit = False, so an aborted
# statement poisons the transaction and every later cur.execute() raises
# InFailedSqlTransaction, which the same swallow() then reported as if each
# field had its own problem. Measured 2026-09-03: 4x UndefinedColumn followed
# by 8x InFailedSqlTransaction under one trace_id.
#
# So the cursor stub below models the thing that actually matters: after a
# failed statement it refuses everything until ROLLBACK TO SAVEPOINT. The last
# case is the control -- a stub that ignores the rollback, standing in for the
# code as it was, must FAIL to label the second field. Without that case a
# green result would prove only that the stub is agreeable.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.stat_link_labels import _populate_link_labels   # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


class InFailedSqlTransaction(Exception):
    pass


class UndefinedColumn(Exception):
    pass


class FakeCursor:
    """Postgres' aborted-transaction behaviour, and nothing else."""

    def __init__(self, poison: str, honour_rollback: bool = True):
        self.poison = poison               # appears in the doomed field's SQL
        self.honour_rollback = honour_rollback
        self.aborted = False
        self.log = []
        self._rows = []

    def execute(self, sql, params=None):
        head = " ".join(sql.split())[:34]
        self.log.append(head)
        upper = head.upper()
        if upper.startswith("ROLLBACK TO SAVEPOINT"):
            if self.honour_rollback:
                self.aborted = False
            return
        if self.aborted:
            raise InFailedSqlTransaction(
                "current transaction is aborted, commands ignored until "
                "end of transaction block")
        if upper.startswith(("SAVEPOINT", "RELEASE")):
            return
        if self.poison and self.poison in sql:
            self.aborted = True
            raise UndefinedColumn('column r."table859model_id" does not exist')
        self._rows = [(1, 7, "Label A"), (2, 8, "Label B")]

    def fetchall(self):
        return self._rows


def meta(pf_col):
    return {"rel_id": 5, "main_col": "a_id", "linked_col": "b_id",
            "linked_tid": 860, "pf_col": pf_col}


def run(honour_rollback=True, ltar=None):
    ltar = ltar or {"Broken": meta("field_poison"), "Healthy": meta("field_ok")}
    rows = [{"Id": 1, "Broken": [], "Healthy": []},
            {"Id": 2, "Broken": [], "Healthy": []}]
    cur = FakeCursor("field_poison", honour_rollback=honour_rollback)
    _populate_link_labels(cur, ltar, rows)
    return cur, rows


# --- the fix ---------------------------------------------------------------
cur, rows = run()
check("the broken field stays empty (its own failure is its own)",
      rows[0]["Broken"] == [] and rows[1]["Broken"] == [])
check("the HEALTHY field after it still gets its labels",
      rows[0]["Healthy"] == [{"id": 7, "value": "Label A"}])
check("the connection was repaired with ROLLBACK TO SAVEPOINT",
      any(x.upper().startswith("ROLLBACK TO SAVEPOINT") for x in cur.log))
check("a successful field releases its savepoint (none left open)",
      sum(x.upper().startswith("SAVEPOINT") for x in cur.log)
      == sum(x.upper().startswith(("RELEASE", "ROLLBACK TO")) for x in cur.log))

# Order must not matter: healthy first, broken second.
cur2, rows2 = run(ltar={"Healthy": meta("field_ok"), "Broken": meta("field_poison")})
check("a healthy field before the broken one is unaffected",
      rows2[0]["Healthy"] == [{"id": 7, "value": "Label A"}])

# Three fields: the cascade used to take every field after the first failure.
cur3, rows3 = run(ltar={"Broken": meta("field_poison"),
                        "Healthy": meta("field_ok"),
                        "AlsoHealthy": meta("field_ok2")})
check("two healthy fields after a broken one both survive",
      rows3[0]["Healthy"] and rows3[0]["AlsoHealthy"])

# A field whose metadata is incomplete is skipped, not fatal (pre-T1430 shape).
cur4, rows4 = run(ltar={"NoRel": {"rel_id": None}, "Healthy": meta("field_ok")})
check("a field with no rel_id is skipped and the rest still run",
      rows4[0]["Healthy"] == [{"id": 7, "value": "Label A"}])

# --- CONTROL: the same test against a connection that never recovers -------
# This is the shape of the code BEFORE the fix. If this case ever passes, the
# assertions above have stopped proving anything.
cur5, rows5 = run(honour_rollback=False)
check("CONTROL: with no recovery, the healthy field IS lost (bug reproduced)",
      rows5[0]["Healthy"] == [])

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all T1430 savepoint assertions passed")
