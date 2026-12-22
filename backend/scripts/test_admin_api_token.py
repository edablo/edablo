#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_admin_api_token.py -- T76 (track B) headless checks.
#
# Pure-logic verification of the Admin API bearer path (backend/machine_auth.py)
# without uvicorn or HTTP: a stub Request object drives the dependency directly.
# The final check (synthetic principal passes the Customers gate) touches the
# LIVE tenant registry, so run it on the server with the .env sourced:
#   set -a && . /path/to/edablo/.env && set +a && python3 backend/scripts/test_admin_api_token.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import bcrypt  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from backend import machine_auth  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}")


class _Client:
    def __init__(self, host):
        self.host = host


class _URL:
    path = "/api/customers"


class Req:
    """Minimal stand-in for fastapi.Request: just what machine_auth touches."""
    method = "GET"
    url = _URL()

    def __init__(self, bearer=None, ip="203.0.113.9"):
        self.headers = {}
        if bearer is not None:
            self.headers["authorization"] = f"Bearer {bearer}"
        self.client = _Client(ip)


def expect_http(fn, status):
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code == status
    return False


def main():
    token = "edablo_adm_TESTONLY_" + "x" * 20
    os.environ[machine_auth._ENV_KEY] = bcrypt.hashpw(
        token.encode(), bcrypt.gensalt(rounds=4)).decode()

    print("[1] no bearer header -> None (falls through to session auth)")
    check("returns None", machine_auth.machine_principal_or_none(Req()) is None)

    print("[2] wrong token -> hard 401 (never falls back to session)")
    check("401", expect_http(lambda: machine_auth.machine_principal_or_none(
        Req(bearer="wrong")), 401))

    print("[3] feature disabled (empty hash) + bearer -> hard 401")
    os.environ[machine_auth._ENV_KEY] = ""
    check("401 when dormant", expect_http(lambda: machine_auth.machine_principal_or_none(
        Req(bearer=token)), 401))
    os.environ[machine_auth._ENV_KEY] = bcrypt.hashpw(
        token.encode(), bcrypt.gensalt(rounds=4)).decode()

    # Live-registry checks [4]-[7] need a registered management tenant (real
    # .env + tenant registry). In CI (zero secrets, no DB) that lookup is empty,
    # so self-skip them -- same idiom as the PG-integration tests that skip when
    # no server is reachable. [1]-[3] above stay hard checks and run everywhere.
    try:
        from backend.tenant_manager import management_tenant_id as _mgmt_id
        _live_registry = bool(_mgmt_id())
    except Exception:
        _live_registry = False
    if not _live_registry:
        print("")
        print("[4-7] SKIP -- management tenant not registered (no live registry/.env; e.g. CI)")
        print(f"{PASS} passed, {FAIL} failed (live-registry checks skipped)")
        return 1 if FAIL else 0

    print("[4] correct token -> synthetic management-tenant owner principal")
    principal = machine_auth.machine_principal_or_none(Req(bearer=token, ip="203.0.113.10"))
    check("principal returned", isinstance(principal, dict))
    check("role owner", principal and principal.get("role") == "owner")
    check("user.machine flag", bool(principal and principal["user"].get("machine")))

    print("[5] principal passes the real Customers gate (live registry)")
    from backend.router_customers import _require_edablo_owner
    from backend.tenant_manager import is_management_tenant
    check("tenant is management", is_management_tenant(principal["tenant_id"]))
    try:
        _require_edablo_owner(principal)
        check("_require_edablo_owner passes", True)
    except HTTPException:
        check("_require_edablo_owner passes", False)

    print("[6] a CLIENT-tenant owner session shape still fails the gate")
    fake_client_owner = {"user": {"email": "o@x", "roles": ["owner"], "role": "owner"},
                         "session": {}, "role": "owner", "tenant_id": "northwind"}
    check("client owner 403", expect_http(
        lambda: _require_edablo_owner(fake_client_owner), 403))

    print("[7] throttle: 10 failures from one IP -> 429")
    ip = "203.0.113.66"
    for _ in range(10):
        try:
            machine_auth.machine_principal_or_none(Req(bearer="nope", ip=ip))
        except HTTPException:
            pass
    check("11th attempt 429", expect_http(lambda: machine_auth.machine_principal_or_none(
        Req(bearer=token, ip=ip)), 429))
    check("other IP unaffected", machine_auth.machine_principal_or_none(
        Req(bearer=token, ip="203.0.113.77")) is not None)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
