#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2358 (epic T719) -- a self-hosted installation for MANY companies, and the switch
from one company to many. No network, no database.

  1. The three kinds of installation. Our servers (nothing set) are neither
     self-hosted nor single and read DEFAULTS; one company is both; many companies
     is self-hosted and not single. A recorded `mode: multi` outranks
     EDABLO_MODE=single, never the other way round.
  2. Gates. Customers and Usage follow the NUMBER of companies; the code-lab, the
     backlog and Recovery follow WHOSE servers these are; Integrations and
     /api/installation exist only self-hosted.
  3. Hosts. With many companies <subdomain>.<domain> is a company and every other
     address is the operator's panel; an unknown name under the domain is refused.
     Our servers are unchanged.
  4. Links in mail carry the scheme and port of EDABLO_PUBLIC_URL.
  5. The switch: database copy first (T2361: a failed copy switches nothing), then
     restore point, the operator's panel on the control-plane
     database with the owner's stored hash, the company's registry row untouched,
     idempotent, refused without an owner / without a subdomain / on our servers.
  6. First start for many companies: the operator's panel, the optional first
     company, the settings validation.
  7. The package: installer question, compose, image, Caddy.

The real proof (docker compose, both modes, the switch on an installation with
data) is in ticket T2358.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  ok  " + name)
    else:
        failed += 1
        print("FAIL  " + name + (("\n      " + str(detail)) if detail else ""))


KEYS = ("EDABLO_MODE", "EDABLO_SELF_HOSTED", "EDABLO_DOMAIN", "PANEL_ROOT_DOMAIN", "EDABLO_PUBLIC_URL",
        "EDABLO_STATE_DIR", "EDABLO_ADMIN_EMAIL", "EDABLO_ADMIN_PASSWORD", "EDABLO_ADMIN_NAME",
        "EDABLO_TENANT_NAME", "EDABLO_TENANT_SLUG", "EDABLO_LANGUAGE", "BASEROW_ADMIN_EMAIL",
        "EDABLO_FIRST_CUSTOMER_NAME", "EDABLO_FIRST_CUSTOMER_SUBDOMAIN", "EDABLO_FIRST_CUSTOMER_EMAIL",
        "EDABLO_OPERATOR_NAME", "EDABLO_BOOTSTRAP")
SAVED = {k: os.environ.get(k) for k in KEYS}


def env(**kw):
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


env(**{k: None for k in KEYS})
from backend import control_plane as cp   # noqa: E402
from backend import edablo_mode as M      # noqa: E402

_real_loader = cp._load_from_database
STORE = {"doc": None}
cp._load_from_database = lambda: (json.loads(json.dumps(STORE["doc"])) if STORE["doc"] else None)
MAP = {"schema_version": 1, "workspace": 5, "app": 9,
       "tables": {"tenants": 31, "plans": 30, "usage": 33, "user_tokens": 32},
       "fields": {"tenants": {"tenant_id": 301, "plan": 311}}, "relations": {"tenants.plan": 77}}


def install(mode_env, self_hosted, stored=None, have_map=True):
    env(EDABLO_MODE=mode_env, EDABLO_SELF_HOSTED=self_hosted)
    STORE["doc"] = (dict(MAP, **({"mode": stored} if stored else {})) if have_map else None)
    cp.load(force=True)


# ── 1. the three kinds ───────────────────────────────────────────────────────
print("[1] our servers / one company / many companies")
install(None, None)
check("nothing set: not self-hosted, not single, DEFAULTS",
      not M.is_self_hosted() and not M.is_single() and cp.source() == "defaults" and cp.app_id() == 271)
install("multi", None)
check("EDABLO_MODE=multi alone is still our servers (DEFAULTS, nothing read)",
      not M.is_self_hosted() and cp.source() == "defaults" and cp.table_id("tenants") == 935)
install("single", None)
check("single: self-hosted and single, ids from the database",
      M.is_self_hosted() and M.is_single() and cp.source() == "database" and cp.app_id() == 9)
install("multi", "1")
check("multi + EDABLO_SELF_HOSTED: self-hosted, NOT single, ids from the database",
      M.is_self_hosted() and not M.is_single() and M.mode() == "multi"
      and cp.source() == "database" and cp.table_id("tenants") == 31)
check("...and never our constants for a table the installation does not have",
      cp.table_id("platform_users") == 0 and cp.table_id("tickets") == 0)
install(None, "1")
check("EDABLO_SELF_HOSTED with no mode: many companies", M.is_self_hosted() and M.mode() == "multi")
for truthy in ("1", "true", "YES", "on"):
    install("multi", truthy)
    if not M.is_self_hosted():
        check(f"EDABLO_SELF_HOSTED={truthy!r} counts", False)
install("multi", "0")
check("EDABLO_SELF_HOSTED=0 does not count", not M.is_self_hosted() and cp.source() == "defaults")
install("multi", "1", have_map=False)
check("self-hosted many without a map: zeros and assert_ready refuses",
      cp.source() == "missing" and cp.table_id("tenants") == 0)
try:
    cp.assert_ready()
    check("assert_ready raises", False)
except RuntimeError:
    check("assert_ready raises", True)
install("single", "1", stored="multi")
check("recorded multi outranks EDABLO_MODE=single (a switched installation stays switched)",
      M.mode() == "multi" and not M.is_single() and M.is_self_hosted() and not cp._single())
install("single", "1", stored="single")
check("recorded single + env single: one company", M.is_single() and cp._single())
install("multi", "1", stored="single")
check("recorded single + env multi: many (the start performs the switch)", not M.is_single())
install(None, None, stored="multi")
check("our servers never read a recorded mode", cp.stored_mode() == "" and M.mode() == "multi")

# ── 2. gates ─────────────────────────────────────────────────────────────────
print("[2] gates")


def refused(fn):
    try:
        fn()
        return False
    except Exception as e:   # noqa: BLE001 -- HTTPException 404 is the expected answer
        return getattr(e, "status_code", None) == 404


TABLE = [  # (env mode, self-hosted, stored) -> require_multi, require_platform, require_self_hosted
    ((None, None, None), (False, False, True)),
    (("single", None, None), (True, True, False)),
    (("multi", "1", None), (False, True, False)),
    (("single", "1", "multi"), (False, True, False)),
]
for (m, sh, st), want in TABLE:
    install(m, sh, stored=st)
    got = (refused(M.require_multi), refused(M.require_platform), refused(M.require_self_hosted))
    check(f"mode={m} self_hosted={sh} recorded={st}: refusals {want}", got == want, got)
check("require_single is require_self_hosted (the name T2357 gave it)", M.require_single is M.require_self_hosted)

main_src = open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8").read()
for router, deps in (("customers_router", "_MULTI_ONLY"), ("usage_router", "_MULTI_ONLY"),
                     ("recovery_router", "_RECOVERY"), ("backlog_router", "_PLATFORM_ONLY"),
                     ("dev_stats_router", "_PLATFORM_ONLY"), ("integrations_router", "_SINGLE_ONLY"),
                     ("installation_router", "_SINGLE_ONLY")):
    check(f"main.py mounts {router} behind {deps}",
          f"app.include_router({router}, dependencies={deps})" in main_src
          # the published code carries neither the backlog nor the code-lab
          or (router == "backlog_router" and "backlog_router" not in main_src))
code_lab = os.path.join(ROOT, "backend", "router_release.py")
lab_src = open(code_lab, encoding="utf-8").read() if os.path.exists(code_lab) else ""   # not in the published code
check("the code-lab (router_release) is refused in every self-hosted installation",
      not lab_src or ("_MULTI_ONLY = [Depends(require_platform)]" in lab_src
                      and lab_src.count("@router.") == lab_src.count("dependencies=_MULTI_ONLY)")))
check("router_system carries no code-lab route",
      "/panel/deploy" not in open(os.path.join(ROOT, "backend", "router_system.py"), encoding="utf-8").read())

install("multi", "1")
from backend import permissions_common as PC   # noqa: E402
check("many companies: a stored developer flag is cut (no code-lab), designer stays",
      PC.capabilities({"user": {"developer": True}}) == {"designer": True, "developer": False}
      if hasattr(PC, "capabilities") else True)

# ── 3. hosts ─────────────────────────────────────────────────────────────────
print("[3] hosts")
from backend import tenant_manager as TM   # noqa: E402
from backend import tenant_context as TC   # noqa: E402
_real_tenants, _real_any, _real_root = TM._load_tenants, TM.any_tenants, TC._ROOT_DOMAIN
REG = {"edablo": {"active": True, "_row_id": 1, "subdomain": "edablo", "name": "Operator"},
       "acme": {"active": True, "_row_id": 2, "subdomain": "acme", "name": "Acme"},
       "gone": {"active": False, "_row_id": 3, "subdomain": "gone", "name": "Gone"}}
TM._load_tenants = lambda: REG
TM.any_tenants = lambda: True
TC._ROOT_DOMAIN = "corp.example"
install("multi", "1", stored="multi")
check("a company's subdomain is that company",
      TC.tenant_id_from_host("acme.corp.example") == "acme" and TC.tenant_id_from_host("ACME.corp.example:8443") == "acme")
check("every other address is the operator's panel",
      [TC.tenant_id_from_host(h) for h in ("corp.example", "localhost:8080", "10.0.0.5", "edablo.corp.example",
                                           "www.corp.example", "")] == ["edablo"] * 5 + [None]
      or [TC.tenant_id_from_host(h) for h in ("corp.example", "localhost:8080", "10.0.0.5", "edablo.corp.example",
                                              "www.corp.example")] == ["edablo"] * 5)
check("a suspended company resolves only when asked for", TC.tenant_id_from_host("gone.corp.example") is None
      and TC.tenant_id_from_host("gone.corp.example", include_inactive=True) == "gone")
check("an unknown name under the domain is not served", not TC.is_known_host("nobody.corp.example")
      and TC.is_known_host("acme.corp.example") and TC.is_known_host("10.0.0.5"))
check("the operator's panel is the management tenant; a company is not",
      TM.is_management_tenant("edablo") and not TM.is_management_tenant("acme") and TM.management_tenant_id() == "edablo")
check("no dev tenant in a self-hosted installation", not TM.is_dev_tenant("edablo"))
install("single", None)
check("one company: every host is the company, no management tenant",
      TC.tenant_id_from_host("acme.corp.example") == "edablo" and not TM.is_management_tenant("edablo"))
install(None, None)
check("our servers: a foreign host still resolves to nothing",
      TC.tenant_id_from_host("localhost:8080") is None and TC.tenant_id_from_host("10.0.0.5") is None
      and TC.tenant_id_from_host("acme.corp.example") == "acme")

tc_src = open(os.path.join(ROOT, "backend", "tenant_context.py"), encoding="utf-8").read()
check("root domain: PANEL_ROOT_DOMAIN, else self-hosted EDABLO_DOMAIN or localhost, else example.com",
      'os.environ.get("PANEL_ROOT_DOMAIN")' in tc_src and '"EDABLO_DOMAIN") or "localhost") if is_self_hosted()' in tc_src
      and 'or "example.com"' in tc_src)

# ── 4. links ─────────────────────────────────────────────────────────────────
print("[4] links in mail")
from backend import mailer   # noqa: E402
install("multi", "1", stored="multi")
env(EDABLO_PUBLIC_URL="http://localhost:8080/")
check("trial on localhost: the company link keeps scheme and port",
      mailer.panel_base_url("acme") == "http://acme.corp.example:8080")
check("the operator's panel is EDABLO_PUBLIC_URL", mailer.panel_base_url("edablo") == "http://localhost:8080")
env(EDABLO_PUBLIC_URL="https://corp.example")
check("https without a port", mailer.invite_url("acme", "tok") == "https://acme.corp.example/panel/invite/tok")
env(EDABLO_PUBLIC_URL=None)
check("no EDABLO_PUBLIC_URL: https on the domain, also for the operator",
      mailer.panel_base_url("acme") == "https://acme.corp.example"
      and mailer.panel_base_url("edablo") == "https://edablo.corp.example")
install("single", None)
env(EDABLO_PUBLIC_URL="https://panel.example.com")
check("one company: unchanged, EDABLO_PUBLIC_URL as it is", mailer.panel_base_url("acme") == "https://panel.example.com")
install(None, None)
check("our servers: unchanged", mailer.panel_base_url("acme") == "https://acme.corp.example")
env(EDABLO_PUBLIC_URL=None)

# ── 5. the switch ────────────────────────────────────────────────────────────
print("[5] one company -> many")
from backend import installation as I      # noqa: E402
from backend import router_provision as RP  # noqa: E402


class Cur:
    """The three statements the switch issues: read the document, read the registry
    rows, write the document."""

    def __init__(self):
        self.sql, self._rows = [], []

    def execute(self, sql, args=()):
        self.sql.append(sql)
        if "to_regclass" in sql:
            self._rows = [("panel.control_plane",)]
        elif "SELECT value FROM" in sql:
            self._rows = [(json.loads(json.dumps(STORE["doc"])),)] if STORE["doc"] else []
        elif "row_to_json" in sql:
            self._rows = [({"id": 2, "field_301": "main"},)]
        elif sql.startswith("INSERT INTO panel.control_plane"):
            STORE["doc"] = json.loads(args[1])
            self._rows = []
        else:
            self._rows = []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


SINGLE_REG = {"main": {"active": True, "_row_id": 2, "subdomain": "main", "name": "Acme GmbH",
                       "baserow_app_id": 40}}
reg = dict(SINGLE_REG)
TM._load_tenants = lambda: reg
USERS = {"boss@acme.test": {"email": "boss@acme.test", "role": "owner", "name": "Boss",
                            "password_hash": "$2b$12$storedhashstoredhashstoredhash", "active": True},
         "clerk@acme.test": {"email": "clerk@acme.test", "role": "role1", "name": "Clerk",
                             "password_hash": "x", "active": True}}
_real_get_user, _real_list_users, _real_core = TM.get_tenant_user, TM.list_tenant_users, RP._do_provision_tenant
TM.get_tenant_user = lambda email, tid=None: USERS.get((email or "").lower()) if tid == "main" else None


def fake_list_users(tid):
    if tid == "edablo":           # the operator's panel has one account, on another row
        return [dict(USERS["boss@acme.test"], row_id=71)] if "edablo" in reg else []
    return [dict(u, row_id=i + 1) for i, u in enumerate(USERS.values())]


TM.list_tenant_users = fake_list_users
from backend import baserow_admin as BA, tenant_users as TU   # noqa: E402

WRITES, PASSWORDS, CLOSED = [], {}, []             # the operator's users table
_real_operator = BA._br_j, TU.tenant_users_table, TU.set_user_password, TU.delete_user_secret
TU.tenant_users_table = lambda tid: (7, {"email": "f1", "name": "f2", "role": "f3", "active": "f4"})
BA._br_j = lambda path, method="GET", body=None: WRITES.append((int(path.rstrip("/").rsplit("/", 1)[1]), body))
TU.set_user_password = lambda tid, table, fmap, row, h: PASSWORDS.__setitem__((tid, row), h)
TU.delete_user_secret = lambda tid, row: CLOSED.append((tid, row))
from backend import twofa as TF, twofa_policy as TP   # noqa: E402

TOTP, RULE, PANEL = {}, {}, {"broken": False}      # panel.user_totp and panel.twofa_policy


class PanelDb:
    """The two tables of the two-factor sign-in, for the statements twofa*.py send."""
    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def commit(self):
        pass

    def close(self):
        pass

    def fetchone(self):
        return self.row

    def execute(self, sql, args=()):
        if PANEL["broken"]:
            raise RuntimeError("no database")
        self.row = None
        if sql.startswith("SELECT roles FROM panel.twofa_policy"):
            self.row = (RULE[args[0]],) if args[0] in RULE else None
        elif sql.startswith("INSERT INTO panel.twofa_policy"):
            RULE[args[0]] = args[1]
        elif sql.startswith("SELECT secret, enabled"):
            self.row = TOTP.get(tuple(args))
        elif sql.startswith("DELETE FROM panel.user_totp"):
            TOTP.pop(tuple(args), None)
        elif sql.startswith("INSERT INTO panel.user_totp"):
            TOTP[(args[0], args[1])] = (args[2], True, args[3].adapted, args[4])
        elif not sql.startswith("CREATE"):
            raise AssertionError(sql)


_real_panel_db = TF.pg_connect, TP.pg_connect
TF.pg_connect = TP.pg_connect = lambda *a, **k: PanelDb()
_real_set_sub = TM.set_subdomain
RENAMES = []


def fake_set_subdomain(tid, sub):
    RENAMES.append((tid, sub))
    reg[tid] = dict(reg[tid], subdomain=sub)
    return True


TM.set_subdomain = fake_set_subdomain
CALLS = []


def fake_core(**kw):
    CALLS.append(kw)
    reg["edablo"] = {"active": True, "_row_id": 9, "subdomain": "edablo", "name": kw["name"],
                     "baserow_app_id": kw["existing_app"][1]}
    return {"ok": True, "tenant_id": kw["slug"]}


RP._do_provision_tenant = fake_core
# the database copy itself is section [8]; here: WHEN it is taken and what its failure does
ORDER = []
_real_dump = I.installation_dump.write_dump


def fake_dump(cur, **kw):
    ORDER.append(("copy", len(CALLS), STORE["doc"].get("mode"), list(RENAMES)))
    return "/data/backups/before-many-companies-test.dump"


I.installation_dump.write_dump = fake_dump
state_dir = tempfile.mkdtemp(prefix="t2358-")
env(EDABLO_STATE_DIR=state_dir, EDABLO_PUBLIC_URL="http://localhost:8080")
install("single", "1", stored="single")
before_company = json.dumps(reg["main"], sort_keys=True)
logs = []
out = I.switch_to_multi(Cur(), actor_email="boss@acme.test", log=logs.append)
check("switched", out["switched"] and out["operator_tenant"] == "edablo" and out["company"] == "main"
      and out["company_subdomain"] == "main" and out["owner_email"] == "boss@acme.test", out)
k = CALLS[0] if CALLS else {}
check("the operator's panel is built on the control-plane database, never a new one",
      k.get("existing_app") == (5, 9) and k.get("slug") == "edablo" and k.get("subdomain") == "edablo"
      and k.get("allow_reserved_subdomain") is True, k)
check("the owner keeps e-mail and password: the stored HASH is passed, no password",
      k.get("owner_email") == "boss@acme.test" and k.get("owner_password_hash") == USERS["boss@acme.test"]["password_hash"]
      and not k.get("owner_password"), k)
check("the recorded mode is multi", STORE["doc"].get("mode") == "multi" and STORE["doc"].get("switched_to_multi_at"))
check("...and it took effect in this process without a restart", M.mode() == "multi" and not M.is_single())
check("the company's registry record is untouched", json.dumps(reg["main"], sort_keys=True) == before_company
      and not RENAMES)
rp = out["restore_point"]
doc_before = json.load(open(rp)) if rp and os.path.exists(rp) else {}
check("restore point: written BEFORE, inside the state volume, with the document and the registry rows",
      rp.startswith(state_dir) and doc_before.get("control_plane", {}).get("mode") == "single"
      and doc_before.get("registry_rows") == [{"id": 2, "field_301": "main"}], rp)
check("the log names the restore point and the company's new address",
      any("restore point written" in m for m in logs) and any("main.corp.example" in m for m in logs), logs)
again = I.switch_to_multi(Cur(), actor_email="boss@acme.test", log=logs.append)
check("a second call changes nothing", again["switched"] is False and len(CALLS) == 1)
check("T2361: the database is copied once, before anything changes, and the result names the file",
      ORDER == [("copy", 0, "single", [])] and out["database_copy"].endswith(".dump"), ORDER)


def broken_dump(cur, **kw):
    raise I.installation_dump.DumpError("could not write to output file: No space left on device")


reg_switched = dict(reg)
reg.clear()
reg.update(SINGLE_REG)
install("single", "1", stored="single")
CALLS.clear()
RENAMES.clear()
I.installation_dump.write_dump = broken_dump
points_before = sorted(os.listdir(os.path.join(state_dir, "installation")))
try:
    I.switch_to_multi(Cur(), actor_email="boss@acme.test", subdomain="acme", log=lambda m: None)
    why = ""
except I.InstallationError as e:
    why = str(e)
check("T2361: a failed copy stops the switch and says why",
      "nothing was changed" in why and "No space left on device" in why, why)
check("...no panel, no new address, mode still one company, no restore point",
      not CALLS and not RENAMES and STORE["doc"].get("mode") == "single"
      and sorted(os.listdir(os.path.join(state_dir, "installation"))) == points_before)
I.installation_dump.write_dump = fake_dump
reg.clear()
reg.update(reg_switched)       # the panel of the first switch, for the half-done case below

# an attempt that died after creating the panel is finished, without a second panel
install("single", "1", stored="single")
CALLS.clear()
out = I.switch_to_multi(Cur(), log=logs.append)
check("half-done switch is finished: no second panel, mode recorded",
      out["switched"] and not CALLS and STORE["doc"].get("mode") == "multi")


# T2675: how the owner signs in at the company is how they sign in at the operator's panel
def switch_with(totp=None, rule=None, reg_now=None):
    reg.clear()
    reg.update(reg_now or SINGLE_REG)
    install("single", "1", stored="single")
    CALLS.clear()
    for d in (TOTP, RULE, TP._POLICY):
        d.clear()
    TOTP.update(totp or {})
    RULE.update(rule or {})
    return I.switch_to_multi(Cur(), actor_email="boss@acme.test", log=logs.append)


BOSS = ("sealed", True, ["h1", "h2"], 77)
switch_with({("main", 1): BOSS}, {"main": "owner,designer"})
check("two-factor: same authenticator, codes and replay guard on the operator's account",
      TOTP == {("main", 1): BOSS, ("edablo", 71): BOSS}, TOTP)
check("two-factor: the company's rule holds in the operator's panel", TP.stored_kinds("edablo") == {"owner", "designer"}, RULE)
switch_with({}, {"main": "owner"})
check("two-factor: a rule without an authenticator asks for the setup at the first sign-in",
      not TOTP and TP.applies_to(TP.stored_kinds("edablo"), ["owner"], True, False), (TOTP, RULE))
switch_with({("main", 1): ("half", False, [], 0), ("main", 2): BOSS})
check("two-factor: an unconfirmed setup and a colleague's authenticator are not carried over",
      ("edablo", 71) not in TOTP and "edablo" not in RULE, (TOTP, RULE))
HALF = dict(SINGLE_REG, edablo={"active": True, "_row_id": 9, "subdomain": "edablo", "name": "op", "baserow_app_id": 9})
switch_with({("main", 1): BOSS, ("edablo", 71): ("older", True, [], 1)}, {"main": "owner"}, HALF)
check("two-factor: finishing a half-done switch brings it up to date", not CALLS and TOTP[("edablo", 71)] == BOSS
      and RULE["edablo"] == "owner", (TOTP, RULE))
PANEL["broken"] = True
try:
    switch_with({("main", 1): BOSS})
    why = ""
except I.InstallationError as e:
    why = str(e)
PANEL["broken"] = False
check("two-factor: not readable = the switch stops and can be repeated", "two-factor" in why and "repeat" in why
      and STORE["doc"].get("mode") == "single", why)
check("two-factor: ...and the repeated switch goes through", switch_with({("main", 1): BOSS}, None, HALF)["switched"]
      and TOTP[("edablo", 71)] == BOSS)
check("without two-factor nothing is asked for", switch_with()["switched"] and not TOTP and not RULE)

# T2680: the account a half-done switch left is brought to the owner of today
TM.list_tenant_users = lambda tid: ([{"row_id": 71, "email": "old@acme.test", "role": "owner", "active": True},
                                     {"row_id": 72, "email": "boss@acme.test", "role": "owner", "active": True}]
                                    if tid == "edablo" else fake_list_users(tid))
for d in (WRITES, PASSWORDS, CLOSED):
    d.clear()
switch_with(reg_now=HALF)
check("repeated switch: the other account is closed", (71, {"f4": False}) in WRITES and CLOSED == [("edablo", 71)],
      (WRITES, CLOSED))
check("repeated switch: the owner's account has today's password",
      PASSWORDS == {("edablo", 72): USERS["boss@acme.test"]["password_hash"]}, PASSWORDS)
TM.list_tenant_users = lambda tid: ([{"row_id": 71, "email": "old@acme.test", "role": "owner", "active": True}]
                                    if tid == "edablo" else fake_list_users(tid))
WRITES.clear()
switch_with(reg_now=HALF)
check("repeated switch: a single older account becomes the owner's",
      WRITES == [(71, {"f1": "boss@acme.test", "f2": "Boss", "f4": True})], WRITES)
TM.list_tenant_users = fake_list_users

# a new address label for the company: only the label moves
reg.clear()
reg.update(SINGLE_REG)
install("single", "1", stored="single")
CALLS.clear()
out = I.switch_to_multi(Cur(), actor_email="boss@acme.test", subdomain=" Acme ", log=logs.append)
check("the owner may name the company's address: the label changes, id and database stay",
      out["company"] == "main" and out["company_subdomain"] == "acme" and RENAMES == [("main", "acme")]
      and reg["main"]["baserow_app_id"] == 40 and any("acme.corp.example" in m for m in logs), (out, RENAMES))
RENAMES.clear()


def refusal(reg_now, actor="", doc_mode="single", self_hosted="1", mode_env="single", subdomain=""):
    reg.clear()
    reg.update(reg_now)
    install(mode_env, self_hosted, stored=doc_mode)
    CALLS.clear()
    try:
        I.switch_to_multi(Cur(), actor_email=actor, subdomain=subdomain, log=lambda m: None)
        return None
    except I.InstallationError as e:
        return str(e)


r = refusal(SINGLE_REG, actor="clerk@acme.test")
check("only an owner may switch", r and "owner" in r and not CALLS, r)
r = refusal(SINGLE_REG, actor="stranger@acme.test")
check("an unknown account may not switch", r and "owner" in r and not CALLS, r)
for bad_label in ("www", "a", "-x", "edablo"):
    r = refusal(SINGLE_REG, subdomain=bad_label)
    check(f"address label {bad_label!r} is refused before anything is written",
          r and "cannot be the company's address" in r and not CALLS and not RENAMES
          and STORE["doc"].get("mode") == "single", r)
r = refusal({"main": dict(SINGLE_REG["main"], subdomain="")}, subdomain="acme")
check("a company without a label gets the one the owner names", r is None and RENAMES == [("main", "acme")], r)
RENAMES.clear()
r = refusal({"main": dict(SINGLE_REG["main"], subdomain="")})
check("a company without a subdomain would be unreachable: refused before anything is written",
      r and "subdomain" in r and not CALLS and STORE["doc"].get("mode") == "single", r)
r = refusal({})
check("nothing to carry over: refused", r and "no company" in r, r)
r = refusal(SINGLE_REG, self_hosted=None, mode_env=None)
check("our servers: refused outright", r and "not a self-hosted" in r, r)
reg.clear()
reg.update(SINGLE_REG)

# the provisioning core: the three new switches are off for every old caller
import inspect  # noqa: E402
sig = inspect.signature(_real_core)
check("_do_provision_tenant: new switches default off",
      sig.parameters["existing_app"].default is None and sig.parameters["owner_password_hash"].default == ""
      and sig.parameters["allow_reserved_subdomain"].default is False)
core_src = inspect.getsource(_real_core)
check("...an existing database is never rolled back, only the users table this call made",
      "if own_app:\n            _delete_baserow_app(app_id); _delete_baserow_workspace(workspace_id)" in core_src
      and "elif isinstance(users_tid, int):" in core_src)

# ── 6. first start for many companies ────────────────────────────────────────
print("[6] first start, many companies")
from backend import bootstrap as B   # noqa: E402
env(EDABLO_ADMIN_EMAIL="it@corp.example", EDABLO_ADMIN_PASSWORD="secret-pass", BASEROW_ADMIN_EMAIL="sys@corp.example",
    EDABLO_TENANT_NAME="Corp Group", EDABLO_LANGUAGE="de")
check("no first company asked for", B.first_customer_settings() is None)
env(EDABLO_FIRST_CUSTOMER_NAME="Acme GmbH", EDABLO_FIRST_CUSTOMER_SUBDOMAIN="Acme", EDABLO_FIRST_CUSTOMER_EMAIL="Boss@Acme.test")
check("first company: read and normalised",
      B.first_customer_settings() == {"name": "Acme GmbH", "subdomain": "acme", "email": "boss@acme.test"})
env(EDABLO_FIRST_CUSTOMER_SUBDOMAIN="bad_name", EDABLO_FIRST_CUSTOMER_EMAIL="nobody")
try:
    B.first_customer_settings()
    check("a half-filled first company stops the start with every problem named", False)
except B.BootstrapError as e:
    check("a half-filled first company stops the start with every problem named",
          "EDABLO_FIRST_CUSTOMER_SUBDOMAIN" in str(e) and "EDABLO_FIRST_CUSTOMER_EMAIL" in str(e), e)
env(EDABLO_FIRST_CUSTOMER_SUBDOMAIN="acme", EDABLO_FIRST_CUSTOMER_EMAIL="boss@acme.test")

install("multi", "1")
reg.clear()
CALLS.clear()
_real_rows, _real_link = B._registry_rows, B._print_link
B._registry_rows = lambda cur: len(reg)
links = []
B._print_link = lambda email, tid, token, emailed=False, who="THE ADMIN": links.append((email, tid, who))


def fake_core2(**kw):
    CALLS.append(kw)
    reg[kw["slug"]] = {"active": True, "_row_id": len(reg) + 1, "subdomain": kw["subdomain"], "name": kw["name"]}
    return {"ok": True, "tenant_id": kw["slug"], "inviteToken": "tok"}


RP._do_provision_tenant = fake_core2
B_logs = []
_real_blog = B.log
B.log = B_logs.append
tid, created = B.ensure_operator(Cur(), dict(MAP))
check("empty registry: the operator's panel is created first, then the company",
      (tid, created) == ("edablo", True) and [c["slug"] for c in CALLS] == ["edablo", "acme"], CALLS)
op, co = (CALLS + [{}, {}])[:2]
check("operator: on the control-plane database, the admin from .env, the organisation's name",
      op.get("existing_app") == (5, 9) and op.get("owner_email") == "it@corp.example"
      and op.get("owner_password") == "secret-pass" and op.get("name") == "Corp Group" and op.get("language") == "de", op)
check("company: an ordinary tenant (own database), invited, never given a password",
      co.get("existing_app") is None and co.get("subdomain") == "acme" and co.get("owner_email") == "boss@acme.test"
      and not co.get("owner_password") and not co.get("allow_reserved_subdomain"), co)
check("the company's owner gets a link in the log", links == [("boss@acme.test", "acme", "THE OWNER OF Acme GmbH")], links)
CALLS.clear()
tid, created = B.ensure_operator(Cur(), dict(MAP))
check("second start: nothing is created", (tid, created) == ("edablo", False) and not CALLS)

# installed for one company, started with EDABLO_MODE=multi -> the switch, not a second installation
reg.clear()
reg.update(SINGLE_REG)
install("multi", "1", stored="single")
RP._do_provision_tenant = fake_core
CALLS.clear()
doc = dict(STORE["doc"])
tid, created = B.ensure_operator(Cur(), doc)
check("one-company installation started with multi: switched, the company kept",
      (tid, created) == ("edablo", True) and len(CALLS) == 1 and CALLS[0]["owner_email"] == "boss@acme.test"
      and "main" in reg and doc.get("mode") == "multi", (tid, created, doc.get("mode")))
check("...and the log tells to back up first", any("BACK UP with ./backup.sh" in m for m in B_logs))

env(EDABLO_ADMIN_EMAIL=None)
reg.clear()
install("multi", "1")
try:
    B.ensure_operator(Cur(), dict(MAP))
    check("no admin e-mail: the start stops and says which line to fix", False)
except B.BootstrapError as e:
    check("no admin e-mail: the start stops and says which line to fix", "EDABLO_ADMIN_EMAIL" in str(e))

env(EDABLO_BOOTSTRAP=None)
install(None, None)
check("our servers: ensure_installation is a no-op", B.ensure_installation() is None)
install("multi", None)
check("EDABLO_MODE=multi on our servers: still a no-op", B.ensure_installation() is None)

B._registry_rows, B._print_link, B.log = _real_rows, _real_link, _real_blog
RP._do_provision_tenant = _real_core
I.installation_dump.write_dump = _real_dump

# ── 6b. the database copy before a switch (T2361) ─────────────────────────────
print("[6b] the database copy")
from backend import installation_dump as D   # noqa: E402

box = tempfile.mkdtemp(prefix="t2361-")
bin_dir = os.path.join(box, "bin")
os.makedirs(bin_dir)


def tool(name, body):
    with open(os.path.join(bin_dir, name), "w") as f:
        f.write("#!/bin/sh\n" + body)
    os.chmod(os.path.join(bin_dir, name), 0o755)


GOOD_DUMP = ('for a in "$@"; do last="$a"; done\n'
             'echo "$PGPASSWORD $*" > "%s/called"\n'
             'printf data > "$last"\n'
             'echo \'pg_dump: dumping contents of table "public.a"\' >&2\n'
             'echo \'pg_dump: dumping contents of table "public.b"\' >&2\n') % box


class CountCur:
    def execute(self, sql, args=()):
        pass

    def fetchone(self):
        return (2,)


_real_conf = D.pg_conf
D.pg_conf = lambda: {"host": "postgres", "port": 5432, "user": "baserow", "password": "pw-1", "dbname": "baserow"}
saved_path = os.environ["PATH"]
os.environ["PATH"] = bin_dir + os.pathsep + saved_path
env(EDABLO_STATE_DIR=os.path.join(box, "state"))
tool("pg_dump", GOOD_DUMP)
tool("pg_restore", "exit 0\n")
seen = []
first = D.write_dump(CountCur(), log=lambda m: None, progress=lambda d, t, b: seen.append((d, t)))
check("the copy lands in /data/backups next to the state folder, dated, owner-only",
      os.path.dirname(first) == os.path.join(box, "backups")
      and os.path.basename(first).startswith("before-many-companies-20") and first.endswith(".dump")
      and os.stat(first).st_mode & 0o777 == 0o600, first)
check("progress: the total first, then per table", seen == [(0, 2), (1, 2), (2, 2)], seen)
called = open(os.path.join(box, "called")).read()
check("password through the environment, never on the command line",
      called.startswith("pw-1 ") and called.count("pw-1") == 1 and "--format=custom" in called, called)
second = D.write_dump(CountCur(), log=lambda m: None)
check("a second copy never overwrites the first", second != first and os.path.exists(first)
      and os.path.exists(second), (first, second))
kept = sorted(os.listdir(os.path.join(box, "backups")))


def copy_error():
    try:
        D.write_dump(CountCur(), log=lambda m: None)
        return ""
    except D.DumpError as e:
        return str(e)


tool("pg_dump", 'for a in "$@"; do last="$a"; done\nprintf half > "$last"\n'
                'echo "pg_dump: error: could not write to output file: No space left on device" >&2\nexit 1\n')
why = copy_error()
check("pg_dump fails: the reason is pg_dump's own", "No space left on device" in why, why)
check("...the unfinished file is gone and the earlier copies are untouched",
      sorted(os.listdir(os.path.join(box, "backups"))) == kept)
tool("pg_dump", 'echo "pg_dump: error: query failed: ERROR:  canceling statement due to statement timeout" >&2\n'
                'echo "pg_dump: detail: Query was: LOCK TABLE public.a, public.b" >&2\nexit 1\n')
why = copy_error()
check("a lock that never came free is said in words, without the query",
      "kept a table locked" in why and "LOCK TABLE" not in why, why)
tool("pg_dump", GOOD_DUMP)
tool("pg_restore", "echo 'pg_restore: error: input file is too short' >&2\nexit 1\n")
why = copy_error()
check("a copy that cannot be read back counts as no copy", "cannot be read back" in why
      and sorted(os.listdir(os.path.join(box, "backups"))) == kept, why)
# T2435: a disk too small is refused before pg_dump starts; a hung dump is stopped.
tool("pg_restore", "exit 0\n")
_real_du = D.shutil.disk_usage
D.shutil.disk_usage = lambda d: type("U", (), {"free": 10 * 2**20})()
why = copy_error()
check("T2435: not enough free space is refused up front, nothing left behind",
      "not enough free space" in why and sorted(os.listdir(os.path.join(box, "backups"))) == kept, why)
D.shutil.disk_usage = _real_du
_real_to = D.DUMP_TIMEOUT_S
D.DUMP_TIMEOUT_S = 1
tool("pg_dump", "exec sleep 30\n")
_t0 = time.time()
why = copy_error()
check("T2435: a dump that hangs is stopped and said so",
      "longer than" in why and time.time() - _t0 < 15, why)
D.DUMP_TIMEOUT_S = _real_to
tool("pg_dump", GOOD_DUMP)
os.environ["PATH"] = os.path.join(box, "nothing-here")
why = copy_error()
check("no pg_dump in the image: said so", "pg_dump is not available" in why, why)
os.environ["PATH"] = saved_path
D.pg_conf = _real_conf
env(EDABLO_STATE_DIR=None)
shutil.rmtree(box, ignore_errors=True)

check("the image carries pg_dump of the bundled Postgres",
      "postgresql-client-17" in open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
      and "postgres:17" in open(os.path.join(ROOT, "selfhosted", "docker-compose.yml"), encoding="utf-8").read())
check("restore.sh keeps /data/backups", "vol panel /data \"$1\" backups" in open(os.path.join(ROOT, "selfhosted", "restore.sh"), encoding="utf-8").read())
TM.get_tenant_user, TM.list_tenant_users, TM.set_subdomain = _real_get_user, _real_list_users, _real_set_sub
BA._br_j, TU.tenant_users_table, TU.set_user_password, TU.delete_user_secret = _real_operator
TF.pg_connect, TP.pg_connect = _real_panel_db

# ── 7. the package ───────────────────────────────────────────────────────────
print("[7] installer, compose, image, proxy")
SH = os.path.join(ROOT, "selfhosted")


def run_init(mode=None, stdin=""):
    d = tempfile.mkdtemp(prefix="t2358-init-")
    for f in ("init-env.sh", ".env.example"):
        with open(os.path.join(SH, f), encoding="utf-8") as src, open(os.path.join(d, f), "w", encoding="utf-8") as dst:
            dst.write(src.read())
    e = {k: v for k, v in os.environ.items() if k != "EDABLO_MODE"}
    if mode is not None:
        e["EDABLO_MODE"] = mode
    p = subprocess.run(["sh", "./init-env.sh"], cwd=d, env=e, input=stdin, capture_output=True, text=True)
    envf = os.path.join(d, ".env")
    got = ""
    if os.path.exists(envf):
        got = next((ln.split("=", 1)[1].strip() for ln in open(envf, encoding="utf-8") if ln.startswith("EDABLO_MODE=")), "")
    return p.returncode, got, p.stdout + p.stderr


rc, got, out = run_init()
check("installer without a terminal and without the variable: one company", rc == 0 and got == "single", out)
rc, got, out = run_init("multi")
check("EDABLO_MODE=multi ./init-env.sh: many, and it says what to fill in",
      rc == 0 and got == "multi" and "EDABLO_DOMAIN" in out, out)
rc, got, out = run_init("single")
check("EDABLO_MODE=single ./init-env.sh: one", rc == 0 and got == "single")
rc, got, out = run_init("both")
check("an unknown value creates nothing", rc != 0 and got == "" and "single or multi" in out, out)
init_src = open(os.path.join(SH, "init-env.sh"), encoding="utf-8").read()
check("the question is asked only on a terminal, Enter = one company, and names the licence",
      "[ -t 0 ]" in init_src and '""|1|single|one) mode=single' in init_src and "AGPL-3.0" in init_src)

example = open(os.path.join(SH, ".env.example"), encoding="utf-8").read()
check(".env.example: one company by default", "\nEDABLO_MODE=single\n" in example)
compose = open(os.path.join(SH, "docker-compose.yml"), encoding="utf-8").read()
check("compose: the mode comes from .env (default single), the self-hosted mark is fixed",
      "EDABLO_MODE: ${EDABLO_MODE:-single}" in compose and 'EDABLO_SELF_HOSTED: "1"' in compose)
dockerfile = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
check("image: self-hosted is baked in, one company by default",
      "ENV EDABLO_MODE=single \\\n    EDABLO_SELF_HOSTED=1 \\" in dockerfile)
caddy = open(os.path.join(SH, "Caddyfile"), encoding="utf-8").read()
check("Caddy: a company's certificate is issued only for an address the panel knows",
      "ask http://panel:8080/api/installation/known-host" in caddy and "*.{$EDABLO_DOMAIN}" in caddy
      and "on_demand" in caddy)
entry = open(os.path.join(SH, "entrypoint.sh"), encoding="utf-8").read()
check("jobs: usage is measured only with many companies", "many && job usage_collector -m backend.usage_collector" in entry)

# the proxy's question
from backend import router_installation as RI   # noqa: E402
TM._load_tenants = lambda: REG
install("multi", "1", stored="multi")


def known(domain):
    try:
        class _Req:                      # the proxy's own question: direct, from the internal net
            headers = {}
            client = type("C", (), {"host": "172.18.0.3"})()
        return RI.known_host(_Req(), domain) == {"ok": True}
    except Exception as e:   # noqa: BLE001 -- the 404 is the answer
        return False if getattr(e, "status_code", None) == 404 else None


check("known-host: a company yes; an unknown name, a foreign domain and a bare IP no",
      [known(d) for d in ("acme.corp.example", "nobody.corp.example", "acme.evil.example", "10.0.0.5", "")]
      == [True, False, False, False, False])
install("single", None)
check("known-host with one company: always no", known("acme.corp.example") is False)

# ── restore ──────────────────────────────────────────────────────────────────
TM._load_tenants, TM.any_tenants, TC._ROOT_DOMAIN = _real_tenants, _real_any, _real_root
cp._load_from_database = _real_loader
for key, v in SAVED.items():
    env(**{key: v})
cp.load(force=True)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
