# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_access.py -- T2562: a proposal may change WHO SEES a table.
#
# One op kind, `table_access.save`, over the route the owner's own dialog uses
# (PUT /api/table-access/{table_id}). Its rules live here:
#
#   1. OWNER ONLY, to propose and to apply (the route says the same). A connector may run
#      it only when the owner allowed that under Workspace > AI (`access_connector`,
#      default OFF); without it the proposal waits and a person applies it in the panel.
#   2. OPENING NEEDS A PERSON'S CLICK. A proposal that lets any role see more is `high`
#      whatever its author wrote: a connector applies it only after "Approve for the
#      assistant" on its page (T2476), one approval for the whole proposal. Closing does
#      not. The server decides which it is, from the access it reads itself.
#   3. WHAT THE PERSON SAW IS WHAT HAPPENS. `target.before` is stamped here at propose
#      time (never taken from the client). When the access changed meanwhile, the proposal
#      is refused whole: a list that would have closed a table could now open it.
#   4. A connector's UNDO never opens a table: that is done on the proposal's page.
#
# A table of the same proposal (`$table:<name>`) starts as owner-only (T2060), so opening
# it is an opening like any other. Works at once; pages wait for Publish.
from fastapi import HTTPException

from .proposal import OpError, SOLO_KINDS, _fid, _tid
from .roles_pool import ROLE_POOL

KIND = "table_access.save"
INVERSE = "table_access.restore"
OWNER_ONLY = ["owner"]


def canonical(roles):
    """The list as table_access stores it: [] = everyone, ["owner"] = the owner only."""
    from .table_access import _clean_roles
    clean = _clean_roles(roles)
    return clean or (list(OWNER_ONLY) if "owner" in [str(r).strip().lower() for r in roles or []] else [])


def seen_by(roles):
    """Every role slot such a list lets in."""
    roles = canonical(roles)
    return set(ROLE_POOL) if not roles else set(roles) | {"owner"}


def opens(before, after):
    """Does `after` let in anybody `before` kept out?"""
    return bool(seen_by(after) - seen_by(before))


def ops_of(prop):
    return [op for op in (prop or {}).get("ops") or [] if isinstance(op, dict) and op.get("kind") == KIND]


def widens(prop):
    """Does a STORED proposal open any table or field? No recorded `before` counts as opening."""
    from . import proposal_field_access
    for op in ops_of(prop):
        before = (op.get("target") or {}).get("before")
        if not isinstance(before, list) or opens(before, (op.get("payload") or {}).get("roles")):
            return True
    return proposal_field_access.widens(prop)


def shape(payload, where):
    """The payload of one op, or OpError."""
    roles = payload.get("roles") if isinstance(payload, dict) else None
    if not isinstance(roles, list) or set(payload) != {"roles"}:
        raise OpError("%s: %s needs payload {\"roles\": [role ids]} -- [] = everyone, "
                      "[\"owner\"] = the owner only" % (where, KIND))
    unknown = [r for r in roles if not (isinstance(r, str) and r.strip().lower() in ROLE_POOL)]
    if unknown:
        raise OpError("%s: unknown role id(s) %s -- use the ids edablo_access returns, not the names"
                      % (where, ", ".join(map(repr, unknown))))


def roles_now(tenant_id, table_id):
    """The access of one table as stored now. 503 when the file cannot be read."""
    from .table_access import TableAccessUnreadable, load
    try:
        return list(load(tenant_id).get(int(table_id), []))
    except TableAccessUnreadable:
        raise HTTPException(503, "Who may see the tables could not be read; nothing was changed.")


def _is_owner(current):
    from .permissions import effective_role
    return effective_role(current) == "owner"


def reasons(ctx, o):
    """proposal._KIND_CHECKS: why this op must be refused."""
    current = getattr(ctx, "current", None) or {}
    if not _is_owner(current):
        return ["%s: who may see a table is decided by the workspace owner -- only the owner's "
                "assistant proposes it" % o.where]
    tenant = current.get("tenant_id")
    from .roles_pool import active_slots
    from .tenant_settings import load_tenant_roles
    active = set(active_slots(load_tenant_roles(tenant))) | {"owner"}
    want = canonical(o.payload["roles"])
    off = [r for r in want if r not in active]
    if off:
        return ["%s: not a role of this workspace: %s" % (o.where, ", ".join(off))]
    planned = getattr(ctx, "_planned", None)
    before = list(OWNER_ONLY) if planned and planned(o.tid) is not None else roles_now(tenant, o.tid)
    if want == before:
        return ["%s: table %d already has exactly this access -- leave this step out" % (o.where, o.tid)]
    return []


def twice(ops):
    """Reasons for a proposal that sets the access of one table or field more than once."""
    from .proposal_field_access import is_access
    seen, out = set(), []
    for i, op in enumerate(ops or []):
        if is_access(op):
            t = op.get("target") or {}
            for k in op["payload"]:
                key = (str(_tid(t)), str(_fid(t.get("fieldId", t.get("field_id")))), k)
                if key in seen:
                    out.append("ops[%d] field_meta.save: %s of field %s is set twice in this proposal" % (i, k, key[1]))
                seen.add(key)
        if op.get("kind") != KIND:
            continue
        t = op.get("target") or {}
        key = str(_tid(t) if _tid(t) is not None else t.get("tableId", t.get("table_id"))).strip()
        if key in seen:
            out.append("ops[%d] %s: the access of table %s is set twice in this proposal" % (i, KIND, key))
        seen.add(key)
    return out


def by_name(ops):
    """Reasons for access ops of a PACKAGE that name an existing table or field by a
    reference. What an op opens is judged from the access NOW and that needs the id; a
    reference passed as a new object, with an empty "before" (security review of T2562).
    Takes the ops as sent, before the package puts virtual ids in."""
    from .proposal_field_access import is_access
    out = []
    for i, op in enumerate(ops or []):
        t = op.get("target") or {}
        if is_access(op) and (_tid(t) is None or _fid(t.get("fieldId", t.get("field_id"))) is None):
            out.append("ops[%d] field_meta.save: who may see, edit or add on a field needs the numbers of an "
                       "existing table and field, not a name -- for a field this proposal makes, send it "
                       "in a second proposal" % i)
        key = str(t.get("tableId", t.get("table_id"))).strip()
        if op.get("kind") == KIND and key.startswith("$") and key.partition(":")[2].strip().isdigit():
            out.append("ops[%d] %s: write the id of an existing table as a number, not %s" % (i, KIND, key))
    return out


def stamp(norm, current):
    """Called once, when an accepted proposal is about to be stored: the access read NOW
    goes into target.before, the list into its stored form, and an opening makes the
    whole proposal `high`. Fields: proposal_field_access.stamp."""
    from . import proposal_field_access
    proposal_field_access.stamp(norm, current)
    for op in ops_of(norm):
        tid = _tid(op["target"])
        op["target"] = {"tableId": tid} if tid is not None else \
            {k: v for k, v in op["target"].items() if k in ("tableId", "table_id")}
        op["target"]["before"] = roles_now(current.get("tenant_id"), tid) if tid is not None else list(OWNER_ONLY)
        op["payload"] = {"roles": canonical(op["payload"]["roles"])}
    raise_risk(norm)


def raise_risk(norm):
    """An opening makes the proposal `high`; what its author wrote stays in `riskAsked`, so
    that the mark goes away with the step that caused it (after_drop)."""
    if widens(norm):
        norm.setdefault("riskAsked", norm.get("risk") or "low")
        norm["risk"] = "high"


def after_drop(norm, stored):
    """T2565: a part was taken out of a waiting package -- the risk of what is LEFT. The
    access is not read again: `before` stays what the person was shown. A proposal stored
    without `riskAsked` keeps its risk (nobody knows whose `high` it is)."""
    if stored.get("riskAsked"):
        norm["risk"] = stored["riskAsked"]
    raise_risk(norm)


def page_link(pid):
    from .router_ai_builder import _preview_url_static
    return _preview_url_static(pid)


def connector_refusal(current, pid):
    """Why THIS connector may not apply or undo a change of access, or None."""
    from . import ai_settings
    if not _is_owner(current):
        return "Who may see a table or a field is changed only by the workspace owner: %s" % page_link(pid)
    if ai_settings.load(current.get("tenant_id")).get("access_connector") is not True:
        return ("Not applied: the assistant may change who sees a table or a field only when the owner allows it "
                "under Workspace > AI. A person can apply this proposal on its page: %s" % page_link(pid))
    return None


def refuse_switched_off(current, row):
    """The owner may turn the switch off after the lock: no further forward write then."""
    why = connector_refusal(current, row.get("id"))
    if why:
        raise HTTPException(403, why)


def governs(prop):
    """Is the access switch, not the high-risk one, what decides over this proposal?"""
    return widens(prop) and not any(op.get("kind") in SOLO_KINDS for op in prop.get("ops") or [])


def preflight(current, row, token):
    """Before the `applying` lock, and before an approval is used up (rules 1 and 3)."""
    prop = (row or {}).get("proposal") or {}
    from . import proposal_field_access as pfa
    if not (ops_of(prop) or pfa.ops_of(prop)) or row.get("status") not in ("proposed", "failed"):
        return
    if not _is_owner(current):
        raise HTTPException(403, "Who may see a table or a field is changed only by the workspace owner.")
    if token:
        why = connector_refusal(current, row["id"])
        if why:
            raise HTTPException(403, why)
        if widens(prop) and row.get("risk") != "high":
            raise HTTPException(403, "Not applied: this proposal opens data and carries no such mark. "
                                     "Make a new proposal.")
    from .proposal_package import pristine
    if any(pfa.changed_since(current.get("tenant_id"), op) for op in pfa.ops_of(pristine(prop))):
        raise HTTPException(409, "Not applied, nothing was changed: who may see or edit a field was changed "
                                 "after this proposal was made. Make a new proposal.")
    for op in ops_of(pristine(prop)):
        tid = _tid(op.get("target") or {})
        if tid is None:
            continue      # a table this proposal makes: it is born owner-only
        now = roles_now(current.get("tenant_id"), tid)
        if now not in (canonical(op["target"].get("before")), canonical(op["payload"]["roles"])) \
                or not isinstance(op["target"].get("before"), list):
            raise HTTPException(409, "Not applied, nothing was changed: who may see table %d was changed after "
                                     "this proposal was made. Make a new proposal." % tid)


# ── the description ──────────────────────────────────────────────────────────

def facts(tenant_id, op):
    """What the sentence needs and cannot be read later: the names, and what the roles
    that come in will find (records, fields that stay hidden, a row rule)."""
    from .access_report import _people
    from .tenant_settings import load_tenant_roles
    t = op.get("target") or {}
    before, after = canonical(t.get("before")), canonical(op["payload"]["roles"])
    cfg = load_tenant_roles(tenant_id)
    from .roles_pool import active_slots
    slots = [r for r in active_slots(cfg) if r != "owner"]
    label = {r: (cfg.get(r) or {}).get("label") or r for r in set(slots) | set(before) | set(after)}
    was, will = seen_by(before), seen_by(after)
    people = _people(tenant_id) or {}
    out = {"before": before, "after": after, "labels": label,
           "in": [{"name": label[r], "people": people.get(r, 0)} for r in slots if r in will - was],
           "out": [label[r] for r in slots if r in was - will]}
    tid = _tid(t)
    if tid is not None and out["in"]:
        from . import ai_proposals
        from .permissions_fields import field_role_blocked_cols
        from .proposal_inverse import BaserowProbe
        from .row_scope_store import rules_for_table
        out["rows"] = BaserowProbe(tenant_id, ai_proposals._conn).row_count(tid)
        rules = rules_for_table(tenant_id, tid)
        for r, item in zip([r for r in slots if r in will - was], out["in"]):
            item["hidden"] = len(field_role_blocked_cols(tid, {r}, tenant_id, if_open=True))
            item["rowRule"] = bool(rules.get(r))
    return out


def _who(roles, label):
    if not roles:
        return "everyone in the workspace"
    names = ", ".join(label.get(r, r) for r in roles if r != "owner")
    return names or "only the owner"


def _with_people(name, count):
    return "%s (%d %s)" % (name, count, "person" if count == 1 else "people")


def _people_words(roles, label, people):
    return ", ".join(_with_people(label.get(r, r), people.get(r, 0)) for r in roles)


def describe(op, f, n):
    """proposal_describe.DESCRIBERS: one op -> {icon, text, details}."""
    a = f.get("access") or {}
    t, after = op.get("target") or {}, canonical((op.get("payload") or {}).get("roles"))
    label, before = a.get("labels") or {}, canonical(t.get("before"))
    opening = opens(before, after)
    text = "%s table %s: %s" % ("Open" if opening else "Close", n.table(t.get("tableId", t.get("table_id"))),
                                _who(after, label))
    det = ["Before: %s" % _who(before, label)]
    if a.get("in"):
        det.append("Get access: " + ", ".join(_with_people(r["name"], r["people"]) for r in a["in"]))
        if a.get("rows") is not None:
            det.append("The table has %d record%s now" % (a["rows"], "" if a["rows"] == 1 else "s"))
        for r in a["in"]:
            extra = (["%d hidden field%s" % (r["hidden"], " stays hidden" if r["hidden"] == 1 else "s stay hidden")] if r.get("hidden") else []) + \
                    (["only the records of this role's row rule"] if r.get("rowRule") else [])
            if extra:
                det.append("%s: %s" % (r["name"], ", ".join(extra)))
    if a.get("out"):
        det.append("Lose access: " + ", ".join(a["out"]))
    det.append("Works at once, without Publish. A role sees the table on the pages it can open; a new page works after Publish")
    return {"icon": "access", "text": text, "details": det}


def opened_tables(ops):
    """Names (`as`) of the new tables this proposal also opens."""
    return {str(_t(op))[len("$table:"):] for op in ops_of({"ops": ops}) if str(_t(op)).startswith("$table:")
            and opens(OWNER_ONLY, (op.get("payload") or {}).get("roles"))}


def _t(op):
    t = op.get("target") or {}
    return t.get("tableId", t.get("table_id"))
