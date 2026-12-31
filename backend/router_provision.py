# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_provision.py -- tenant provisioning (E5 Slice 4)
# Owner-gated provisioning of users, plus password change/reset.
#   (T83-S5: POST /api/provision/tenant is GONE with the operator. Tenant creation
#    is POST /api/customers -- router_customers -- which calls the shared
#    _do_provision_tenant core below WITHOUT an owner password.)
#   POST  /api/provision/user      -- add a user to an existing tenant
#   PATCH /api/provision/password  -- self change (verify old) or owner reset (no old)
#
# Writes to the master base go through the admin-JWT REST helper (_br_j), never a
# raw PG UPDATE (E5 decision). Slug-safing and the master-base field ids are
# imported from their single sources (tenant_paths / tenant_manager) so this
# module can never drift from the resolver or the schema. The owner gate uses the
# REAL role (permissions_common.require_owner -> permissions.effective_role) so
# View-As never affects enforcement.

import re
import os
import shutil
import urllib.parse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from .public_errors import upstream_error   # T2513
from .deps import get_current_user
from .attempt_guard import client_ip
from .tenant_auth import revoke_other_sessions, refresh_session_capabilities, refresh_session_roles   # T1787, T63, T1865
from .twofa import purge as _totp_purge   # T2412 p2
from .audit import log_auth, annotate_activity   # T1788; T1966: Users-list activity
from .baserow_client import br_host_headers   # T1347
from .observability.swallow import swallow   # T2159
from . import account_links, security_alerts   # T2286, T2679
from .permissions import validate_role_list
# T1486: the owner gate is ONE function. Eight copies of its two-line body lived
# in this file; T1347 merged the "four routers each kept a private _require_owner"
# case and never reached the ones written inline, which look like ordinary code
# rather than a helper and so were not counted as copies.
from .permissions_common import require_owner, refuse_self_designer_removal   # T1881
from .tenant_paths import (
    tenant_data_root, page_configs_dir, sidebar_config_dir, _safe_tenant, is_tenant_id, DATA_ROOT, NS_DRAFT, NS_LIVE,
)
from .tenant_manager import (
    get_tenant, get_tenant_user, tenant_users_table,
    hash_password, verify_password, invalidate_tenant_cache,
    set_user_secret, set_user_password, delete_user_secret, clear_user_invite,
    list_tenant_users, get_user_record, count_active_owners, has_owner_role, USER_TABLE_FIELD_SPEC,
    IDENTITY_TABLE_NAME,
    is_dev_tenant, list_customers,        # T83-S2 uniqueness (T106 availability moved to subdomain_rules.py)
    tenant_app_ids, tenant_max_databases, app_assigned_tenant,   # T38: multi-base resolvers
    add_extra_app_id, app_is_database,                           # T38-S5: attach a base
    remove_extra_app_id,                                         # T1145: detach a base
    _T_TBL, _T_ID, _T_NAME, _T_APP, _T_ACTIVE, _T_BRANDING, _T_USERS_TBL, _T_WORKSPACE,
    _T_SUBDOMAIN, _T_MAX_DB,                                     # T83-S2: write reachable subdomain + base limit
)
from .baserow_admin import _br_j, _br_job
from .baserow_wait import waiting   # T2517
from .atomic_json import write_json_atomic
from . import admin_audit, base_slots, baserow_identity, clone_access, invite_tokens, provision_limits
from .presence import online_logins                               # T1974: Users-list Online = open tab now
from . import mailer                                             # T35: invite / reset mail via the n8n channel

router = APIRouter(route_class=admin_audit.audited_routes(**admin_audit.PROVISION_ACTS))   # T2443

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MIN_PW = 8

# T106 subdomain rules (host label + reserved names + uniqueness) live in subdomain_rules.py (moved T2286).
from .subdomain_rules import ensure_subdomain_available as _ensure_subdomain_available   # noqa: E402
from .identity_proof import prove_for_capabilities, prove_for_owner, prove_for_owner_account, prove_for_owner_role   # noqa: E402 -- T2674
from .provision_requests import (   # noqa: E402
    ProvisionUserRequest, PasswordChangeRequest, UserRoleRequest, UserEmailRequest, CloneDatabaseRequest,
    UserActiveRequest, UserNameRequest, UserCapabilitiesRequest, UserDeleteRequest, UserAccessRequest,
)

# Baserow REST rows API needs the NUMERIC table id; derive it from the PG table
# name (single source = tenant_manager _T_TBL) -- no new magic number. The user
# identity table is no longer a fixed id here: it is resolved per tenant via
# tenant_users_table() (T54-S3).
_T_TBL_ID = int(_T_TBL.rsplit("_", 1)[1])


def _valid_email(email: str) -> bool:
    return len(e := (email or "").strip()) <= 320 and bool(_EMAIL_RE.match(e))


_br_wait = waiting(lambda *a, **kw: _br_j(*a, **kw))   # T2517: asks again while Baserow is busy


# -- write helpers (admin JWT REST). T1739: no master-workspace app creator -----
def _delete_baserow_app(app_id) -> None:
    """Best-effort rollback of a created app. Never raises."""
    if not isinstance(app_id, int):
        return
    try:
        _br_j(f"/api/applications/{app_id}/", method="DELETE")
    except Exception:
        pass


def _create_tenant_workspace(name: str) -> int:
    """Create a DEDICATED Baserow workspace for a tenant (T53 workspace-per-tenant).
    Each tenant gets its own workspace so a per-user token scoped to that workspace
    can never reach another tenant or the control plane. Returns its id."""
    resp = _br_wait("/api/workspaces/", method="POST", body={"name": name})
    wid = resp.get("id")
    if not isinstance(wid, int):
        raise HTTPException(502, "Baserow workspace create: no id in response")
    return wid


def _create_baserow_app_in(workspace_id: int, name: str) -> int:
    """Create a Baserow database app inside a SPECIFIC workspace. Returns its id."""
    resp = _br_wait(f"/api/applications/workspace/{int(workspace_id)}/", method="POST", body={"name": name, "type": "database"})
    app_id = resp.get("id")
    if not isinstance(app_id, int):
        raise HTTPException(502, "Baserow app create: no id in response")
    return app_id


def _delete_baserow_workspace(workspace_id) -> None:
    """Best-effort rollback of a created workspace. Never raises."""
    if not isinstance(workspace_id, int):
        return
    try:
        _br_j(f"/api/workspaces/{workspace_id}/", method="DELETE")
    except Exception:
        pass


def _add_row(table: str, body: dict) -> int:
    """POST a row to a master-base table; return its row id."""
    resp = _br_wait(f"/api/database/rows/table/{table}/", method="POST", body=body)
    rid = resp.get("id")
    if not isinstance(rid, int):
        raise HTTPException(502, f"Master-base write: no row id ({table})")
    return rid


def _delete_row(table: str, row_id) -> None:
    """Best-effort rollback of a created row. Never raises."""
    if not isinstance(row_id, int):
        return
    try:
        _br_j(f"/api/database/rows/table/{table}/{row_id}/", method="DELETE")
    except Exception:
        pass


def _find_user_row_id(email: str, table_id: int, fmap: dict, tenant_id: str = None):
    """Row id of a user row by exact (lowercased) email in the given identity
    table, or None. Filters on the stable email field id (no user_field_names) so
    it is rename-proof. T54-S3: for the shared 850 fallback (fmap carries a
    'tenant' key) the query is also scoped to tenant_id; a per-tenant table needs
    no such scope (the app IS the tenant)."""
    key = (email or "").strip().lower()
    if not key or not table_id or not fmap or not fmap.get("email"):
        return None
    q = urllib.parse.quote(key, safe="")
    url = (f"/api/database/rows/table/{int(table_id)}/"
           f"?filter__{fmap['email']}__equal={q}&size=1")
    if "tenant" in fmap and tenant_id:
        tq = urllib.parse.quote((tenant_id or "").strip().lower(), safe="")
        url += f"&filter__{fmap['tenant']}__equal={tq}&filter_type=AND"
    resp = _br_wait(url)
    results = resp.get("results") or []
    return results[0].get("id") if results else None


def _create_users_table(app_id: int):
    """Create the per-tenant `users` identity table inside a Baserow app and
    return (table_id, {canonical_name: 'field_<id>'}). The fmap uses the same
    'field_<id>' string keys as tenant_manager._tenant_user_fieldmap (so it drops
    straight into _add_row / _br_j row bodies). Mirrors the one-shot S2a migration
    (scripts/t54_s2a_migrate_users.py); the canonical schema is the single source
    tenant_manager.USER_TABLE_FIELD_SPEC. Raises (502/422) on a Baserow error --
    the caller rolls back the whole app on failure."""
    tbl = _br_wait(f"/api/database/tables/database/{int(app_id)}/", "POST", {"name": IDENTITY_TABLE_NAME}, raise_400_as_422=True)
    new_tid = tbl["id"]
    seed = _br_wait(f"/api/database/fields/table/{new_tid}/")
    prim = next(f for f in seed if f.get("primary"))
    _br_wait(f"/api/database/fields/{prim['id']}/", "PATCH", {"name": "email"})
    for f in seed:                              # drop Baserow's other seed fields
        if f.get("primary"):
            continue
        try:
            _br_wait(f"/api/database/fields/{f['id']}/", "DELETE")
        except Exception:
            pass
    field_map = {"email": f"field_{prim['id']}"}
    for canon, body in USER_TABLE_FIELD_SPEC:
        if canon == "email":
            continue
        b = dict(body); b["name"] = canon
        cf = _br_wait(f"/api/database/fields/table/{new_tid}/", "POST", b, raise_400_as_422=True)
        field_map[canon] = f"field_{cf['id']}"
    # clear Baserow's seed rows so the table starts empty
    rows = _br_wait(f"/api/database/rows/table/{new_tid}/?size=200")
    for row in rows.get("results", []):
        try:
            _br_wait(f"/api/database/rows/table/{new_tid}/{row['id']}/", "DELETE")
        except Exception:
            pass
    return new_tid, field_map


def _seed_tenant_config(tenant_id: str, app_id: int, language: str = "en") -> None:
    """Write a MINIMAL empty config skeleton for a new tenant -- never a copy of
    Northwind (its field ids belong to app 254 and would be dead here). Idempotent.

    T58: a new tenant is namespaced, so seed BOTH draft (owner edits) and live
    (end-users read) with the same empty skeleton -- the owner gets something to
    edit and end-users get a valid page to read immediately, before any publish.
    For Northwind the two namespaces collapse to the one flat dir (harmless)."""
    page_seed = {
        "slug": "default", "name": "Default", "layout": [],
        "view": {"_v": 2, "shared": {"databaseId": app_id}, "views": [],
                 "viewAccess": {"enabledTypes": [], "defaultViewId": None,
                                "allowUserSwitch": False}},
    }
    for ns in (NS_DRAFT, NS_LIVE):
        default_page = os.path.join(page_configs_dir(tenant_id, ns), "default.json")
        if not os.path.exists(default_page):
            write_json_atomic(default_page, page_seed, indent=2)
        full_cfg = os.path.join(sidebar_config_dir(tenant_id, ns), "full_config.json")
        if not os.path.exists(full_cfg):
            write_json_atomic(full_cfg, {"sections": []}, indent=2)
    # T65: seed the starter role config (owner + role1..role4 active with English
    # starter labels Technician/Office/Manager/HR; role5..20 inactive). Idempotent.
    from .tenant_settings import seed_tenant_roles
    seed_tenant_roles(tenant_id)
    # T34: relabel the seeded starter roles into the tenant's UI language. Best-
    # effort — the EN labels above are already valid, so a hiccup must not roll back
    # the tenant, and the owner can rename role labels anytime (labels are data).
    if language in ("pl", "de", "es", "it"):
        try:
            from .tenant_settings import save_tenant_roles
            from .roles_pool import starter_labels
            save_tenant_roles(tenant_id, {slot: {"label": lbl}
                                          for slot, lbl in starter_labels(language).items()})
        except Exception as e:
            print(f"[provision_tenant] role-label localisation deferred for {tenant_id}/{language}: {e}", flush=True)


def _rmtree_quiet(path) -> None:
    """Best-effort rollback of a seeded dir. Hard guard: only ever deletes a
    subdirectory of DATA_ROOT, so the in-repo northwind/backend dir can never be hit."""
    try:
        if not path:
            return
        ap = os.path.abspath(path)
        root = os.path.abspath(DATA_ROOT)
        if ap.startswith(root + os.sep) and os.path.isdir(ap):
            shutil.rmtree(ap)
    except Exception:
        pass


# -- endpoints -----------------------------------------------------------
# T83-S5: the legacy operator endpoint `POST /api/provision/tenant` is REMOVED.
# It was gated by the operator session flag and forwarded `owner_password`, i.e.
# whoever provisioned a tenant could set (and therefore know) its owner's password
# and log in as that customer. Re-gating it to the EDABLO owner would have kept
# exactly that hole with a nicer name, so the endpoint is gone instead.
#
# The ONE way to create a customer is now `POST /api/customers` (router_customers,
# owner-EDABLO-gated), which calls the same `_do_provision_tenant` core WITHOUT a
# password: the customer activates the account through a one-time invite link and
# picks their own password. The core below is unchanged and stays the single
# implementation.


def _do_provision_tenant(*, name, slug, subdomain="", owner_email,
                         owner_password="", owner_name="", branding="",
                         language="en", max_databases=1, created_by=None,
                         existing_app=None, owner_password_hash="",
                         allow_reserved_subdomain=False, mail_lang=None):
    """Shared tenant-provisioning core (T83-S2). Creates the tenant's dedicated
    Baserow workspace + app, seeds its config and its OWN users table, writes the
    registry row (INCLUDING the reachable `subdomain` and the `max_databases`
    limit), seeds the initial owner, and rolls everything back on any failure.

    Credential delivery has two modes, chosen by owner_password:
      * non-empty  -> the hash is stored directly (legacy operator path).
      * empty ("")  -> INVITE FLOW: the owner row gets an unusable random hash +
        must_reset, and a one-time invite token is minted and returned as
        `inviteToken`. The caller (EDABLO owner) never sets or learns the
        customer's password -- the new owner activates through the link. This is
        the T83 privacy boundary; e-mailing the link straight to the customer is S4.

    T2358 (self-hosted, many companies) adds three keyword-only switches, all off
    for every caller that existed before:
      * existing_app=(workspace_id, app_id) -> the tenant is built ON that Baserow
        database instead of a new one. This is how the OPERATOR's panel is made:
        like our own `edablo` tenant it lives on the control-plane database, so
        the registry is a table its owner can open. Nothing of that database is
        ever rolled back -- only the users table this call created.
      * owner_password_hash -> the stored hash of an account the owner ALREADY has
        in this installation (the switch from one company to many: same person,
        same password, no second invitation).
      * allow_reserved_subdomain -> `edablo` is on the reserved list precisely so
        no customer can take it; the operator's panel is the one that may.

    Returns {ok, tenant_id, subdomain, app_id, workspace_id, max_databases,
    owner_email, owner_write_identity, [inviteToken]}.
    """
    slug = _safe_tenant(slug)
    if len(slug) < 2 or not is_tenant_id(slug):
        raise HTTPException(400, "Slug must be >=2 chars of [a-z0-9_-] and start with a letter or a digit")
    name = (name or "").strip()
    if len(name) < 2:
        raise HTTPException(400, "Name must be >=2 chars")
    if not _valid_email(owner_email):
        raise HTTPException(400, "Owner email is not a valid address")
    invite_via_link = not (owner_password or "").strip() and not owner_password_hash
    if (owner_password or "").strip() and len(owner_password) < _MIN_PW:
        raise HTTPException(400, f"Owner password must be >={_MIN_PW} chars")
    try:
        max_databases = max(1, int(max_databases))
    except (TypeError, ValueError):
        max_databases = 1
    # host label the tenant is reachable at; defaults to slug. _safe_tenant keeps
    # it to [a-z0-9_-] so it can never be an unroutable host.
    sub = _safe_tenant(subdomain) if (subdomain or "").strip() else slug
    if allow_reserved_subdomain:
        from .tenant_manager import tenant_for_subdomain as _taken
        if _taken(sub, include_inactive=True):
            raise HTTPException(409, "Subdomain already in use")
    else:
        _ensure_subdomain_available(sub)                        # T106: format + reserved + inactive-inclusive uniqueness
    # Slug (tenant_id) uniqueness INCLUDING suspended tenants (get_tenant is
    # active-only; reusing a suspended slug would duplicate its registry row).
    if any(c["tenant_id"] == slug for c in list_customers()):
        raise HTTPException(409, "Slug already in use")

    owner_email = owner_email.strip().lower()
    owner_name = (owner_name or "").strip() or owner_email.split("@")[0]

    app_id = None
    workspace_id = None
    seeded_root = None
    tenant_row_id = None
    invite_token = None
    users_tid = None
    own_app = existing_app is None      # T2358: only what THIS call created is rolled back

    def _rollback():
        _delete_row(_T_TBL_ID, tenant_row_id); _rmtree_quiet(seeded_root)
        if own_app:
            _delete_baserow_app(app_id); _delete_baserow_workspace(workspace_id)
        elif isinstance(users_tid, int):
            try:
                _br_j(f"/api/database/tables/{users_tid}/", method="DELETE")
            except Exception as e:   # best-effort, like the other rollback steps
                swallow("router_provision.provision_tenant.rollback_users_table", reason=str(e)[:300])
    try:
        # T53: each tenant gets its OWN Baserow workspace, and its app lives inside
        # it -- a per-user token scoped to that workspace is isolated from every
        # other tenant and from the control plane (workspace boundary + token scope).
        if own_app:
            workspace_id = _create_tenant_workspace(name)
            app_id = _create_baserow_app_in(workspace_id, name)
        else:
            workspace_id, app_id = int(existing_app[0]), int(existing_app[1])
        seeded_root = tenant_data_root(slug)        # path known up-front for rollback
        _seed_tenant_config(slug, app_id, language)
        # the tenant's OWN identity table (T54-S3); email is unique PER TENANT, so
        # no global owner-email check -- a fresh tenant starts with zero users.
        users_tid, fmap = _create_users_table(app_id)
        tenant_row_id = _add_row(_T_TBL_ID, {
            _T_ID: slug, _T_NAME: name, _T_APP: app_id,
            _T_ACTIVE: True, _T_BRANDING: (branding or ""),
            _T_USERS_TBL: users_tid,                # register users_table_id
            _T_WORKSPACE: workspace_id,             # T53: the tenant's workspace id
            _T_SUBDOMAIN: sub,                      # T83-S2: make the tenant reachable
            _T_MAX_DB: max_databases,               # T83-S2: base limit (primary incl.)
        })
        # seed the initial owner INTO the tenant's users table (not the shared 850).
        # The password hash goes to the secret store (panel.user_secrets), NOT a
        # column of the in-app users table (which a tenant token could read).
        owner_body = {
            fmap["email"]:  owner_email,
            fmap["role"]:   "owner",
            fmap["name"]:   owner_name,
            fmap["active"]: True,
            # T1739 (the maintainer 2026-09-19, wariant A): FIRST owner gets `designer` SEEDED --
            # owner does NOT imply it, so a fresh tenant opened on "This page doesn't exist."
            fmap["designer"]: True,
        }
        if invite_via_link and fmap.get("must_reset"):
            owner_body[fmap["must_reset"]] = True
        _owner_row_id = _add_row(users_tid, owner_body)
        if invite_via_link:
            # no owner-set password: store an unusable random hash; the owner picks
            # a real one when activating through the one-time invite link.
            import secrets as _secrets
            set_user_secret(slug, _owner_row_id,
                            password_hash=hash_password(_secrets.token_urlsafe(24)))
            invite_token = invite_tokens.create_for_row(_owner_row_id, slug, users_tid, fmap)
        else:
            set_user_secret(slug, _owner_row_id,
                            password_hash=owner_password_hash or hash_password(owner_password))
    except HTTPException:
        _rollback()
        raise
    except Exception as e:
        _rollback()
        raise upstream_error(e, "Provisioning failed, nothing was created", "router_provision.provision_tenant", 500)

    invalidate_tenant_cache()

    # T53-S2: give the owner a native Baserow write identity (account + scoped token).
    # Best-effort -- the tenant + owner row already exist; if this hiccups the
    # write-path lazily provisions the token at first write, so never fail here.
    owner_identity = False
    try:
        baserow_identity.provision_write_identity(slug, owner_email, workspace_id, app_id,
                                                  name=owner_name)
        owner_identity = True
    except Exception as e:   # T2159: the reason reaches GlitchTip, not stdout
        swallow("router_provision.provision_tenant.owner_write_identity", tenant=slug, reason=str(e)[:600])

    security_alerts.tenant_created(slug, owner_email, by=created_by, subdomain=sub)   # T2286
    out = {"ok": True, "tenant_id": slug, "subdomain": sub, "app_id": app_id,
           "workspace_id": workspace_id, "max_databases": max_databases,
           "owner_email": owner_email, "owner_write_identity": owner_identity}
    if invite_token:
        out["inviteToken"] = invite_token
        out["inviteUrl"] = mailer.invite_url(slug, invite_token)   # T1739: registry host
        # T35: mail the link to the new owner (the operator never learns the password);
        # best-effort, inviteToken stays. T2559: inviter's language, not `language`.
        out["emailed"] = mailer.send_invite_email(   # first_owner: an EMPTY tenant, T1752 S6
            slug, owner_email, invite_token, workspace_name=name, first_owner=True, lang=mail_lang)
    return out


# ── owner: attach an additional Baserow base to their own tenant (T38-S5) ──────
class AddDatabaseRequest(BaseModel):
    # connect-existing when app_id is given; otherwise create a new empty base
    # named `name`. Privacy: the owner supplies the id directly -- we never list
    # other tenants' unassigned apps (PROMPT_T38 §8).
    name: str = ""
    app_id: int | None = None


@router.post("/database")
def add_database(req: AddDatabaseRequest, current=Depends(get_current_user)):
    """Owner: attach an additional Baserow base to the CALLER'S OWN tenant --
    either CREATE a new empty base (reuse the provisioning app-creation) or
    CONNECT an existing UNASSIGNED base. Both consume a slot; the server enforces
    max_databases (primary counts as 1) and, for connect, the one-base-one-tenant
    rule (app_assigned_tenant must be None). The users table always stays in the
    primary base -- create/connect never touch identity."""
    require_owner(current)
    tid = current["tenant_id"]
    # slot/limit gate -- single-base tenants (max_databases=1) can never add.
    if len(tenant_app_ids(tid)) >= tenant_max_databases(tid):
        raise HTTPException(403, "Database limit reached for this tenant")

    if req.app_id is not None:
        # connect existing: must be a real database app, not already attached.
        app_id = int(req.app_id)
        if not app_is_database(app_id, baserow_identity.tenant_workspace_id(tid)):  # T2198
            raise HTTPException(404, "No such Baserow database in this workspace")
        if app_assigned_tenant(app_id) is not None:
            raise HTTPException(409, "That base is already attached to a tenant")
        if not base_slots.attach(tid, app_id, tenant_app_ids, tenant_max_databases, add_extra_app_id):
            raise HTTPException(403, "Database limit reached for this tenant")
        return {"ok": True, "mode": "connect", "app_id": app_id}

    # create new: a fresh empty app in the TENANT'S OWN workspace, then register it;
    # roll back the orphan on a failed registry write. T1739: it used to land in
    # BASEROW_WORKSPACE_ID -- outside T53 isolation and the T97 token scope; no
    # workspace of its own -> refuse, like every other write path in the backend.
    name = (req.name or "").strip() or "New database"
    ws_id = baserow_identity.tenant_workspace_id(tid)
    if not ws_id:
        raise HTTPException(400, "This tenant has no Baserow workspace configured.")
    app_id = _create_baserow_app_in(int(ws_id), name)
    try:
        if not base_slots.attach(tid, app_id, tenant_app_ids, tenant_max_databases, add_extra_app_id):
            raise HTTPException(403, "Database limit reached for this tenant")
    except Exception:
        _delete_baserow_app(app_id)
        raise
    return {"ok": True, "mode": "create", "app_id": app_id, "name": name}


# ── owner: duplicate one of their own bases (T30 clone — native Baserow job) ──
@router.post("/database/clone")
def clone_database(req: CloneDatabaseRequest, current=Depends(get_current_user)):
    """Owner: start a WRITABLE clone of one of the CALLER'S OWN bases via
    Baserow's native duplicate-application job (T30 — no manual metadata/data/
    junction copying, the id remap is Baserow's problem). The clone consumes a
    database slot exactly like create/connect, so the limit gates the kick-off
    and is re-checked at attach time. Returns the Baserow job id; the front
    polls /database/clone-status/{job_id} until the clone is attached."""
    require_owner(current)
    tid = current["tenant_id"]
    src = int(req.source_app_id)   # int-ok: a number by the model
    if src not in tenant_app_ids(tid) or not app_is_database(src, baserow_identity.tenant_workspace_id(tid)):
        raise HTTPException(404, "No such base in this tenant")
    provision_limits.refuse_control_base(tid, src)
    if len(tenant_app_ids(tid)) >= tenant_max_databases(tid):
        raise HTTPException(403, "Database limit reached for this tenant")
    provision_limits.CLONES.require(tid, "Too many copies of databases today. Try again tomorrow.")
    job = _br_j(f"/api/applications/{src}/duplicate/async/", method="POST", body={})
    job_id = job.get("id")
    if not isinstance(job_id, int):
        raise HTTPException(502, "Baserow duplicate: no job id in response")
    return {"ok": True, "job_id": job_id, "source_app_id": src}


@router.get("/database/clone-status/{job_id}")
def clone_status(job_id: int, current=Depends(get_current_user)):
    """Poll the duplicate job; on 'finished' attach the new base to the caller's
    tenant. Stateless ownership proof: the job's original_application must be
    one of the CALLER'S OWN bases — polling somebody else's job id can never
    attach anything here. The slot is re-checked at attach (it may have filled
    up while the job ran); a clone that no longer fits is deleted, never left
    orphaned. Idempotent: re-polling a finished, already-attached job returns
    the same success payload."""
    require_owner(current)
    tid = current["tenant_id"]
    j = _br_job(int(job_id))   # T2453: an expired job is a clean 404, not a 502 event
    # T2412: ownership BEFORE any state -- job ids are sequential, and another
    # company's pending/failed job answered with its progress and error text.
    orig = (j.get("original_application") or {}).get("id") if isinstance(j, dict) else None
    if (j or {}).get("type") != "duplicate_application" or orig not in tenant_app_ids(tid):
        raise HTTPException(404, "Not a clone of this tenant's base")
    state = (j.get("state") or "").lower()
    if state == "failed":
        return {"state": "failed",
                "error": j.get("human_readable_error") or "Duplicate failed"}
    if state != "finished":
        return {"state": state or "pending",
                "progress": j.get("progress_percentage") or 0}
    orig = (j.get("original_application") or {}).get("id")
    dup_obj = j.get("duplicated_application") or {}
    dup = dup_obj.get("id")
    if not isinstance(dup, int) or orig not in tenant_app_ids(tid):
        raise HTTPException(404, "Not a clone of this tenant's base")
    if dup in tenant_app_ids(tid):                       # idempotent re-poll
        return {"state": "finished", "app_id": dup, "attached": True,
                "name": dup_obj.get("name") or ""}
    if app_assigned_tenant(dup) is not None:
        raise HTTPException(409, "That base is already attached to a tenant")
    clone_access.prepare(tid, orig, dup, (current.get("session") or {}).get("login"))
    if not base_slots.attach(tid, dup, tenant_app_ids, tenant_max_databases, add_extra_app_id):
        _delete_baserow_app(dup)                         # slot filled meanwhile
        raise HTTPException(403, "Database limit reached — clone discarded")
    return {"state": "finished", "app_id": dup, "attached": True,
            "name": dup_obj.get("name") or ""}


# ── owner: detach one of their own extra bases (T1145) ────────────────────────
class DetachDatabaseRequest(BaseModel):
    app_id: int


@router.post("/database/detach")
def detach_database(req: DetachDatabaseRequest, current=Depends(get_current_user)):
    """Owner: DETACH an additional base from the CALLER'S OWN tenant -- the exact
    inverse of the connect half of POST /database, and the missing counterpart
    T718's checklist assumed existed. Detach removes ONLY the tenant<->app
    association (extra_app_ids); the Baserow app and all its data survive, so the
    base can be re-attached later through the same connect path (it reads as
    unassigned again). Nothing here deletes -- destroying a base is a separate
    decision and has no endpoint on this route.

    Gates: owner only, and the app must be one of THIS tenant's extras. The
    PRIMARY (home) base is refused -- it carries the `users` table, so detaching
    it would strand the tenant without identity; that is enforced in
    remove_extra_app_id() too, so no caller can route around it.

    Freeing the slot is the whole point: tenant_app_ids() shrinks by one, so the
    tenant may add or clone another base right away. Tables of the detached base
    stop resolving immediately (require_table_in_tenant), which is what makes the
    base vanish from the switcher and from global search on the next read --
    same cache-invalidation guarantee as attach."""
    require_owner(current)
    tid = current["tenant_id"]
    app_id = int(req.app_id)
    owned = tenant_app_ids(tid)
    if app_id not in owned:
        raise HTTPException(404, "No such base in this tenant")
    if owned and app_id == owned[0]:
        raise HTTPException(400, "The primary base cannot be detached")
    if not base_slots.in_turn(remove_extra_app_id, tid, app_id):
        raise HTTPException(502, "Failed to detach the base")
    return {"ok": True, "app_id": app_id, "bases": len(tenant_app_ids(tid)),
            "max_databases": tenant_max_databases(tid)}


@router.post("/user")
def provision_user(req: ProvisionUserRequest, current=Depends(get_current_user)):
    require_owner(current)
    actor_tenant = current.get("tenant_id")

    target_tenant = _safe_tenant(req.tenant_id)
    if not get_tenant(target_tenant):
        raise HTTPException(404, "Tenant not found")
    # T54-S3(b): an owner provisions only into their OWN tenant. The operator
    # seeds a tenant + its initial owner via /tenant; it does not add users to
    # other tenants here (cross-tenant access is the separate S4 mechanism).
    if target_tenant != actor_tenant:
        raise HTTPException(403, "Cannot provision users for another tenant")

    roles = validate_role_list(req.roles if req.roles is not None else [req.role])
    if not roles:
        raise HTTPException(400, "Invalid or empty role selection")
    # T65: granting is owner-only (gated above); opaque slots are not a ladder, so
    # there is no "role above your own" to check — owner may grant any valid slot.
    if not _valid_email(req.email):
        raise HTTPException(400, "Email is not a valid address")
    # email is unique PER TENANT now (two tenants may share an email as different
    # people) -> check within this tenant only.
    if get_tenant_user(req.email, target_tenant):
        raise HTTPException(409, "Email already in use")

    tid, fmap = tenant_users_table(target_tenant)
    if not tid or not fmap:
        raise HTTPException(503, "User store unavailable")
    prove_for_owner_role(current, req, roles)   # T2674

    email = req.email.strip().lower()
    provision_limits.require_invite(target_tenant, email)
    name = (req.name or "").strip() or email.split("@")[0]
    # No owner-set password. Store an unusable random hash and flag the account so
    # it can only be activated through the one-time invite link, where the user
    # picks their own password. Email is owner-controlled (bound into the token).
    import secrets as _secrets
    _pwhash = hash_password(_secrets.token_urlsafe(24))   # unusable until the invite sets a real one
    body = {
        fmap["email"]: email,
        fmap["role"]:  ",".join(roles),
        fmap["name"]:  name,
        fmap["active"]: True,
    }
    if fmap.get("must_reset"):
        body[fmap["must_reset"]] = True
    _legacy = "tenant" in fmap
    if _legacy:                                # shared 850 fallback: secrets on the row
        body[fmap["tenant"]] = target_tenant
        body[fmap["password_hash"]] = _pwhash
    # T63 capability flags on create (developer is dev-tenant-only; implies designer)
    _dev_ok = is_dev_tenant(actor_tenant)
    if fmap.get("designer"):
        body[fmap["designer"]] = bool(req.designer) or (bool(req.developer) and _dev_ok)
    if fmap.get("developer"):
        body[fmap["developer"]] = bool(req.developer) and _dev_ok
    account_links.started(current, target_tenant, email); new_row_id = _add_row(tid, body)  # noqa: E702 -- T2679
    if not _legacy:                            # migrated -> hash to the secret store
        set_user_secret(target_tenant, new_row_id, password_hash=_pwhash)
    invalidate_tenant_cache()
    # T2286: a NEW account that starts out privileged is the quiet way to keep a door open.
    security_alerts.role_granted(
        target_tenant, email,
        security_alerts.privileged(roles, body.get(fmap.get("designer")), body.get(fmap.get("developer"))),
        by=(current.get("session") or {}).get("login"), new_user=True)
    token = invite_tokens.create_for_row(new_row_id, target_tenant, tid, fmap)

    # T53-S2: provision this user's native Baserow write identity (account + token
    # scoped to the tenant's app). Best-effort -- the panel user row already exists,
    # so on any hiccup we defer to lazy provisioning at first write rather than fail.
    write_identity = False
    try:
        _t = get_tenant(target_tenant) or {}
        ws_id = baserow_identity.tenant_workspace_id(target_tenant)
        app_id = _t.get("baserow_app_id")
        if ws_id and app_id:
            baserow_identity.provision_write_identity(target_tenant, email, ws_id, app_id, name=name)
            write_identity = True
    except Exception as e:   # T2159: deferred to the first write; the reason reaches GlitchTip
        swallow("router_provision.provision_user.write_identity", tenant=target_tenant, reason=str(e)[:600])

    # T35: mail the link. Best-effort -- inviteToken is returned for copying.
    emailed = mailer.send_invite_email(target_tenant, email, token,
                                       workspace_name=(get_tenant(target_tenant) or {}).get("name", ""), lang=req.lang)

    return {"ok": True, "email": email, "tenant_id": target_tenant,
            "role": roles[-1], "roles": roles, "inviteToken": token,
            "inviteUrl": mailer.invite_url(target_tenant, token),   # T1739: registry host
            "emailed": emailed, "writeIdentity": write_identity, **mailer.mail_off()}


@router.patch("/password")
def change_password(req: PasswordChangeRequest, request: Request, current=Depends(get_current_user)):
    if len(req.new_password or "") < _MIN_PW:
        raise HTTPException(400, f"New password must be >={_MIN_PW} chars")

    actor_tenant = current.get("tenant_id")
    self_email = (current.get("session", {}).get("login") or "").strip().lower()
    target_email = (req.email or "").strip().lower()
    is_self = (not target_email) or (target_email == self_email)

    # T54-S3: resolve the user within the actor's OWN tenant (email is no longer
    # globally unique). Owner-reset is own-tenant only (cross-tenant = S4).
    if is_self:
        from . import public_demo   # T2386: one shared login -- a new password locks out everyone
        public_demo.refuse_for_demo_account(current, "change its password")
        target_email = self_email
        pu = get_tenant_user(target_email, actor_tenant)
        if not pu:
            raise HTTPException(400, "Password change is only available for tenant users")
        from .attempt_guard import password_ok_guarded   # T2412: sign-in's account counter
        if not password_ok_guarded("%s:%s" % (actor_tenant, target_email),
                                   lambda: verify_password(req.old_password, pu["password_hash"])):
            raise HTTPException(403, "Current password is incorrect")
    else:
        require_owner(current)
        pu = get_tenant_user(target_email, actor_tenant)
        if not pu:
            raise HTTPException(404, "User not found")
        prove_for_owner(current, req, pu)   # T2674

    tid, fmap = tenant_users_table(actor_tenant)
    if not tid or not fmap:
        raise HTTPException(503, "User store unavailable")
    row_id = _find_user_row_id(target_email, tid, fmap, actor_tenant)
    if not row_id:
        raise HTTPException(404, "User not found")
    # password hash persists in the secret store (migrated) / its own column
    # (legacy) -- never a token-exposed column of the in-app users table.
    set_user_password(actor_tenant, tid, fmap, row_id, hash_password(req.new_password))
    # T1787 konczy pozostale sesje (tenant_auth.revoke_other_sessions), T1788 zapisuje zdarzenie; `by` tylko przy resecie przez wlasciciela.
    _revoked = revoke_other_sessions(target_email, actor_tenant, cookies=request.cookies if is_self else None)
    log_auth("auth.password_change", target_email, actor_tenant, sessions_revoked=_revoked, by=None if is_self else (current.get("session") or {}).get("login"))
    return {"ok": True, "email": target_email, "sessions_revoked": _revoked, **account_links.after_sign_out(current, actor_tenant, target_email, req.revoke_tokens)}


# -- per-user management endpoints (T13) ---------------------------------
# All reads come from tenant_manager (PG direct, master base); all WRITES go
# through the admin-JWT REST helper (_br_j) -- never raw PG (E5 decision). The
# owner gate uses the REAL role (View-As ignored); tenant-scope mirrors
# provision/user: platform owner (northwind) acts on any tenant, a tenant owner only
# on its own.

def _require_owner_for_user(current, email: str):
    """Owner-gate + own-tenant resolution for a per-user mutation. T54-S3: the
    target is looked up in the ACTOR'S OWN tenant users table (tenant_users_table)
    -- an owner manages only their own tenant; the operator's cross-tenant access
    is the separate S4 mechanism, not this surface. Returns (rec, table_id, fmap)
    so the caller writes straight to the resolved identity table. Raises 403 (not
    owner), 503 (store unavailable) or 404 (no such user in this tenant)."""
    require_owner(current)
    actor_tenant = current.get("tenant_id")
    tid, fmap = tenant_users_table(actor_tenant)
    if not tid or not fmap:
        raise HTTPException(503, "User store unavailable")
    rec = get_user_record(email, actor_tenant)
    if not rec:
        raise HTTPException(404, "User not found")
    return rec, tid, fmap


@router.get("/users")
def list_users(current=Depends(get_current_user)):
    """Owner-only list of the caller's OWN tenant users (no hash). T54-S3(b): the
    operator does not list other tenants' users from this surface -- each owner
    sees only their own tenant. Reads the tenant's own users table."""
    require_owner(current)
    actor_tenant = current.get("tenant_id")
    if not get_tenant(actor_tenant):
        raise HTTPException(404, "Tenant not found")
    users = list_tenant_users(actor_tenant)
    online = online_logins(actor_tenant)   # T1974: open tab now, not a 30-day session
    from .twofa import enabled_row_ids
    twofa_ids = enabled_row_ids(actor_tenant)   # T33: 2FA badge in the owner list
    for u in users:
        u["online"] = u["email"] in online
        u["twofa"] = u.get("row_id") in twofa_ids
    return {"tenant_id": actor_tenant, "users": users, **annotate_activity(users, actor_tenant)}   # T1966


@router.patch("/user/role")
def update_user_role(req: UserRoleRequest, current=Depends(get_current_user)):
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    roles = validate_role_list(req.roles if req.roles is not None else [req.role])
    if not roles:
        raise HTTPException(400, "Invalid or empty role selection")
    # T65: owner-only (gated in _require_owner_for_user); opaque slots have no rank,
    # so no "role above your own" guard — owner may grant any valid slot.
    old_roles = rec.get("roles") or ([rec["role"]] if rec.get("role") else [])
    # self-lockout guard: never strip 'owner' from the only active owner of a tenant
    if rec["active"] and "owner" in old_roles and "owner" not in roles \
            and count_active_owners(rec["tenant_id"]) <= 1:
        raise HTTPException(409, "Cannot demote the last active owner of a tenant")
    if set(roles) == set(old_roles):
        return {"ok": True, "email": rec["email"], "role": roles[-1], "roles": roles}   # no-op
    prove_for_owner_role(current, req, roles, old_roles, rec["email"])   # T2674, T2719
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body={fmap["role"]: ",".join(roles)})
    invalidate_tenant_cache()
    refresh_session_roles(rec["email"], current.get("tenant_id"), roles)   # T1865: _pu snapshot, else roles apply only after re-login
    security_alerts.role_granted(   # T2286: only what this write ADDED
        current.get("tenant_id"), rec["email"],
        security_alerts.privileged(roles) - security_alerts.privileged(old_roles),
        by=(current.get("session") or {}).get("login"))
    return {"ok": True, "email": rec["email"], "role": roles[-1], "roles": roles, **(account_links.lost_building(current, rec["email"]) if "owner" in old_roles and "owner" not in roles and not (get_tenant_user(rec["email"], rec["tenant_id"]) or {}).get("designer") else {})}


@router.patch("/user/capabilities")
def update_user_capabilities(req: UserCapabilitiesRequest, current=Depends(get_current_user)):
    """Owner-only: set the per-user T63 capability flags (designer/developer) on a
    user in the owner's OWN tenant. developer implies designer (stored so the
    toggle state stays consistent). Owner implies NO capability (T63), so owners use it too."""
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    # T63: the developer capability exists ONLY in the dev/operator tenant — a
    # customer tenant can never store developer=true (frontend hides it too).
    developer = bool(req.developer) and is_dev_tenant(current.get("tenant_id"))
    designer  = bool(req.designer) or developer        # developer implies designer
    refuse_self_designer_removal(current, rec["email"], designer)   # T1881
    prove_for_capabilities(current, req, rec, designer, developer)   # T2713
    body = {}
    if fmap.get("designer"):
        body[fmap["designer"]] = designer
    if fmap.get("developer"):
        body[fmap["developer"]] = developer
    if not body:
        raise HTTPException(503, "Capability columns unavailable on this users table")
    # T2286: the flags as they stand BEFORE this write (get_user_record carries none),
    # so the alert below names only what the write added.
    _before = get_tenant_user(rec["email"], current.get("tenant_id")) or {}
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body=body)
    invalidate_tenant_cache()
    # T63: capability flags are cached in the session snapshot (_pu) at login, which
    # /me reads -- refresh the edited user's live session(s) so a self-grant (owner
    # enabling their own Designer/Developer) takes effect WITHOUT re-login; the
    # frontend refreshUser() after a self-edit then surfaces the new mode pill.
    refresh_session_capabilities(rec["email"], current.get("tenant_id"), designer, developer)
    security_alerts.role_granted(   # T2286: only what this write ADDED
        current.get("tenant_id"), rec["email"],
        security_alerts.privileged((), designer, developer)
        - security_alerts.privileged((), _before.get("designer"), _before.get("developer")),
        by=(current.get("session") or {}).get("login"))
    return {"ok": True, "email": rec["email"], "designer": designer, "developer": developer, **({} if designer or has_owner_role(rec) else account_links.lost_building(current, rec["email"]))}


@router.patch("/user/email")
def update_user_email(req: UserEmailRequest, current=Depends(get_current_user)):
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    new_email = (req.new_email or "").strip().lower()
    if not _valid_email(new_email):
        raise HTTPException(400, "Email is not a valid address")
    if new_email == rec["email"]:
        return {"ok": True, "email": new_email, "requires_relogin": False}   # no-op
    # collision against ANY user in this tenant (active or inactive) but this row
    clash = _find_user_row_id(new_email, tid, fmap, rec["tenant_id"])
    if clash and clash != rec["row_id"]:
        raise HTTPException(409, "Email already in use")
    prove_for_owner(current, req, rec)   # T2674
    # T2674: a link belongs to the address it was sent to. Before the write, so a failure
    # changes nothing; and after it, for a link asked for in between.
    clear_user_invite(rec["tenant_id"], tid, fmap, rec["row_id"])
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body={fmap["email"]: new_email})
    invalidate_tenant_cache()   # T2412 p2: the old login's sessions are revoked, not just said to be
    revoked = revoke_other_sessions(rec["email"], rec["tenant_id"]); account_links.renamed(current, rec["tenant_id"], rec["email"], new_email)  # noqa: E702
    clear_user_invite(rec["tenant_id"], tid, fmap, rec["row_id"])
    return {"ok": True, "email": new_email, "requires_relogin": True, "sessions_revoked": revoked}


@router.patch("/user/active")
def update_user_active(req: UserActiveRequest, current=Depends(get_current_user)):
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    new_active = bool(req.active)
    # self-lockout guard: never deactivate the only active owner of a tenant
    if rec["active"] and not new_active and has_owner_role(rec) \
            and count_active_owners(rec["tenant_id"]) <= 1:
        raise HTTPException(409, "Cannot deactivate the last active owner of a tenant")
    if new_active == rec["active"]:
        return {"ok": True, "email": rec["email"], "active": new_active}   # no-op
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body={fmap["active"]: new_active})
    invalidate_tenant_cache()
    # If deactivating: kill all live sessions for this user immediately so they
    # get 401 on their next request instead of finishing their current session TTL.
    # T1787: ta sama droga co przy zmianie hasla (mechanika w revoke_other_sessions).
    # Bylo tu WLASNE przeszukanie `_auth.SESSIONS`, czyli pamieci JEDNEGO procesu --
    # sesja z drugiego kanalu przezywala dezaktywacje -- i bez zakresu tenanta.
    _revoked = 0
    if not new_active:
        _revoked = revoke_other_sessions(rec["email"], rec["tenant_id"])
    return {"ok": True, "email": rec["email"], "active": new_active,
            "sessions_revoked": _revoked, **({} if new_active else account_links.lost_building(current, rec["email"]))}


@router.patch("/user/name")
def update_user_name(req: UserNameRequest, current=Depends(get_current_user)):
    """Owner: set a user's display name on their tenant identity row."""
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    name = (req.name or "").strip()
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body={fmap["name"]: name})
    invalidate_tenant_cache()
    return {"ok": True, "email": rec["email"], "name": name}


@router.post("/user/avatar")
# T299b: sync `def` (threadpool) -- the Baserow upload (requests, timeout=60)
# and the identity-row PATCH ran ON the event loop. Multipart fields become
# explicit Form/File params (sync handlers cannot await request.form()).
def set_user_avatar(email: str = Form(""), file: UploadFile = File(None),
                    current=Depends(get_current_user)):
    """Owner: set a user's avatar. Uploads to Baserow user-files and attaches the
    file to the user's tenant identity row. Multipart: email + file
    (<=2 MB, png/jpg/webp/gif). Served afterwards via the /api/file proxy."""
    email = str(email or "").strip().lower()
    rec, tid, fmap = _require_owner_for_user(current, email)
    if not fmap.get("avatar"):
        raise HTTPException(422, "This tenant's user table has no avatar field")
    if file is None:
        raise HTTPException(400, "No file provided")
    from .router_auth import read_avatar_upload   # T2412: the T2399 cap + byte sniff
    data, ct, ext = read_avatar_upload(file, current)
    import requests as _requests
    from .router_baserow import _br_internal_url, BASEROW_TOKEN
    try:
        up = _requests.post(
            f"{_br_internal_url()}/api/user-files/upload-file/",
            headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}"),   # T1347
            files={"file": (f"avatar{ext}", data, ct)},
            timeout=60,
        )
    except Exception as e:
        raise upstream_error(e, "The picture could not be uploaded", "router_provision.avatar")
    if not up.ok:
        raise HTTPException(502, f"Baserow upload error {up.status_code}")
    fname = up.json().get("name")
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body={fmap["avatar"]: [{"name": fname}]})
    invalidate_tenant_cache()
    from urllib.parse import quote as _q
    from .file_tokens import sig_query as _sig_q   # T137 S1
    return {"ok": True, "email": rec["email"],
            "avatarUrl": f"/api/file?name={_q(fname)}&inline=true&mime_type={_q(ct)}"
                         + _sig_q(fname, current.get("tenant_id"))}


@router.delete("/user/avatar")
def clear_user_avatar(req: UserDeleteRequest, current=Depends(get_current_user)):
    """Owner: remove a user's avatar (revert to initials). Clears the avatar
    file field on the user's tenant identity row. Idempotent — clearing an
    already-empty field is a harmless no-op PATCH."""
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    if not fmap.get("avatar"):
        raise HTTPException(422, "This tenant's user table has no avatar field")
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/",
          method="PATCH", body={fmap["avatar"]: []})
    invalidate_tenant_cache()
    return {"ok": True, "email": rec["email"]}


@router.post("/user/new-invite")
def new_invite(req: UserAccessRequest, current=Depends(get_current_user)):
    """Owner: mint a fresh invite token for an existing user without touching
    the must_reset flag. Use when the previous link expired before activation.
    T35: the link is also mailed to the user (best-effort; the token is still
    returned so the owner can copy the link if delivery failed)."""
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    prove_for_owner_account(current, req, rec)   # T2674
    provision_limits.require_invite(rec["tenant_id"], rec["email"])
    token = invite_tokens.create_for_row(rec["row_id"], rec["tenant_id"], tid, fmap)
    emailed = mailer.send_invite_email(
        rec["tenant_id"], rec["email"], token,
        workspace_name=(get_tenant(rec["tenant_id"]) or {}).get("name", ""), lang=req.lang)
    return {"ok": True, "email": rec["email"], "inviteToken": token, "emailed": emailed, **mailer.mail_off(),
            "inviteUrl": mailer.invite_url(rec["tenant_id"], token)}   # T1739: registry host, not the caller's


@router.post("/user/2fa-reset")
def reset_user_twofa(req: UserAccessRequest, request: Request, current=Depends(get_current_user)):
    """Owner: clear a user's two-factor authentication (lost phone / lost
    recovery codes). The user signs in with password only afterwards and can
    re-enroll from their Account screen. T33."""
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    prove_for_owner_account(current, req, rec)   # T2674
    _totp_purge(rec["tenant_id"], rec["row_id"])
    security_alerts.twofa_off(rec["tenant_id"], rec["email"], ip=client_ip(request),
                              by=(current.get("session") or {}).get("login"))
    return {"ok": True, "email": rec["email"]}


@router.delete("/user")
def delete_user(req: UserDeleteRequest, current=Depends(get_current_user)):
    """Owner: permanently delete a user row from their tenant identity table.
    Blocked if the target is the last active owner of their tenant (self-lockout
    guard)."""
    rec, tid, fmap = _require_owner_for_user(current, req.email)
    if rec["active"] and has_owner_role(rec) \
            and count_active_owners(rec["tenant_id"]) <= 1:
        raise HTTPException(409, "Cannot delete the last active owner of a tenant")
    _br_j(f"/api/database/rows/table/{tid}/{rec['row_id']}/", method="DELETE")
    delete_user_secret(rec["tenant_id"], rec["row_id"]); _totp_purge(rec["tenant_id"], rec["row_id"])  # noqa: E702 -- credentials + 2FA (T2412 p2)
    invalidate_tenant_cache(); account_links.ended(current, rec["tenant_id"], rec["email"])  # noqa: E702 -- sessions (T2412 p2/T2441), tokens + chats (T2679)
    return {"ok": True, "email": rec["email"], "sessions_revoked": revoke_other_sessions(rec["email"], rec["tenant_id"]), **account_links.lost_building(current, rec["email"])}
