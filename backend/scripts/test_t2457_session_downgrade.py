#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2457 / R2-23 (Gemini re-audit 2026-12-18): a role or capability taken away
must stay taken away.

Two processes share one session file (stable and beta). Until this ticket
`auth._save` merged THIS process's memory over the file unconditionally, so a
process that still held the pre-downgrade copy of a session wrote the old
`_pu` (owner / designer) back on its next save for ANY reason -- somebody else
signing in was enough -- and the other process then loaded it again. Tombstones
(T2441) only cover REMOVED sessions; a changed one had no version at all.

The test loads the REAL auth.py twice as two independent modules (= two
processes, each with its own SESSIONS) and drives the REAL
tenant_auth.refresh_session_roles / refresh_session_capabilities against one
of them at a time.
"""
import atexit
import importlib.util
import os
import shutil
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="t2457_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)

from backend import tenant_auth  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


def load(name):
    """A fresh copy of auth.py with its own module state = a second process."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, "auth.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = load("auth_a")
B = load("auth_b")


def on(mod):
    """Point the real tenant_auth at one 'process'."""
    tenant_auth._auth = mod
    return tenant_auth


def mint(mod, login, role="owner", designer=True):
    return on(mod).mint_session(login, {"name": login, "role": role, "roles": [role],
                                        "designer": designer, "developer": designer},
                                "sandbox")


def pu_on_disk(tok):
    data = A._read_file() or {}
    for k in A._keys_of(tok):
        if k in data:
            return data[k].get("_pu") or {}
    return None


def pu(mod, tok):
    s = mod.get_session(tok)
    return (s or {}).get("_pu") or {}


print("1. owner demoted on A; B signs somebody else in from stale memory")
t1 = mint(A, "boss@x")
check("B holds the session as owner", pu(B, t1).get("role"), "owner")
check("A patched one session", on(A).refresh_session_roles("boss@x", "sandbox", ["role1"]), 1)
check("disk says role1 after the demotion", pu_on_disk(t1).get("roles"), ["role1"])
mint(B, "other@x")                                  # B saves WITHOUT reloading first
check("disk still says role1 after B's save", pu_on_disk(t1).get("roles"), ["role1"])
check("disk role scalar", pu_on_disk(t1).get("role"), "role1")
check("A answers role1", pu(A, t1).get("role"), "role1")
check("B answers role1", pu(B, t1).get("role"), "role1")

print("2. designer taken away on A; B logs somebody out from stale memory")
t2 = mint(A, "maker@x", role="role2", designer=True)
gone = mint(B, "leaver@x")
check("B holds the session as designer", pu(B, t2).get("designer"), True)
on(A).refresh_session_capabilities("maker@x", "sandbox", False, False)
B.logout(gone)                                      # a save on B, stale copy of t2 in memory
check("disk: designer stays off", pu_on_disk(t2).get("designer"), False)
check("A: designer off", pu(A, t2).get("designer"), False)
check("B: designer off", pu(B, t2).get("designer"), False)
check("B: developer off", pu(B, t2).get("developer"), False)

print("3. two patches from two processes: neither undoes the other")
t3 = mint(A, "both@x", role="owner", designer=True)
check("B holds it", pu(B, t3).get("role"), "owner")
on(A).refresh_session_roles("both@x", "sandbox", ["role3"])
# B has NOT reloaded: its snapshot of t3 still says owner. It changes capabilities only.
on(B).refresh_session_capabilities("both@x", "sandbox", False, False)
check("disk: roles from A survive B's patch", pu_on_disk(t3).get("roles"), ["role3"])
check("disk: capabilities from B applied", pu_on_disk(t3).get("designer"), False)
check("A: role3, no designer", (pu(A, t3).get("role"), pu(A, t3).get("designer")), ("role3", False))

print("4. View-As written from a stale copy does not bring the old role back")
t4 = mint(A, "viewer@x", role="owner", designer=True)
check("B holds it", pu(B, t4).get("role"), "owner")
stale = B._lookup(t4)[1]
on(A).refresh_session_roles("viewer@x", "sandbox", ["role1"])
B.patch_session(stale, {"view_as": ["role2"]})      # what PATCH /view-as does with the live object
check("disk: still role1", pu_on_disk(t4).get("roles"), ["role1"])
check("B: still role1", pu(B, t4).get("role"), "role1")

print("5. what must keep working")
t5 = mint(A, "up@x", role="role1", designer=False)
B.get_session(t5)
on(B).refresh_session_roles("up@x", "sandbox", ["role1", "role4"])
check("a grant made on B reaches A", pu(A, t5).get("roles"), ["role1", "role4"])
own = A._lookup(t5)[1]
A.patch_session(own, {"view_as": None})
check("patch_session keeps the entry", A.get_session(t5) is not None, True)
t6 = mint(A, "vo@x", role="owner")
A.set_view_as(t6, ["office"])            # legacy helper: only config.ALL_ROLES names pass
check("set_view_as stored", (B.get_session(t6) or {}).get("view_as"), ["office"])
check("set_view_as did not touch roles", pu(B, t6).get("role"), "owner")
A.revoke_sessions("vo@x", "sandbox")
B._save()
check("a revoked session still stays dead (T2441)", B.get_session(t6), None)
# a session written by code from before this ticket has no revision at all
old = A.generate_token()
with A._MEM_LOCK:
    A.SESSIONS[A.store_key(old)] = {"login": "old@x", "created": time.time(), "ttl": 3600,
                                    "view_as": None, "tenant_id": "sandbox",
                                    "_pu": {"role": "owner", "roles": ["owner"], "designer": True}}
    A._save()
check("B reads a revision-less session", pu(B, old).get("role"), "owner")
on(A).refresh_session_roles("old@x", "sandbox", ["role1"])
mint(B, "noise@x")
check("revision-less session: demotion holds too", pu_on_disk(old).get("roles"), ["role1"])

print()
if FAILED:
    print(f"FAILED: {len(FAILED)} -> {FAILED}")
    sys.exit(1)
print("ALL OK")
