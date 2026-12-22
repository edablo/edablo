#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_token_scope_sync.py -- T2434.

An "All tables" Baserow key takes in a table created after its last save, and
never a hidden one (users table, control-plane tables). No database: the
registry, Baserow's permission rows and the writer are stubbed.

  A. an all-tables key missing a new table gets it, on the enabled ops only
  B. a hidden table is never added, and is REMOVED if the key has it
  C. a key already matching is not rewritten (no audit noise every 2 minutes)
  D. a whole-workspace (NULL/NULL) row is replaced by the explicit list
  E. a key with every op off is skipped
  F. the lock held by the other process -> this round does nothing
  H. the owner narrowed the key meanwhile -> not widened back
  I. a tenant with no table left -> skipped, the loop survives
  J. a permissions save moves the intent in the safe order; a failed flag
     write answers 503 (narrowing: before Baserow, widening: after)
  G. router_tokens records the intent: mint without scopes -> true, a narrowed
     save -> false, regenerate carries the old flag (source check)

Run: python3 backend/scripts/test_token_scope_sync.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import token_scope_sync as TS
    from backend import router_tokens as RT
    from backend import baserow_identity as BI
    from backend import platform_tables as PT
    from backend import audit
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_token_scope_sync: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else " " + str(detail)))
    if not cond:
        FAILS.append(name)


HIDDEN = 934
TABLES = {854, 855, 1716}          # what the tenant can reach now (1716 is new)


class LockCur:
    def __init__(self, got): self.got, self._r = got, None
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None): self._r = (self.got,)
    def fetchone(self): return self._r


class LockConn:
    def __init__(self, got): self.got = got
    def cursor(self): return LockCur(self.got)
    def close(self): pass


def run(perms, scopes, got_lock=True, still=True, tables=None):
    written, logged = [], []
    saved = (TS.pg_connect, TS._registered_all_tables, BI.get_workspace_token_permissions,
             BI.get_workspace_token_scopes, BI.set_token_permissions, RT._tenant_table_ids,
             PT.hidden_table_ids, audit.log_change, TS._still_all_tables)
    try:
        TS._still_all_tables = lambda btid: still
        TS.pg_connect = lambda **k: LockConn(got_lock)
        TS._registered_all_tables = lambda: [("northwind", 24, 162, "n8n")]
        BI.get_workspace_token_permissions = lambda ws: {24: perms}
        BI.get_workspace_token_scopes = lambda ws: {24: scopes}
        BI.set_token_permissions = lambda t, p, s: written.append((t, p, s))
        RT._tenant_table_ids = lambda tenant: set(TABLES if tables is None else tables)   # minus hidden
        PT.hidden_table_ids = lambda tenant: {HIDDEN}
        audit.log_change = lambda *a, **k: logged.append((a, k))
        done = TS.sync_once()
    finally:
        (TS.pg_connect, TS._registered_all_tables, BI.get_workspace_token_permissions,
         BI.get_workspace_token_scopes, BI.set_token_permissions, RT._tenant_table_ids,
         PT.hidden_table_ids, audit.log_change, TS._still_all_tables) = saved
    return done, written, logged


RW = {"create": True, "read": True, "update": True, "delete": False}

# A
done, written, logged = run(RW, {"create": [854, 855], "read": [854, 855], "update": [854, 855]})
check("A: one key rewritten", len(written) == 1, written)
tgt = written[0][2] if written else {}
check("A: new table added on every enabled op", all(tgt.get(op) == [854, 855, 1716] for op in ("create", "read", "update")), tgt)
check("A: disabled op not granted", "delete" not in tgt, tgt)
check("A: audit row carries the added table", logged and logged[0][0][3]["changes"]["read"]["added"] == [1716], logged)

# B
done, written, _ = run(RW, {"create": [854, 855, 1716, HIDDEN], "read": [854, 855, 1716], "update": [854, 855, 1716]})
tgt = written[0][2] if written else {}
check("B: hidden table removed, never added", written and all(HIDDEN not in v for v in tgt.values()), tgt)
check("B: reported as removed", done and done[0][2]["create"][1] == [HIDDEN], done)

# C
done, written, logged = run(RW, {"create": [854, 855, 1716], "read": [1716, 855, 854], "update": [854, 855, 1716]})
check("C: matching key left alone, no audit", not written and not logged, (written, logged))

# D
done, written, _ = run({"read": True}, {"read": None})
check("D: whole-workspace row replaced by the list", written and written[0][2] == {"read": [854, 855, 1716]}, written)

# E
done, written, _ = run({op: False for op in RW}, {})
check("E: all-off key skipped", not written, written)

# F
done, written, _ = run(RW, {"read": [854]}, got_lock=False)
check("F: other process holds the lock -> nothing", not written and done == [], written)

# H. narrowed by the owner between read and write -> not widened
done, written, _ = run(RW, {"read": [854]}, still=False)
check("H: narrowed meanwhile -> not rewritten", not written, written)

# I. a tenant with no table left: the 422 does not escape (the loop would die)
try:
    done, written, _ = run(RW, {"read": [854]}, tables=set())
    check("I: no tables -> key left alone, no exception", not written)
except Exception as e:   # noqa: BLE001
    check("I: no tables -> key left alone, no exception", False, e)

# G
src = open(os.path.join(_ROOT, "backend", "router_tokens.py"), encoding="utf-8").read()
check("G: mint stores scopes-is-None as the intent", "(scopes is None) if all_tables is None else all_tables" in src)

# J. set_token_permissions moves the intent in the safe order (release review of 1e2ef4261)
from fastapi import HTTPException
from backend.pg import PgError


AUDITED = []


def perms_call(tables, flag_fails):
    AUDITED.clear()
    events = []
    saved = (RT._require_owner, RT._registry_get, RT._tenant_table_ids, BI.set_token_permissions,
             RT._set_all_tables, audit.log_change)
    try:
        RT._require_owner = lambda cur: "northwind"
        RT._registry_get = lambda t, r: {"id": r, "baserow_token_id": 24, "name": "n8n"}
        RT._tenant_table_ids = lambda t: set(TABLES)
        BI.set_token_permissions = lambda *a: events.append("baserow")

        def flag(t, r, v):
            if flag_fails:
                raise PgError("flag write failed")
            events.append("flag=%s" % v)
        RT._set_all_tables = flag
        audit.log_change = lambda *a, **k: AUDITED.append((a, k))
        try:
            RT.set_token_permissions(3, RT.PermsReq(create=False, read=True, update=False,
                                                     delete=False, tables=tables), current={})
            return 200, events, None
        except HTTPException as e:
            return e.status_code, events, e.detail
    finally:
        (RT._require_owner, RT._registry_get, RT._tenant_table_ids, BI.set_token_permissions,
         RT._set_all_tables, audit.log_change) = saved


code, ev, _ = perms_call([854], False)
check("J: narrowing sets the flag false BEFORE Baserow", ev == ["flag=False", "baserow"], ev)
code, ev, msg = perms_call([854], True)
check("J: narrowing, flag write fails -> 503 and Baserow untouched", code == 503 and ev == [], (code, ev))
check("J: ... and says nothing was changed", "nothing was changed" in str(msg), msg)
code, ev, _ = perms_call(None, False)
check("J: widening writes Baserow BEFORE the flag", ev == ["baserow", "flag=True"], ev)
code, ev, msg = perms_call(None, True)
check("J: widening, flag write fails -> 503 after the Baserow write", code == 503 and ev == ["baserow"], (code, ev))
check("J: ... and says new tables will not follow", "not be added" in str(msg), msg)
check("J: T2448 widening whose flag write failed still leaves an audit entry", len(AUDITED) == 1 and AUDITED[0][0][3].get("all_tables_flag") == "not saved", AUDITED)
check("G: regenerate carries the flag", "all_tables=bool(all_tables)" in src)
check("G: the column is created idempotently", "ADD COLUMN IF NOT EXISTS all_tables boolean" in src)
msrc = open(os.path.join(_ROOT, "backend", "main.py"), encoding="utf-8").read()
check("G: the loop is started", "from .token_scope_sync import start_loop" in msrc)

if FAILS:
    print(f"FAIL test_token_scope_sync: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_token_scope_sync")
