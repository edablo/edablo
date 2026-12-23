# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_field_access.py -- T2562: who may SEE, EDIT and ADD on one field, in a
# proposal. The rules of proposal_access.py (owner only, opening = a person's click, the
# server's own "before", refused when it changed, a connector's undo never opens) for the
# three role lists of field_meta. No new op: field_meta.save carries them, alone in the op.
#
# A list is not what a role sees: a formula with a list of ITS OWN stops inheriting the
# blocks of the fields it reads (permissions_fields), so a first list can OPEN it although
# it looks like a restriction. `newly` therefore compares with what each role sees NOW.
from fastapi import HTTPException

from .proposal import OpError, _fid, _tid
from .proposal_access import canonical, refuse_switched_off, seen_by
from .roles_pool import ROLE_POOL

KEYS = {"roleAccess": "see", "editRoles": "edit", "addRoles": "add options or records in"}


def is_access(op):
    return (isinstance(op, dict) and op.get("kind") == "field_meta.save"
            and any(k in KEYS for k in op.get("payload") or {}))


def ops_of(prop):
    return [op for op in (prop or {}).get("ops") or [] if is_access(op)]


def widens(prop):
    """Does a STORED proposal open any field? No server's mark counts as opening."""
    return any(not isinstance((op.get("target") or {}).get("newly"), dict) or op["target"]["newly"]
               for op in ops_of(prop))


def shape(payload, where):
    """The access part of a field_meta.save payload, or OpError."""
    if not set(payload) & set(KEYS):
        return
    other = sorted(set(payload) - set(KEYS))
    if other:
        raise OpError("%s: %s (who may see, edit or add on a field) goes in an op of its own -- move %s to "
                      "another field_meta.save" % (where, ", ".join(sorted(set(payload) & set(KEYS))), ", ".join(other)))
    for k, v in payload.items():
        if v is None:
            continue
        bad = [r for r in v if not (isinstance(r, str) and r.strip().lower() in ROLE_POOL)] \
            if isinstance(v, list) else [v]
        if bad:
            raise OpError("%s: %s needs a list of role ids from edablo_access ([] = everyone, [\"owner\"] = "
                          "the owner only), not %s" % (where, k, ", ".join(map(repr, bad))))


def lists_now(tenant_id, table_id, fid):
    """{key: list} of one field as stored now ([] = everyone). 503 when unreadable."""
    from .permissions_fields import FieldMetaUnreadable, _field_meta_fields
    try:
        entry = _field_meta_fields(int(table_id), tenant_id).get("field_%d" % int(fid))
    except FieldMetaUnreadable:
        raise HTTPException(503, "Who may see the fields could not be read; nothing was changed.")
    entry = entry if isinstance(entry, dict) else {}
    return {k: canonical(entry.get(k)) for k in KEYS}


def newly(tenant_id, table_id, fid, before, after):
    """{key: [role ids]} let in by `after`. `before` = lists_now; tid/fid None = a field
    this proposal makes."""
    from .permissions_fields import field_role_blocked_cols
    out = {}
    for k, want in after.items():
        come = seen_by(want) - seen_by(before.get(k))
        if k == "roleAccess" and table_id is not None and fid is not None:
            col = "field_%d" % int(fid)
            come |= {r for r in seen_by(want) & _active(tenant_id) if r != "owner"
                     and col in field_role_blocked_cols(int(table_id), {r}, tenant_id, if_open=True)}
        if come:
            out[k] = sorted(come, key=ROLE_POOL.index)
    return out


def _active(tenant_id):
    from .roles_pool import active_slots
    from .tenant_settings import load_tenant_roles
    return set(active_slots(load_tenant_roles(tenant_id))) | {"owner"}


def _want(op):
    return {k: canonical(v) for k, v in (op.get("payload") or {}).items() if k in KEYS}


def _ids(op):
    t = op.get("target") or {}
    return _tid(t), _fid(t.get("fieldId", t.get("field_id")))


def reasons(ctx, o):
    """Why an accepted shape must still be refused (called from the field_meta.save check)."""
    from .proposal_access import _is_owner
    want = _want({"payload": o.payload})
    if not want:
        return []
    current = getattr(ctx, "current", None) or {}
    if not _is_owner(current):
        return ["%s: who may see, edit or add on a field is decided by the workspace owner -- only the "
                "owner's assistant proposes it" % o.where]
    off = sorted({r for v in want.values() for r in v} - _active(current.get("tenant_id")))
    if off:
        return ["%s: not a role of this workspace: %s" % (o.where, ", ".join(off))]
    planned = getattr(ctx, "_planned", None)
    fid = _fid(o.target.get("fieldId", o.target.get("field_id")))
    if fid is not None and not (planned and planned(o.tid) is not None):
        now = lists_now(current.get("tenant_id"), o.tid, fid)
        if all(now[k] == v for k, v in want.items()):
            return ["%s: the field already has exactly this access -- leave this step out" % o.where]
    return []


def stamp(norm, current):
    """The server's `before` and `newly` go into the target (proposal_access.stamp, the only
    caller, sets the risk)."""
    tenant = current.get("tenant_id")
    for op in ops_of(norm):
        tid, fid = _ids(op)
        want = _want(op)
        if tid is None or fid is None:      # proposal_access.twice refused it; never guess "before"
            raise HTTPException(422, "Who may see a field is set only by the numbers of its table and field.")
        now = lists_now(tenant, tid, fid)
        # plain numbers: the panel builds "field_<id>" from this text, and "072" would close nothing
        op["target"] = dict(tableId=int(tid), fieldId=int(fid), before={k: now[k] for k in want}, newly=newly(tenant, tid, fid, now, want))
        op["payload"] = {k: (v or None) for k, v in want.items()}     # [] is stored as "no list"


def changed_since(tenant_id, op):
    """Is the access no longer the one the person was shown (nor the wanted one)?"""
    tid, fid = _ids(op)
    if tid is None or fid is None:
        return True          # cannot be checked = not what the person was shown
    t, want, now = op.get("target") or {}, _want(op), lists_now(tenant_id, tid, fid)
    if all(now[k] == v for k, v in want.items()):
        return False
    if not isinstance(t.get("before"), dict) or any(now[k] != canonical(t["before"].get(k)) for k in want):
        return True
    fresh, told = newly(tenant_id, tid, fid, now, want), t.get("newly") or {}
    return any(set(v) - set(told.get(k) or []) for k, v in fresh.items())


def guard(current, row, table_id, patch, was, link):
    """One PUT of a connector: {"field_7.roleAccess": value} against the access now.
    pat_inverse_guard already bound the values to the proposal."""
    tenant = (current or {}).get("tenant_id")
    fields = {}
    for path, v in patch.items():
        fkey, _, k = path.partition(".")
        if k in KEYS:
            fields.setdefault(fkey, {})[k] = canonical(v)
    for fkey, want in fields.items():
        fid = _fid(fkey)
        now = {k: canonical(was.get("%s.%s" % (fkey, k))) for k in KEYS}
        if row.get("status") == "applying":
            continue                       # judged under the lock by before_values()
        if newly(tenant, table_id, fid, now, want):
            raise HTTPException(403, "Undoing this opens the field again, and that is done by a person on "
                                     "the proposal's page: " + link)


def _reads(fid):
    """Every field `fid` is computed from, through any number of formulas, and {field: table}."""
    from .permissions_fields import _dependency_graph
    edges, table_of, _by_table = _dependency_graph()
    todo, seen = list(edges.get(fid, ())), set()
    while todo:
        d = todo.pop()
        if d not in seen:
            seen.add(d)
            todo.extend(edges.get(d, ()))
    return seen, table_of


def _closed_by(done, fid):
    """Roles that lost the sight of what `fid` is computed from through the EARLIER steps of
    the same proposal. They saw the field when it was proposed, so its list gives them nothing new."""
    from .proposal_access import ops_of as table_ops
    out, (reads, table_of) = set(), _reads(fid)
    for op in ops_of({"ops": done}):
        if _ids(op)[1] in reads and "roleAccess" in _want(op):
            out |= seen_by(((op.get("target") or {}).get("before") or {}).get("roleAccess")) - seen_by(_want(op)["roleAccess"])
    for op in table_ops({"ops": done}):
        if _tid(op.get("target") or {}) in {table_of.get(d) for d in reads}:
            out |= seen_by((op.get("target") or {}).get("before")) - seen_by((op.get("payload") or {}).get("roles"))
    return out


def before_values(current, row, table_id, patch, was):
    """While applying: the first write of an access list meets the list the person saw, and
    (T2565) lets in no role the person was not told of: the list of a formula can be the same
    while what it inherits was closed in the meantime."""
    ops = ((row or {}).get("proposal") or {}).get("ops") or []
    for i, op in enumerate(ops):
        if not is_access(op):
            continue
        tid, fid = _ids(op)
        if str(tid) != str(table_id):
            continue
        for k, v in _want(op).items():
            path = "field_%s.%s" % (fid, k)
            if path not in patch or canonical(patch[path]) != v:
                continue
            refuse_switched_off(current, row)
            if canonical(was.get(path)) != canonical(((op.get("target") or {}).get("before") or {}).get(k)):
                raise HTTPException(409, "Who may see or edit this field was changed after the proposal was made.")
            if k == "roleAccess":
                told = ((op.get("target") or {}).get("newly") or {}).get(k) or []
                come = newly((current or {}).get("tenant_id"), tid, fid, {k: canonical(was.get(path))}, {k: v}).get(k, [])
                more = set(come) - set(told)
                if more and more - _closed_by(ops[:i], fid):
                    raise HTTPException(409, "Who sees this field was changed after the proposal was made: "
                                             "it would now open for more roles than the proposal says.")


def way_back(row, table_id, patch, was):
    """While applying: a rollback starts from the list this proposal wrote, not a later one."""
    for op in ops_of((row or {}).get("proposal")):
        tid, fid = _ids(op)
        for k, v in _want(op).items():
            path = "field_%s.%s" % (fid, k)
            if str(tid) == str(table_id) and path in patch and v not in (canonical(patch[path]), canonical(was.get(path))):
                raise HTTPException(409, "Who may see or edit this field was changed since; it is not put back.")


def facts(tenant_id, op):
    from .access_report import _people
    from .roles_pool import active_slots
    from .tenant_settings import load_tenant_roles
    cfg = load_tenant_roles(tenant_id)
    slots = [r for r in active_slots(cfg) if r != "owner"]
    return {"labels": {r: (c or {}).get("label") or r for r, c in cfg.items()}, "slots": slots,
            "people": _people(tenant_id) or {}}


def describe(op, f, n):
    from .proposal_access import _who, _people_words
    a, t = f.get("access") or {}, op.get("target") or {}
    label, slots = a.get("labels") or {}, a.get("slots") or []
    new, want = t.get("newly") or {}, _want(op)
    det = []
    for k, after in want.items():
        before = canonical((t.get("before") or {}).get(k))
        det.append("Who may %s it: %s (before: %s)" % (KEYS[k], _who(after, label), _who(before, label)))
        come = [r for r in slots if r in (new.get(k) or [])]
        gone = [r for r in slots if r in seen_by(before) - seen_by(after)]
        if come:
            det.append("Get this right: " + _people_words(come, label, a.get("people") or {}))
        if gone:
            det.append("Lose this right: " + ", ".join(label.get(r, r) for r in gone))
    det.append("Works at once, without Publish. Who sees the table does not change")
    return {"icon": "access", "text": "%s field %s of table %s" % (
        "Open" if new else "Close", n.field(_tid(t), t.get("fieldId", t.get("field_id"))), n.table(_tid(t))),
        "details": det}
