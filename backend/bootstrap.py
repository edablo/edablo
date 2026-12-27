# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/bootstrap.py -- T2340 (epic T719): first-run bootstrap of a self-hosted
# installation (EDABLO_MODE=single; since T2358 also EDABLO_MODE=multi with
# EDABLO_SELF_HOSTED=1, an installation for many companies).
#
# From an EMPTY Postgres + an EMPTY Baserow, the first start builds a complete
# installation and every later start changes nothing:
#
#   phase 1  (no ids exist yet -- talks to Baserow with its own tiny client)
#     * wait for Postgres and for Baserow to answer;
#     * the Baserow admin account the panel works as (BASEROW_ADMIN_EMAIL /
#       BASEROW_ADMIN_PASS): created when the instance has no users at all, and
#       public sign-up is then switched off;
#     * the control plane: workspace "EDABLO system", database "EDABLO control
#       plane", the tables and fields of control_plane.SCHEMA -- each FOUND BY
#       NAME or created, never recreated;
#     * the ids Baserow assigned, written to `panel.control_plane` (the map
#       control_plane.py serves every other module from);
#     * the service token (BASEROW_TOKEN) when .env does not carry one.
#   migrations  (T2341 -- backend/migrations.py)
#     * every schema migration the database has not seen, in order. A FRESH
#       installation runs them all and each finds its work done; an UPDATED one
#       runs the new ones. A migration that fails stops the start.
#   phase 2  (ids known -- uses the ordinary provisioning core)
#     * ONE tenant with its owner, when the registry is empty: the same
#       `_do_provision_tenant` the Customers page calls on our platform. The
#       owner gets the password from EDABLO_ADMIN_PASSWORD, or -- when that is
#       empty -- a one-time link to set one, printed to the log;
#     * AI switched on for the tenant the first time ANTHROPIC_API_KEY is
#       present (the maintainer, 2026-12-11). Once: an owner who later turns AI off in
#       Workspace > AI is not overruled by the next restart.
#   phase 2, MANY COMPANIES (T2358 -- EDABLO_MODE=multi; backend/installation.py)
#     * instead of the one tenant: the OPERATOR's panel (tenant `edablo` on the
#       control-plane database, owner = EDABLO_ADMIN_EMAIL), whose owner adds
#       companies in Customers; and, when EDABLO_FIRST_CUSTOMER_* is set, the first
#       company with an invitation for its owner;
#     * an installation that was set up for ONE company and now starts with
#       EDABLO_MODE=multi is switched: the company stays as it is and becomes the
#       first customer (installation.switch_to_multi -- the same step as the
#       button in Settings > About).
#   The mode is recorded in the control-plane document (`mode`). Once it says
#   `multi` it stays: EDABLO_MODE=single in .env no longer turns it back.
#
# IDEMPOTENT BY CONSTRUCTION, not by a "done" flag. Every step asks the system
# what exists (a table of that name, a row in the registry) and only creates
# what is missing, so a start that died half-way is finished by the next one,
# and a start on a complete installation reads four small things and leaves.
# A Postgres advisory lock makes two simultaneous starts take turns.
#
# WHAT IT NEVER DOES: overwrite. An existing admin password, tenant name, owner,
# limit or AI setting is not touched by a later start, whatever .env says by
# then. The base limit stays at the default 1 (the maintainer, 2026-12-11).
#
# OUR SERVERS never run this: ensure_installation() returns at once unless the
# installation is self-hosted (EDABLO_MODE=single or EDABLO_SELF_HOSTED=1), and
# neither variable is set there.
#
#   python3 -m backend.bootstrap                 run it (what main.py does)
#   python3 -m backend.bootstrap --check         report the state, write nothing
#   python3 -m backend.bootstrap --admin-link    a fresh set-password link for the owner
#   python3 -m backend.bootstrap --api-token n8n [e-mail] [--company X]    a personal API token, shown once
#   python3 -m backend.bootstrap --reset-2fa <e-mail> [company]    remove a lost second step
#
# IMPORT RULE: this module's top level and all of phase 1 may import only
# control_plane, baserow_net, pg and the standard library. Anything else reaches
# tenant_manager, whose ids are frozen at import -- before phase 1 wrote them.
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from . import control_plane as cp

LOCK_KEY = 2340_0719          # pg_advisory_lock id: one bootstrap at a time
SERVICE_TOKEN_NAME = "EDABLO service"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")


class BootstrapError(RuntimeError):
    """The installation cannot be brought up; the message says what to fix."""


def log(msg: str) -> None:
    print(f"[bootstrap] {msg}", flush=True)


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or "").strip() or default


def _wait_seconds() -> int:
    try:
        return max(0, int(_env("EDABLO_BOOTSTRAP_WAIT", "900")))
    except ValueError:
        return 900


# ── settings ─────────────────────────────────────────────────────────────────
def check_env() -> list[str]:
    """Every problem with the environment, all at once (an installer fixes .env
    in one pass, not one restart per missing line). Empty list = fine."""
    bad = []
    for name, why in (
            ("BASEROW_URL", "the address of this installation's Baserow, e.g. http://baserow"),
            ("BASEROW_ADMIN_EMAIL", "the Baserow account edablo works as (created on first start)"),
            ("BASEROW_ADMIN_PASS", "its password, at least 8 characters"),
            ("PG_PASS", "the password of the Baserow Postgres user"),
            ("BASEROW_TOKEN_KEY", "encrypts stored Baserow tokens; generate with: python3 -c "
                                  "\"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""),
            # T2356: empty = file_tokens' grace mode, i.e. links to files work unsigned.
            # `multi` keeps that mode on purpose (file_tokens.py); here nobody would notice.
            ("FILE_TOKEN_KEY", "signs links to files; generate with: openssl rand -hex 32")):
        if name == "PG_PASS" and not _env(name) and _env("PG_PASS_FILE"):
            from .pg import pg_password    # T2451: the password made by db-setup
            if not pg_password():
                bad.append(f"PG_PASS_FILE ({_env('PG_PASS_FILE')}) is missing or empty -- the service "
                           "db-setup makes it: sudo docker compose up -d, then sudo docker compose logs db-setup")
            continue
        if not _env(name):
            bad.append(f"{name} is not set -- {why}")
    if _env("BASEROW_ADMIN_EMAIL") and not _EMAIL_RE.match(_env("BASEROW_ADMIN_EMAIL")):
        bad.append("BASEROW_ADMIN_EMAIL is not an e-mail address")
    if _env("BASEROW_ADMIN_PASS") and len(_env("BASEROW_ADMIN_PASS")) < 8:
        bad.append("BASEROW_ADMIN_PASS must be at least 8 characters")
    if _env("BASEROW_TOKEN_KEY"):
        try:
            from cryptography.fernet import Fernet
            Fernet(_env("BASEROW_TOKEN_KEY").encode("utf-8"))
        except Exception:   # noqa: BLE001 -- any failure means the same thing: not a key
            bad.append("BASEROW_TOKEN_KEY is not a valid Fernet key (32 url-safe base64 bytes)")
    return bad


def tenant_settings() -> dict:
    """What the ONE tenant is created from. Raises BootstrapError naming every
    problem. Read only when the registry is empty."""
    s = {
        "email": _env("EDABLO_ADMIN_EMAIL").lower(),
        "password": os.environ.get("EDABLO_ADMIN_PASSWORD") or "",
        "owner_name": _env("EDABLO_ADMIN_NAME"),
        "name": _env("EDABLO_TENANT_NAME", "edablo"),
        "slug": _env("EDABLO_TENANT_SLUG", "main").lower(),
        "language": _env("EDABLO_LANGUAGE", "en").lower(),
    }
    bad = []
    if not s["email"]:
        bad.append("EDABLO_ADMIN_EMAIL is not set -- the e-mail the installation's admin signs in with")
    elif not _EMAIL_RE.match(s["email"]):
        bad.append("EDABLO_ADMIN_EMAIL is not an e-mail address")
    elif s["email"] == _env("BASEROW_ADMIN_EMAIL").lower():
        # provision_write_identity refuses to mint a write token for a Baserow
        # staff account (it backs the admin JWT) -- so an owner sharing that
        # address could sign in and never save a row.
        bad.append("EDABLO_ADMIN_EMAIL must differ from BASEROW_ADMIN_EMAIL (the Baserow system "
                   "account is not a person; use e.g. edablo-system@<your domain> for it)")
    if s["password"] and len(s["password"]) < 8:
        bad.append("EDABLO_ADMIN_PASSWORD must be at least 8 characters (or leave it empty to get "
                   "a one-time set-password link in the log)")
    if not _SLUG_RE.match(s["slug"]):
        bad.append("EDABLO_TENANT_SLUG must be 2-40 characters of a-z 0-9 _ -")
    if len(s["name"]) < 2:
        bad.append("EDABLO_TENANT_NAME must be at least 2 characters")
    if s["language"] not in ("en", "pl", "de", "es", "it"):
        bad.append("EDABLO_LANGUAGE must be one of en, pl, de, es, it")
    if bad:
        raise BootstrapError("first start needs these fixed in .env:\n  - " + "\n  - ".join(bad))
    return s


# ── Postgres ─────────────────────────────────────────────────────────────────
def _pg_connect():
    from .pg import _direct_connect
    return _direct_connect(_apply_snapshot=False, connect_timeout=5)


def wait_for_postgres(deadline: float):
    last = None
    announced = False
    while True:
        try:
            conn = _pg_connect()   # conn-ok: returned to ensure_installation, which closes it
            conn.autocommit = True
            return conn
        except Exception as e:   # noqa: BLE001 -- retried until the deadline, then reported
            last = e
        if time.time() >= deadline:
            raise BootstrapError(f"Postgres did not accept a connection in time: {last}")
        if not announced:
            log("waiting for Postgres ...")
            announced = True
        time.sleep(2)


def _scalar(cur, sql, args=()):
    cur.execute(sql, args)
    r = cur.fetchone()
    return r[0] if r else None


def _baserow_migrated(cur) -> bool:
    """Baserow has created its own schema (it runs its migrations on first start,
    which takes a minute or two on an empty database)."""
    return all(_scalar(cur, "SELECT to_regclass(%s) IS NOT NULL", (t,))
               for t in ("auth_user", "core_settings", "database_table", "database_token"))


# ── Baserow, phase-1 client (admin JWT, internal URL) ────────────────────────
class _Baserow:
    def __init__(self):
        from .baserow_net import _br_internal_url, br_host_headers
        self.base = _br_internal_url()
        self._headers = br_host_headers
        self.jwt = None

    def raw(self, method, path, body=None, auth=True, timeout=60):
        """-> (status, parsed json | text). Never raises on an HTTP status;
        status -1 = could not reach Baserow at all."""
        h = self._headers(**{"Content-Type": "application/json"})
        if auth and self.jwt:
            h["Authorization"] = f"JWT {self.jwt}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, raw[:300]
        except (OSError, ValueError) as e:
            # raw-error-ok: an internal result; first-run setup prints it to the operator (T2513)
            return -1, str(e)[:200]

    def call(self, method, path, body=None):
        """A call that must succeed. One re-login on 401 (the JWT lives 10 min)."""
        st, resp = self.raw(method, path, body)
        if st == 401 and self.login():
            st, resp = self.raw(method, path, body)
        if not 200 <= st < 300:
            raise BootstrapError(f"Baserow {method} {path} answered {st}: {str(resp)[:300]}")
        return resp

    def login(self) -> bool:
        st, resp = self.raw("POST", "/api/user/token-auth/", auth=False, body={
            "email": _env("BASEROW_ADMIN_EMAIL"), "password": os.environ.get("BASEROW_ADMIN_PASS") or ""})
        if st == 200 and isinstance(resp, dict):
            self.jwt = resp.get("access_token") or resp.get("token")
            return bool(self.jwt)
        return False

    def ready(self) -> bool:
        st, _ = self.raw("GET", "/api/settings/", auth=False, timeout=10)
        return st == 200


def wait_for_baserow(cur, deadline: float) -> _Baserow:
    br = _Baserow()
    announced = False
    while True:
        try:
            if _baserow_migrated(cur) and br.ready():
                return br
        except Exception as e:   # noqa: BLE001 -- a catalog read during Baserow's migrations
            log(f"Baserow not ready yet ({str(e)[:120]})")
        if time.time() >= deadline:
            raise BootstrapError(
                f"Baserow at {br.base} did not become ready in time (set BASEROW_INTERNAL_URL "
                "if that address is wrong; raise EDABLO_BOOTSTRAP_WAIT on a slow first start)")
        if not announced:
            log(f"waiting for Baserow at {br.base} (its first start runs migrations; minutes, not seconds) ...")
            announced = True
        time.sleep(3)


def ensure_admin(br: _Baserow, cur) -> bool:
    """Log in as the Baserow admin, creating the account when -- and only when --
    the instance has no users at all. Returns True if it was created."""
    if br.login():
        return False
    users = _scalar(cur, "SELECT count(*) FROM auth_user")
    if users:
        raise BootstrapError(
            "Baserow refused BASEROW_ADMIN_EMAIL / BASEROW_ADMIN_PASS, and this Baserow "
            f"already has {users} account(s), so none will be created. Put the credentials "
            "of an existing Baserow ADMIN account in .env.")
    email = _env("BASEROW_ADMIN_EMAIL")
    st, resp = br.raw("POST", "/api/user/", auth=False, body={
        "name": "EDABLO system", "email": email,
        "password": os.environ.get("BASEROW_ADMIN_PASS") or "",
        "language": "en", "authenticate": True})
    if not 200 <= st < 300:
        raise BootstrapError(f"creating the Baserow admin account failed ({st}): {str(resp)[:300]}")
    if not br.login():
        raise BootstrapError("the Baserow admin account was created but cannot log in")
    if not _scalar(cur, "SELECT is_staff FROM auth_user WHERE lower(email) = lower(%s)", (email,)):
        raise BootstrapError("the account created in Baserow is not an instance admin "
                             "(another account was created first); use that one in .env")
    log(f"created the Baserow admin account {email}")
    # A Baserow that anyone on the network can register in is a way around the
    # panel. EDABLO creates the accounts it needs through the admin API (T1784).
    # T2401: a Baserow anyone can register in is a way around the panel, so a failure here
    # is not a warning: retry, then stop the start (the next start tries again).
    st, resp = 0, ""
    for attempt in range(4):
        st, resp = br.raw("PATCH", "/api/settings/update/", body={"allow_new_signups": False})
        if 200 <= st < 300:
            log("public sign-up in Baserow switched off")
            break
        time.sleep(2 * (attempt + 1))
    else:
        raise BootstrapError(f"could not switch off public sign-up in Baserow ({st}): {str(resp)[:200]}. "
                             "Not starting with an open Baserow; fix the connection and start again.")
    return True


def _by_name(items, name, **match):
    for it in items or []:
        if (it.get("name") or "") == name and all(it.get(k) == v for k, v in match.items()):
            return it
    return None


def ensure_schema(br: _Baserow, cur, known: dict | None = None) -> dict:
    """Find-or-create the control plane and return the id map (control_plane
    document shape). `known` is a previously stored map: its workspace / app are
    reused by ID, so renaming them in Baserow does not make a second copy."""
    known = known or {}
    created = []

    ws_id = cp._int(known.get("workspace"))
    workspaces = br.call("GET", "/api/workspaces/")
    if not any(w.get("id") == ws_id for w in workspaces):
        ws = _by_name(workspaces, cp.WORKSPACE_NAME)
        if not ws:
            ws = br.call("POST", "/api/workspaces/", {"name": cp.WORKSPACE_NAME})
            created.append(f"workspace {cp.WORKSPACE_NAME!r}")
        ws_id = ws["id"]

    app_id = cp._int(known.get("app"))
    apps = br.call("GET", f"/api/applications/workspace/{ws_id}/")
    if not any(a.get("id") == app_id and a.get("type") == "database" for a in apps):
        app = _by_name(apps, cp.DATABASE_NAME, type="database")
        if not app:
            app = br.call("POST", f"/api/applications/workspace/{ws_id}/",
                          {"name": cp.DATABASE_NAME, "type": "database"})
            created.append(f"database {cp.DATABASE_NAME!r}")
        app_id = app["id"]

    doc = {"schema_version": cp.SCHEMA_VERSION, "workspace": ws_id, "app": app_id,
           "tables": {}, "fields": {}, "relations": {}}
    for k, v in known.items():       # everything a later step stored in the map
        if k not in doc:
            doc[k] = v

    # tables first (a link_row needs its target to exist), then fields
    have_tables = {t["name"]: t["id"] for t in br.call("GET", f"/api/database/tables/database/{app_id}/")}
    for tkey, tname, fields in cp.SCHEMA:
        tid = have_tables.get(tname)
        if not tid:
            primary_name = fields[0][1]
            # data + first_row_header: exactly ONE column and ZERO rows -- none of
            # Baserow's sample scaffolding to delete afterwards.
            t = br.call("POST", f"/api/database/tables/database/{app_id}/",
                        {"name": tname, "data": [[primary_name]], "first_row_header": True})
            tid = t["id"]
            created.append(f"table {tname!r}")
        doc["tables"][tkey] = tid
    for tkey, tname, fields in cp.SCHEMA:
        tid = doc["tables"][tkey]
        have = {f["name"]: f for f in br.call("GET", f"/api/database/fields/table/{tid}/")}
        doc["fields"][tkey] = {}
        for i, (fkey, fname, spec) in enumerate(fields):
            f = have.get(fname)
            if not f and i == 0:
                f = next((x for x in have.values() if x.get("primary")), None)   # renamed primary
            if not f:
                body = dict(spec, name=fname)
                if body.get("type") == "link_row":
                    body["link_row_table_id"] = doc["tables"][body.pop("link_row_table")]
                f = br.call("POST", f"/api/database/fields/table/{tid}/", body)
                created.append(f"field {tname}.{fname}")
            doc["fields"][tkey][fkey] = f["id"]

    # link_row -> its many-to-many table (plan_limits joins through it in SQL)
    rel = _scalar(cur, "SELECT link_row_relation_id FROM database_linkrowfield WHERE field_ptr_id = %s",
                  (doc["fields"]["tenants"]["plan"],))
    if not rel:
        raise BootstrapError("the registry's Plan link has no relation id in Baserow")
    doc["relations"]["tenants.plan"] = int(rel)
    if created:
        log(f"control plane: created {len(created)} object(s): " + ", ".join(created[:8])
            + (" ..." if len(created) > 8 else ""))
    return doc


def map_is_usable(cur, doc) -> bool:
    """A stored map is trusted only while every table it names still exists."""
    if not isinstance(doc, dict) or cp._int(doc.get("schema_version")) < cp.SCHEMA_VERSION:
        return False
    # Only the tables the map NAMES: a table added to SCHEMA by a newer version
    # is not in the map yet, and creating it is that version's migration.
    ids = [cp._int(v) for v in (doc.get("tables") or {}).values()]
    if not ids or not all(ids) or not cp._int((doc.get("tables") or {}).get("tenants")):
        return False
    n = _scalar(cur, "SELECT count(*) FROM database_table WHERE id = ANY(%s) AND NOT trashed", (ids,))
    return n == len(ids)


def ensure_service_token(get_br, cur, doc) -> bool:
    """BASEROW_TOKEN for this process when .env has none: the token the panel
    uploads files with. Its key is read back from Baserow's own table on every
    start, so the secret is stored once, where Baserow already keeps it.
    Returns True when `doc` changed."""
    if _env("BASEROW_TOKEN"):
        return False
    tok_id = cp._int(doc.get("service_token_id"))
    key = _scalar(cur, "SELECT key FROM database_token WHERE id = %s", (tok_id,)) if tok_id else None
    changed = False
    if not key:
        row = None
        cur.execute("SELECT id, key FROM database_token WHERE name = %s AND workspace_id = %s "
                    "ORDER BY id LIMIT 1", (SERVICE_TOKEN_NAME, doc["workspace"]))
        row = cur.fetchone()
        if row:
            tok_id, key = row
        else:
            t = get_br().call("POST", "/api/database/tokens/",
                              {"name": SERVICE_TOKEN_NAME, "workspace": doc["workspace"]})
            tok_id, key = t["id"], t["key"]
            log("created the Baserow service token")
        doc["service_token_id"] = int(tok_id)
        changed = True
    os.environ["BASEROW_TOKEN"] = key
    return changed


def phase1(conn, deadline: float):
    """-> (id map, Baserow client getter, fresh: this start created the control plane)."""
    cur = conn.cursor()
    doc = cp.read_store(cur)
    fresh = not doc
    _br = {}

    def get_br():
        if "br" not in _br:
            br = wait_for_baserow(cur, deadline)
            ensure_admin(br, cur)
            _br["br"] = br
        return _br["br"]

    if map_is_usable(cur, doc):
        changed = False
    else:
        if doc and cp._int(doc.get("schema_version")) >= cp.SCHEMA_VERSION:
            # The map names tables Baserow no longer has. Recreating them EMPTY
            # would bring the panel up with no tenant over the customer's data.
            raise BootstrapError(
                "the stored control-plane map points at tables that no longer exist in Baserow "
                f"(database {doc.get('app')}). Restore them from Baserow's trash or from a backup; "
                "nothing was changed.")
        doc = ensure_schema(get_br(), cur, known=doc)
        changed = True
    changed = ensure_service_token(get_br, cur, doc) or changed
    # Every start, not only the first: the panel edits schema and manages
    # accounts as this Baserow admin, so a password changed in Baserow but not in
    # .env must stop the start HERE with its own sentence -- not surface days
    # later as "could not add the field". It also makes the panel wait for a
    # Baserow that is still coming up after a reboot.
    get_br()
    if changed:
        cp.write_store(cur, doc)
        log(f"control-plane ids stored in {cp.STORE_TABLE} (database {doc['app']}, "
            f"registry table {doc['tables']['tenants']})")
    return doc, get_br, fresh


# ── schema migrations (T2341) ────────────────────────────────────────────────
def _sync_schema(get_br):
    """The callable a control-plane migration reaches through
    `ctx.sync_control_plane()`: the SAME find-or-create pass that builds a fresh
    installation, so a new table or field is described once (control_plane.SCHEMA)."""
    def sync(ctx):
        new = ensure_schema(get_br(), ctx.cur, known=ctx.doc)
        ctx.doc.clear()
        ctx.doc.update(new)
        cp.write_store(ctx.cur, ctx.doc)
    return sync


def migrate(conn, doc, get_br, fresh: bool) -> dict:
    from . import migrations
    try:
        out = migrations.run_pending(conn, "single", doc=doc, sync_schema=_sync_schema(get_br),
                                     fresh=fresh)
    except migrations.MigrationError as e:
        raise BootstrapError(str(e)) from e
    migrations.remember(out["state"])
    return out


# ── phase 2: tenant, owner, AI ───────────────────────────────────────────────
def _registry_rows(cur) -> int:
    """Rows in the tenant registry. RAISES on a read failure: 'cannot tell' must
    never be read as 'empty', or a hiccup would provision a second tenant."""
    return int(_scalar(cur, f"SELECT count(*) FROM {cp.table('tenants')} WHERE NOT trashed"))


def ensure_tenant(cur, settings=None):
    """-> (tenant_id, created: bool). `settings`: from the setup page (T2594, setup_flow.py)."""
    from . import tenant_manager as tm
    if _registry_rows(cur):
        tm.invalidate_tenant_cache()
        tid = tm.single_tenant_id(include_inactive=True)
        if not tid:
            raise BootstrapError("the tenant registry has rows but none could be read")
        return tid, False
    s = settings or tenant_settings()
    from fastapi import HTTPException
    from .router_provision import _do_provision_tenant
    log(f"creating the tenant {s['slug']!r} with owner {s['email']}")
    try:
        out = _do_provision_tenant(
            name=s["name"], slug=s["slug"], subdomain=s["slug"], owner_email=s["email"],
            owner_password=s["password"], owner_name=s["owner_name"], language=s["language"],
            max_databases=1, created_by="first-run bootstrap")
    except HTTPException as e:
        raise BootstrapError(f"creating the tenant failed: {e.detail}") from e
    if not out.get("owner_write_identity"):
        log("note: the owner's Baserow write identity was not created now; it is created at their first save")
    if s["password"]:
        log(s.get("ready") or f"READY: sign in as {s['email']} with the password from EDABLO_ADMIN_PASSWORD")
    else:
        _print_link(s["email"], s["slug"], out.get("inviteToken"), out.get("emailed"))
    return out["tenant_id"], True


def first_customer_settings() -> dict | None:
    """The optional first company of an installation for many companies
    (EDABLO_FIRST_CUSTOMER_NAME / _SUBDOMAIN / _EMAIL). None when not asked for.
    Raises BootstrapError naming every problem."""
    name = _env("EDABLO_FIRST_CUSTOMER_NAME")
    sub = _env("EDABLO_FIRST_CUSTOMER_SUBDOMAIN").lower()
    email = _env("EDABLO_FIRST_CUSTOMER_EMAIL").lower()
    if not (name or sub or email):
        return None
    bad = []
    if len(name) < 2:
        bad.append("EDABLO_FIRST_CUSTOMER_NAME must be at least 2 characters")
    if not re.match(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])$", sub):
        bad.append("EDABLO_FIRST_CUSTOMER_SUBDOMAIN must be 2-63 characters of a-z 0-9 - "
                   "(it becomes <subdomain>.<EDABLO_DOMAIN>)")
    if not _EMAIL_RE.match(email):
        bad.append("EDABLO_FIRST_CUSTOMER_EMAIL is not an e-mail address")
    if bad:
        raise BootstrapError("the first company needs these fixed in .env (or remove all three "
                             "EDABLO_FIRST_CUSTOMER_* lines):\n  - " + "\n  - ".join(bad))
    return {"name": name, "subdomain": sub, "email": email}


def ensure_operator(cur, doc):
    """EDABLO_MODE=multi. -> (operator tenant id, created: bool). Creates the
    operator's panel on an empty registry; switches an installation that was set
    up for one company; otherwise only looks."""
    from fastapi import HTTPException
    from . import installation, tenant_manager as tm
    rows = _registry_rows(cur)
    op = installation.operator_tenant_id() if rows else None
    if op:
        return op, False
    if rows:
        # Tenants but no operator's panel: this installation was one company.
        log("EDABLO_MODE=multi on an installation set up for one company: switching it. "
            "The company is kept as it is and becomes the first customer.")
        log("The database is copied to /data/backups first. Files, pages and .env are not in "
            "that copy: BACK UP with ./backup.sh too if you have not.")
        try:
            # The company keeps its address label unless .env names another one.
            out = installation.switch_to_multi(
                cur, subdomain=_env("EDABLO_FIRST_CUSTOMER_SUBDOMAIN").lower(), log=log)
        except installation.InstallationError as e:
            raise BootstrapError(
                f"switching to many companies failed: {e}\n"
                "To keep serving one company meanwhile, set EDABLO_MODE=single in .env and run "
                "sudo docker compose up -d.") from e
        doc.clear()
        doc.update(cp.read_store(cur) or {})
        return out["operator_tenant"], True
    s = tenant_settings()
    first = first_customer_settings()
    log(f"creating the operator's panel with owner {s['email']}")
    try:
        out = installation.create_operator_tenant(
            owner_email=s["email"], owner_password=s["password"], owner_name=s["owner_name"],
            name=_env("EDABLO_OPERATOR_NAME") or (s["name"] if s["name"].lower() != "edablo" else ""),
            language=s["language"])
    except HTTPException as e:
        raise BootstrapError(f"creating the operator's panel failed: {e.detail}") from e
    if s["password"]:
        log(f"READY: sign in as {s['email']} with the password from EDABLO_ADMIN_PASSWORD")
    else:
        _print_link(s["email"], out["tenant_id"], out.get("inviteToken"), out.get("emailed"))
    if first:
        from .router_provision import _do_provision_tenant
        log(f"creating the first company {first['name']!r} at {first['subdomain']}.{installation.root_domain()}")
        try:
            c = _do_provision_tenant(
                name=first["name"], slug=first["subdomain"], subdomain=first["subdomain"],
                owner_email=first["email"], language=s["language"], max_databases=1,
                created_by="first-run bootstrap")
        except HTTPException as e:
            # The operator's panel is up; a company is one click away in Customers.
            log(f"WARNING: the first company was NOT created: {e.detail}. Add it in Customers.")
        else:
            _print_link(first["email"], c["tenant_id"], c.get("inviteToken"), c.get("emailed"),
                        who=f"THE OWNER OF {first['name']}")
    tm.invalidate_tenant_cache()
    return out["tenant_id"], True


def _print_link(email, tenant_id, token, emailed=False, who="THE ADMIN"):
    from . import mailer
    url = mailer.invite_url(tenant_id, token) or f"<address of this installation>/panel/invite/{token}"
    log("=" * 72)
    log(f"SET THE PASSWORD OF {who} ({email}) -- one-time link, valid 72 hours:")
    log(f"  {url}")
    if emailed:
        log("  (also sent to that address)")
    if "<address" in url:
        log("  set EDABLO_PUBLIC_URL in .env to get complete links")
    if who == "THE ADMIN":     # admin-link makes a link for the admin only; run on the server
        log("  expired? in the installation folder: sudo docker compose exec panel edablo admin-link")
    log("=" * 72)


def ensure_ai(cur, doc, tenant_id) -> bool:
    """Switch AI on for the tenant the FIRST time a key is present. Returns True
    when `doc` changed."""
    if doc.get("ai_autoenabled"):
        return False
    from . import ai_key, ai_settings
    if not ai_key.configured():
        return False
    cfg = ai_settings.load(tenant_id)
    if not cfg.get("enabled"):
        cfg["enabled"] = True
        ai_settings.save(tenant_id, cfg)
        log("ANTHROPIC_API_KEY is set: AI switched on for the tenant (Workspace > AI turns it off)")
    doc["ai_autoenabled"] = True
    return True


def _home_tenant_id():
    """The tenant the installation's ADMIN signs in to: the one company, or -- with
    many companies -- the operator's panel."""
    from . import edablo_mode, tenant_manager as tm
    return tm.single_tenant_id() if edablo_mode.is_single() else tm.management_tenant_id()


def new_admin_link() -> int:
    """--admin-link: a fresh one-time set-password link for the tenant's first
    active owner. For the installer whose first link expired unused."""
    from . import tenant_manager as tm, invite_tokens
    tid = _home_tenant_id()
    if not tid:
        log("no tenant yet -- start the installation first")
        return 1
    owners = [u for u in tm.list_tenant_users(tid)
              if u.get("active") and "owner" in tm._parse_roles(u.get("role"))]
    if not owners:
        log("the tenant has no active owner")
        return 1
    u = sorted(owners, key=lambda x: x.get("row_id") or 0)[0]
    table_id, fmap = tm.tenant_users_table(tid)
    token = invite_tokens.create_for_row(u["row_id"], tid, table_id, fmap)
    _print_link(u["email"], tid, token)
    return 0


def new_api_token(name: str, login: str = "", company: str = "") -> int:
    """--api-token: a personal access token (T2357), so an outside program (n8n) works
    with records over the panel's own address, within that person's role. Baserow's own
    tokens need Baserow's port, which the package does not publish. Printed once, like
    the admin link: the terminal is the operator's."""
    from . import personal_tokens, tenant_manager as tm
    # T2401: --company, like --reset-2fa: with many companies the token is for THAT company.
    tid = tm.tenant_for_subdomain(company, include_inactive=True) if company else _home_tenant_id()
    if not tid:
        log(f"there is no company with the address {company!r}" if company
            else "no tenant yet -- start the installation first")
        return 1
    login = (login or _env("EDABLO_ADMIN_EMAIL")).strip().lower()
    try:
        token_id, plaintext = personal_tokens.mint(tid, login, name, "cli:edablo api-token")
    except ValueError as e:
        log(f"no token was made: {e}")
        return 1
    log(f"token {token_id} {name!r} acts as {login}. It is shown only now:")
    print(plaintext, flush=True)
    log("send it as the header  Authorization: Bearer <token>")
    log("revoke it in Workspace > API access")
    return 0


def reset_twofa(login: str, company: str = "") -> int:
    """--reset-2fa: remove one person's second step, when nobody can do it in
    Workspace > Users (the only owner lost the phone and the recovery codes, T2374).
    The password is still needed. `company` = the name in its address, with many
    companies; without it the person is looked up where the administrator signs in."""
    from . import tenant_manager as tm, twofa
    from .audit import log_auth
    login = (login or "").strip().lower()
    tid = tm.tenant_for_subdomain(company, include_inactive=True) if company else _home_tenant_id()
    if not tid:
        log(f"there is no company with the address {company!r}" if company
            else "no tenant yet -- start the installation first")
        return 1
    rec = tm.get_user_record(login, tid)
    if not rec or rec.get("row_id") is None:
        log(f"{login} has no account in {tid!r}")
        return 1
    if not twofa.purge(tid, rec["row_id"]):
        log("the database refused the change; nothing was removed")
        return 1
    log_auth("auth.2fa_reset", login, tid, by="cli:edablo reset-2fa")
    log(f"{login} in {tid!r} signs in with the password only. Set up two-factor sign-in "
        "again in Settings > Account.")
    return 0


# ── entry points ─────────────────────────────────────────────────────────────
def ensure_installation(room=None) -> dict | None:
    """Bring a self-hosted installation up; no-op on our servers. Raises
    BootstrapError with a message an installer can act on."""
    if not cp._self_hosted():
        return None
    if _env("EDABLO_BOOTSTRAP").lower() in ("off", "0", "skip"):
        # For tests and for an operator repairing a database by hand. The app
        # then serves whatever the stored map says -- or nothing, if there is none.
        log("skipped (EDABLO_BOOTSTRAP=off)")
        return None
    bad = check_env()
    if bad:
        raise BootstrapError("a self-hosted installation needs these fixed in .env:\n  - " + "\n  - ".join(bad))
    if "backend.tenant_manager" in sys.modules and cp.source() != "database":
        raise BootstrapError(
            "bootstrap started after backend.tenant_manager was imported: its control-plane ids "
            "are already frozen at zero. Run it first (main.py does; or python3 -m backend.bootstrap).")
    t0 = time.time()
    deadline = t0 + _wait_seconds()
    conn = wait_for_postgres(deadline)
    try:
        cur = conn.cursor()
        cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        doc, get_br, fresh = phase1(conn, deadline)
        # Before the ids are loaded for the app: a migration may add to the map.
        migrated = migrate(conn, doc, get_br, fresh)
        cp.load(force=True)
        cp.assert_ready()
        # T2358: one company or many. The recorded mode outranks .env once it says
        # `multi` (cp._single() reads it), so a switched installation stays switched.
        many = not cp._single()
        if many:
            tenant_id, created = ensure_operator(cur, doc)
        elif room is not None or _env("EDABLO_SETUP").lower() == "browser":
            from . import setup_flow                         # T2594: the owner comes from a page
            tenant_id, created = setup_flow.tenant(cur, room)
        else:
            tenant_id, created = ensure_tenant(cur)
        want = "multi" if many else "single"
        changed = doc.get("mode") != want
        if changed:
            if doc.get("mode") == "multi":
                raise BootstrapError("the installation serves many companies; it cannot go back to one")
            doc["mode"] = want
        if ensure_ai(cur, doc, tenant_id) or changed:
            cp.write_store(cur, doc)
            cp.load(force=True)
        if many and cp._env_single():
            log("note: EDABLO_MODE=single in .env is ignored -- this installation was switched "
                "to many companies. Set EDABLO_MODE=multi to stop seeing this line.")
        if not created and os.environ.get("EDABLO_ADMIN_PASSWORD"):
            log("note: EDABLO_ADMIN_PASSWORD is still in .env. It only creates the first account and is "
                "not used any more: clear that line (EDABLO_ADMIN_PASSWORD=).")
        from .version import APP_VERSION
        what = "operator's panel" if many else "tenant"
        log(f"installation ready: edablo {APP_VERSION}, schema version {migrated['state']['current']}, "
            f"{'many companies' if many else 'one company'}, "
            f"{what} {tenant_id!r}{' (created now)' if created else ''}, {time.time() - t0:.1f}s")
        return {"tenant_id": tenant_id, "created": created, "ids": doc,
                "migrated": migrated["applied"]}
    finally:
        conn.close()        # also releases the advisory lock


def start() -> None:
    """What main.py calls. Same as ensure_installation(), except that a failure
    ends the process with the reason as the LAST lines of the log instead of a
    traceback an installer has to read upwards through."""
    room = None
    try:
        from . import setup_flow
        room = setup_flow.open_setup()          # None unless EDABLO_SETUP=browser (T2594)
        ensure_installation(room)
    except BootstrapError as e:
        log("=" * 72)
        log("edablo DID NOT START.")
        for line in str(e).splitlines():
            log(line)
        log("=" * 72)
        raise SystemExit(1) from None
    finally:
        if room is not None:
            room.close()        # the port belongs to the application from here on


def check() -> int:
    """--check: what a start WOULD find. Writes nothing."""
    if not cp._self_hosted():
        log("not a self-hosted installation: nothing to bootstrap (ids are the built-in defaults)")
        return 0
    for b in check_env():
        log(f"env: {b}")
    try:
        conn = _pg_connect()
    except Exception as e:   # noqa: BLE001 -- the answer --check exists to give
        log(f"Postgres: not reachable ({e})")
        return 1
    try:
        cur = conn.cursor()
        doc = cp.read_store(cur)
        if not doc:
            log("control plane: not created yet (first start will create it)")
            return 0
        usable = map_is_usable(cur, doc)
        log(f"control plane: database {doc.get('app')}, schema v{doc.get('schema_version')}, "
            f"{'all tables present' if usable else 'INCOMPLETE or outdated -- the next start completes it'}")
        if usable:
            cur.execute(f"SELECT count(*) FROM database_table_{cp._int(doc['tables']['tenants'])} WHERE NOT trashed")
            log(f"tenants in the registry: {cur.fetchone()[0]}")
        log(f"mode: {'many companies' if not cp._single() else 'one company'}"
            f" (recorded: {doc.get('mode') or 'not yet'})")
        log(f"AI auto-enabled once: {bool(doc.get('ai_autoenabled'))}")
        from . import migrations
        st = migrations.state(cur, "single")
        log(f"schema version {st['current']} of {st['latest']}"
            + (f"; the next start applies {st['pending']}" if st["pending"] else "")
            + (f"; AHEAD of this version ({st['ahead']}) -- this version will refuse to start"
               if st["ahead"] else ""))
        return 0
    finally:
        conn.close()


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="edablo first-run bootstrap (self-hosted)")
    ap.add_argument("--check", action="store_true", help="report the state, write nothing")
    ap.add_argument("--admin-link", action="store_true",
                    help="print a fresh one-time set-password link for the owner")
    ap.add_argument("--api-token", nargs="+", metavar=("NAME", "E-MAIL"),
                    help="make a personal API token for another program; default person: the owner")
    ap.add_argument("--company", default="", metavar="COMPANY",
                    help="with --api-token: the company (its name in the address) the token is for")
    ap.add_argument("--reset-2fa", nargs="+", metavar=("E-MAIL", "COMPANY"),
                    help="remove the two-factor sign-in of one person (lost phone and recovery codes)")
    ap.add_argument("--designer-token", nargs=argparse.REMAINDER, metavar="...",
                    help="create <name> [e-mail] [--days N] | list | revoke <id>: a token an AI "
                         "assistant builds with, for an owner")
    a = ap.parse_args(argv)
    try:
        if a.check:
            return check()
        ensure_installation()
        if a.admin_link:
            return new_admin_link()
        if a.api_token:
            return new_api_token(*a.api_token[:2], company=a.company)
        if a.reset_2fa:
            return reset_twofa(*a.reset_2fa[:2])
        if a.designer_token is not None:
            from .designer_token_cli import designer_token
            return designer_token(a.designer_token)
        return 0
    except BootstrapError as e:
        log(f"FAILED: {e}")
        return 1


if __name__ == "__main__":
    # setup_flow imports this file a second time, with its own BootstrapError: run THAT copy.
    from backend.bootstrap import main as _main
    sys.exit(_main())
