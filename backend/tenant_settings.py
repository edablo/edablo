# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/tenant_settings.py — per-tenant panel settings (E12 S4 + T65).
# One JSON file per tenant: tenant_settings/settings.json resolved via
# tenant_paths (every tenant -> data volume outside the repo, gitignored runtime
# config like page_configs). Publish copies DEV->LIVE; backup.sh includes the dir
# alongside its siblings.
#
# Keys in settings.json:
#   roles             {slot: {label,active,order[,locked]}}   T65 opaque role
#                            slots: the per-tenant, editable role NAMES (no colour
#                            since T1107) + which of owner+role1..role20 are active.
#                            Slots key by the stable pool id (roles_pool), never by label.
#
# T1568 (the maintainer's call, 2026-09-07): the file used to carry two more keys —
# `raw_data_roles` and `schema_edit_roles`, per-tenant lists of non-owner roles
# granted Raw Data browse / schema edit. The whole branch is gone: the writer
# (save_tenant_settings), the reader of the lists (load_tenant_settings), the keys
# themselves, the OR-arm in the two gates below and the regression test that
# guarded them. It had had no writer since GET/PUT /api/raw/settings was retired,
# so the lists could be set ONLY by hand-editing a tenant's settings.json —
# configuration that could not be configured. T1151 had already moved both gates
# onto the `designer` capability and kept the lists purely as an additive OR, so
# that no tenant carrying a legacy value would lose access the day it shipped.
# Measured before removing that arm: all twelve tenant settings.json files carried
# NEITHER key, so it granted nothing to nobody and the reason for keeping it had no
# subject left. Should choosing roles for Raw Data ever be wanted again, it returns
# as a deliberate feature with a screen — not as dead code that looks like it works.
#
# Owner ALWAYS has full access. Destructive deletes (field/table) are NOT owner-only
# any more: T1151 (the maintainer, 2026-08-26) moved them onto the same schema-edit gate,
# superseding D3/D4 of 2026-06-11. What keeps them recoverable never was a
# permission and did not move — deleting a table still refuses without a recent
# snapshot, deleting a field still goes through Baserow's trash.
#
# Enforcement uses the REAL role (permissions.effective_role) — View-As is a
# UI-only preview and never alters server permissions (E4 semantics).

import os
import json

from .roles_pool import (
    ROLE_POOL, clamp_roles_config, active_slots, default_roles_config,
)
from .atomic_json import write_json_atomic   # T2443
from .tenant_paths import tenant_settings_dir

_ROLES_KEY = "roles"


def _settings_path(tenant_id):
    return os.path.join(tenant_settings_dir(tenant_id), "settings.json")


def _read_raw(tenant_id) -> dict:
    """Whole settings.json as a dict ({} on missing/corrupt). Single low-level
    reader so every higher-level load/save round-trips the full file and never
    drops a sibling key — a save of one key must keep the others."""
    try:
        with open(_settings_path(tenant_id), encoding="utf-8") as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:
        # Unreadable/corrupt file = safe default, never a 500.
        return {}


def _write_raw(tenant_id, data: dict):
    """Persist the whole settings dict atomically (tmp + os.replace)."""
    path = _settings_path(tenant_id)
    write_json_atomic(path, data, ensure_ascii=False, indent=2)


# ── Raw Data / schema-edit gates ────────────────────────────────

def _builder(current) -> bool:
    """T1151 (the maintainer, 2026-08-26): Raw Data is a BUILDER surface, so it tracks the
    `designer` CAPABILITY -- "designer must know what is happening and where
    things come from". owner always; developer implies designer already
    (permissions.capabilities).

    This finishes a migration that was documented as done and never was:
    hooks/useRawAccess.js has claimed since June 2026 that Raw Data "tracks the
    designer capability" and that "the server enforces the same", while the two
    gates below stayed on the pre-capability role lists. On a tenant with an
    empty raw_data_roles -- the default -- a non-owner designer therefore got the
    page rendered and every /api/raw call refused (T1149 found it, T1151 fixes
    it). Local import: permissions imports tenant_settings at module level.

    Enforced on REAL identity -- can_design ignores View-As, and effective_roles
    reads the role off the user record, so an owner previewing a role is still
    the owner here. That is deliberate: this is an access gate, not a preview.
    """
    from .permissions import can_build
    return can_build(current)   # T2416: owner or designer, the one builder gate


def can_browse_raw(current) -> bool:
    """May the caller browse Raw Data? owner OR the `designer` capability
    (T1151), and nothing else since T1568 took the vestigial raw_data_roles
    overlap out of this OR (see the module header for why, and for the
    measurement that made it safe).

    Neither this nor can_edit_schema reads the tenant's settings file any more.
    That is the point of the removal, not a side effect: a hand-edited
    settings.json was the last remaining way to widen either gate, and it was
    not a way anybody was meant to use.

    Deliberately NOT delegated to permissions.can_admin_workspace, which today
    answers the same question: that gate speaks for four Workspace surfaces at
    once (Databases, Snapshots, Automations, Webhooks), and Raw Data has to stay
    able to move without dragging the other three along."""
    return _builder(current)


def can_edit_schema(current) -> bool:
    """May the caller edit the schema (field create/update, formulas, table
    create/rename, AND -- since T1151 -- the destructive deletes)? Same bar as
    can_browse_raw: owner OR `designer`; the legacy schema_edit_roles overlap is
    gone with the rest of that branch (T1568).

    T1151 (the maintainer, 2026-08-26) extends this to deleting fields and tables, which
    were owner-only (D3/D4). I recommended keeping deletes with the owner; the maintainer
    chose full edit, so full edit it is. What did NOT move are the safety
    interlocks, because they are not permissions: deleting a table still refuses
    without a recent snapshot, and deleting a field still goes through Baserow's
    trash (restorable). A capability decides WHO may ask; those decide whether
    the operation is recoverable."""
    return _builder(current)


# ── T65: per-tenant role config (opaque slots: editable label/active/order) ──

def load_tenant_roles(tenant_id) -> dict:
    """Full, clamped per-tenant role config for owner+role1..role20 (missing ->
    starter default). Always returns the complete pool with defaults filled, so
    callers can trust every slot is present. owner is forced active+locked."""
    return clamp_roles_config(_read_raw(tenant_id).get(_ROLES_KEY))


def save_tenant_roles(tenant_id, slots: dict) -> dict:
    """Owner edit of the role config. `slots` is a partial {slot: {label?,
    active?, order?}} patch; each named slot is merged onto the current config
    field-by-field (so a label-only edit keeps the rest), then the whole thing is
    re-clamped (owner stays active+locked, labels sanitised, the full pool
    re-filled). Unknown slot ids / non-dict patches are ignored; so is a `color`
    key (T1107: roles have no colour, and the clamp drops the stored one on the
    next save). Returns the clamped config. Raises ValueError on a non-dict
    payload (router -> 422)."""
    if not isinstance(slots, dict):
        raise ValueError("roles must be an object of {slot: {label,active,order}}")
    cur = load_tenant_roles(tenant_id)
    for slot, patch in slots.items():
        if slot not in ROLE_POOL or not isinstance(patch, dict):
            continue
        base = cur.setdefault(slot, {})
        if "label" in patch:
            base["label"] = patch["label"]
        if "active" in patch and slot != "owner":   # owner never deactivatable
            base["active"] = bool(patch["active"])
        if "order" in patch and slot != "owner":    # owner is pinned first (T879)
            base["order"] = patch["order"]
    clamped = clamp_roles_config(cur)
    raw = _read_raw(tenant_id)
    raw[_ROLES_KEY] = clamped
    _write_raw(tenant_id, raw)
    return clamped


def roles_payload(tenant_id) -> dict:
    """Compact role-config payload for the frontend (rides in /me and /api/roles):
    the full clamped config keyed by slot + the ordered active slot ids. The UI
    reads label/active per slot from `config` and iterates `active` for
    every role picker."""
    cfg = load_tenant_roles(tenant_id)
    return {"config": cfg, "active": active_slots(cfg)}


def seed_tenant_roles(tenant_id) -> dict:
    """Idempotently ensure a starter role config exists for a tenant
    (default_roles_config: owner + role1..role4 active, role5..20 inactive).
    Leaves an existing config untouched. Used by provisioning + the T65 migration.
    Returns the clamped config."""
    raw = _read_raw(tenant_id)
    if not isinstance(raw.get(_ROLES_KEY), dict):
        raw[_ROLES_KEY] = clamp_roles_config(default_roles_config())
        _write_raw(tenant_id, raw)
    return clamp_roles_config(raw.get(_ROLES_KEY))
