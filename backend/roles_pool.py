# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/roles_pool.py — T65 opaque role slots (global structural pool).
#
# Roles are no longer semantic names. The code / storage / permission layer rides
# on STABLE OPAQUE IDs; the human-facing name is a separate, per-tenant, editable
# string (DATA, stored in tenant_settings under the "roles" key), never code.
# This module is that structural pool — the single source of truth for "which
# role IDs are structurally valid" plus their canonical (cosmetic) order.
#
#   ROLE_POOL = ["owner", "role1", ..., "role20"]
#
#   owner          reserved god-mode: always active, never deactivatable; its
#                  power is hard-coded (permissions.py + capability gates). Only
#                  its label is per-tenant data.
#   role1..role20  business slots. Empty by default; a tenant activates + names
#                  only the ones it needs. Bumping POOL_SIZE later = one line here.
#
# Validation/clamp is by POOL MEMBERSHIP (global + simple), NOT by the per-tenant
# active set: the active set is a DISPLAY filter + what an owner may GRANT, never
# a structural-validity check. Configs key roles by the stable slot id (role1…),
# never by the editable label — the same rename-safety as field_XXXX.
#
# Pure module: zero heavy deps, no env read, so it imports cleanly in headless
# tests too (unlike config.py, which needs the runtime environment).

POOL_SIZE = 20
OWNER = "owner"
BUSINESS_SLOTS = [f"role{i}" for i in range(1, POOL_SIZE + 1)]
ROLE_POOL = [OWNER] + BUSINESS_SLOTS

# Canonical lookup for the STRUCTURAL order: owner first, role1..role20 by slot
# index. This is NOT a privilege ladder — opaque slots have no inherent rank —
# and it is NOT the owner-editable display order either (that is the per-tenant
# "order" key, T879, consumed only by active_slots()). pool_index() feeds
# permissions.representative_role() and the field/layout role sorts, so it must
# stay tenant-independent: rewiring it to a tenant preference would change what
# the backend computes, not just what the UI shows.
_INDEX = {r: i for i, r in enumerate(ROLE_POOL)}


def is_pool_role(role) -> bool:
    """True iff `role` is a structurally valid pool id (owner or role1..roleN)."""
    return isinstance(role, str) and role in _INDEX


def pool_index(role) -> int:
    """Canonical sort key (owner=0, role1=1, …). Unknown -> len(pool) so a stray
    value sorts last instead of crashing a sort. Cosmetic ordering only."""
    return _INDEX.get(role, len(ROLE_POOL))


# -- default seed (per-tenant config is editable DATA; this is the template) ----
# role1..role4 ship as a usable starter set (the Northwind migration maps
# technik->role1, biuro->role2, manager->role3, hr->role4); role5..role20 ship
# inactive, ready to be activated + named.
_DEFAULT_LABELS = {
    "owner":  "Owner",
    "role1":  "Technician",
    "role2":  "Office",
    "role3":  "Manager",
    "role4":  "HR",
}

# T34: starter labels per UI language. EN is the canonical source above; the rest
# let a tenant be SEEDED in its own language at provisioning. Only the slots that
# ship active (owner + role1..role4) need a translation; inactive slots seed empty
# regardless. The labels are editable per-tenant DATA afterwards — this only sets
# the initial seed. Unknown languages fall back to EN.
_STARTER_LABELS_BY_LANG = {
    "en": _DEFAULT_LABELS,
    "pl": {"owner": "Właściciel",   "role1": "Technik",   "role2": "Biuro",   "role3": "Kierownik", "role4": "Kadry"},
    "de": {"owner": "Inhaber",      "role1": "Techniker", "role2": "Büro",    "role3": "Manager",   "role4": "Personal"},
    "es": {"owner": "Propietario",  "role1": "Técnico",   "role2": "Oficina", "role3": "Gerente",   "role4": "RR. HH."},
    "it": {"owner": "Proprietario", "role1": "Tecnico",   "role2": "Ufficio", "role3": "Manager",   "role4": "Risorse umane"},
}


def starter_labels(lang: str) -> dict:
    """{slot: label} for the slots that ship active (owner + role1..role4) in the
    given UI language — for seeding a new tenant in its language (T34). Falls back
    to EN for unknown languages. The labels are editable per-tenant data after."""
    return _STARTER_LABELS_BY_LANG.get(lang, _DEFAULT_LABELS)


# T1107: roles have NO colour. OWNER_COLOR / PALETTE / default_color are gone;
# a stored `color` key (every tenant written before T1107 has one) is simply
# ignored by normalize_roles_config like any other unknown key -- no migration.

# How many business slots are active in a freshly-seeded tenant (the starter
# template the owner can extend/rename): role1..role{DEFAULT_ACTIVE} active.
DEFAULT_ACTIVE = 4


def default_label(slot: str) -> str:
    return _DEFAULT_LABELS.get(slot, "")


def default_roles_config() -> dict:
    """The starter per-tenant role config: owner (locked, active) + role1..role4
    active with English starter labels, role5..role20 inactive. Slots key by the
    stable pool id; label/active/order are the editable per-tenant data.
    `order` seeds to the slot index, so a tenant that never reorders anything
    renders in exactly the pool order (T879)."""
    cfg = {OWNER: {"label": default_label(OWNER),
                   "active": True, "locked": True, "order": 0}}
    for i, slot in enumerate(BUSINESS_SLOTS, start=1):
        cfg[slot] = {"label": default_label(slot),
                     "active": i <= DEFAULT_ACTIVE, "order": i}
    return cfg


def _coerce_order(v, fallback):
    """Accept an int-ish display position (T879); otherwise return `fallback`.
    bool is rejected explicitly — it is an int subclass, so True would silently
    become position 1. Values are NOT range-checked or de-duplicated: order is
    cosmetic, and active_slots() tie-breaks on pool index, so a hand-edited file
    with duplicate or negative numbers still sorts deterministically."""
    if isinstance(v, bool):
        return fallback
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v == int(v):
        return int(v)
    if isinstance(v, str):
        try:
            return int(v.strip())
        except ValueError:
            return fallback
    return fallback


def clamp_roles_config(raw) -> dict:
    """Normalise a stored roles config into the FULL pool with defaults filled,
    so a hand-edited / partial / stale file can never drop a slot or widen the
    structural pool. owner is ALWAYS active + locked (its power lives in code;
    only its label is honoured from storage). Unknown keys ignored -- which is
    how the pre-T1107 `color` key every tenant file carries is dropped. Pure."""
    raw = raw if isinstance(raw, dict) else {}
    out = default_roles_config()
    for slot in ROLE_POOL:
        stored = raw.get(slot)
        if not isinstance(stored, dict):
            continue
        cur = out[slot]
        if isinstance(stored.get("label"), str):
            cur["label"] = stored["label"].strip()[:60]
        if slot == OWNER:
            cur["active"] = True            # never deactivatable
            cur["locked"] = True
            cur["order"] = 0                # always rendered first
        else:
            cur["active"] = bool(stored.get("active", cur["active"]))
            cur["order"] = _coerce_order(stored.get("order"), cur["order"])
    return out


def active_slots(config: dict) -> list:
    """Ordered list of active slot ids for an already-clamped config — the
    DISPLAY/grant filter every role picker iterates. Inactive slots never appear
    in a picker. owner is pinned first; the rest follow the owner-set cosmetic
    `order` (T879), tie-broken on pool index so equal/missing values still sort
    deterministically. THIS is the single chokepoint the whole app inherits its
    role order from: /me and /api/roles ship this list pre-sorted and the
    frontend's activeRoles() only reads it, so no picker needs to know order
    exists."""
    cfg = config if isinstance(config, dict) else {}
    act = [r for r in ROLE_POOL if isinstance(cfg.get(r), dict) and cfg[r].get("active")]

    def _key(slot):
        if slot == OWNER:
            return (0, 0, 0)
        o = cfg[slot].get("order")
        if isinstance(o, bool) or not isinstance(o, int):
            o = pool_index(slot)
        return (1, o, pool_index(slot))

    return sorted(act, key=_key)
