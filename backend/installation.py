# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/installation.py -- T2358 (epic T719): a self-hosted installation that serves
# MANY companies, and the switch from one company to many.
#
# WHAT "MANY COMPANIES" IS MADE OF. Exactly what our own platform is made of, built by
# the installation itself instead of by hand:
#
#   * the OPERATOR's panel -- a tenant with the subdomain `edablo`, living on the
#     control-plane database (so the registry of companies is a table its owner can
#     open), whose owner gets the Customers area. `tenant_manager.is_management_tenant`
#     recognises it by that subdomain, on our servers and here alike;
#   * every company -- an ordinary tenant with its own Baserow workspace and
#     database, made by Customers > Add customer (`POST /api/customers`), reachable
#     at <subdomain>.<EDABLO_DOMAIN>.
#
# Every address of the installation that is NOT a company's subdomain is the
# operator's panel (tenant_context.tenant_id_from_host).
#
# THE SWITCH FROM ONE COMPANY TO MANY changes three things and nothing else:
#   1. the operator's panel is created, owned by the person who owns the company
#      (same e-mail, same password -- the stored hash is copied, never the password --
#      and the same two-factor sign-in and 2FA rule, T2675);
#   2. the mode recorded in the installation's database becomes `multi`
#      (control_plane document, key `mode`), which outranks EDABLO_MODE=single in .env;
#   3. from then on the company answers only at <its subdomain>.<EDABLO_DOMAIN>.
# The company's database, users, pages, files and settings are not touched: its
# registry row is not rewritten at all. Before step 1 the panel copies the whole
# database to the data volume (T2361, installation_dump.py) and writes a small
# restore point of everything the switch touches (`state/installation/`). No copy,
# no switch. A backup of files, pages and .env as well stays the job of backup.sh,
# which runs on the host: the screen and the README recommend it.
#
# There is no switch back. Many companies cannot be folded into one.
#
# IMPORT RULE (the same as bootstrap.py's phase 2): everything that reaches
# tenant_manager is imported inside the functions, after the control-plane ids are
# loaded.
from __future__ import annotations

import os
import time

from . import control_plane as cp
from . import installation_dump

OPERATOR_SLUG = "edablo"          # tenant_manager.is_management_tenant reads this subdomain
OPERATOR_NAME_DEFAULT = "edablo operator"


class InstallationError(RuntimeError):
    """The step cannot be done; the message says why, for the person who asked."""


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or "").strip() or default


def root_domain() -> str:
    from .tenant_context import root_domain as _rd
    return _rd()


def _registry() -> dict:
    from . import tenant_manager as tm
    tm.invalidate_tenant_cache()
    return tm._load_tenants()


def operator_tenant_id(include_inactive: bool = True) -> str | None:
    """The operator's panel, read from the registry by its subdomain. Unlike
    tenant_manager.management_tenant_id it answers in `single` too: the switch has
    to see a panel left behind by an attempt that died half-way."""
    for tid, t in _registry().items():
        if (t.get("subdomain") or "").strip().lower() == OPERATOR_SLUG and (
                include_inactive or t.get("active")):
            return tid
    return None


def create_operator_tenant(*, owner_email, owner_password="", owner_password_hash="",
                           owner_name="", name="", language="en", created_by="first-run bootstrap"):
    """The operator's panel, on the control-plane database. -> _do_provision_tenant's
    answer. Raises fastapi.HTTPException like the core it calls."""
    from .router_provision import _do_provision_tenant
    return _do_provision_tenant(
        name=name or _env("EDABLO_OPERATOR_NAME", OPERATOR_NAME_DEFAULT),
        slug=OPERATOR_SLUG, subdomain=OPERATOR_SLUG,
        owner_email=owner_email, owner_password=owner_password,
        owner_password_hash=owner_password_hash, owner_name=owner_name,
        language=language, max_databases=1, created_by=created_by,
        existing_app=(cp.workspace_id(), cp.app_id()), allow_reserved_subdomain=True)


# ── restore point ────────────────────────────────────────────────────────────
def _restore_point_dir() -> str:
    # The image keeps installation state in /data/state (EDABLO_STATE_DIR), next to
    # the tenants' folders and inside the same backed-up volume.
    state = _env("EDABLO_STATE_DIR")
    if state:
        return os.path.join(state, "installation")
    from .tenant_paths import DATA_ROOT
    return os.path.join(DATA_ROOT, "_installation")


def write_restore_point(cur, doc: dict, reason: str) -> str:
    """Everything the switch is about to touch, as it is NOW: the control-plane
    document and every registry row. One JSON file on the data volume; its path is
    returned (and logged by the caller). Raises OSError when it cannot be written --
    the switch then does not start."""
    cur.execute(f"SELECT row_to_json(t) FROM {cp.table('tenants')} t WHERE NOT trashed ORDER BY id")
    rows = [r[0] for r in cur.fetchall()]
    d = _restore_point_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, time.strftime("before-%Y%m%d-%H%M%S-") + reason + ".json")
    from .atomic_json import write_json_atomic
    write_json_atomic(path, {
        "written_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "reason": reason,
        "what": "control-plane document and tenant registry rows as they were before the step",
        "control_plane": doc, "registry_table": cp.table("tenants"), "registry_rows": rows,
    }, indent=2, mode=0o600)   # T2430: born 0600 -- the chmod below used to leave a 0644 window
    os.chmod(path, 0o600)     # registry rows: for the administrator of the volume only (also an existing file)
    return path


def renew_operator_account(owner: dict, op: str, log=print) -> None:
    """T2680: a switch that stopped half-way has made the operator's account already, for
    the owner and the password of that day. The repeated switch brings it to the owner of
    today and closes any other account. Repeatable; a failed write stops the switch."""
    from . import baserow_admin, tenant_manager as tm, tenant_users as tu
    accounts = sorted(tm.list_tenant_users(op), key=lambda u: u.get("row_id") or 0)
    if not accounts:
        return      # carry_sign_in_rules stops the switch and says it
    email = (owner.get("email") or "").strip().lower()
    mine = next((u for u in accounts if u.get("email") == email), accounts[0])
    try:
        table_id, fmap = tu.tenant_users_table(op)

        def write(row_id, values):
            baserow_admin._br_j(f"/api/database/rows/table/{int(table_id)}/{int(row_id)}/", "PATCH",
                                {fmap[k]: v for k, v in values.items() if fmap.get(k)})

        for u in accounts:
            if u is not mine and u.get("active"):
                write(u["row_id"], {"active": False})
                tu.delete_user_secret(op, u["row_id"])
                log(f"an earlier account of the operator's panel is closed: {u.get('email')}")
        values = {"email": email, "name": owner.get("name") or email.split("@")[0], "active": True}
        if "owner" not in tm._parse_roles(mine.get("role")):
            values["role"] = "owner"
        write(mine["row_id"], values)
        if owner.get("password_hash"):
            tu.set_user_password(op, table_id, fmap, mine["row_id"], owner["password_hash"])
    except Exception as e:   # noqa: BLE001 -- whatever it was, the switch must not go on
        raise InstallationError("the operator's account could not be brought up to date; "
                                "repeat the switch") from e


def carry_sign_in_rules(company: str, op: str, log=print) -> None:
    """T2675: the owners of the operator's panel sign in there the way they do at the
    company: with the same authenticator, under the same 2FA rule. Whoever the rule names
    and has no authenticator sets one up at the first sign-in (twofa_policy.enforce).
    Repeatable; anything that cannot be read or written stops the switch."""
    from . import tenant_manager as tm, twofa, twofa_policy
    owners = [u for u in tm.list_tenant_users(op) if "owner" in tm._parse_roles(u.get("role"))]
    at_company = {(u.get("email") or "").strip().lower(): u for u in tm.list_tenant_users(company)}
    if not owners or not at_company:
        raise InstallationError("the accounts could not be read, so the operator's panel has no "
                                "sign-in rules yet; repeat the switch")
    try:
        kinds = twofa_policy.stored_kinds(company)
        if kinds != twofa_policy.stored_kinds(op):
            twofa_policy.set_required_kinds(op, kinds, "switch to many companies")
        for u in owners:
            same = at_company.get((u.get("email") or "").strip().lower())
            if same and twofa.copy_account(company, same["row_id"], op, u["row_id"]):
                log("the operator's panel asks for the same two-factor code as the company")
    except Exception as e:   # noqa: BLE001 -- whatever it was, the switch must not go on
        raise InstallationError("the two-factor sign-in could not be carried over to the operator's "
                                "panel; repeat the switch") from e


# ── the switch ───────────────────────────────────────────────────────────────
def company_of_single() -> tuple[str, dict] | tuple[None, None]:
    """(tenant_id, registry record) of THE company of a one-company installation."""
    reg = _registry()
    best = None
    for tid, t in reg.items():
        if (t.get("subdomain") or "").strip().lower() == OPERATOR_SLUG:
            continue
        rank = (0 if t.get("active") else 1, t.get("_row_id") or 0)
        if best is None or rank < best[0]:
            best = (rank, tid)
    return (best[1], reg[best[1]]) if best else (None, None)


def _first_owner(tenant_id: str) -> dict | None:
    from . import tenant_manager as tm
    owners = [u for u in tm.list_tenant_users(tenant_id)
              if u.get("active") and "owner" in tm._parse_roles(u.get("role"))]
    return sorted(owners, key=lambda x: x.get("row_id") or 0)[0] if owners else None


def switch_to_multi(cur, *, actor_email: str = "", subdomain: str = "", log=print,
                    progress=None) -> dict:
    """One company -> many. `cur` is an autocommit cursor on the installation's
    database. Idempotent: an attempt that died after creating the operator's panel
    is finished by the next call, and a call on an installation that already
    serves many companies changes nothing. `subdomain` gives the company a new
    address label (its id, data and files stay); empty keeps the one it has.
    `progress(phase, done, total, bytes)` reports the database copy and the change.
    -> {switched, operator_tenant, company, company_subdomain, database_copy,
    restore_point, owner_email}"""
    if not cp._self_hosted():
        raise InstallationError("this is not a self-hosted installation")
    doc = cp.read_store(cur) or {}
    if not doc:
        raise InstallationError("the installation has not finished its first start")
    op = operator_tenant_id()
    company, rec = company_of_single()
    if doc.get("mode") == "multi" and op:
        return {"switched": False, "operator_tenant": op, "company": company,
                "company_subdomain": (rec or {}).get("subdomain") or "",
                "database_copy": None, "restore_point": None, "owner_email": ""}
    if not company:
        raise InstallationError("there is no company to carry over; start the installation "
                                "with EDABLO_MODE=multi instead")
    from . import tenant_manager as tm
    current_sub = (rec.get("subdomain") or "").strip().lower()
    new_sub = (subdomain or "").strip().lower() or current_sub
    if not new_sub:
        raise InstallationError(f"the company {company!r} has no subdomain in the registry, so it "
                                "would be unreachable after the switch; give it one")
    if new_sub != current_sub:
        from fastapi import HTTPException
        from .subdomain_rules import ensure_subdomain_available
        try:
            ensure_subdomain_available(new_sub)
        except HTTPException as e:
            raise InstallationError(f"{new_sub!r} cannot be the company's address: {e.detail}") from e
    owner = None
    if actor_email:
        owner = tm.get_tenant_user(actor_email, company)
        if not owner or "owner" not in tm._parse_roles(owner.get("role")):
            raise InstallationError("only an owner of the company can switch the installation")
    else:
        first = _first_owner(company)
        owner = tm.get_tenant_user(first["email"], company) if first else None
    if not owner:
        raise InstallationError("the company has no active owner to make the operator")

    # Everything above only looked. From here on the order matters: copy, then change.
    try:
        database_copy = installation_dump.write_dump(
            cur, log=log,
            progress=(lambda d, t, b: progress("copy", d, t, b)) if progress else None)
    except installation_dump.DumpError as e:
        raise InstallationError(f"the database could not be copied first, so nothing was "
                                f"changed: {e}") from e
    if progress:
        progress("switch", 0, 0, 0)
    restore_point = write_restore_point(cur, doc, "switch-to-many-companies")
    log(f"restore point written: {restore_point}")
    if not op:
        from fastapi import HTTPException
        try:
            out = create_operator_tenant(
                owner_email=owner["email"], owner_password_hash=owner.get("password_hash") or "",
                owner_name=owner.get("name") or "",
                language=_env("EDABLO_LANGUAGE", "en").lower(),
                created_by=actor_email or "switch to many companies")
        except HTTPException as e:
            raise InstallationError(f"creating the operator's panel failed: {e.detail}") from e
        op = out["tenant_id"]
        log(f"operator's panel created (tenant {op!r}, owner {owner['email']})")
    else:
        renew_operator_account(owner, op, log)
    tm.invalidate_tenant_cache()
    carry_sign_in_rules(company, op, log)
    if new_sub != current_sub:
        if not tm.set_subdomain(company, new_sub):
            raise InstallationError(f"could not give the company the address {new_sub!r}; the "
                                    "installation still serves one company and the switch "
                                    "can be repeated")
        log(f"the company's address label: {current_sub or '(none)'} -> {new_sub}")
    doc["mode"] = "multi"
    doc["switched_to_multi_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    cp.write_store(cur, doc)
    cp.load(force=True)
    tm.invalidate_tenant_cache()
    log(f"the installation now serves many companies; {company!r} is the first one, at "
        f"{new_sub}.{root_domain()}")
    return {"switched": True, "operator_tenant": op, "company": company,
            "company_subdomain": new_sub, "database_copy": database_copy,
            "restore_point": restore_point, "owner_email": owner["email"]}


# ── what Settings > About shows ──────────────────────────────────────────────
def describe(tenant_id: str) -> dict:
    """The installation as its owner needs to see it. No secrets, no other
    company's data: mode, the domain companies live under, and -- in a one-company
    installation -- where things will be after a switch."""
    from . import edablo_mode, mailer, tenant_manager as tm
    mode = edablo_mode.mode()
    dom = root_domain()
    t = tm.get_tenant(tenant_id) or {}
    out = {"self_hosted": True, "mode": mode, "domain": dom,
           "domain_configured": bool(_env("PANEL_ROOT_DOMAIN") or _env("EDABLO_DOMAIN")),
           "is_operator": tm.is_management_tenant(tenant_id)}
    if mode == edablo_mode.SINGLE:
        sub = (t.get("subdomain") or "").strip().lower()
        public = _env("EDABLO_PUBLIC_URL").rstrip("/")
        scheme, port = "https", ""
        if public:
            from urllib.parse import urlparse
            u = urlparse(public)
            scheme, port = (u.scheme or "https"), (f":{u.port}" if u.port else "")
        out.update({"can_switch": True, "company_name": t.get("name") or tenant_id,
                    "company_subdomain": sub,
                    # "{name}" is where the screen puts the label the owner types
                    "company_address_template": f"{scheme}://{{name}}.{dom}{port}",
                    "company_address_after": f"{scheme}://{sub}.{dom}{port}" if sub else "",
                    "operator_address_after": public or f"{scheme}://{dom}{port}"})
    else:
        out["companies"] = max(0, len(tm.list_customers()) - 1)
        out["operator_address"] = mailer.panel_base_url(tm.management_tenant_id() or "")
    return out


def require_admin(current) -> None:
    """Gate for what belongs to the INSTALLATION (its .env, its mode): the owner of
    the one company, or -- with many companies -- the owner of the operator's panel.
    A company's owner gets 404 there: the surface does not exist for them."""
    from fastapi import HTTPException
    from . import edablo_mode, tenant_manager as tm
    from .permissions_common import require_owner
    require_owner(current)
    if not edablo_mode.is_single() and not tm.is_management_tenant(current.get("tenant_id")):
        raise HTTPException(status_code=404, detail="Not available in this installation")
