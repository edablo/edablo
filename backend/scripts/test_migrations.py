#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2341 -- schema migrations + app version (no network, no DB).

  1. version: VERSION is semver, frontend/package.json carries the same number.
  2. the shipped list: 1, 2, 3 ... with known scopes; MULTI_BASELINE inside it.
  3. single: pending migrations run in order, once; the ledger row is written
     with the migration; a second run changes nothing.
  4. a failing migration stops the run, rolls its own ledger row back, leaves
     the earlier ones applied, and the next run resumes AT it.
  5. a database ahead of the code refuses to start (single).
  6. multi (our servers): the state is read without a ledger and without a
     write; nothing is pending today; a control-plane migration is never run.
  7. bootstrap: the stored map stays usable when SCHEMA gains a table, and the
     schema sync a migration triggers keeps every key the map carried.

The real proof (install N -> update to N+1 in containers) is in ticket T2341.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

os.environ.pop("EDABLO_MODE", None)
from backend import migrations as M          # noqa: E402
from backend import version as V             # noqa: E402

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  ok  " + name)
    else:
        failed += 1
        print("FAIL  " + name + (("\n      " + str(detail)) if detail else ""))


class FakeDB:
    """Just enough Postgres for the runner: the ledger table, transactions,
    and a record of every statement."""

    def __init__(self):
        self.ledger = None          # None = table absent; else {version: row}
        self._snap = None
        self.sql = []
        self.writes = 0

    def cursor(self):
        return FakeCur(self)


class FakeCur:
    def __init__(self, db):
        self.db, self._rows = db, []

    def execute(self, sql, args=()):
        db = self.db
        db.sql.append(sql)
        s = " ".join(sql.split())
        if s == "BEGIN":
            db._snap = None if db.ledger is None else dict(db.ledger)
            db._had = db.ledger is not None
        elif s == "ROLLBACK":
            db.ledger = db._snap if db._had else None
        elif s == "COMMIT":
            pass
        elif "to_regclass" in s:
            self._rows = [("x" if db.ledger is not None else None,)]
        elif s.startswith("SELECT version, name"):
            self._rows = [(v, r["name"], "now", r["app_version"], r["note"])
                          for v, r in sorted(db.ledger.items())]
        elif s.startswith("CREATE TABLE IF NOT EXISTS panel.schema_migrations"):
            db.writes += db.ledger is None
            if db.ledger is None:
                db.ledger = {}
        elif s.startswith("INSERT INTO panel.schema_migrations"):
            v, name, appv, _ms, note = args
            if v not in db.ledger:
                db.ledger[v] = {"name": name, "app_version": appv, "note": note}
                db.writes += 1
        elif s.startswith("CREATE SCHEMA") or "pg_advisory" in s:
            pass
        else:
            raise AssertionError("unexpected SQL in test: " + s[:80])

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


# ── 1. version ───────────────────────────────────────────────────────────────
print("[1] app version")
raw = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
check("VERSION is semver", bool(re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?", raw)), raw)
check("backend reads it", V.APP_VERSION == raw and raw != "0.0.0", V.APP_VERSION)
pkg = json.load(open(os.path.join(ROOT, "frontend", "package.json"), encoding="utf-8"))
check("frontend/package.json carries the same number", pkg["version"] == raw, pkg["version"])
lock = json.load(open(os.path.join(ROOT, "frontend", "package-lock.json"), encoding="utf-8"))
check("and so does package-lock.json", lock["version"] == raw and lock["packages"][""]["version"] == raw)

# ── 2. the shipped list ──────────────────────────────────────────────────────
print("[2] the shipped list")
try:
    M._validate(M.MIGRATIONS)
    check("numbered 1, 2, 3 ... with known scopes", True)
except M.MigrationError as e:
    check("numbered 1, 2, 3 ... with known scopes", False, e)
check("MULTI_BASELINE names a shipped migration", 1 <= M.MULTI_BASELINE <= M.latest_version())
check("no control-plane migration hides under the multi baseline",
      all(m.scope == M.PANEL for m in M.MIGRATIONS if m.version <= M.MULTI_BASELINE))
try:
    M._validate([M.Migration(1, "a", None), M.Migration(3, "c", None)])
    check("a gap in the numbers is refused", False)
except M.MigrationError:
    check("a gap in the numbers is refused", True)

# ── 3. single: in order, once ────────────────────────────────────────────────
print("[3] single: pending migrations run in order, once")
ran = []


def mk(n, fail=False, scope=M.PANEL):
    def run(ctx):
        ran.append(n)
        if fail:
            raise RuntimeError("column \"x\" does not exist")
    return M.Migration(n, f"step {n}", run, scope)


db = FakeDB()
out = M.run_pending(db, "single", migrations=[mk(1), mk(2)], fresh=True)
check("fresh install: every migration runs, lowest first", ran == [1, 2] and out["applied"] == [1, 2])
check("ledger has both rows with the app version",
      sorted(db.ledger) == [1, 2] and db.ledger[2]["app_version"] == V.APP_VERSION)
check("state: current == latest, nothing pending",
      out["state"]["current"] == 2 and out["state"]["latest"] == 2 and not out["state"]["pending"])
ran.clear()
w = db.writes
out = M.run_pending(db, "single", migrations=[mk(1), mk(2)])
check("second start: nothing runs, nothing is written", ran == [] and out["applied"] == [] and db.writes == w)
out = M.run_pending(db, "single", migrations=[mk(1), mk(2), mk(3)])
check("update to N+1: only the new migration runs", ran == [3] and out["applied"] == [3]
      and out["state"]["current"] == 3)

# ── 4. a failing migration ───────────────────────────────────────────────────
print("[4] a failing migration stops the start")
ran.clear()
db = FakeDB()
M.run_pending(db, "single", migrations=[mk(1)], fresh=True)
try:
    M.run_pending(db, "single", migrations=[mk(1), mk(2), mk(3, fail=True), mk(4)])
    check("raises", False)
except M.MigrationError as e:
    msg = str(e)
    check("raises MigrationError naming the migration and the cause",
          "migration 3" in msg and "step 3" in msg and 'column "x" does not exist' in msg, msg)
    check("says where the schema stays and what to do", "stays at version 2" in msg
          and "does not start" in msg and "safe to repeat" in msg, msg)
check("the one before it stays applied; the failed one and those after are not recorded",
      sorted(db.ledger) == [1, 2] and ran == [1, 2, 3], (sorted(db.ledger), ran))
ran.clear()
out = M.run_pending(db, "single", migrations=[mk(1), mk(2), mk(3), mk(4)])
check("after the fix the next start resumes AT the failed migration", ran == [3, 4]
      and out["state"]["current"] == 4)

# ── 5. database ahead of the code ────────────────────────────────────────────
print("[5] an older version on a newer database")
ran.clear()
try:
    M.run_pending(db, "single", migrations=[mk(1), mk(2)])
    check("refuses", False)
except M.MigrationError as e:
    check("refuses to start, names both versions, changes nothing",
          "schema version 4" in str(e) and "only knows schema version 2" in str(e)
          and "Nothing was changed" in str(e) and ran == [], e)

# ── 6. multi: our servers ────────────────────────────────────────────────────
print("[6] multi: baseline without a write")
db = FakeDB()
st = M.state(db.cursor(), "multi")
check("the shipped list: nothing pending on our servers today", st["pending"] == [], st)
check("...counted from the baseline, with no ledger and no write",
      st["baseline"] == list(range(1, M.MULTI_BASELINE + 1)) and not st["recorded"]
      and db.ledger is None and db.writes == 0)
check("...and the state read is SELECTs only",
      all(s.lstrip().upper().startswith("SELECT") for s in db.sql), db.sql)
out = M.run_pending(db, "multi", only_scope=M.PANEL)
check("--apply with nothing pending creates no ledger", out["applied"] == [] and db.ledger is None)
st1 = M.state(FakeDB().cursor(), "single")
check("CONTROL: the same empty database in single has everything pending",
      st1["pending"] == [m.version for m in M.MIGRATIONS])

ran.clear()
base = [mk(i) for i in range(1, M.MULTI_BASELINE + 1)]
nxt = M.MULTI_BASELINE + 1
db = FakeDB()
out = M.run_pending(db, "multi", migrations=base + [mk(nxt)], only_scope=M.PANEL)
check("a later panel migration: applied explicitly, baseline rows written with it",
      ran == [nxt] and sorted(db.ledger) == list(range(1, nxt + 1))
      and db.ledger[1]["note"].startswith("baseline"), (ran, db.ledger))
ran.clear()
db = FakeDB()
try:
    M.run_pending(db, "multi", migrations=base + [mk(nxt, scope=M.CONTROL_PLANE)], only_scope=M.PANEL)
    check("a control-plane migration is refused in multi", False)
except M.MigrationError as e:
    check("a control-plane migration is NEVER run in multi (app 271)",
          ran == [] and "app 271" in str(e) and "--mark-applied" in str(e)
          and db.ledger is None and db.writes == 0, (e, db.ledger))
try:
    M.Ctx(db.cursor(), "multi").sync_control_plane()
    check("ctx.sync_control_plane refuses outside single", False)
except M.MigrationError:
    check("ctx.sync_control_plane refuses outside single", True)
src = open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8").read()
check("main.py does not run migrations by itself (only through the single-mode bootstrap)",
      not re.search(r"^\s*(from|import)\b[^#\n]*\bmigrations\b", src, re.M)
      and "from .bootstrap import start" in src)

# ── 7. bootstrap seams ───────────────────────────────────────────────────────
print("[7] bootstrap: map survives a SCHEMA that grew")
from backend import bootstrap as B           # noqa: E402
from backend import control_plane as cp      # noqa: E402


class CountCur:
    def __init__(self, n):
        self.n = n

    def execute(self, sql, args=()):
        self.args = args

    def fetchone(self):
        return (min(self.n, len(self.args[0])),)


doc = {"schema_version": 1, "workspace": 1, "app": 2,
       "tables": {t: i + 10 for i, (t, _n, _f) in enumerate(cp.SCHEMA)}, "fields": {}, "relations": {}}
check("complete map is usable", B.map_is_usable(CountCur(99), doc))
real = cp.SCHEMA
cp.SCHEMA = real + [("newer", "Added by a newer version", [("name", "Name", cp.TXT)])]
check("still usable when SCHEMA gained a table (creating it is the migration's job)",
      B.map_is_usable(CountCur(99), doc))
cp.SCHEMA = real
check("a table the map names but Baserow lost -> not usable", not B.map_is_usable(CountCur(len(real) - 1), doc))
check("bootstrap no longer creates panel tables on its own (migration 1 does)",
      not hasattr(B, "ensure_panel_tables"))

# ── 8. /api/version tiers ────────────────────────────────────────────────────
print("[8] /api/version")
from fastapi import HTTPException           # noqa: E402
from backend import router_health as rh     # noqa: E402

_saved = (rh._from_inside, rh._optional_user, rh._is_operator, M.report)
M.report = lambda *a, **k: {"current": 1, "latest": 1, "pending": [], "recorded": False}


def ask(inside=False, user=None, operator=False):
    rh._from_inside = lambda r: inside
    rh._optional_user = lambda r: user
    rh._is_operator = lambda u: operator
    return rh.version(object())


try:
    ask()
    check("anonymous from outside -> 401", False)
except HTTPException as e:
    check("anonymous from outside -> 401", e.status_code == 401)
check("a signed-in user gets the version and nothing else",
      ask(user={"user": {}}) == {"version": V.APP_VERSION})
op = ask(user={"user": {}}, operator=True)
check("an owner/developer also gets commit, mode and the schema state",
      set(op) == {"version", "commit", "mode", "schema"} and op["mode"] == "multi"
      and op["schema"]["current"] == 1, op)
check("so does a caller from inside the machine", set(ask(inside=True)) == set(op))
rh._from_inside, rh._optional_user, rh._is_operator, M.report = _saved
check("/api/health carries `version` in the signed-in tier, not the public one",
      "version" in rh._SIGNED_IN and "version" not in rh._ALWAYS)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
