#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_provision_tenant_scope.py
# T1739 -- three provisioning invariants a fresh customer depends on. Pure stubs:
# every Baserow/PG call is replaced, so this runs anywhere (no server, no secrets).
#   python3 backend/scripts/test_provision_tenant_scope.py
# 1. A base created from Workspace -> Databases lands in the TENANT'S OWN Baserow
#    workspace (T53), never in the control-plane workspace. That was the bug: the
#    customer's base sat outside their isolation boundary and outside the reach of
#    their workspace-scoped API token (T97).
# 2. A tenant with no workspace of its own is REFUSED, not quietly served from the
#    control plane -- the same answer every other write path gives.
# 3. The FIRST owner of a new tenant is seeded with the `designer` capability
#    (the maintainer 2026-09-19). Without it the first screen after the invite is
#    "This page doesn't exist.", with no route to the switch that fixes it.
# 4. The session the INVITE LINK itself hands out carries those capabilities. The
#    first screen runs on that session, so a flag dropped here looks exactly like a
#    flag that was never seeded -- and "log out and back in" was the only cure.
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException
from backend import router_provision as rp
from backend.tenant_users import USER_TABLE_FIELD_SPEC

fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + (("  -- " + detail) if detail and not cond else ""))
    if not cond:
        fails.append(label)


CONTROL_PLANE_WS = 161          # the workspace the bug created customer bases in
TENANT_WS = 987                 # the tenant's own workspace in this fixture


class _Req:
    """Stand-in for AddDatabaseRequest / the provisioning inputs."""
    def __init__(self, **kw):
        self.name = kw.get("name", "")
        self.app_id = kw.get("app_id")


def _restore(saved):
    for owner, attr, val in saved:
        setattr(owner, attr, val)


# -- 1 + 2: /database/add creates inside the tenant's workspace ----------------
def test_add_database():
    created = []
    saved = [(rp, n, getattr(rp, n)) for n in
             ("require_owner", "tenant_app_ids", "tenant_max_databases",
              "add_extra_app_id", "_create_baserow_app_in")]
    saved.append((rp.baserow_identity, "tenant_workspace_id",
                  rp.baserow_identity.tenant_workspace_id))
    try:
        rp.require_owner = lambda current: None
        rp.tenant_app_ids = lambda tid: [1]
        rp.tenant_max_databases = lambda tid: 5
        rp.add_extra_app_id = lambda tid, app_id: True
        rp._create_baserow_app_in = lambda ws, name: created.append((ws, name)) or 4242
        rp.baserow_identity.tenant_workspace_id = lambda tid: TENANT_WS

        out = rp.add_database(_Req(name="Orders"), current={"tenant_id": "acme"})
        check("new base is created in the TENANT's workspace",
              created == [(TENANT_WS, "Orders")], "created=%r" % (created,))
        check("the control-plane workspace is never the target",
              all(ws != CONTROL_PLANE_WS for ws, _ in created), "created=%r" % (created,))
        check("the created app id comes back to the caller",
              out.get("app_id") == 4242 and out.get("mode") == "create", "out=%r" % (out,))

        # 2: no workspace of its own -> refuse, do NOT fall back to the master one
        created.clear()
        rp.baserow_identity.tenant_workspace_id = lambda tid: None
        try:
            rp.add_database(_Req(name="Orders"), current={"tenant_id": "acme"})
            check("a tenant with no workspace is refused", False, "no exception raised")
        except HTTPException as e:
            check("a tenant with no workspace is refused", e.status_code == 400,
                  "status=%s" % e.status_code)
        check("nothing is created when the workspace is missing", created == [],
              "created=%r" % (created,))
    finally:
        _restore(saved)


# -- 3: the first owner row carries designer=True ------------------------------
def test_owner_designer_seed():
    fmap = {c: "field_%d" % (100 + i) for i, (c, _b) in enumerate(USER_TABLE_FIELD_SPEC)}
    rows = []
    names = ("_ensure_subdomain_available", "list_customers", "_create_tenant_workspace",
             "_create_baserow_app_in", "_seed_tenant_config", "_create_users_table",
             "_add_row", "hash_password", "set_user_secret", "invalidate_tenant_cache")
    saved = [(rp, n, getattr(rp, n)) for n in names]
    saved += [(rp.invite_tokens, "create_for_row", rp.invite_tokens.create_for_row),
              (rp.mailer, "send_invite_email", rp.mailer.send_invite_email),
              (rp.mailer, "invite_url", rp.mailer.invite_url),
              (rp.baserow_identity, "provision_write_identity",
               rp.baserow_identity.provision_write_identity)]
    try:
        rp._ensure_subdomain_available = lambda sub: None
        rp.list_customers = lambda *a, **k: []
        rp._create_tenant_workspace = lambda name: TENANT_WS
        rp._create_baserow_app_in = lambda ws, name: 555
        rp._seed_tenant_config = lambda tid, app_id, language="en": None
        rp._create_users_table = lambda app_id: (777, fmap)
        rp._add_row = lambda table, body: rows.append((table, body)) or len(rows)
        rp.hash_password = lambda pw: "hash"
        rp.set_user_secret = lambda *a, **k: None
        rp.invalidate_tenant_cache = lambda: None
        rp.invite_tokens.create_for_row = lambda *a, **k: "tok"
        rp.mailer.send_invite_email = lambda *a, **k: False
        rp.mailer.invite_url = lambda tid, tok: "https://acme.example.com/panel/invite/" + tok
        rp.baserow_identity.provision_write_identity = lambda *a, **k: None

        out = rp._do_provision_tenant(name="Acme", slug="acme", subdomain="acme",
                                      owner_email="owner@example.org", language="pl")
        owner_rows = [b for t, b in rows if t == 777]
        check("the first owner row is written", len(owner_rows) == 1, "rows=%r" % (rows,))
        if owner_rows:
            body = owner_rows[0]
            check("the first owner is seeded as a designer",
                  body.get(fmap["designer"]) is True, "owner row=%r" % (body,))
            check("the first owner is still an owner and active",
                  body.get(fmap["role"]) == "owner" and body.get(fmap["active"]) is True,
                  "owner row=%r" % (body,))
        check("the invite url comes from the registry, not the caller's host",
              out.get("inviteUrl", "").startswith("https://acme.example.com/"),
              "out=%r" % (out.get("inviteUrl"),))
    finally:
        _restore(saved)


# -- 4: the session handed out by the invite link carries the capabilities -----
def test_invite_accept_keeps_capabilities():
    """The FIRST screen a new owner sees runs on the session minted here, not on a
    later login -- so a capability dropped at this hop is indistinguishable from a
    capability that was never seeded."""
    from backend import router_auth as ra
    from backend import invite_tokens, pg, tenant_context, tenant_manager, tenant_auth
    from backend import baserow_admin, twofa

    fmap = {c: "field_%d" % (100 + i) for i, (c, _b) in enumerate(USER_TABLE_FIELD_SPEC)}
    minted = []

    class _Cur:
        def execute(self, *a, **k): pass
        def fetchone(self):  # role, name, designer, developer, active -- as the row stands
            return ("owner", "Owner One", True, False, True)
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class _Conn:
        def cursor(self): return _Cur()
        def close(self): pass

    class _Req:
        headers = {"host": "acme.example.com"}
        client = None
        new_password = "a-long-enough-password"

    saved = [(invite_tokens, "peek", invite_tokens.peek),
             (pg, "pg_connect", pg.pg_connect),
             (tenant_context, "tenant_id_from_host", tenant_context.tenant_id_from_host),
             (tenant_manager, "tenant_users_table", tenant_manager.tenant_users_table),
             (tenant_manager, "get_tenant", tenant_manager.get_tenant),
             (tenant_manager, "hash_password", tenant_manager.hash_password),
             (tenant_manager, "set_user_password", tenant_manager.set_user_password),
             (tenant_manager, "clear_user_invite", tenant_manager.clear_user_invite),
             (tenant_manager, "invalidate_tenant_cache", tenant_manager.invalidate_tenant_cache),
             (tenant_manager, "record_login", tenant_manager.record_login),
             (baserow_admin, "_br_j", baserow_admin._br_j),
             (tenant_auth, "mint_session", tenant_auth.mint_session),
             (tenant_auth, "revoke_other_sessions", tenant_auth.revoke_other_sessions),
             (invite_tokens, "consume", invite_tokens.consume),
             (twofa, "totp_enabled", twofa.totp_enabled)]
    try:
        invite_tokens.peek = lambda tok, host: {"email": "owner@example.org", "row_id": 7,
                                                "tenant_id": "acme"}
        pg.pg_connect = lambda **k: _Conn()
        tenant_context.tenant_id_from_host = lambda host: "acme"
        tenant_manager.tenant_users_table = lambda tid: (777, fmap)
        tenant_manager.get_tenant = lambda tid: {"tenant_id": "acme"}
        tenant_manager.hash_password = lambda pw: "hash"
        tenant_manager.set_user_password = lambda *a, **k: None
        tenant_manager.clear_user_invite = lambda *a, **k: None
        tenant_manager.invalidate_tenant_cache = lambda: None
        tenant_manager.record_login = lambda *a, **k: None
        baserow_admin._br_j = lambda *a, **k: {}
        tenant_auth.revoke_other_sessions = lambda *a, **k: 0       # T2399
        invite_tokens.consume = lambda *a, **k: True                # T2399
        twofa.totp_enabled = lambda *a, **k: False                  # T2399: no second factor here
        tenant_auth.mint_session = lambda uname, pu, tid, remember=False: (
            minted.append((uname, pu, tid)) or "tok")

        ra.invite_accept("tok", _Req(), _Req())
        check("the invite link mints exactly one session", len(minted) == 1, "minted=%r" % (minted,))
        if minted:
            pu = minted[0][1]
            check("the invite session carries the row's `designer`",
                  pu.get("designer") is True, "pu=%r" % (pu,))
            check("the invite session carries the row's `developer`",
                  pu.get("developer") is False, "pu=%r" % (pu,))
            check("the invite session still carries role and name",
                  pu.get("role") == "owner" and pu.get("name") == "Owner One", "pu=%r" % (pu,))
    finally:
        _restore(saved)


# -- the users table can carry the flag at all --------------------------------
def test_schema_has_designer():
    check("USER_TABLE_FIELD_SPEC still defines `designer`",
          any(c == "designer" for c, _b in USER_TABLE_FIELD_SPEC))


# -- 5: connect-existing / clone accept only a base from the TENANT's workspace (T2198)
def test_connect_requires_own_workspace():
    """Measured 2026-11-11 on sandbox: base 313 sat in the control-plane workspace
    161, attached as sandbox's second base. Reads worked (admin JWT), every write
    was ERROR_NO_PERMISSION_TO_TABLE -- and any owner could have attached any
    unassigned base of any workspace."""
    attached = []
    names = ("require_owner", "tenant_app_ids", "tenant_max_databases", "add_extra_app_id",
             "app_is_database", "app_assigned_tenant", "_br_j")
    saved = [(rp, n, getattr(rp, n)) for n in names]
    saved.append((rp.baserow_identity, "tenant_workspace_id",
                  rp.baserow_identity.tenant_workspace_id))
    ws_of = {50: TENANT_WS, 51: CONTROL_PLANE_WS, 52: None}
    try:
        rp.require_owner = lambda current: None
        rp.tenant_app_ids = lambda tid: [1]
        rp.tenant_max_databases = lambda tid: 5
        rp.add_extra_app_id = lambda tid, app_id: attached.append(app_id) or True
        # the real app_is_database's workspace rule, over a fake Baserow
        rp.app_is_database = lambda app_id, workspace_id="any": (
            workspace_id == "any" or (bool(workspace_id) and ws_of.get(int(app_id)) == workspace_id))
        rp.app_assigned_tenant = lambda app_id: None
        rp.baserow_identity.tenant_workspace_id = lambda tid: TENANT_WS
        cur = {"tenant_id": "acme"}

        out = rp.add_database(_Req(app_id=50), current=cur)
        check("a base from the tenant's own workspace connects",
              out.get("mode") == "connect" and attached == [50], "out=%r" % (out,))
        for aid, label in ((51, "a base from another workspace"),
                           (52, "a base whose workspace cannot be read")):
            attached.clear()
            try:
                rp.add_database(_Req(app_id=aid), current=cur)
                check(label + " is refused", False, "no exception raised")
            except HTTPException as e:
                check(label + " is refused", e.status_code == 404, "status=%s" % e.status_code)
            check(label + " is not attached", attached == [], "attached=%r" % (attached,))

        # clone: the duplicate lands in the SOURCE's workspace, so gate the source
        jobs = []
        rp._br_j = lambda path, method="GET", body=None: jobs.append(path) or {"id": 9}
        rp.tenant_app_ids = lambda tid: [1, 51]
        ws_of.update({1: TENANT_WS})

        class _C:
            def __init__(self, s):
                self.source_app_id = s
        try:
            rp.clone_database(_C(51), current=cur)
            check("cloning a foreign-workspace base is refused", False, "no exception raised")
        except HTTPException as e:
            check("cloning a foreign-workspace base is refused", e.status_code == 404,
                  "status=%s" % e.status_code)
        check("no duplicate job starts for it", jobs == [], "jobs=%r" % (jobs,))
        out = rp.clone_database(_C(1), current=cur)
        check("cloning an own-workspace base still starts", out.get("job_id") == 9, "out=%r" % (out,))
    finally:
        _restore(saved)


def test_parallel_requests_keep_the_limit():
    """T2680: eight requests at once, one free place."""
    import threading
    import time
    have, made, gone, out = [1], [], [], []
    names = ("require_owner", "tenant_app_ids", "tenant_max_databases", "add_extra_app_id",
             "_create_baserow_app_in", "_delete_baserow_app")
    saved = [(rp, n, getattr(rp, n)) for n in names]
    saved.append((rp.baserow_identity, "tenant_workspace_id", rp.baserow_identity.tenant_workspace_id))

    def add(tid, app_id):
        now = list(have)
        time.sleep(0.01)
        have[:] = now + [app_id]
        return True

    def ask():
        try:
            out.append(rp.add_database(_Req(name="More"), current={"tenant_id": "acme"})["app_id"])
        except HTTPException as e:
            out.append(e.status_code)

    try:
        rp.require_owner = lambda current: None
        rp.baserow_identity.tenant_workspace_id = lambda tid: TENANT_WS
        rp.tenant_app_ids = lambda tid: list(have)
        rp.tenant_max_databases = lambda tid: 2
        rp.add_extra_app_id = add
        rp._create_baserow_app_in = lambda ws, name: (time.sleep(0.01), made.append(100 + len(made)), made[-1])[2]
        rp._delete_baserow_app = gone.append
        threads = [threading.Thread(target=ask) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        check("one place is given once", len(have) == 2 and out.count(403) == 7, "have=%r out=%r" % (have, out))
        check("a base made for a refused request is removed", len(gone) == len(made) - 1, "made=%r gone=%r" % (made, gone))
        check("a base that is attached already stays", rp.base_slots.attach("acme", have[1], rp.tenant_app_ids,
                                                                        rp.tenant_max_databases, add) is True)
    finally:
        _restore(saved)


def test_app_is_database_workspace_rule():
    """The REAL tenant_manager.app_is_database over a fake Baserow answer (T2198)."""
    from backend import tenant_manager as tm
    from backend import baserow_admin as ba
    apps = {50: {"type": "database", "workspace": {"id": TENANT_WS}},
            51: {"type": "database", "workspace": {"id": CONTROL_PLANE_WS}},
            53: {"type": "builder", "workspace": {"id": TENANT_WS}}}
    saved = [(ba, "_br_j", ba._br_j)]
    try:
        ba._br_j = lambda path, *a, **k: apps[int(path.rstrip("/").rsplit("/", 1)[1])]
        check("own-workspace database passes", tm.app_is_database(50, TENANT_WS))
        check("foreign-workspace database fails", not tm.app_is_database(51, TENANT_WS))
        check("no tenant workspace never passes", not tm.app_is_database(50, None))
        check("a non-database app fails", not tm.app_is_database(53, TENANT_WS))
        check("without a workspace the old rule holds", tm.app_is_database(51))
    finally:
        _restore(saved)


print("test_provision_tenant_scope (T1739)")
test_schema_has_designer()
test_add_database()
test_owner_designer_seed()
test_invite_accept_keeps_capabilities()
test_connect_requires_own_workspace()
test_app_is_database_workspace_rule()
test_parallel_requests_keep_the_limit()
print("FAILED: %d" % len(fails) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
