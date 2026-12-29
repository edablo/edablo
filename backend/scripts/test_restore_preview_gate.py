#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_restore_preview_gate.py -- T2417.

A SNAPSHOT "RESTORE TO THIS POINT" REWOUND EVERY ROW WHILE THE SCREEN SAID IT
DID NOT. restore_schema replaced every table with the point's rows, so a
structure restore silently removed everything typed since. These checks pin the
new contract without a database:

  1. merged_options: a structure-only restore keeps options added since, reuses
     the live id of a re-created option, and never duplicates a value.
  2. may_rewind_data: real owner only, and NOT while that owner is in View-As;
     a designer is refused.
  3. name_matches: the typed company name, case and outer spaces ignored.
  4. restore_schema(with_data=True) refuses BEFORE anything is read or written
     (no diff, no snapshot) for a non-owner, a View-As owner and a wrong name.
  5. restore_schema(structure only) never calls the whole-table row replace,
     records mode 'schema', and patches select fields with the merged options.
  6. with_data=True does call the replace and records 'schema+rows'.
  7. router: a held restore lock answers 409, a denied rewind or Undo 403;
     the snapshot Undo accepts only snapshot restores.

Run: python3 backend/scripts/test_restore_preview_gate.py
"""
import os
import sys
from contextlib import contextmanager, nullcontext

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import schema_restore as sr
    from backend import schema_restore_values as srv
    from backend import restore_preview as rp
    from backend import router_recovery as rr
    from backend import recovery_common as rc
    from fastapi import HTTPException
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_restore_preview_gate: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def user(roles, view_as=None):
    return {"tenant_id": "sandbox", "user": {"roles": roles, "username": "t"},
            "session": {"view_as": view_as} if view_as else {}}


OWNER = user(["owner"])
OWNER_VIEWAS = user(["owner"], view_as=["role3"])
DESIGNER = user(["role2"])


# 1. merged options ---------------------------------------------------------- #
print("merged_options")
point = [{"id": 10, "value": "A", "color": "red"}, {"id": 11, "value": "B", "color": "blue"}]
live = [{"id": 10, "value": "A2", "color": "red"},      # renamed since
        {"id": 12, "value": "B", "color": "green"},     # B deleted + re-created
        {"id": 13, "value": "C", "color": "gray"}]      # added since
m = srv.merged_options(point, live)
check("point option keeps its id and point value", m[0] == {"id": 10, "value": "A", "color": "red"}, m)
check("re-created option reuses the LIVE id (cells keep it)", m[1]["id"] == 12 and m[1]["value"] == "B", m)
check("option added since is kept", any(o["id"] == 13 and o["value"] == "C" for o in m), m)
check("no value appears twice", len([o for o in m if o["value"] == "B"]) == 1, m)
check("no id appears twice", len({o["id"] for o in m}) == len(m), m)
row = {"point_name": "S", "point_type": "single_select", "live_type": "single_select",
       "point_options": point, "live_options": live}
b_merge = sr._payload_for(row, {}, "single_select", keep_live_options=True)
b_exact = sr._payload_for(row, {}, "single_select")
check("structure-only payload carries 3 options", len(b_merge["select_options"]) == 3, b_merge)
check("data-rewind payload is the exact point (2)", len(b_exact["select_options"]) == 2, b_exact)

# 2./3. gate and name ---------------------------------------------------------- #
print("may_rewind_data / name_matches")
check("owner may", rp.may_rewind_data(OWNER) == (True, None))
check("owner in View-As may not", rp.may_rewind_data(OWNER_VIEWAS) == (False, "view_as"))
check("designer may not", rp.may_rewind_data(DESIGNER) == (False, "owner_only"))
_orig_get = rp.get_tenant
rp.get_tenant = lambda tid: {"name": "Sandbox Firma"}
try:
    check("exact name", rp.name_matches("sandbox", "Sandbox Firma"))
    check("case + spaces ignored", rp.name_matches("sandbox", "  sandbox firma "))
    check("wrong name refused", not rp.name_matches("sandbox", "Sandbox"))
    check("empty refused", not rp.name_matches("sandbox", ""))
finally:
    rp.get_tenant = _orig_get


# 4.-6. restore_schema --------------------------------------------------------- #
class Boom(Exception):
    pass


calls = []


class FakeCur:
    rowcount = 0

    def execute(self, q, p=None):
        calls.append(("sql", str(q)[:40]))

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    autocommit = True

    def cursor(self):
        return FakeCur()

    def commit(self):
        calls.append(("commit",))

    def rollback(self):
        pass

    def close(self):
        pass


DIFF = {"partial": False, "tables": [{"id": 5, "name": "T"}], "tables_only_in_point": [],
        "tables_only_live": [], "fields": [
            {"field_id": 7, "table_id": 5, "status": "options_changed", "name": "S",
             "point_name": "S", "live_name": "S", "point_type": "single_select",
             "live_type": "single_select", "point_params": {}, "live_params": {},
             "point_options": point, "live_options": live, "reversibility": "full",
             "blocked_reason": None, "trash_state": None}]}


@contextmanager
def patched():
    saved = {}

    def put(mod, name, val):
        saved[(mod, name)] = getattr(mod, name)
        setattr(mod, name, val)
    put(sr, "schema_diff", lambda t, s: (calls.append(("diff",)), DIFF)[1])
    put(sr.sm, "create_snapshot", lambda t, label, a: (calls.append(("snap", label)),
                                                        {"schema_name": "snap_u", "id": 1})[1])
    put(sr, "_br_j", lambda path, method="GET", body=None, **k: (
        calls.append(("br", method, path, body)),
        {"select_options": (body or {}).get("select_options", [])})[1])
    put(sr, "_record_undo_entry", lambda *a, **k: (calls.append(("undo_entry", k.get("mode"))), 99)[1])
    put(sr, "require_table_in_tenant", lambda tid, t: None)
    put(sr, "require_table_for_restore", lambda tid, t: None)
    put(sr, "invalidate_schema_cache", lambda tid: None)
    put(sr, "invalidate_tenant_cache", lambda: None)
    put(sr, "_conn", lambda: FakeConn())
    put(sr, "_tables_changed", lambda t: None)
    put(sr.audit, "log_change", lambda *a, **k: calls.append(("audit", a[0], a[3].get("with_data"))))
    put(sr.rm, "_ensure_registry", lambda cur: None)
    put(sr.rm, "_schema_tenant_tables", lambda cur, s, t: [5])
    put(sr.rm, "_replace_from_schema", lambda *a, **k: (calls.append(("replace",)), (1, 2, 3))[1])
    put(rp, "get_tenant", lambda tid: {"name": "Sandbox Firma"})
    try:
        yield
    finally:
        for (mod, name), val in saved.items():
            setattr(mod, name, val)


print("restore_schema with_data refusals")
with patched():
    for who, cur_user, name in [("designer", DESIGNER, "Sandbox Firma"),
                                ("owner in View-As", OWNER_VIEWAS, "Sandbox Firma")]:
        calls.clear()
        try:
            sr.restore_schema("sandbox", "snap_x", [], cur_user, with_data=True, confirm_name=name)
            check(f"{who} refused", False, "no exception")
        except sr.DataRewindDenied:
            check(f"{who} refused before any read or write", calls == [], calls)
    calls.clear()
    try:
        sr.restore_schema("sandbox", "snap_x", [], OWNER, with_data=True, confirm_name="nope")
        check("wrong name refused", False, "no exception")
    except ValueError as e:
        check("wrong name refused before any read or write",
              calls == [] and "company name" in str(e), (calls, e))

print("restore_schema structure only")
with patched():
    calls.clear()
    r = sr.restore_schema("sandbox", "snap_x", [], OWNER)
    check("no whole-table replace", not any(c[0] == "replace" for c in calls), calls)
    check("undo entry mode 'schema'", ("undo_entry", "schema") in calls, calls)
    patch = [c for c in calls if c[0] == "br" and c[1] == "PATCH"]
    check("select patched with merged options (3)",
          patch and len(patch[0][3]["select_options"]) == 3, patch)
    check("pre-restore snapshot taken", ("snap", "Before structure restore") in calls, calls)
    check("audit says with_data False", ("audit", "recovery_restore_schema", False) in calls, calls)
    check("no rows reported", r["inserted"] == r["updated"] == r["deleted"] == 0, r)

print("restore_schema with data (owner, right name)")
with patched():
    calls.clear()
    r = sr.restore_schema("sandbox", "snap_x", [], OWNER, with_data=True,
                          confirm_name="sandbox firma")
    check("whole-table replace runs", ("replace",) in calls, calls)
    check("undo entry mode 'schema+rows'", ("undo_entry", "schema+rows") in calls, calls)
    patch = [c for c in calls if c[0] == "br" and c[1] == "PATCH"]
    check("select patched with the exact point options (2)",
          patch and len(patch[0][3]["select_options"]) == 2, patch)
    check("rows reported", r["inserted"] == 1 and r["updated"] == 2 and r["deleted"] == 3, r)
    check("pre-restore snapshot named for data", ("snap", "Before data restore") in calls, calls)


print("broken step in the middle")
with patched():
    # a field step fails: reported, the rest goes on, Undo and audit still written
    calls.clear()
    _ok_br = sr._br_j
    def _br_fail(path, method="GET", body=None, **k):
        if method == "PATCH":
            raise Boom("baserow said no")
        return _ok_br(path, method=method, body=body, **k)
    sr._br_j = _br_fail
    r = sr.restore_schema("sandbox", "snap_x", [], OWNER)
    sr._br_j = _ok_br
    check("failed field step is reported, not raised", [f["field_id"] for f in r["failed"]] == [7], r["failed"])
    check("Undo entry written although a step failed", ("undo_entry", "schema") in calls, calls)
    check("audit written although a step failed", ("audit", "recovery_restore_schema", False) in calls, calls)

    # the row step breaks halfway: one transaction, rolled back; the Undo entry
    # was already committed on its own, so the owner can still undo the fields
    calls.clear()

    class RbConn(FakeConn):
        def rollback(self):
            calls.append(("rollback",))
    sr._conn = lambda: RbConn()
    def _replace_boom(*a, **k):
        calls.append(("replace",))
        raise Boom("disk full")
    sr.rm._replace_from_schema = _replace_boom
    try:
        sr.restore_schema("sandbox", "snap_x", [], OWNER, with_data=True, confirm_name="Sandbox Firma")
        check("broken row step raises", False, "no exception")
    except Boom:
        check("broken row step raises", True)
    check("row step rolled back, never committed",
          ("rollback",) in calls and ("commit",) not in calls[calls.index(("replace",)):], calls)
    check("Undo entry committed before the row step",
          ("undo_entry", "schema+rows") in calls and calls.index(("undo_entry", "schema+rows")) < calls.index(("replace",)), calls)

# the company lock is given back when the restore inside it fails
lock_sql = []


class LockCur(FakeCur):
    def execute(self, q, p=None):
        lock_sql.append(str(q))

    def fetchone(self):
        return (True,)


class LockConn(FakeConn):
    closed = False

    def cursor(self):
        return LockCur()

    def close(self):
        LockConn.closed = True


_saved_conn = rc._conn
rc._conn = lambda: LockConn()
try:
    try:
        with rc.restore_lock("sandbox"):
            raise Boom("restore broke")
    except Boom:
        pass
    check("lock released after a failed restore",
          any("pg_advisory_unlock" in q for q in lock_sql) and LockConn.closed, lock_sql)
finally:
    rc._conn = _saved_conn


# 7. router --------------------------------------------------------------------- #
print("router: lock and gate")


@contextmanager
def busy_lock(tid):
    raise rc.RestoreBusy("Another restore or Undo is running for this company.")
    yield  # pragma: no cover


saved_lock = rr.restore_lock
rr.restore_lock = busy_lock
try:
    req = rr.RestoreSchemaRequest(snap_schema="snap_x")
    try:
        rr.restore_schema(req, current=OWNER)
        check("busy -> 409", False, "no exception")
    except HTTPException as e:
        check("busy -> 409", e.status_code == 409, e.status_code)
    try:
        rr.undo(rr.UndoRequest(restore_id=1), current=OWNER)
        check("undo busy -> 409", False, "no exception")
    except HTTPException as e:
        check("undo busy -> 409", e.status_code == 409, e.status_code)
finally:
    rr.restore_lock = saved_lock

try:
    rr.restore_tenant(rr.RestoreTenantRequest(snap_schema="snap_x", confirm="sandbox"),
                      current=OWNER_VIEWAS)
    check("workspace rewind in View-As -> 403", False, "no exception")
except HTTPException as e:
    check("workspace rewind in View-As -> 403", e.status_code == 403, e.status_code)
try:
    rr.restore_preview(schema="snap_x", with_data=False, current=DESIGNER)
    check("preview for a designer -> 403", False, "no exception")
except HTTPException as e:
    check("preview for a designer -> 403", e.status_code == 403, e.status_code)

try:
    rr.snapshot_undo(rr.UndoRequest(restore_id=1), current=OWNER_VIEWAS)
    check("snapshot Undo in View-As -> 403", False, "no exception")
except HTTPException as e:
    check("snapshot Undo in View-As -> 403", e.status_code == 403, e.status_code)
_saved_list = rr.rm.list_restores
rr.rm.list_restores = lambda tid: [{"id": 1, "mode": "rows"}, {"id": 2, "mode": "schema"}]
try:
    try:
        rr.snapshot_undo(rr.UndoRequest(restore_id=1), current=OWNER)
        check("snapshot Undo of a Recovery row restore -> 404", False, "no exception")
    except HTTPException as e:
        check("snapshot Undo of a Recovery row restore -> 404", e.status_code == 404, e.status_code)
    lst = rr.snapshot_restores(current=OWNER)["list"]
    check("snapshot-restores lists snapshot modes only", [r["id"] for r in lst] == [2], lst)
finally:
    rr.rm.list_restores = _saved_list


# --- the data preview runs before the structure is put back (beta 2026-12-17:
# Qty number -> text since the point gave "operator does not exist: numeric = text")
class SqlCur:
    def __init__(self):
        self.sqls = []
    def execute(self, q, params=None):
        self.sqls.append(q.as_string(None) if hasattr(q, "as_string") else str(q))
    def fetchone(self):
        return (0,)
import backend.recovery_restore as _rr_mod
_saved_cmp = _rr_mod._compare_cols
try:
    _rr_mod._compare_cols = lambda cur, schema, table: ["field_1", "field_2", "trashed"]
    sc = SqlCur()
    try:
        from psycopg2.extensions import quote_ident  # noqa: F401
        rp.table_row_changes(sc, "snap_x", 5)
        joined = " ".join(sc.sqls)
        ok_txt = 's."field_1"::text' in joined and 'l."field_2"::text' in joined
    except Exception:
        # as_string(None) needs a connection on some psycopg2 builds: read the Composed parts
        ok_txt = None
    if ok_txt is None:
        from psycopg2 import sql as _sql
        seen = []
        class PartsCur(SqlCur):
            def execute(self, q, params=None):
                def walk(x):
                    if isinstance(x, _sql.Composed):
                        for y in x.seq: walk(y)
                    elif isinstance(x, _sql.SQL):
                        seen.append(x.string)
                    elif isinstance(x, _sql.Identifier):
                        seen.append('"%s"' % ".".join(x.strings))
                walk(q)
        rp.table_row_changes(PartsCur(), "snap_x", 5)
        joined = "".join(seen)
        ok_txt = 's."field_1"::text' in joined and 'l."field_2"::text' in joined
    check("data preview compares point and live columns as text", ok_txt, joined[:300])
    # beta 2026-12-17: a row deleted in the panel is only trashed, so it must count
    # as "comes back", not as "goes back"; and the trashed flag is not an edit
    check("deleted-since counts live rows that are trashed", "(l.id IS NULL OR l.trashed)" in joined, joined[:400])
    check("created-since ignores rows trashed live", "NOT l.trashed AND (s.id IS NULL OR s.trashed)" in joined, joined[:400])
    check("trashed is not compared as an edit", '"trashed"::text' not in joined, joined[:400])
finally:
    _rr_mod._compare_cols = _saved_cmp

# the owner gets a readable message for a restore that broke halfway, not a bare 500
_saved_sr = rr.sr.restore_schema
_saved_lock = rr.restore_lock
try:
    rr.restore_lock = lambda tid: nullcontext()
    def _broken(*a, **k):
        raise Boom("disk full")
    rr.sr.restore_schema = _broken
    try:
        rr.restore_schema(rr.RestoreSchemaRequest(snap_schema="snap_x"), current=OWNER)
        check("broken restore -> readable 500", False, "no exception")
    except HTTPException as e:
        check("broken restore -> readable 500 that names the Undo",
              e.status_code == 500 and "Undo" in str(e.detail) and "Boom" in str(e.detail), e.detail)
finally:
    rr.sr.restore_schema = _saved_sr
    rr.restore_lock = _saved_lock


# T2417 follow-up: every Undo keeps the current state FIRST; no snapshot, no Undo
print("undo: snapshot before, cells not rows")
from backend import recovery_restore as _rrm
from backend import restore_undo as _ru
_sv = {k: getattr(_rrm, k) for k in ("_conn", "_release_claim", "_undo_claimed")}
_sv_snap = _ru.snapshot_before_undo
_sv_up = {k: getattr(_rrm._up, k) for k in ("require_anchor", "is_halfway")}   # T2459, has its own test


class ClaimCur(FakeCur):
    def fetchone(self):
        return ("schema", [])


class ClaimConn(FakeConn):
    def cursor(self):
        return ClaimCur()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


try:
    order = []
    _rrm._up.require_anchor = lambda t, r: None
    _rrm._up.is_halfway = lambda t, r: False
    _rrm._conn = lambda: ClaimConn()
    _rrm._release_claim = lambda t, r: order.append("released")
    _rrm._undo_claimed = lambda t, r, r0, cur, pre=None: (order.append(("undo", pre)), {"ok": 1})[1]
    _ru.snapshot_before_undo = lambda t, r, a: (order.append("snap"), {"id": 5})[1]
    _rrm.undo_restore("sandbox", 3, OWNER)
    check("snapshot taken before the Undo runs", order == ["snap", ("undo", {"id": 5})], order)
    order.clear()

    def _nosnap(t, r, a):
        raise Boom("disk full")
    _ru.snapshot_before_undo = _nosnap
    try:
        _rrm.undo_restore("sandbox", 3, OWNER)
        check("Undo refused without the snapshot", False, "no exception")
    except ValueError as e:
        check("Undo refused without the snapshot, claim handed back",
              "nothing was changed" in str(e) and order == ["released"], (e, order))
finally:
    for k, v in _sv.items():
        setattr(_rrm, k, v)
    _ru.snapshot_before_undo = _sv_snap
    for k, v in _sv_up.items():
        setattr(_rrm._up, k, v)

# the structural Undo sends along the options cells use
with patched():
    calls.clear()
    sr.undo_schema_actions([{"op": "patched", "field_id": 7, "table_id": 5,
                             "before": {"name": "S", "type": "single_select",
                                        "select_options": [{"id": 10, "value": "A", "color": "red"}]}}],
                           keep_options={7: [{"id": 12, "value": "C", "color": "blue"}]})
    patch = [c for c in calls if c[0] == "br" and c[1] == "PATCH"]
    check("Undo keeps an option in use", patch and [o["id"] for o in patch[0][3]["select_options"]] == [10, 12], patch)


if FAILS:
    print(f"FAIL test_restore_preview_gate: {len(FAILS)} failed")
    sys.exit(1)
print("OK test_restore_preview_gate")
