#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2441 point 1 (Gemini audit part 26): a revoked session must stay dead.

Before the fix `auth._save` merged THIS process's memory over the file, so any
process (or thread) still holding a token re-wrote it on its next save: logout,
password change and deactivation came back. The test loads the REAL auth.py
twice as two independent modules -- two processes sharing one session file,
each with its own SESSIONS dict -- and once more under 40 threads.

SESSION_FILE is set BEFORE the import (auth reads it at import time); the temp
dir is removed by atexit so a failing run does not leave a stray store behind
(check_session_store would trip on it).
"""
import atexit
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time

_TMP = tempfile.mkdtemp(prefix="t2441_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)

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


def mint(mod, login, tenant="sandbox"):
    tok = mod.generate_token()
    with mod._MEM_LOCK:
        mod.SESSIONS[mod.store_key(tok)] = {
            "login": login, "created": time.time(), "ttl": mod.SESSION_TTL_REMEMBER,
            "view_as": None, "tenant_id": tenant, "_pu": {"role": "role1"}}
        mod._save()
    return tok


def on_disk(mod, tok):
    data = mod._read_file() or {}
    return any(k in data for k in mod._keys_of(tok))


A = load("auth_a")
B = load("auth_b")

print("1. revoke on A, any save on B -> token stays dead")
victim = mint(A, "victim@x")
check("B sees the new session", B.get_session(victim) is not None, True)
check("victim token is in B's memory", B._lookup(victim)[1] is not None, True)
n = A.revoke_sessions("victim@x", "sandbox")
check("A revoked one session", n, 1)
# B saves for an unrelated reason WITHOUT reloading first (the old resurrection path)
other = mint(B, "other@x")
check("victim not back on disk after B's save", on_disk(A, victim), False)
check("A rejects victim", A.get_session(victim), None)
check("B rejects victim", B.get_session(victim), None)
check("B's own new session lives", A.get_session(other) is not None, True)

print("2. logout on B, set_view_as/save on A with stale memory -> stays dead")
t2 = mint(A, "owner@x")
check("B knows t2", B.get_session(t2) is not None, True)
check("A knows t2", A.get_session(t2) is not None, True)
B.logout(t2)
A._save()                                   # stale A memory still holds t2
check("t2 not on disk", on_disk(A, t2), False)
check("A rejects t2 after logout on B", A.get_session(t2), None)

print("3. same-second revocation is seen (mtime_ns/inode, not 1 s mtime)")
t3 = mint(A, "fast@x")
check("B knows t3", B.get_session(t3) is not None, True)
A.revoke_sessions("fast@x", "sandbox")
check("B rejects t3 immediately", B.get_session(t3), None)

print("4. prune on A wins over B's stale copy")
toks = [mint(A, "many@x") for _ in range(3)]
for t in toks:
    B.get_session(t)
A.prune_login_sessions("many@x", "sandbox", keep=1)
B._save()
alive = [t for t in toks if A.get_session(t) is not None]
check("only the newest survives", alive, toks[-1:])

print("5. tombstone file: 0600, both key shapes, plain-token revoke")
mode = oct(os.stat(A._REVOKED_FILE).st_mode & 0o777)
check("revoked file mode", mode, "0o600")
rev = json.load(open(A._REVOKED_FILE))
check("tombstone keyed by digest", A.session_key(victim) in rev, True)
check("no raw token stored for a hashed session", victim in rev, False)

print("6. old tombstones expire")
with A._MEM_LOCK:
    with A._locked():
        r = A._read_revoked()
        r["h1:" + "0" * 64] = time.time() - A._REVOKED_KEEP_S - 10
        A._write_json_atomic(A._REVOKED_FILE, r)
check("expired tombstone dropped on read", ("h1:" + "0" * 64) in A._read_revoked(), False)

print("7. 40 threads: logins, logouts and revokes interleaved")
dead = []
lock = threading.Lock()
errors = []


def worker(i):
    try:
        mod = A if i % 2 else B
        t = mint(mod, f"u{i % 5}@x")
        if i % 3 == 0:
            mod.logout(t)
            with lock:
                dead.append(t)
        elif i % 7 == 0:
            mod.revoke_sessions(f"u{i % 5}@x", "sandbox", except_token=None)
        mod.get_session(t)
    except Exception as exc:  # noqa: BLE001 -- report every thread failure
        errors.append(repr(exc))


ths = [threading.Thread(target=worker, args=(i,)) for i in range(40)]
for t in ths:
    t.start()
for t in ths:
    t.join()
A._save()
B._save()
check("no thread raised", errors, [])
check("session file is valid JSON", isinstance(json.load(open(os.environ["SESSION_FILE"])), dict), True)
check("no logged-out token alive", [t for t in dead if A.get_session(t) or B.get_session(t)], [])
left = [n for n in os.listdir(_TMP) if ".tmp." in n]
check("no temp files left", left, [])

if FAILED:
    print(f"\n{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("\nall assertions passed")
