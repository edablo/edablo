#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2465 (follow-up of T2457 / R2-23): rights come from the users table, not from
the session.

A session carries a snapshot of the user (`_pu`: role, roles, designer,
developer) taken at sign-in. T2457 stopped one process writing an old snapshot
back over a demotion, but the snapshot was still what every request trusted --
so a stale entry that survives ANYWHERE (a process still running the old merge,
a patch that failed to reach the file) kept the old rights until the cookie ran
out. Now `deps.get_current_user` takes role / roles / designer / developer from
the same cached row read that already answers "is this account still allowed in"
(session_liveness, 30 s), and the snapshot is only a label.

Real auth.py (loaded twice = two processes, one session file), real tenant_auth,
real deps.get_current_user, real session_liveness (loaded twice = one cache per
process) including its SQL; only the database connection and the users-table
lookup are replaced.

Run: python3 backend/scripts/test_t2465_live_rights.py   (no DB, no network)
"""
import atexit
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="t2465_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)

from fastapi import HTTPException  # noqa: E402

import backend.pg as pg  # noqa: E402
import backend.tenant_users as tenant_users  # noqa: E402
from backend import deps, tenant_auth, tenant_manager, twofa_policy  # noqa: E402
import backend.session_liveness as SL_A  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


def load(name, rel):
    """A fresh copy of a module with its own state = a second process."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, rel),
                                                  submodule_search_locations=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "backend" if rel.startswith("backend") else ""
    spec.loader.exec_module(mod)
    return mod


AUTH_A = load("auth_a", "auth.py")
AUTH_B = load("auth_b", "auth.py")
SL_B = load("backend.session_liveness_b", os.path.join("backend", "session_liveness.py"))
PROC = {"A": (AUTH_A, SL_A), "B": (AUTH_B, SL_B)}

# ── the users table: one row per login, read through the REAL SQL of _read ──────
FMAP = {"email": "field_1", "active": "field_2", "must_reset": "field_3",
        "role": "field_4", "designer": "field_5", "developer": "field_6"}
ROWS = {}
DB = {"up": True, "reads": 0, "sql": ""}
tenant_users.tenant_users_table = lambda tenant_id: (900, dict(FMAP))


class _Cur:
    def __init__(self):
        self.row = None

    def __enter__(self):
        return self

    def __exit__(self, *e):
        return False

    def execute(self, sql, args=()):
        DB["reads"] += 1
        DB["sql"] = sql
        cols = [c.strip() for c in re.search(r"SELECT (.*?) FROM", sql, re.S).group(1).split(",")]
        rec = ROWS.get(args[0])
        by_col = {v: k for k, v in FMAP.items()}
        self.row = None if rec is None else tuple(rec.get(by_col.get(c)) for c in cols)

    def fetchone(self):
        return self.row


class _Conn:
    def cursor(self):
        return _Cur()

    def close(self):
        pass


def fake_connect(*a, **k):
    if not DB["up"]:
        raise RuntimeError("connection refused")
    return _Conn()


pg.pg_connect = fake_connect
tenant_manager.get_tenant = lambda tid: {"name": "Sandbox"} if tid == "sandbox" else None
deps.tenant_id_from_host = lambda host: None
twofa_policy.enforce = lambda path, current: None


class Req:
    def __init__(self, token):
        self.url = type("U", (), {"path": "/api/auth/me"})()
        self.cookies = {"edablo_session": token}
        self.headers = {}
        self.method = "GET"
        self.state = type("S", (), {})()


def on(proc):
    """Point the real deps / tenant_auth at one 'process'."""
    a, sl = PROC[proc]
    tenant_auth._auth = a
    deps._auth = a
    sys.modules["backend.session_liveness"] = sl
    import backend
    backend.session_liveness = sl
    return a, sl


def who(proc, tok):
    """(status, roles, role, designer, developer) as the request sees them."""
    on(proc)
    try:
        cur = deps.get_current_user(Req(tok))
    except HTTPException as e:
        return (e.status_code,)
    u = cur["user"]
    return (200, tuple(u["roles"]), cur["role"], u["designer"], u["developer"])


def expire(proc):
    """Let the 30 s cache of one process run out (no sleeping)."""
    sl = PROC[proc][1]
    with sl._LOCK:
        for k, v in list(sl._CACHE.items()):
            sl._CACHE[k] = (v[0] - sl.TTL_S - 1,) + tuple(v[1:])


def stale_snapshot(tok, pu):
    """What R2-23 did: an old `_pu` is back in the file and in both memories."""
    for a, _sl in PROC.values():
        with a._MEM_LOCK:
            a._save(mutate=lambda store: [s["_pu"].update(pu) or a._bump(s)
                                          for k, s in store.items() if k in a._keys_of(tok)])
    for a, _sl in PROC.values():
        a.get_session(tok)


OWNER_PU = {"role": "owner", "roles": ["owner"], "designer": True, "developer": True}

print("-- 1. owner + designer signs in; both processes agree")
ROWS["u@example.org"] = {"email": "u@example.org", "active": True, "must_reset": False,
                  "role": '["owner"]', "designer": True, "developer": True}
on("A")
tok = tenant_auth.mint_session("u@example.org", dict(OWNER_PU, name="U"), "sandbox")
check("A", who("A", tok), (200, ("owner",), "owner", True, True))
check("B", who("B", tok), (200, ("owner",), "owner", True, True))
check("one query carries the rights (no second round trip)",
      all(c in DB["sql"] for c in ("field_2", "field_3", "field_4", "field_5", "field_6")), True)

print("-- 2. demoted in the table; the session snapshot still says owner + designer")
ROWS["u@example.org"].update(role='["role1"]', designer=False, developer=False)
SL_A.invalidate()            # the process that made the change (invalidate_tenant_cache)
stale_snapshot(tok, OWNER_PU)
check("snapshot on A really is stale", (AUTH_A.get_session(tok) or {}).get("_pu", {}).get("role"), "owner")
check("A (made the change): new rights at once", who("A", tok), (200, ("role1",), "role1", False, False))
check("B: old answer only inside its cache window", who("B", tok)[0], 200)
expire("B")
check("B after the window: new rights", who("B", tok), (200, ("role1",), "role1", False, False))

print("-- 3. designer removed only (roles stay), stale snapshot again")
ROWS["d@example.org"] = {"email": "d@example.org", "active": True, "must_reset": False,
                  "role": "role2,role4", "designer": True, "developer": False}
on("B")
tok_d = tenant_auth.mint_session("d@example.org", {"name": "D", "role": "role4", "roles": ["role2", "role4"],
                                           "designer": True, "developer": False}, "sandbox")
check("before", who("A", tok_d), (200, ("role2", "role4"), "role4", True, False))
ROWS["d@example.org"]["designer"] = False
expire("A")
expire("B")
check("A", who("A", tok_d), (200, ("role2", "role4"), "role4", False, False))
check("B", who("B", tok_d), (200, ("role2", "role4"), "role4", False, False))

print("-- 4. a promotion is seen too (no re-login), View-As needs the LIVE owner role")
ROWS["d@example.org"].update(role='["owner"]')
expire("A")
check("promoted", who("A", tok_d)[:3], (200, ("owner",), "owner"))
on("A")
AUTH_A.patch_session(AUTH_A.get_session(tok), {"view_as": ["role2"]})
check("demoted owner's View-As is ignored", who("A", tok)[2], "role1")

print("-- 5. database unreadable: 503, never the snapshot")
DB["up"] = False
for sl in (SL_A, SL_B):
    sl.invalidate()
check("cold cache -> 503", who("A", tok), (503,))
check("cold cache -> 503 (B)", who("B", tok_d), (503,))
DB["up"] = True
for sl in (SL_A, SL_B):
    sl.invalidate()
check("back", who("A", tok)[0], 200)
DB["up"] = False
expire("A")
time.sleep(0)
check("blip inside STALE_S: last KNOWN rights, not the snapshot",
      who("A", tok), (200, ("role1",), "role1", False, False))
with SL_A._LOCK:
    for k, v in list(SL_A._CACHE.items()):
        SL_A._CACHE[k] = (v[0] - SL_A.STALE_S - 1,) + tuple(v[1:])
    SL_A._FAILED.clear()
check("past STALE_S -> 503", who("A", tok), (503,))
DB["up"] = True

print("-- 6. gone / inactive / must_reset still 401")
for sl in (SL_A, SL_B):
    sl.invalidate()
ROWS["u@example.org"]["must_reset"] = True
check("must_reset", who("A", tok), (401,))
ROWS["u@example.org"].update(must_reset=False, active=False)
SL_A.invalidate()
check("inactive", who("A", tok), (401,))
del ROWS["d@example.org"]
SL_A.invalidate()
check("gone", who("A", tok_d), (401,))

print("-- 7. a lookup that says 'ok' without rights is not a pass")
SL_A.invalidate()
ROWS["n@example.org"] = {"email": "n@example.org", "active": True, "must_reset": False, "role": "role1"}
on("A")
tok_n = tenant_auth.mint_session("n@example.org", dict(OWNER_PU, name="N"), "sandbox")
real_read = SL_A._read
SL_A._read = lambda login, tenant: "ok"
check("'ok' with no rights -> 503", who("A", tok_n), (503,))
SL_A._read = real_read
SL_A.invalidate()
FMAP_FULL = dict(FMAP)
for k in ("designer", "developer"):
    FMAP.pop(k)
check("table without capability columns: no capability, whatever the snapshot says",
      who("A", tok_n), (200, ("role1",), "role1", False, False))
FMAP.update(FMAP_FULL)

if FAILED:
    print(f"\n{len(FAILED)} FAILED: {', '.join(FAILED)}")
    sys.exit(1)
print("\nall ok")
