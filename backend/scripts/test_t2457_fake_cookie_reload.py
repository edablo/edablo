#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2457 / R2-32 (Gemini re-audit 2026-12-18): an unknown cookie must not make
the process re-read the session files on every request.

`auth.get_session` answered every token it did not know with
`_reload_if_changed(force=True)`: both JSON files read and parsed under the
process-wide session lock, although nothing on disk had changed. Anybody could
send random cookies; no account needed.

The forced re-read is kept as a net under the change signature (inode,
mtime_ns, size), but at most once per `_FORCE_RELOAD_MIN_S`. The second half of
the test is the proof the audit asked for before touching it: every write path
of the OTHER process is seen through the signature alone, with the net off.
"""
import atexit
import importlib.util
import os
import shutil
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="t2457b_")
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


A = load("auth_a")
B = load("auth_b")
real = mint(A, "real@x")
check("B knows the real session", B.get_session(real) is not None, True)

loads = []
orig_load = B._load


def counting_load():
    loads.append(1)
    return orig_load()


B._load = counting_load

print("1. 500 unknown cookies, nothing changed on disk")
for _ in range(500):
    B.get_session(B.generate_token())
check("at most one re-read of the files", len(loads) <= 1, True)
print(f"      ({len(loads)} re-read(s) for 500 unknown cookies)")
check("the real session still answers", B.get_session(real) is not None, True)
check("a digest sent as a cookie matches nothing", B.get_session(B.session_key(real)), None)
check("an empty cookie reads nothing", (B.get_session(""), B.get_session(None)), (None, None))

print("2. the net is rate-limited, not removed")
check("limit is set and at least a second", getattr(B, "_FORCE_RELOAD_MIN_S", 0) >= 1.0, True)
B._last_forced = time.monotonic() - 3600         # the window has passed
del loads[:]
B.get_session(B.generate_token())
B.get_session(B.generate_token())
check("one forced re-read once the window has passed", len(loads), 1)

print("3. with the net OFF, the signature alone sees every write of the other process")
B._FORCE_RELOAD_MIN_S = 10 ** 9
B._last_forced = time.monotonic()
del loads[:]
missed = 0
for i in range(200):                              # same-second mint on A -> known on B at once
    t = mint(A, f"fast{i % 3}@x")
    if B.get_session(t) is None:
        missed += 1
check("200 sessions minted on A, each known on B immediately", missed, 0)
t = mint(A, "gone@x")
check("B knows it", B.get_session(t) is not None, True)
A.logout(t)
check("logout on A is seen", B.get_session(t), None)
t = mint(A, "rev@x")
B.get_session(t)
A.revoke_sessions("rev@x", "sandbox")
check("revoke on A is seen", B.get_session(t), None)
toks = [mint(A, "cap@x") for _ in range(4)]
for x in toks:
    B.get_session(x)
A.prune_login_sessions("cap@x", "sandbox", keep=1)   # same count of entries in, different file out
check("prune on A is seen", [B.get_session(x) is not None for x in toks], [False, False, False, True])
t = mint(A, "va@x")
sess = A.get_session(t)
B.get_session(t)
A.patch_session(sess, {"view_as": ["role2"]})
check("a patched entry on A is seen", (B.get_session(t) or {}).get("view_as"), ["role2"])
check("every one of those came through the signature, none through force", len(loads) > 200, True)

print()
if FAILED:
    print(f"FAILED: {len(FAILED)} -> {FAILED}")
    sys.exit(1)
print("ALL OK")
