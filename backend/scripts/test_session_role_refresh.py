#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1865: a role change reaches the edited user's LIVE sessions.

Measured 2026-10-13 on LIVE: the users table held role1..role8 for a user whose
session snapshot (`_pu.roles`) still said ['role1'], so every role-gated sidebar
section stayed hidden until she logged out and back in. Roles are frozen into
`_pu` at login and update_user_role never refreshed them (capabilities were).

Pure python, real functions from auth.py / backend.tenant_auth, nothing copied.
Covers both halves of the shared session file: a session this process holds in
memory AND one that exists only on disk (minted by the other channel, LIVE vs beta).

SESSION_FILE is set BEFORE importing auth (it is read at import time; setting it
later would silently run against the production session file).
"""
import atexit
import json
import os
import shutil
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="t1865_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import auth  # noqa: E402
from backend import tenant_auth  # noqa: E402
from backend import tenant_users  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


def rec(login, tenant, roles):
    return {"login": login, "created": time.time(), "ttl": auth.SESSION_TTL_REMEMBER,
            "view_as": None, "tenant_id": tenant,
            "_pu": {"name": login, "role": roles[-1], "roles": list(roles),
                    "designer": False, "developer": False}}


def pu_of(token):
    _, s = auth._lookup(token)
    return (s or {}).get("_pu") or {}


# -- setup: one in-memory session, one disk-only session (other channel), and
#    two bystanders (same login on another tenant, another login same tenant).
auth.SESSIONS.clear()
with open(os.environ["SESSION_FILE"], "w", encoding="utf-8") as fh:
    json.dump({}, fh)
auth.SESSIONS["tok-mem"] = rec("ewa@example.org", "northwind", ["role1"])
auth.SESSIONS["tok-other-tenant"] = rec("ewa@example.org", "sandbox", ["role1"])
auth.SESSIONS["tok-other-user"] = rec("bob@example.org", "northwind", ["role1"])
auth._save()
disk = auth._read_file() or {}
disk[auth.store_key("tok-disk")] = rec("Ewa@EXAMPLE.org", "northwind", ["role1"])
with open(os.environ["SESSION_FILE"], "w", encoding="utf-8") as fh:
    json.dump(disk, fh)

print("[1] role change refreshes every live session of that user on that tenant")
n = tenant_auth.refresh_session_roles("ewa@example.org", "northwind", ["role1", "role3", "role8"])
check("sessions updated", n, 2)
check("in-memory session roles", pu_of("tok-mem").get("roles"), ["role1", "role3", "role8"])
check("in-memory session role", pu_of("tok-mem").get("role"), "role8")

print("[2] the session that existed only on disk is refreshed too, and persisted")
auth.SESSIONS.clear()
auth._reload_if_changed(force=True)
check("disk-only session roles", pu_of("tok-disk").get("roles"), ["role1", "role3", "role8"])
check("in-memory session persisted", pu_of("tok-mem").get("roles"), ["role1", "role3", "role8"])

print("[3] bystanders untouched")
check("same login, other tenant", pu_of("tok-other-tenant").get("roles"), ["role1"])
check("other login, same tenant", pu_of("tok-other-user").get("roles"), ["role1"])

print("[4] resolve_user_from_session hands the NEW roles to permissions")
_, s = auth._lookup("tok-disk")
check("resolved roles", tenant_auth.resolve_user_from_session(s).get("roles"),
      ["role1", "role3", "role8"])

print("[5] capability refresh shares the path and leaves roles alone")
n = tenant_auth.refresh_session_capabilities("ewa@example.org", "northwind", True, False)
check("capability sessions updated", n, 2)
check("designer set", pu_of("tok-disk").get("designer"), True)
check("roles kept", pu_of("tok-disk").get("roles"), ["role1", "role3", "role8"])

print("[6] empty input is a no-op, never a wipe")
check("empty roles -> 0", tenant_auth.refresh_session_roles("ewa@example.org", "northwind", []), 0)
check("roles still there", pu_of("tok-mem").get("roles"), ["role1", "role3", "role8"])
check("no login -> 0", tenant_auth.refresh_session_roles("", "northwind", ["role1"]), 0)

print("[7] T2435: an owner given an extra slot stays 'owner' in the session")
tenant_auth.refresh_session_roles("ewa@example.org", "northwind", ["owner", "role2"])
check("owner + role2 -> role owner", pu_of("tok-mem").get("role"), "owner")
check("owner + role2 -> roles kept", pu_of("tok-mem").get("roles"), ["owner", "role2"])
tenant_auth.refresh_session_roles("ewa@example.org", "northwind", ["role8", "role1"])
check("non-owner: same scalar a fresh login stores",
      pu_of("tok-mem").get("role"), tenant_users._primary_role(["role8", "role1"]))

if FAILED:
    print(f"FAILED: {len(FAILED)}")
    sys.exit(1)
print("ALL OK")
