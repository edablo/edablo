#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_snapshot_savepoint.py -- T2432 (audit part 28).

The snapshot copy is ONE transaction, and its best-effort steps (junction
discovery and copy) swallowed errors without a savepoint: after one failure every
later statement answered "current transaction is aborted" and the snapshot was
lost. A fake cursor that behaves like PG (aborted until ROLLBACK TO SAVEPOINT)
runs the real _copy_tenant_into_schema with one junction missing.

Run: python3 backend/scripts/test_snapshot_savepoint.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import snapshot_manager as sm
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_snapshot_savepoint: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def text(q):
    try:
        from psycopg2 import sql
        if isinstance(q, sql.Composable):
            parts = []
            for p in getattr(q, "seq", [q]):
                parts.append(p.string if isinstance(p, sql.SQL) else
                             ".".join(p.strings) if isinstance(p, sql.Identifier) else str(p))
            return "".join(parts)
    except Exception:   # silent-ok: test helper, plain strings fall through
        pass
    return str(q)


class PgLikeCur:
    def __init__(self):
        self.aborted, self.created, self._r = False, [], None

    def execute(self, q, params=None):
        t = text(q)
        if t.startswith("ROLLBACK TO SAVEPOINT"):
            self.aborted = False
            return
        if self.aborted:
            raise RuntimeError("current transaction is aborted")
        if t.startswith(("SAVEPOINT", "RELEASE")):
            return
        if "FROM database_table" in t:
            self._r = [(1,)]
        elif "link_row_relation_id" in t:
            self._r = [(5,), (6,)]
        elif "multipleselectfield" in t:
            self._r = []
        elif t.startswith("CREATE TABLE") and "relation_5 " in t + " ":
            self.aborted = True
            raise RuntimeError('relation "database_relation_5" does not exist')
        elif t.startswith("CREATE"):
            self.created.append(t)

    def fetchall(self):
        return self._r


sm._copy_tenant_metadata = lambda *a: None
sm._schema_size_bytes = lambda *a: 123
import backend.copy_freeze as cf   # T2436: pages and settings, tested in test_copy_package.py
cf.freeze = lambda *a: 0
import backend.platform_tables as pt
pt.hidden_table_ids = lambda t: set()
cur = PgLikeCur()
print("test_snapshot_savepoint")
try:
    copied, size = sm._copy_tenant_into_schema(cur, "sandbox", [1], "snap_x")
    ok = True
except Exception as e:
    ok, copied = False, str(e)
check("one missing junction does not abort the snapshot", ok and copied == 1, copied)
check("the next junction after the failed one is still copied",
      any("relation_6" in c for c in cur.created), cur.created)
check("transaction is usable afterwards", cur.aborted is False)

if FAILS:
    print(f"FAIL test_snapshot_savepoint: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_snapshot_savepoint")
