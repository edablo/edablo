#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2340 -- control-plane id registry + first-run bootstrap (no network, no DB).

  1. multi (our servers): every id is the constant it was before T2340 -- pinned
     here as LITERALS, so a typo in control_plane.DEFAULTS cannot pass.
  2. single without a stored map: every id is 0 (never our constants -- on a
     customer's Baserow table 850 is THEIR table), and assert_ready refuses.
  3. single with a stored map: the map wins everywhere.
  4. No consumer module carries a control-plane id literal any more.
  5. bootstrap: env validation, find-or-create against a fake Baserow is
     idempotent, a stored map naming vanished tables is refused (never rebuilt
     empty), `multi` is a no-op.
  6. single: every host resolves to the one tenant.

The real proof (empty Postgres + empty Baserow in containers) is in ticket T2340.
"""
import os
import re
import sys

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


SAVED = {k: os.environ.get(k) for k in (
    "EDABLO_MODE", "EDABLO_BOOTSTRAP", "BASEROW_URL", "BASEROW_ADMIN_EMAIL", "BASEROW_ADMIN_PASS",
    "PG_PASS", "BASEROW_TOKEN_KEY", "EDABLO_ADMIN_EMAIL", "EDABLO_ADMIN_PASSWORD",
    "EDABLO_TENANT_SLUG", "EDABLO_TENANT_NAME", "EDABLO_LANGUAGE", "BASEROW_TOKEN")}


def env(**kw):
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


env(EDABLO_MODE=None)
from backend import control_plane as cp   # noqa: E402

# ── 1. multi = the constants of before ───────────────────────────────────────
print("[1] multi: ids are the pre-T2340 constants")
check("source is defaults", cp.load(force=True) == "defaults")
check("workspace 161 / app 271", (cp.workspace_id(), cp.app_id()) == (161, 271))
EXPECT_TABLES = {"tenants": 935, "platform_users": 936, "user_tokens": 939, "panel_users": 850,
                 "tickets": 1079, "slices": 1080, "plans": 1282, "usage": 1283}
check("table ids", {k: cp.table_id(k) for k in EXPECT_TABLES} == EXPECT_TABLES,
      {k: cp.table_id(k) for k in EXPECT_TABLES})
check("registry table / tenant id field", (cp.table("tenants"), cp.field("tenants", "tenant_id"))
      == ("database_table_935", "field_11685"))
check("plan relation", (cp.relation("tenants.plan"), cp.relation_column("tenants"),
                        cp.relation_column("plans"))
      == ("database_relation_1663", "table935model_id", "table1282model_id"))
check("every SCHEMA table and field has a default id",
      all(cp.table_id(t) and all(cp.field_id(t, f) for f, _n, _s in fields)
          for t, _name, fields in cp.SCHEMA))
check("assert_ready passes in multi", cp.assert_ready() is None)

from backend import bootstrap as B        # noqa: E402
check("bootstrap is a no-op in multi", B.ensure_installation() is None)

# ── 2. single, no stored map ─────────────────────────────────────────────────
print("[2] single without a map: zeros, never our constants")
env(EDABLO_MODE="single")
_real_loader = cp._load_from_database
cp._load_from_database = lambda: None
check("source is missing", cp.load(force=True) == "missing")
check("ids are 0", (cp.app_id(), cp.table_id("tenants"), cp.table_id("panel_users"),
                    cp.field_id("tenants", "tenant_id")) == (0, 0, 0, 0))
check("names point at nothing", (cp.table("panel_users"), cp.field("tenants", "name"))
      == ("database_table_0", "field_0"))
try:
    cp.assert_ready()
    check("assert_ready refuses", False)
except RuntimeError as e:
    check("assert_ready refuses, naming the bootstrap", "bootstrap" in str(e))


def _boom():
    raise OSError("no database")


cp._load_from_database = _boom
check("unreadable store -> missing, not defaults", cp.load(force=True) == "missing"
      and cp.table_id("tenants") == 0)

# ── 3. single with a stored map ──────────────────────────────────────────────
print("[3] single with a stored map")
STORED = {"schema_version": 1, "workspace": 3, "app": 5,
          "tables": {"tenants": 22, "plans": 21, "user_tokens": 23, "usage": 24},
          "fields": {"tenants": {"tenant_id": 301, "name": 302}}, "relations": {"tenants.plan": 9}}
cp._load_from_database = lambda: STORED
check("source is database", cp.load(force=True) == "database")
check("map wins", (cp.app_id(), cp.table("tenants"), cp.field("tenants", "name"),
                   cp.relation("tenants.plan")) == (5, "database_table_22", "field_302",
                                                    "database_relation_9"))
check("a table the map does not have stays 0 (legacy 850 / backlog)",
      (cp.table_id("panel_users"), cp.table_id("tickets")) == (0, 0))
check("stored schema version", cp.stored_schema_version() == 1)

# ── 4. no literals left in the consumers ─────────────────────────────────────
print("[4] consumers carry no control-plane id literal")
LITERAL = re.compile(r"database_table_(935|936|939|850|1079|1080|1282|1283)\b|"
                     r"database_relation_1663|table(935|1282)model_id|"
                     r"\bfield_(116[89]\d|117[0-3]\d|1458\d|1459\d|1460\d)\b")
for mod in ("tenant_manager", "tenant_users", "baserow_identity", "plan_limits",
            "usage_collector", "baserow_admin", "platform_tables"):
    hits = []
    with open(os.path.join(ROOT, "backend", mod + ".py"), encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            code = line.split("#", 1)[0]
            if LITERAL.search(code):
                hits.append(f"{n}: {line.strip()[:90]}")
    check(f"{mod}.py", not hits, hits[:4])

# ── 5. bootstrap ─────────────────────────────────────────────────────────────
print("[5] bootstrap")
env(BASEROW_URL=None, BASEROW_ADMIN_EMAIL=None, BASEROW_ADMIN_PASS=None, PG_PASS=None,
    BASEROW_TOKEN_KEY=None, FILE_TOKEN_KEY=None)
bad = B.check_env()
check("check_env names every missing setting at once",
      all(any(k in b for b in bad) for k in ("BASEROW_URL", "BASEROW_ADMIN_EMAIL",
                                              "BASEROW_ADMIN_PASS", "PG_PASS", "BASEROW_TOKEN_KEY", "FILE_TOKEN_KEY")), bad)
from cryptography.fernet import Fernet    # noqa: E402
env(BASEROW_URL="http://baserow", BASEROW_ADMIN_EMAIL="system@example.com",
    BASEROW_ADMIN_PASS="long-enough-pass", PG_PASS="x", BASEROW_TOKEN_KEY=Fernet.generate_key().decode(), FILE_TOKEN_KEY="k")
check("complete env passes", B.check_env() == [], B.check_env())
# T2356: an empty key is file_tokens' silent grace mode (unsigned links to files).
for empty in ("", "  "):
    env(FILE_TOKEN_KEY=empty)
    check(f"an empty FILE_TOKEN_KEY ({empty!r}) alone refuses the start",
          [b.split()[0] for b in B.check_env()] == ["FILE_TOKEN_KEY"], B.check_env())
try:
    env(EDABLO_MODE="single", EDABLO_BOOTSTRAP=None)
    B.ensure_installation()
    check("...with a message naming it", False, "ensure_installation returned")
except B.BootstrapError as e:
    check("...with a message naming it", "FILE_TOKEN_KEY is not set" in str(e), e)
env(EDABLO_MODE=None)
check("multi does not ask for it", B.ensure_installation() is None)
env(EDABLO_MODE="single", FILE_TOKEN_KEY="k")
env(BASEROW_TOKEN_KEY="not-a-key")
check("malformed BASEROW_TOKEN_KEY is caught at start", any("Fernet" in b for b in B.check_env()))
env(BASEROW_TOKEN_KEY=Fernet.generate_key().decode())


def settings_error(**kw):
    env(EDABLO_ADMIN_EMAIL="admin@example.com", EDABLO_ADMIN_PASSWORD=None, EDABLO_TENANT_SLUG=None,
        EDABLO_TENANT_NAME=None, EDABLO_LANGUAGE=None)
    env(**kw)
    try:
        B.tenant_settings()
        return ""
    except B.BootstrapError as e:
        return str(e)


check("defaults: tenant 'main', no password = invite link",
      settings_error() == "" and B.tenant_settings()["slug"] == "main"
      and B.tenant_settings()["password"] == "")
check("owner e-mail required", "EDABLO_ADMIN_EMAIL is not set" in settings_error(EDABLO_ADMIN_EMAIL=None))
check("owner must not be the Baserow system account",
      "must differ" in settings_error(EDABLO_ADMIN_EMAIL="System@Example.com"))
check("short password refused", "8 characters" in settings_error(EDABLO_ADMIN_PASSWORD="short"))
check("bad slug refused", "EDABLO_TENANT_SLUG" in settings_error(EDABLO_TENANT_SLUG="My Company!"))


class FakeBaserow:
    """Just enough of Baserow's REST for ensure_schema: name-addressed objects
    with ids from one counter."""

    def __init__(self):
        self.n = 100
        self.ws, self.apps, self.tables, self.fields = [], [], {}, {}
        self.posts = 0

    def _id(self):
        self.n += 1
        return self.n

    def call(self, method, path, body=None):
        if method == "POST":
            self.posts += 1
        if path == "/api/workspaces/":
            if method == "GET":
                return list(self.ws)
            w = {"id": self._id(), "name": body["name"]}
            self.ws.append(w)
            return w
        m = re.match(r"/api/applications/workspace/(\d+)/$", path)
        if m:
            if method == "GET":
                return [a for a in self.apps if a["ws"] == int(m.group(1))]
            a = {"id": self._id(), "name": body["name"], "type": body["type"], "ws": int(m.group(1))}
            self.apps.append(a)
            self.tables[a["id"]] = []
            return a
        m = re.match(r"/api/database/tables/database/(\d+)/$", path)
        if m:
            if method == "GET":
                return list(self.tables[int(m.group(1))])
            assert body["first_row_header"] is True and len(body["data"]) == 1, body
            t = {"id": self._id(), "name": body["name"]}
            self.tables[int(m.group(1))].append(t)
            self.fields[t["id"]] = [{"id": self._id(), "name": body["data"][0][0], "primary": True}]
            return t
        m = re.match(r"/api/database/fields/table/(\d+)/$", path)
        if m:
            if method == "GET":
                return list(self.fields[int(m.group(1))])
            assert "link_row_table" not in body, "the schema key leaked into the REST body"
            if body["type"] == "link_row":
                assert body["link_row_table_id"] in self.fields, body
            f = {"id": self._id(), "name": body["name"], "primary": False}
            self.fields[int(m.group(1))].append(f)
            return f
        raise AssertionError("unexpected call " + method + " " + path)


class FakeCur:
    """Answers the three catalog questions the bootstrap asks."""

    def __init__(self, live_tables=()):
        self.live = set(live_tables)
        self._row = None

    def execute(self, sql, args=()):
        if "database_linkrowfield" in sql:
            self._row = (777,)
        elif "FROM database_table WHERE id = ANY" in sql:
            self._row = (len([i for i in args[0] if i in self.live]),)
        else:
            raise AssertionError("unexpected SQL " + sql)

    def fetchone(self):
        return self._row


fb = FakeBaserow()
B.log = lambda msg: None
doc = B.ensure_schema(fb, FakeCur())
check("first run creates workspace, database and 4 tables",
      len(fb.ws) == 1 and len(fb.apps) == 1 and len(fb.tables[doc["app"]]) == 4)
check("every SCHEMA field got an id",
      all(doc["fields"][t][f] for t, _n, fields in cp.SCHEMA for f, _fn, _s in fields))
check("field ids are unique", len({i for t in doc["fields"].values() for i in t.values()})
      == sum(len(f) for _t, _n, f in cp.SCHEMA))
check("relation id recorded", doc["relations"] == {"tenants.plan": 777})
check("map has the stored shape", doc["schema_version"] == cp.SCHEMA_VERSION
      and set(doc["tables"]) == {t for t, _n, _f in cp.SCHEMA})
posts = fb.posts
doc2 = B.ensure_schema(fb, FakeCur(), known=doc)
check("second run creates NOTHING and returns the same ids", fb.posts == posts and doc2 == doc,
      fb.posts - posts)
# a start that died half-way: one table and one field are missing
victim = fb.tables[doc["app"]].pop()
fb.fields[doc["tables"]["tenants"]] = fb.fields[doc["tables"]["tenants"]][:-1]
posts = fb.posts
doc3 = B.ensure_schema(fb, FakeCur(), known=doc)
check("a half-finished start is completed, not restarted",
      len(fb.tables[doc["app"]]) == 4 and doc3["tables"]["tenants"] == doc["tables"]["tenants"]
      and doc3["app"] == doc["app"] and 0 < fb.posts - posts < 40, fb.posts - posts)
# renamed workspace/database: found by stored id, no second copy
fb.ws[0]["name"] = "Renamed by the customer"
fb.apps[0]["name"] = "Also renamed"
B.ensure_schema(fb, FakeCur(), known=doc3)
check("renamed workspace / database are reused by id", len(fb.ws) == 1 and len(fb.apps) == 1)

live = set(doc3["tables"].values())
check("usable map: all tables present", B.map_is_usable(FakeCur(live), doc3))
check("map with a vanished table is not usable", not B.map_is_usable(FakeCur(list(live)[1:]), doc3))
check("older schema version is not usable", not B.map_is_usable(FakeCur(live), dict(doc3, schema_version=0)))
check("empty store is not usable", not B.map_is_usable(FakeCur(live), None))


class StoreCur(FakeCur):
    def execute(self, sql, args=()):
        if "to_regclass" in sql or "panel.control_plane" in sql:
            self._row = None
            return
        super().execute(sql, args)


class FakeConn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur


_real_read = cp.read_store
cp.read_store = lambda cur: doc3
try:
    B.phase1(FakeConn(FakeCur(list(live)[1:])), 0)
    check("vanished control-plane tables stop the start", False)
except B.BootstrapError as e:
    check("vanished control-plane tables stop the start (never rebuilt empty)",
          "no longer exist" in str(e) and "nothing was changed" in str(e), e)
cp.read_store = _real_read

env(EDABLO_BOOTSTRAP="off")
check("EDABLO_BOOTSTRAP=off skips", B.ensure_installation() is None)
env(EDABLO_BOOTSTRAP=None)

# ── 6. single: every host is the one tenant ──────────────────────────────────
print("[6] single: host -> the one tenant")
from backend import tenant_manager as TM   # noqa: E402
from backend import tenant_context as TC   # noqa: E402
_real_tenants = TM._load_tenants
_real_any = TM.any_tenants
TM._load_tenants = lambda: {"later": {"active": True, "_row_id": 7},
                            "main": {"active": True, "_row_id": 2},
                            "old": {"active": False, "_row_id": 1}}
check("oldest ACTIVE row is the tenant", TM.single_tenant_id() == "main")
check("any host resolves to it", [TC.tenant_id_from_host(h) for h in
                                  ("localhost:8083", "10.0.0.5", "panel.example.com", "")]
      == ["main"] * 4)
check("every host is known", TC.is_known_host("anything.example.org"))
TM._load_tenants = lambda: {}
check("no tenant yet -> None", TC.tenant_id_from_host("localhost") is None)
env(EDABLO_MODE=None)
TM._load_tenants = lambda: {"main": {"active": True, "_row_id": 2, "subdomain": "main"}}
TM.any_tenants = lambda: True
check("multi is unchanged: a foreign host resolves to nothing, an unregistered label is unknown",
      TC.tenant_id_from_host("panel.example.com") is None
      and not TC.is_known_host("nobody-registered-this." + TC._ROOT_DOMAIN))
TM._load_tenants = _real_tenants
TM.any_tenants = _real_any

# ── restore ──────────────────────────────────────────────────────────────────
cp._load_from_database = _real_loader
for k, v in SAVED.items():
    env(**{k: v})
cp.load(force=True)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
