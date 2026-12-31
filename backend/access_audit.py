# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2256 (audit 2026-11-04, S-2) -- who changed who-may-see-what, and from what.

The table access rules (table_access.json) and the role keys of the field
settings (field_meta) decide what people read and write, and a change to either
left no before -> after: on a live tenant nobody could say who set the current
rules. Both are written from several places, so the entries are built here and
called next to the write. Fail-open like every log_change; an unchanged value
writes nothing.

`actor` is the login: several writers (templates, copy import) hold a login, not
the request's user dict.
"""
import json
import os

from .config_lock import config_write_lock
from .atomic_json import read_json_or_empty, write_json_atomic
from .audit import log_change

# The field_meta keys that name roles (field_meta_schema: who reads, edits, adds,
# and who may move a stage -- T2476). The rest of the overlay is appearance.
FIELD_ROLE_KEYS = ("roleAccess", "editRoles", "addRoles", "transitions")


def _current(tenant_id, actor):
    return {"tenant_id": str(tenant_id), "session": {"login": actor}}


def table_access_changed(tenant_id, table_id, before, after, actor=None):
    """before / after: role lists, [] = everyone."""
    if before == after:
        return
    log_change("table_access.set", table_id, None,
               {"table_id": int(table_id), "roles": {"from": before, "to": after}},
               current=_current(tenant_id, actor))


def field_role_changes(old_fields, new_fields) -> dict:
    """{field_key: {role_key: {"from": x, "to": y}}} -- None = not set."""
    out = {}
    for fkey in sorted(set(old_fields or {}) | set(new_fields or {})):
        old = (old_fields or {}).get(fkey)
        new = (new_fields or {}).get(fkey)
        old = old if isinstance(old, dict) else {}
        new = new if isinstance(new, dict) else {}
        diff = {k: {"from": old.get(k), "to": new.get(k)}
                for k in FIELD_ROLE_KEYS if old.get(k) != new.get(k)}
        if diff:
            out[fkey] = diff
    return out


def field_roles_changed(tenant_id, table_id, old_fields, new_fields, actor=None, **extra):
    changes = field_role_changes(old_fields, new_fields)
    if not changes:
        return
    log_change("field_roles.set", table_id, None,
               dict(extra, table_id=int(table_id), fields=changes),
               current=_current(tenant_id, actor))


def carry_field_meta(tenant_id, table_id, old_field_id, new_field_id, actor=None):
    """A field that was made again under a new id keeps its settings, the role keys among
    them (T2694). Raises when they cannot be read or written; nothing kept = nothing done."""
    from .field_meta_schema import normalize_field_meta
    from .tenant_paths import field_meta_dir
    path = os.path.join(field_meta_dir(tenant_id), "%d.json" % int(table_id))
    if not os.path.exists(path):
        return
    with config_write_lock(path):   # a save meanwhile is not lost
        with open(path, encoding="utf-8") as f:
            cfg = normalize_field_meta(json.load(f), int(table_id))
        entry = (cfg.get("fields") or {}).get("field_%d" % int(old_field_id))
        if entry:
            cfg["fields"]["field_%d" % int(new_field_id)] = dict(entry)
            write_field_meta(path, cfg, tenant_id, int(table_id), actor)


def copy_field_roles(tenant_id, table_id, field_id, new_field_id, actor=None):
    """A copy of a field that takes the values takes who may read and write them, too."""
    from .field_meta_schema import normalize_field_meta
    from .tenant_paths import field_meta_dir
    path = os.path.join(field_meta_dir(tenant_id), "%d.json" % int(table_id))
    if not os.path.exists(path):
        return
    with config_write_lock(path):
        with open(path, encoding="utf-8") as f:
            cfg = normalize_field_meta(json.load(f), int(table_id))
        fields = cfg.get("fields") or {}
        entry = fields.get("field_%d" % int(field_id)) or {}
        roles = {k: entry[k] for k in ("roleAccess", "editRoles") if entry.get(k)}
        if roles:
            new = "field_%d" % int(new_field_id)
            fields[new] = {**(fields.get(new) or {}), **roles}
            write_field_meta(path, cfg, tenant_id, int(table_id), actor)


def write_field_meta(path, cfg, tenant_id, table_id, actor=None):
    """The field-meta save: write `cfg`, then record what happened to the role keys."""
    from .field_meta_schema import normalize_field_meta
    old = read_json_or_empty(path)
    unread = {"previousUnreadable": True} if not old and os.path.exists(path) else {}
    write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
    field_roles_changed(tenant_id, table_id, normalize_field_meta(old, table_id).get("fields"),
                        cfg.get("fields"), actor, **unread)


def keep_field_settings(tenant_id, actions, actor, api):
    """A structure restore made a field again (actions[-1]): it gets the old one's settings
    BEFORE any value goes in. When that fails the field is removed: without them it would be
    open to every role (T2694). `api`: the caller's Baserow call."""
    a = actions[-1]
    try:
        carry_field_meta(tenant_id, a["table_id"], a["old_field_id"], a["field_id"], actor)
    except Exception:
        api("/api/database/fields/%d/" % a["field_id"], method="DELETE", raise_400_as_422=True)
        actions.pop()
        raise
