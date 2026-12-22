#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_recovery_sequence_undo.py -- T2435 point 1.

1. A restore inserts rows WITH their ids, past the table's id sequence, so the
   next ordinary create drew a taken id (IntegrityError 500). `_sync_id_sequence`
   moves the sequence to MAX(id), never backwards.
2. Two Undo clicks both passed the `undone=false` read and both ran. undo_restore
   now CLAIMS the row with one conditional UPDATE; the loser is refused, and a
   failed undo hands the claim back.

No database: fake cursors/connections record what is sent.
Run: python3 backend/scripts/test_recovery_sequence_undo.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import recovery_common as rc
    from backend import recovery_restore as rr
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_recovery_sequence_undo: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


class SeqCur:
    def __init__(self, seq, top, last, called):
        self.seq, self.top, self.last, self.called = seq, top, last, called
        self.setval = None
        self._r = None

    def execute(self, q, params=None):
        text = q if isinstance(q, str) else repr(q)
        if "pg_get_serial_sequence" in text:
            self._r = (self.seq,)
        elif "MAX(id)" in text:
            self._r = (self.top,)
        elif "last_value" in text:
            self._r = (self.last, self.called)
        elif "setval" in text:
            self.setval = params
            self._r = (params[1],)
        else:
            raise AssertionError(text)

    def fetchone(self):
        return self._r


print("test_recovery_sequence_undo")
c = SeqCur("public.database_table_9_id_seq", 15, 10, True)
check("restored ids above the sequence: setval to MAX(id)",
      rc._sync_id_sequence(c, "database_table_9") == 15 and c.setval == ("public.database_table_9_id_seq", 15), c.setval)
c = SeqCur("s", 5, 10, True)
check("sequence already ahead: never moved backwards",
      rc._sync_id_sequence(c, "t") is None and c.setval is None)
c = SeqCur("s", 1, 1, False)
check("fresh sequence (is_called=false, last 1) and max 1: moved so 1 is not handed out again",
      rc._sync_id_sequence(c, "t") == 1)
c = SeqCur(None, 99, 0, False)
check("table without a serial id: nothing touched",
      rc._sync_id_sequence(c, "t") is None and c.setval is None)
check("the table name reaches pg_get_serial_sequence quoted",
      rc._quote('a"b') == '"a""b"')


# ── undo claim ──────────────────────────────────────────────────────────────
class ClaimDB:
    """Shared state for fake connections: one restore row."""
    def __init__(self):
        self.undone = False
        self.log = []


class ClaimCur:
    def __init__(self, db):
        self.db, self._r = db, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, params=None):
        self.db.log.append(q)
        if q.startswith("UPDATE panel.recovery_restores SET undone=true"):
            if self.db.undone:
                self._r = None
            else:
                self.db.undone = True
                self._r = ("table", None)
        elif q.startswith("UPDATE panel.recovery_restores SET undone=false"):
            self.db.undone = False
        else:
            self._r = None      # _ensure_registry DDL

    def fetchone(self):
        return self._r


class ClaimConn:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return ClaimCur(self.db)

    def close(self):
        pass


db = ClaimDB()
rr._conn = lambda: ClaimConn(db)
calls = []
# T2417 follow-up: every Undo first keeps the current state as a snapshot (stubbed here)
from backend import restore_undo as _ru
_ru.snapshot_before_undo = lambda t, r, a: {"id": 1}
rr._up.require_anchor = lambda t, r: None       # T2459, has its own test
rr._undo_claimed = lambda t, r, r0, cur, pre=None: calls.append(r) or {"undone": True}
check("first Undo claims the restore and runs", rr.undo_restore("sandbox", 7, {}) == {"undone": True} and calls == [7])
try:
    rr.undo_restore("sandbox", 7, {})
    second = "ran"
except ValueError as e:
    second = str(e)
check("second Undo of the same restore is refused, nothing runs twice",
      second == "Restore not found or already undone" and calls == [7], second)


def boom(*a):
    raise RuntimeError("row half failed")


db2 = ClaimDB()
rr._conn = lambda: ClaimConn(db2)
rr._undo_claimed = boom
try:
    rr.undo_restore("sandbox", 8, {})
except RuntimeError:
    pass
check("a failed undo hands the claim back, so it can be retried", db2.undone is False)

if FAILS:
    print(f"FAIL test_recovery_sequence_undo: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_recovery_sequence_undo")
