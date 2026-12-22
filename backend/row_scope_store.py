# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1744 -- storage for the per-(table, role) row-visibility rules.

ONE FILE PER TENANT: ``tenant_settings/row_scope.json``, next to settings.json
under the tenant's data root. Three deliberate choices, each of which was the
alternative's failure mode:

  * NOT a key in settings.json. tenant_settings._write_raw round-trips the WHOLE
    file, so two writers of two different keys can clobber each other; a security
    boundary must not share a read-modify-write with role labels and AI limits.
    (It also means this module owns its file outright -- no import of the private
    _read_raw/_write_raw, no coupling to a file somebody else's feature grows.)

  * NOT draft/live-namespaced. Interface config splits into draft and live so an
    owner can edit a page without publishing it; a data boundary must take effect
    when it is saved, and must never exist in two versions at once. tenant_settings/
    is flat (see tenant_paths), so this file is live the moment it is written --
    on purpose, and worth saying out loud because every neighbour in the config
    tree behaves the other way.

  * NOT in Baserow. The rules gate the reads that go to Baserow; storing them
    behind the thing they protect makes the boundary depend on the surface it is
    drawing. The file is small, read through an mtime cache, and copied by the
    same publish/backup that already covers the directory.

SHAPE

    {"version": 1,
     "tables": {"<tableId>": {"<role>": <filter-tree> | null, ...}, ...}}

A filter tree is the FilterControl envelope the rest of the panel already speaks
({logic|filter_type, conditions|filters:[...]}) -- the same thing
filters_sql._build_where_from_br_filters compiles, so a rule is authored, stored
and compiled by machinery that already exists and is already tested. `null` (or
an absent key) is NO RULE, which means "this role sees every row": absence of a
rule is not absence of access (the maintainer's default, T1744).

UNREADABLE IS NOT EMPTY. The loader mirrors _field_meta_fields exactly: an
ABSENT file is {} (nothing configured), but a file that is THERE and will not
parse raises RowScopeUnreadable rather than answering "no rules". {} is the
positive claim "this tenant restricts no rows", and row_scope would act on it by
letting everybody see everything -- one truncated write turning the boundary off
for the whole tenant, silently. Stale beats open: the last value read
successfully is preferred over raising, for the same reason T1340 gave.
"""
import json
import os
import re

from .atomic_json import write_json_atomic   # T2443
from .config_lock import config_write_lock   # T2512
from .observability.swallow import swallow, swallowed
from .tenant_paths import tenant_settings_dir

FILENAME = "row_scope.json"
VERSION = 1
_FIELD_COL_RE = re.compile(r"^field_\d+$")

# (tenant_id) -> (mtime, {table_id:int -> {role:str -> tree|None}})
_CACHE: dict = {}


class RowScopeUnreadable(RuntimeError):
    """The row-scope file for a tenant EXISTS but could not be read or parsed.

    Deliberately NOT collapsed into "no rules" -- see the module header. Callers
    turn this into permissions_common.refuse_unreadable, i.e. a 503 saying the
    rules are unavailable, never a 200 answering with unscoped rows."""


def path_for(tenant_id) -> str:
    return os.path.join(tenant_settings_dir(tenant_id), FILENAME)


def _normalize_identity(raw) -> dict:
    """The tenant's account -> people-row mapping, or {} when unset (T1762).

    Shape: {"tableId": int, "emailField": "field_<id>"}. It says which of the
    tenant's OWN tables holds people and which column of it carries the address
    an account logs in with -- the only join between __edablo_users (accounts)
    and the customer's own model, where a person is usually a row in "Baza
    uzytkownikow" that nothing links to a login.

    Tolerant like the rules: a malformed entry is dropped rather than raised on,
    and a dropped mapping means link rules go back to being REFUSED, which is
    the safe direction."""
    ident = raw.get("identity") if isinstance(raw, dict) else None
    if not isinstance(ident, dict):
        return {}
    try:
        tid = int(ident.get("tableId"))
    except (TypeError, ValueError):
        return {}
    col = str(ident.get("emailField") or "").strip()
    if not _FIELD_COL_RE.match(col):
        return {}
    return {"tableId": tid, "emailField": col}


def _normalize(raw) -> dict:
    """Storage dict -> {table_id:int -> {role:str -> tree|None}}.

    Tolerant on the way IN because the file is data: a malformed table id, a
    non-dict rule map or a rule that is neither a dict nor null is dropped
    rather than raising. That is not fail-open -- a DROPPED rule is a rule that
    was never enforced, and the owner sees it missing in the editor the next time
    they look. What must never be dropped silently is a rule we cannot even get
    to, which is the parse failure above, not this."""
    out = {}
    tables = raw.get("tables") if isinstance(raw, dict) else None
    if not isinstance(tables, dict):
        return out
    for tid_s, per_role in tables.items():
        try:
            tid = int(tid_s)
        except (TypeError, ValueError):
            continue
        if not isinstance(per_role, dict):
            continue
        clean = {}
        for role, tree in per_role.items():
            if not isinstance(role, str):
                continue
            if tree is None or isinstance(tree, dict):
                clean[role.strip().lower()] = tree
        if clean:
            out[tid] = clean
    return out


def load(tenant_id) -> dict:
    """{table_id -> {role -> tree|None}} for a tenant; {} when the file is
    absent. mtime-keyed cache, so a save applies on the very next request with
    no TTL lag (the same contract _field_meta_fields gives). Raises
    RowScopeUnreadable when the file is present and unreadable."""
    return _load_doc(tenant_id)[0]


def _load_doc(tenant_id):
    """(rules, identity) -- the whole file, read and cached ONCE. Both halves
    are wanted on the same request (a link rule needs the mapping to compile),
    so they share the read, the cache entry and the refusal."""
    key = tenant_id
    path = path_for(tenant_id)
    try:
        mtime = os.path.getmtime(path)
    except FileNotFoundError:
        _CACHE.pop(key, None)
        return {}, {}
    except OSError:
        mtime = -1               # T2444: there, but not even stat() works -- the open below refuses
    hit = _CACHE.get(key)
    if hit and hit[0] == mtime:
        return hit[1], hit[2]
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        rules = _normalize(raw)
        identity = _normalize_identity(raw)
    except Exception as exc:
        stale = _CACHE.get(key)
        if stale:
            # Stale beats open, exactly as in T1340: the rules we last read are
            # restrictions the owner actually configured, and nothing about an
            # unparseable NEW file says they were meant to be lifted.
            return swallowed("row_scope_store.stale", (stale[1], stale[2]),
                             tenant_id=str(tenant_id), error=type(exc).__name__)
        swallow("row_scope_store.unreadable",
                tenant_id=str(tenant_id), error=type(exc).__name__)
        raise RowScopeUnreadable(
            "row_scope.json for tenant %r exists but could not be read (%s)"
            % (tenant_id, type(exc).__name__)) from exc
    _CACHE[key] = (mtime, rules, identity)
    return rules, identity


def _load_for_write(tenant_id):
    """_load_doc past the cache: two writes inside one tick of the file clock share
    an mtime. A file that will not parse still answers with the last good read."""
    hit = _CACHE.pop(tenant_id, None)
    try:
        return _load_doc(tenant_id)
    except RowScopeUnreadable:
        if hit is None:
            raise
        return hit[1], hit[2]


def identity_map(tenant_id) -> dict:
    """{"tableId": int, "emailField": "field_<id>"} or {} when this tenant has
    not mapped its people table. Same file, same mtime cache, same refusal on
    an unreadable file as the rules -- it is read on the same request path and
    a second cache would be a second thing to be stale."""
    return _load_doc(tenant_id)[1]


def rules_for_table(tenant_id, table_id) -> dict:
    """{role -> tree|None} for one table; {} when the table has no rules at all.
    The common case by a wide margin, and the one that must stay cheap: one
    stat(2) on a cache hit."""
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return {}
    return load(tenant_id).get(tid) or {}


def _write(tenant_id, rules: dict, identity: dict):
    """Persist the WHOLE document atomically (tmp + os.replace). Table entries
    that ended up empty are dropped, so deleting the last rule on a table
    leaves no husk for the next reader to puzzle over.

    `identity` is passed EXPLICITLY rather than re-read here, and both writers
    hand back what they did not change. The first version of this function
    wrote only `tables`, so adding the identity key would have silently deleted
    the mapping on the next rule save -- the same read-modify-write loss this
    file exists apart from settings.json to avoid, reproduced inside it."""
    data = {"version": VERSION,
            "tables": {str(tid): per_role
                       for tid, per_role in sorted(rules.items())
                       if per_role}}
    if identity:
        data["identity"] = identity
    path = path_for(tenant_id)
    write_json_atomic(path, data, ensure_ascii=False, indent=2)
    _CACHE.pop(tenant_id, None)


def set_rule(tenant_id, table_id, role, tree) -> dict:
    """Set (or, with tree=None, clear) ONE (table, role) rule. Returns the
    tenant's full rule map afterwards.

    One rule per call on purpose: a whole-map PUT would let a stale editor tab
    silently drop a rule another owner added between its load and its save, and
    the thing it would drop is a restriction."""
    tid = int(table_id)
    role = (role or "").strip().lower()
    if not role:
        raise ValueError("role is required")
    if tree is not None and not isinstance(tree, dict):
        raise ValueError("rule must be a filter tree object or null")
    with config_write_lock(path_for(tenant_id)):   # T2512: two saves at once must not drop one of them
        rules, identity = _load_for_write(tenant_id)
        rules = dict(rules)
        per_role = dict(rules.get(tid) or {})
        if tree is None:
            per_role.pop(role, None)
        else:
            per_role[role] = tree
        if per_role:
            rules[tid] = per_role
        else:
            rules.pop(tid, None)
        _write(tenant_id, rules, identity)
    return rules


def set_identity_map(tenant_id, table_id, email_field) -> dict:
    """Point this tenant at its people table, or clear the mapping with
    table_id=None. Returns the stored mapping ({} when cleared).

    Validated HERE rather than trusted from the router, because a malformed
    mapping does not fail loudly later -- it makes every link rule refuse, and
    "the rule I saved stopped working" is a much harder thing to trace back to
    a typo in a settings screen than a 422 at the moment of typing it."""
    if table_id is None:
        _replace_identity(tenant_id, {})
        return {}
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        raise ValueError("tableId must be a table id")
    col = str(email_field or "").strip()
    if not _FIELD_COL_RE.match(col):
        raise ValueError('emailField must look like "field_<id>"')
    ident = {"tableId": tid, "emailField": col}
    _replace_identity(tenant_id, ident)
    return ident


def _replace_identity(tenant_id, ident):
    with config_write_lock(path_for(tenant_id)):   # T2512
        rules, _old = _load_for_write(tenant_id)
        _write(tenant_id, rules, ident)
