# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2139 -- table-level role visibility: "who may see this table at all".

WHY A TABLE GRAIN. Until now the only data boundary below "the page shows it"
was per FIELD (field_meta.roleAccess). Hiding a whole table therefore meant
locking every one of its fields AND every link field pointing at it, and a field
added later was born open -- the fail-open the maintainer named on 2026-11-03 ("jak
dodamy nowe pole, nie bedziemy o tym pamietac"), measured on northwind 869
Rozliczenia pracownikow, which role "Zadania" read 479/479 rows of through the
link 859.field_8615.

THE RULE. A table with a non-empty role list is visible ONLY to those roles
(owner always). Empty / absent == everyone, exactly like roleAccess. The answer
is consumed in two places and nowhere else, so no reader has to learn it:

  * table_reach -- the table drops out of the REACHABLE set, so every
    require_table_reachable / reachable_tables caller (grid, record, search,
    stat, chart, pivot, links, comments, audit, the AI data tools) refuses it,
    and the one-hop link walk cannot reach it either;
  * permissions_fields.field_role_blocked_cols -- every field OF the table and
    every link field INTO it count as blocked. That is what makes a field added
    tomorrow inherit the boundary, and (through the T1102 dependency graph) a
    lookup/rollup elsewhere that reads the table through a link is blocked too.
    The link field itself is then re-admitted as a MASKED column by the row
    readers (masked_link_cols): the column stays, its value reads "No access"
    with no record name and no id (the maintainer's decision 2, 2026-11-03).

STORAGE mirrors row_scope_store (T1744) for the same three reasons: one file
per tenant in tenant_settings/ (not a key of settings.json, whose writer
round-trips the whole file), NOT draft/live-namespaced (a data boundary takes
effect when saved and never exists in two versions), NOT in Baserow. An ABSENT
file is {}; a file that is there and will not parse is refused (stale beats
open, then 503), never read as "nothing hidden".

SHAPE  {"version": 1, "tables": {"<tableId>": ["role8", ...], ...}}
"""
import json
import os

from .atomic_json import write_json_atomic   # T2443
from .config_lock import config_write_lock   # T2512
from .observability.swallow import swallow, swallowed
from .permissions_common import FieldMetaUnreadable, coerce_roles
from .roles_pool import ROLE_POOL, pool_index
from .tenant_paths import tenant_settings_dir

FILENAME = "table_access.json"
VERSION = 1
NO_ACCESS = "No access"

# tenant_id -> (mtime, {table_id:int -> [roles]})
_CACHE: dict = {}


class TableAccessUnreadable(FieldMetaUnreadable):
    """table_access.json EXISTS but could not be read. A subclass of
    FieldMetaUnreadable on purpose: every gate that already refuses (503) on an
    unreadable field overlay refuses on this one too, with no new handler."""


def path_for(tenant_id) -> str:
    return os.path.join(tenant_settings_dir(tenant_id), FILENAME)


def _clean_roles(roles) -> list:
    """Pool roles only, owner dropped (always admitted), canonical pool order."""
    if not isinstance(roles, (list, tuple, set)):
        return []
    return sorted({r.strip().lower() for r in roles
                   if isinstance(r, str) and r.strip().lower() in ROLE_POOL
                   and r.strip().lower() != "owner"}, key=pool_index)


def _normalize(raw) -> dict:
    out = {}
    tables = raw.get("tables") if isinstance(raw, dict) else None
    if not isinstance(tables, dict):
        return out
    for tid_s, roles in tables.items():
        try:
            tid = int(tid_s)
        except (TypeError, ValueError):
            continue
        clean = _clean_roles(roles)
        if isinstance(roles, list) and roles and not clean:
            # Every listed role was unknown (or only "owner"). Dropping the entry
            # would OPEN the table; an owner-only table is the faithful reading.
            out[tid] = ["owner"]
            continue
        if clean:
            out[tid] = clean
    return out


def load(tenant_id) -> dict:
    """{table_id -> [roles]} for a tenant; {} when the file is absent. mtime
    cache: a save applies on the next request. Raises TableAccessUnreadable on
    a present-but-unreadable file with no earlier good read."""
    path = path_for(tenant_id)
    try:
        mtime = os.path.getmtime(path)
    except FileNotFoundError:
        _CACHE.pop(tenant_id, None)
        return {}
    except OSError:
        mtime = -1               # T2444: there, but not even stat() works -- the open below refuses
    hit = _CACHE.get(tenant_id)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            rules = _normalize(json.load(f))
    except (OSError, ValueError) as exc:
        if hit:
            return swallowed("table_access.stale", hit[1],
                             tenant_id=str(tenant_id), error=type(exc).__name__)
        swallow("table_access.unreadable", tenant_id=str(tenant_id), error=type(exc).__name__)
        raise TableAccessUnreadable(
            "table_access.json for tenant %r exists but could not be read (%s)"
            % (tenant_id, type(exc).__name__)) from exc
    _CACHE[tenant_id] = (mtime, rules)
    return rules


def _load_for_write(tenant_id) -> dict:
    """load() past the cache: two writes inside one tick of the file clock share an
    mtime. A file that will not parse still answers with the last good read."""
    hit = _CACHE.pop(tenant_id, None)
    try:
        return load(tenant_id)
    except TableAccessUnreadable:
        if hit is None:
            raise
        return hit[1]


def hidden_tables(roles, tenant_id) -> set:
    """Table ids the role set may NOT see. Owner -> empty set."""
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    if "owner" in roleset:
        return set()
    return {tid for tid, allow in load(tenant_id).items() if roleset.isdisjoint(allow)}


def set_table_roles(tenant_id, table_id, roles, actor=None) -> dict:
    """Set one table's role list ([] clears it). Returns the full map. One table
    per call, like row_scope: a whole-map PUT from a stale tab would silently
    drop a restriction somebody else added."""
    tid = int(table_id)
    clean = _clean_roles(roles)
    # T2562: compared the way _clean_roles reads it -- ["Owner"] must never be stored as [] (everyone)
    if not clean and isinstance(roles, (list, tuple, set)) and \
            any(isinstance(r, str) and r.strip().lower() == "owner" for r in roles):
        clean = ["owner"]   # "owner only" -- an explicit choice, not "everyone"
    path = path_for(tenant_id)
    with config_write_lock(path):   # T2512: two saves at once must not drop one of them
        rules = dict(_load_for_write(tenant_id))
        before = list(rules.get(tid, []))
        if clean:
            rules[tid] = clean
        else:
            rules.pop(tid, None)
        data = {"version": VERSION,
                "tables": {str(t): r for t, r in sorted(rules.items()) if r}}
        write_json_atomic(path, data, ensure_ascii=False, indent=2)
        _CACHE.pop(tenant_id, None)
    from .table_reach import invalidate_access_caches   # noqa: PLC0415 -- T2432: revoke now, not in 30 s
    invalidate_access_caches()
    from .access_audit import table_access_changed   # noqa: PLC0415 -- T2256
    table_access_changed(tenant_id, tid, before, clean, actor)
    return rules


def born_owner_only(tenant_id, table_id, drop_table, actor=None) -> None:
    """T2060 (the maintainer, 2026-10-26): a table the panel CREATES (new or duplicated) is
    visible to the owner only until somebody opens it ("Who can see this table").

    Why at birth and not as a default read: an absent entry means "everyone"
    (the T2139 contract every existing table relies on, no migration), so the
    only way to make NEW tables closed without touching old ones is to write
    the entry the moment the table exists. Fails CLOSED: if the entry cannot be
    written the table is dropped again (`drop_table()`) and the caller gets the
    exception -- a table that exists without its entry would be open to every
    role, every personal token and every assistant connector at once, which is
    exactly the leak this ticket closes."""
    try:
        set_table_roles(tenant_id, table_id, ["owner"], actor)
    except Exception:
        try:
            drop_table()
        except Exception:
            swallow("table_access.born_owner_only.drop", tenant_id=str(tenant_id),
                    table_id=str(table_id))
        raise
