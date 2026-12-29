#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_personal_tokens.py -- T1840 headless checks.
#
# Pure logic of the personal-API-token path (backend/personal_tokens.py) with a
# stub Request and the storage/identity lookups replaced in-process. No DB, no
# HTTP, no secrets -> runs in CI as-is:
#   python3 backend/scripts/test_personal_tokens.py
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import personal_tokens as pt  # noqa: E402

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
    host = "203.0.113.7"


class _URL:
    def __init__(self, path):
        self.path = path


class Req:
    def __init__(self, bearer=None, method="GET", path="/api/baserow/tables/860/data",
                 host="panel.example.com"):
        self.headers = {"host": host}
        if bearer is not None:
            self.headers["authorization"] = f"Bearer {bearer}"
        self.method = method
        self.url = _URL(path)
        self.client = _Client()


def status_of(fn):
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code
    return None


TID = "a1b2c3d4e5f6"
SECRET = "S" * 43
TOKEN = f"{pt.PREFIX}{TID}_{SECRET}"
STATE = {}


def reset():
    STATE.clear()
    STATE.update(row=("northwind", "ewa@example.com", pt._sha(SECRET), None, False, "data"),
                 host=None, tenant=True,
                 user={"active": True, "role": "biuro", "roles": ["biuro"],
                       "name": "Ewa"})
    pt._fails.clear()


pt._lookup_row = lambda tid: STATE["row"] if tid == TID else None
pt._host_tenant = lambda host: STATE["host"]
pt._tenant_active = lambda t: STATE["tenant"]
pt._user_snapshot = lambda login, t: STATE["user"]
pt._touch = lambda tid: None
pt._client_ip = lambda r: "203.0.113.7"


def main():
    print("[1] allowlist")
    check("GET data", pt.path_allowed("GET", "/api/baserow/tables/860/data"))
    check("PATCH row", pt.path_allowed("PATCH", "/api/baserow/tables/860/data/12"))
    check("POST rows", pt.path_allowed("POST", "/api/baserow/tables/860/rows"))
    check("DELETE row", pt.path_allowed("DELETE", "/api/baserow/tables/860/rows/12/"))
    check("upload", pt.path_allowed("POST", "/api/upload-file"))
    check("geo search", pt.path_allowed("GET", "/api/geo/search"))
    check("geo reverse", pt.path_allowed("GET", "/api/geo/reverse"))
    check("no geo route", not pt.path_allowed("POST", "/api/geo/route"))
    check("record history", pt.path_allowed("GET", "/api/audit/record"))
    check("no activity stream", not pt.path_allowed("GET", "/api/audit/tables"))
    check("no history write", not pt.path_allowed("POST", "/api/audit/record"))
    # T2315: the batch twins of the row writes are on the data surface ...
    check("bulk-create", pt.path_allowed("POST", "/api/baserow/tables/860/rows/bulk-create"))
    check("bulk-patch", pt.path_allowed("POST", "/api/baserow/tables/860/rows/bulk-patch"))
    check("bulk-delete", pt.path_allowed("POST", "/api/baserow/tables/860/rows/bulk-delete"))
    # ... but not the rest of the batch family, nor the job status they would need
    check("no bulk-duplicate", not pt.path_allowed("POST", "/api/baserow/tables/860/rows/bulk-duplicate"))
    check("no bulk-create GET", not pt.path_allowed("GET", "/api/baserow/tables/860/rows/bulk-create"))
    check("no job status", not pt.path_allowed_any("GET", "/api/jobs/abc123"))
    check("no job cancel", not pt.path_allowed_any("POST", "/api/jobs/abc123/cancel"))
    check("no DELETE on data", not pt.path_allowed("DELETE", "/api/baserow/tables/860/data/12"))
    check("no customers", not pt.path_allowed("GET", "/api/customers"))
    check("no page configs", not pt.path_allowed("PUT", "/api/page-configs/x"))
    check("no prefix smuggling", not pt.path_allowed("GET", "/api/baserow/tables/860/data/../../x"))

    print("[2] split_token")
    check("valid", pt.split_token(TOKEN) == (TID, SECRET))
    check("secret with underscores", pt.split_token(f"{pt.PREFIX}{TID}_{'a_b' * 12}") is not None)
    check("short secret", pt.split_token(f"{pt.PREFIX}{TID}_short") is None)
    check("bad id", pt.split_token(f"{pt.PREFIX}XYZ_{SECRET}") is None)

    reset()
    print("[3] not ours -> None (cookie path / machine_auth untouched)")
    check("no header", pt.pat_principal_or_none(Req()) is None)
    check("other bearer", pt.pat_principal_or_none(Req(bearer="edablo_adm_x")) is None)

    print("[4] refusals")
    check("disallowed path 403",
          status_of(lambda: pt.pat_principal_or_none(Req(TOKEN, path="/api/customers"))) == 403)
    # T2147 (audit 2026-11-04, attachment E K-2): the path answer comes AFTER the
    # token is proven. It used to open the function, so any token-shaped string
    # read the allowlist off the status code (403 here, 401 there) for free.
    reset()
    bogus = f"{pt.PREFIX}ffffffffffff_{SECRET}"
    check("NEG an UNPROVEN token on a disallowed path is 401, not 403 (no allowlist oracle)",
          status_of(lambda: pt.pat_principal_or_none(Req(bogus, path="/api/customers"))) == 401)
    check("...the same answer as on an allowed path",
          status_of(lambda: pt.pat_principal_or_none(Req(bogus))) == 401)
    check("...and both attempts count toward the throttle", pt._fails.count("203.0.113.7") == 2)
    reset()
    check("wrong secret 401",
          status_of(lambda: pt.pat_principal_or_none(Req(f"{pt.PREFIX}{TID}_{'X' * 43}"))) == 401)
    check("unknown id 401",
          status_of(lambda: pt.pat_principal_or_none(Req(f"{pt.PREFIX}ffffffffffff_{SECRET}"))) == 401)
    reset()
    STATE["row"] = STATE["row"][:4] + (True, "data")
    check("revoked 401", status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)
    reset()
    STATE["row"] = STATE["row"][:3] + (int(time.time()) - 5, False, "data")
    check("expired 401", status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)
    reset()
    STATE["host"] = "sandbox"
    check("other tenant's host 401", status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)
    reset()
    STATE["user"] = dict(STATE["user"], active=False)
    check("deactivated user 401", status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)
    reset()
    STATE["user"] = dict(STATE["user"], must_reset=True)
    check("must_reset user 401", status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)
    reset()
    STATE["tenant"] = False
    check("inactive tenant 401", status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)

    print("[5] throttle")
    reset()
    wrong = f"{pt.PREFIX}ffffffffffff_{'X' * 43}"
    codes = [status_of(lambda: pt.pat_principal_or_none(Req(wrong))) for _ in range(pt._FAIL_LIMIT + 3)]
    check("wrong tokens: 401 up to the limit, then 429", codes == [401] * pt._FAIL_LIMIT + [429] * 3)
    check("...refused ones are not counted, so the window drains",
          pt._fails.count("203.0.113.7") == pt._FAIL_LIMIT)
    # T2582: many people can share one address. The wrong tokens of one of them must
    # not refuse the valid token of another.
    p = pt.pat_principal_or_none(Req(TOKEN))
    check("NEG another principal's VALID token from the same address still works",
          (p or {}).get("tenant_id") == "northwind" and p["session"]["login"] == "ewa@example.com")
    check("...also for the body limit", pt.live_token_company(Req(TOKEN)) == "northwind")
    check("...which still refuses the wrong one", pt.live_token_company(Req(wrong)) is None)
    check("a wrong secret on a real token id stays blocked",
          status_of(lambda: pt.pat_principal_or_none(Req(f"{pt.PREFIX}{TID}_{'X' * 43}"))) == 429)
    check("a malformed token stays blocked",
          status_of(lambda: pt.pat_principal_or_none(Req(f"{pt.PREFIX}zzz"))) == 429)
    check("the valid token did not reset the counter for the wrong ones",
          status_of(lambda: pt.pat_principal_or_none(Req(wrong))) == 429)
    STATE["row"] = STATE["row"][:4] + (True, "data")
    check("a revoked token is still refused from a blocked address",
          status_of(lambda: pt.pat_principal_or_none(Req(TOKEN))) == 401)

    print("[6] happy path -> session-shaped principal")
    reset()
    p = pt.pat_principal_or_none(Req(TOKEN, method="PATCH",
                                     path="/api/baserow/tables/860/data/12"))
    check("tenant", p["tenant_id"] == "northwind")
    check("login carried for _br_as_user", p["session"]["login"] == "ewa@example.com")
    check("no view-as", p["session"]["view_as"] is None)
    check("pat id in session", p["session"]["pat"] == TID)
    check("user resolved", (p["user"] or {}).get("name") == "Ewa")
    check("role is the user's, not owner", p["role"] != "owner")

    # T2147 (audit 2026-11-04, attachment E K-1): the panel's token list. A token
    # whose account was deactivated is refused on every request, yet the list
    # called it "active" -- an owner checking after an offboarding saw a live
    # credential.
    print("[7] the token list says why a token no longer works")
    from backend import router_tokens as rt
    reset()
    row = {"revoked_at": None, "expires_at": None, "login": "ewa@example.com"}
    check("an active account's token reads active",
          rt._pat_state(row, rt._pat_account_ok("northwind", "ewa@example.com")) == "active")
    STATE["user"] = dict(STATE["user"], active=False)
    check("NEG a deactivated account's token reads 'account inactive' (was: active)",
          rt._pat_state(row, rt._pat_account_ok("northwind", "ewa@example.com")) == "account inactive")
    STATE["user"] = dict(STATE["user"], active=True, must_reset=True)
    check("NEG so does one that must reset its password (the request path refuses it)",
          rt._pat_state(row, rt._pat_account_ok("northwind", "ewa@example.com")) == "account inactive")
    STATE["user"] = None
    check("NEG an account that no longer exists", rt._pat_account_ok("northwind", "gone@example.com") is False)
    check("revoked wins over the account state", rt._pat_state(dict(row, revoked_at=1), False) == "revoked")
    real_snap = pt._user_snapshot

    def boom(login, t):
        raise OSError("registry unreachable")
    pt._user_snapshot = boom
    check("NEG fail-closed: a lookup that fails never reads as active",
          rt._pat_state(row, rt._pat_account_ok("northwind", "ewa@example.com")) == "account inactive")
    pt._user_snapshot = real_snap

    print(f"\n{PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
