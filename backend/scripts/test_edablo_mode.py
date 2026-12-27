#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_edablo_mode.py -- T2338 (epic T719): EDABLO_MODE=single|multi.

WHAT IS GUARDED
  1. The switch itself: UNSET = multi (our servers never set it, so their
     behaviour must not move), `single`/`multi` read case-insensitively, an
     unknown value refuses to boot (validate_at_startup) and never raises inside
     a request.
  2. The source cuts: in `single` the developer capability is off (every
     code-lab gate reads it), there is no dev tenant and no management tenant
     (Customers gate, platform tables, the Admin API pin).
  3. The API, through the REAL app (backend.main): every platform-only route
     answers 404 in `single`, and in `multi` / unset the same routes are reached
     past the mode gate (unauthenticated -> 401, i.e. today's behaviour). Routes a
     self-hosted owner needs (View-As, build-status, /me, Users) are NOT gated.

Pure logic + TestClient, no database: the gate runs before any handler body.
Named test_* so CI and edablo-build-ok pick it up by glob.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print("FAIL  " + name + (("\n      " + str(detail)) if detail else ""))


def set_mode(value):
    if value is None:
        os.environ.pop("EDABLO_MODE", None)
    else:
        os.environ["EDABLO_MODE"] = value


from fastapi import HTTPException                     # noqa: E402

from backend import edablo_mode as M                  # noqa: E402

ORIGINAL = os.environ.get("EDABLO_MODE")

# ── 1. the switch ────────────────────────────────────────────────────────────
print("[1] mode switch")
set_mode(None)
check("UNSET -> multi", M.mode() == "multi" and not M.is_single())
check("UNSET passes startup validation as multi", M.validate_at_startup() == "multi")
set_mode("")
check("empty -> multi", M.mode() == "multi")
set_mode("multi")
check("multi -> multi", M.mode() == "multi" and not M.is_single())
set_mode(" Single ")
check("' Single ' -> single (trimmed, case-insensitive)", M.mode() == "single" and M.is_single())
set_mode("single")
check("single passes startup validation", M.validate_at_startup() == "single")
set_mode("singel")
try:
    M.validate_at_startup()
    check("unknown value refuses to boot", False, "validate_at_startup returned")
except RuntimeError as e:
    check("unknown value refuses to boot", "singel" in str(e), e)
check("unknown value inside a request falls back to multi, no raise", M.mode() == "multi")


def gate_status():
    try:
        M.require_multi()
        return None
    except HTTPException as e:
        return e.status_code


set_mode(None)
check("require_multi passes when UNSET", gate_status() is None)
set_mode("multi")
check("require_multi passes in multi", gate_status() is None)
set_mode("single")
check("require_multi answers 404 in single", gate_status() == 404)

# ── 2. source cuts ───────────────────────────────────────────────────────────
print("[2] capability and tenant-kind cuts")
from backend.permissions_common import capabilities   # noqa: E402
from backend import tenant_manager as TM               # noqa: E402

dev_user = {"user": {"developer": True, "designer": False}, "tenant_id": "x"}
designer_user = {"user": {"designer": True}, "tenant_id": "x"}
set_mode(None)
check("UNSET: developer stays developer", capabilities(dev_user) == {"designer": True, "developer": True})
set_mode("single")
check("single: developer flag is cut, designer kept",
      capabilities(dev_user) == {"designer": True, "developer": False}, capabilities(dev_user))
check("single: a plain designer is unchanged",
      capabilities(designer_user) == {"designer": True, "developer": False})

_real_get_tenant = TM.get_tenant
_real_load = TM._load_tenants
TM.get_tenant = lambda tid: {"subdomain": tid, "active": True}
TM._load_tenants = lambda: {"edablo": {"subdomain": "edablo", "active": True}}
try:
    set_mode(None)
    check("UNSET: 'dev' is the dev tenant", TM.is_dev_tenant("dev") is True)
    check("UNSET: 'edablo' is the management tenant", TM.is_management_tenant("edablo") is True)
    check("UNSET: Admin API pins to the management tenant", TM.management_tenant_id() == "edablo")
    set_mode("single")
    check("single: no dev tenant", TM.is_dev_tenant("dev") is False)
    check("single: no management tenant", TM.is_management_tenant("edablo") is False)
    check("single: Admin API has no tenant to pin to", TM.management_tenant_id() is None)
finally:
    TM.get_tenant = _real_get_tenant
    TM._load_tenants = _real_load

# ── 3. the real app ──────────────────────────────────────────────────────────
print("[3] API through backend.main")
from backend.scripts.skip_policy import skip_import    # noqa: E402
from backend import recovery_selfhosted as RS          # noqa: E402
set_mode(None)
try:
    from fastapi.testclient import TestClient          # noqa: E402
    from backend.main import app                       # noqa: E402
except Exception as e:                                 # pragma: no cover - env-dependent
    skip_import("test_edablo_mode", e)

# T2340: in `single` every host resolves to the one tenant, which is a registry
# read per request. This test has no registry (CI has no Postgres at all), so
# each request waited out a connect timeout -- 447 s in CI, past the job limit.
# The answer the mode gates need is the old one: this host is nobody's.
from backend import tenant_context as _TC_t2340   # noqa: E402
_TC_t2340.single_tenant_id = lambda include_inactive=False: None
paths = {getattr(r, "path", "") for r in app.routes}
if "/api/customers" not in paths:
    # Same guard as test_route_parity: an app that came up without its routers
    # cannot answer this question.
    print("  skip  app came up without router-mounted routes")
else:
    client = TestClient(app)
    GATED = [
        ("GET", "/api/customers"), ("POST", "/api/customers"), ("GET", "/api/customers/plans"),
        ("POST", "/api/customers/plan"), ("POST", "/api/customers/limits"),
        ("POST", "/api/customers/active"), ("GET", "/api/usage"),
        ("GET", "/panel/dev-stats"),
        ("GET", "/api/recovery/points"),   # T2356
    ]
    OPEN = [("GET", "/panel/build-status")]

    def call(method, path):
        return client.request(method, path, json={})

    set_mode("single")
    for method, path in GATED:
        r = call(method, path)
        check(f"single: {method} {path} -> 404", r.status_code == 404
              and "installation" in r.text, f"{r.status_code} {r.text[:120]}")
    for method, path in OPEN:
        r = call(method, path)
        check(f"single: {method} {path} stays open", r.status_code == 200, f"{r.status_code}")
    r = call("GET", "/api/auth/me")
    check("single: /me is not mode-gated (401 unauthenticated, not 404)", r.status_code == 401,
          f"{r.status_code}")

    # T2642: Recovery switched on in the installation's .env opens its routes and no other.
    for raw, opens in (("nightly", True), ("NIGHTLY ", True), ("off", False), ("", False), ("yes", False)):
        os.environ["EDABLO_RECOVERY"] = raw
        r = call("GET", "/api/recovery/points")
        check(f"single, EDABLO_RECOVERY={raw!r}: Recovery {'answers' if opens else 'stays 404'}",
              ("installation" not in r.text) == opens, f"{r.status_code} {r.text[:120]}")
        r = call("GET", "/api/backlog/items")
        check(f"single, EDABLO_RECOVERY={raw!r}: the backlog stays 404", r.status_code == 404)
    os.environ.pop("EDABLO_RECOVERY", None)

    for label, value in (("UNSET", None), ("multi", "multi")):
        set_mode(value)
        for method, path in GATED:
            r = call(method, path)
            check(f"{label}: {method} {path} passes the mode gate (not the 404)",
                  "installation" not in r.text, f"{r.status_code} {r.text[:120]}")

    # Every gated path really carries the dependency (not just happens to 404).
    gated_paths = {p for _, p in GATED}
    carriers = set()
    for r in app.routes:
        dep = getattr(r, "dependant", None)
        if dep is None:
            continue
        calls = {getattr(d, "call", None) for d in dep.dependencies}
        # T2358: Customers / Usage carry require_multi; what assumes OUR servers (code-lab,
        # backlog, Recovery) carries require_platform. Both answer 404 with one company.
        # T2642: Recovery carries require_recovery: ours on our servers, an option (off by
        # default) of a self-hosted installation.
        if M.require_multi in calls or M.require_platform in calls or RS.require_recovery in calls:
            carriers.add(r.path)
    # T2417: the Snapshots screen also previews a restore and undoes one, self-hosted too
    snapshots_use = {"/api/recovery/schema-diff", "/api/recovery/restore-schema",
                     "/api/recovery/restore-preview", "/api/recovery/snapshot-restores",
                     "/api/recovery/snapshot-undo", "/api/recovery/undo-preview"}
    recovery = {p for p in paths if p.startswith("/api/recovery")} - snapshots_use
    check("T2356: the Recovery routes were found", len(recovery) > 10, sorted(recovery))
    missing = sorted((gated_paths | recovery) - carriers)
    check("every gated path carries require_multi or require_platform", not missing, missing)
    leaked = sorted(p for p in carriers if p in snapshots_use | {"/panel/build-status", "/panel/set-view-as",
                                                 "/api/auth/me", "/api/provision/users"})
    check("owner surfaces of a self-hosted install are NOT gated", not leaked, leaked)

set_mode(ORIGINAL)
print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
