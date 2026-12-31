# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1744 -- owner-only HTTP surface over the row-visibility rules.

GET  /api/row-scope             the whole tenant's rules: {tables:{tid:{role:tree}}}
GET  /api/row-scope/{table_id}  one table's rules (what the editor opens with)
PUT  /api/row-scope/{table_id}  set or clear ONE (table, role) rule

ONE SURFACE, NOT TWO. The sketch in T1744 offered a choice -- edit the rules in
Workspace > Roles, or in the table's settings -- and said to pick one. Roles
won: the question an owner asks is "what may this role see", they ask it about
every table at once, and the answer has to be reviewable in one place. A rule
hidden in the settings of the table it applies to can only be audited by opening
every table in turn, which is how a boundary ends up with a hole nobody knew
about. The routes are keyed by table because that is the storage grain; the
SCREEN is per role.

A PUT CARRIES ONE RULE, deliberately. A whole-map PUT lets a tab that loaded ten
minutes ago silently drop a rule somebody added in between -- and what it would
drop is a restriction, i.e. the failure is always in the unsafe direction.

THE DRY RUN IS THE POINT OF THE 422. Every rule is compiled here, at save time,
against the real table. A rule that compiles to nothing -- a field renamed away,
an operator the compiler does not implement for that field kind -- would DENY
every row at read time (row_scope rule 4b), and the owner would find out by a
user reporting an empty screen. Compiling at save turns that into a message at
the moment the mistake is made, which is the only moment it is cheap.
"""
import json

from fastapi import APIRouter, Body, Depends, HTTPException

from .row_scope_options import gone_options, shown_options   # T2692
from .deps import get_current_user
from .filters_sql import _build_where_from_br_filters
from .permissions_common import require_owner   # T1347: shared owner gate
from .pg import pg_connect
from .roles_pool import ROLE_POOL, active_slots
from .row_scope import (_has_conditions, inexact_token_leaves, leaves,
                        resolve_identity_leaves, unknown_field_ids)
from .row_scope_store import RowScopeUnreadable, identity_map, load, set_rule, set_identity_map
from .schema_lookup import field_catalog
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int   # T2513
from .tenant_settings import load_tenant_roles
from . import people_map as _people
from . import user_tokens as _utok

router = APIRouter()


def _payload(tenant_id) -> dict:
    """The tenant's rules plus the vocabulary the editor needs to render them:
    which role slots are active, and which token spellings are legal. Sent
    together so the screen cannot offer a token the server will not resolve."""
    cfg = load_tenant_roles(tenant_id)
    return {
        "tables": {str(tid): per_role for tid, per_role in sorted(load(tenant_id).items())},
        "roles": [r for r in active_slots(cfg) if r != "owner"],
        "roleLabels": {slot: (cfg.get(slot) or {}).get("label") or slot for slot in ROLE_POOL},
        "tokens": list(_utok.TOKENS),
        # T1762: the screen needs to know whether a link rule is even offerable,
        # and the 422 it would otherwise meet is a worse way to find out.
        "identity": identity_map(tenant_id),
    }


@router.get("/api/row-scope")
def get_row_scope(current=Depends(get_current_user)):
    """Every row rule in the tenant. Owner-only: these ARE the access rules, and
    a role that could read them could read which columns it is being filtered on."""
    require_owner(current)
    try:
        return _payload(current.get("tenant_id"))
    except RowScopeUnreadable as exc:
        # The owner is the one person who can fix the file, so say so plainly
        # rather than answering "no rules" and letting them believe it.
        raise HTTPException(503, "row_scope.json exists but could not be read: %s"
                            % type(exc.__cause__ or exc).__name__)


@router.get("/api/row-scope/{table_id}")
def get_table_row_scope(table_id: str, current=Depends(get_current_user)):
    require_owner(current)
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current.get("tenant_id"))
    try:
        data = _payload(current.get("tenant_id"))
    except RowScopeUnreadable as exc:
        raise HTTPException(503, "row_scope.json exists but could not be read: %s"
                            % type(exc.__cause__ or exc).__name__)
    data["tableId"] = tid
    data["rules"] = data["tables"].get(str(tid)) or {}
    return data


def _dry_run(cur, tid, tree, tenant_id, current):
    """Compile the rule now, so a rule that would hide everything is a 422 here
    instead of an empty screen for somebody else later. Raises HTTPException."""
    field_rows = field_catalog(cur, tid)
    if not field_rows:
        raise HTTPException(422, "table %d has no fields to filter on" % tid)
    # A condition keyed `field_<id>` is NOT dropped when the id is unknown --
    # the compiler trusts it and emits SQL for a column that is not there, so
    # the rule would save cleanly and then 500 every read of the table for that
    # role. Measured on the beta run for T1744; "compiles to nothing" only ever
    # described the title-keyed half. Caught here AND at read time (deny).
    gone = unknown_field_ids(tree, field_rows)
    if gone:
        raise HTTPException(
            422,
            "this rule names %s, which this table does not have. A rule keyed by "
            "field id is not dropped when the field is gone -- it would compile to "
            "SQL for a missing column and fail every read of this table for that "
            "role. Re-point the condition at a live field."
            % ", ".join("field_%d" % f for f in gone))
    # T1762: a link to the tenant's DECLARED people table can carry an identity
    # after all -- the token becomes the caller's ROW ID and the comparison is
    # an equality, not a substring. Resolve first, then judge what is left: the
    # exactness check below is about leaves no mapping could rescue.
    tree, unresolved = resolve_identity_leaves(cur, tid, tree, current, field_rows, probe=True)
    if unresolved:
        mapped = _people.mapping_for(tenant_id)
        raise HTTPException(
            422,
            "%s uses {{currentUser}} on a LINK, and %s. A link can carry an "
            "identity only when it points at the table this workspace has "
            "declared as its people table, and the person saving the rule has a "
            "row there -- then the match is on the row ID, which is exact. %s"
            % (", ".join(f for f, _why in unresolved),
               "; ".join(why for _f, why in unresolved),
               "Map your people table under Workspace > Roles > Row visibility."
               if not mapped else
               "The people table is mapped, but this link points somewhere else."))

    bad = inexact_token_leaves(tree, field_rows)
    if bad:
        raise HTTPException(
            422,
            "%s uses {{currentUser}} on a field/operator that cannot identify ONE "
            "person. On a LINK field the only operator that accepts a name is a "
            "SUBSTRING match on the related table's primary, so \"Anna Kowal\" would "
            "also match \"Anna Kowalska\" -- close enough for a display filter, not "
            "for a boundary. Use a Collaborator or Created-by field with \"is\", a "
            "link to the mapped people table, or compare a plain text field with "
            "\"is\"."
            % ", ".join("%s (%s)" % (f, o) for f, o in bad))

    # Text substitution AFTER identity, same order as the read path -- see
    # resolve_identity_leaves. `_ok` is ignored on purpose: whether the OWNER's
    # own identity resolves says nothing about the user the rule will run for;
    # what is under test is whether the tree COMPILES.
    resolved, _ok = _utok.substitute_tree(tree, _utok.identity_of(current))
    frag, _params = _build_where_from_br_filters(
        cur, tid, json.dumps(resolved), field_rows, tenant_id)
    if not frag:
        raise HTTPException(
            422,
            "this rule compiles to nothing -- every condition in it was dropped "
            "(a renamed or deleted field, or an operator that does not apply to "
            "that field type). Saved as-is it would hide EVERY row from that "
            "role, so it is refused here instead.")
    # Every condition must survive, not just one: an AND of two where one drops
    # compiles fine and is then enforced WIDER than it was written.
    stale = gone_options(cur, leaves(resolved), field_rows, shown_options(tid, tenant_id))
    if stale:
        raise HTTPException(
            422,
            "this rule names an option that does not exist (%s). Pick one of the "
            "options the field has now." % ", ".join(stale))
    for leaf in leaves(resolved):
        one, _p = _build_where_from_br_filters(
            cur, tid, json.dumps({"logicalOperator": "and", "conditions": [leaf]}),
            field_rows, tenant_id)
        if not one:
            raise HTTPException(
                422,
                "the condition on %s (%s) compiles to nothing -- that operator does "
                "not apply to that field type. The rest of the rule WOULD compile, "
                "so saving it would enforce a rule wider than the one written."
                % (leaf.get("field"), leaf.get("operator") or leaf.get("type")))


@router.put("/api/row-scope/{table_id}")
def put_table_row_scope(table_id: str, body: dict = Body(...),
                        current=Depends(get_current_user)):
    """Set (`rule` = a filter tree) or clear (`rule` = null) one role's rule on
    one table. Body: {"role": "role3", "rule": {...}|null}."""
    require_owner(current)
    tid = request_int(table_id, "table id")
    tenant_id = current.get("tenant_id")
    require_table_in_tenant(tid, tenant_id)

    role = (body.get("role") or "").strip().lower()
    if role not in ROLE_POOL:
        raise HTTPException(422, "unknown role slot %r" % body.get("role"))
    if role == "owner":
        # Rule 2 of the model. Accepting it would store a rule that is never
        # read, which is worse than refusing: the owner would believe it works.
        raise HTTPException(422, "the owner is never row-scoped -- see backend/row_scope.py")

    rule = body.get("rule")
    if rule is not None and not isinstance(rule, dict):
        raise HTTPException(422, "rule must be a filter tree object, or null to clear it")
    if rule is not None and not _has_conditions(rule):
        # An empty envelope restricts nothing, and storing it would read as "a
        # rule exists here" in the editor while behaving as "no rule". Clearing
        # is what the caller meant.
        rule = None

    if rule is not None:
        conn = pg_connect()
        try:
            _dry_run(conn.cursor(), tid, rule, tenant_id, current)
        finally:
            conn.close()

    try:
        set_rule(tenant_id, tid, role, rule)
    except (RowScopeUnreadable, ValueError) as exc:
        raise HTTPException(422, str(exc))
    return _payload(tenant_id)


def _measured_current(tenant_id, login, roles):
    """A session-shaped `current` for the person (or the bare role set) the
    owner wants measured. Never the owner's own session: the point is to see
    the boundary as SOMEBODY ELSE meets it. A login carries an identity, so
    `{{currentUser}}` in a designer filter resolves; a bare role list does not,
    and a widget whose filter needs one is then reported unusable."""
    from .permissions_common import coerce_roles
    if login:
        from .tenant_manager import get_tenant_user
        pu = get_tenant_user(login.strip().lower(), tenant_id)
        if not pu:
            raise HTTPException(404, "No such user in this workspace.")
        return {"tenant_id": tenant_id,
                "user": {"roles": pu.get("roles") or [pu.get("role")], "name": pu.get("name"),
                         "designer": bool(pu.get("designer")), "developer": bool(pu.get("developer"))},
                "session": {"login": login.strip().lower()}}
    got = sorted(coerce_roles([r.strip() for r in (roles or "").split(",") if r.strip()]) - {"owner"})
    if not got:
        raise HTTPException(422, "Name a user (login=) or one or more role slots (roles=role1,role2).")
    return {"tenant_id": tenant_id, "user": {"roles": got}, "session": {}}


@router.get("/api/row-scope-widgets")
def get_widget_boundary(login: str = None, roles: str = None, current=Depends(get_current_user)):
    """T2147 (S-19) / T2161 pt 4: the widget boundary, measured for one person
    or role set -- "what this role sees".

    the maintainer's decision of 2026-11-05 makes a list's designer filter a boundary on
    EVERY read. This is the dry run that goes with it (widget_scope_preview):
    for every table the role can reach, whether it stays `whole`, is cut to its
    `lists` (pages and record cards, each BY NAME), is shown on `cards` only,
    is on `none` (closed) or `hidden`; how many rows are left out of how many;
    and what every tile / chart / pivot on that table will count. It measures
    what switching ON would do, whatever `panelEnforced` says. Owner-only,
    counts only."""
    require_owner(current)
    from . import widget_scope, widget_scope_preview
    if not (login or "").strip() and not (roles or "").strip():
        # The screen asks for the switch alone before anybody is picked.
        return {"login": None, "roles": [], "unrestricted": False, "tables": None,
                "panelEnforced": _panel_enforced_or_503(current.get("tenant_id"))}
    who = _measured_current(current.get("tenant_id"), login, roles)
    try:
        tables = widget_scope_preview.measure(who)
    except RowScopeUnreadable as exc:
        raise HTTPException(503, "row_scope.json exists but could not be read: %s"
                            % type(exc.__cause__ or exc).__name__)
    return {"login": (login or "").strip().lower() or None,
            "roles": sorted(who["user"]["roles"]),
            "unrestricted": widget_scope.role_unrestricted(who),
            # T2161: `tables` is what the boundary WOULD do; this says whether it does.
            "panelEnforced": _panel_enforced_or_503(current.get("tenant_id")),
            "tables": tables}


def _panel_enforced_or_503(tenant_id) -> bool:
    from . import widget_boundary
    try:
        return widget_boundary.panel_enforced(tenant_id)
    except widget_boundary.WidgetBoundaryUnreadable as exc:
        raise HTTPException(503, "widget_boundary.json exists but could not be read: %s"
                            % type(exc.__cause__ or exc).__name__)


@router.put("/api/row-scope-widgets")
def put_widget_boundary(body: dict = Body(...), current=Depends(get_current_user)):
    """T2161 pt 1: switch the widget boundary on PANEL reads on or off for this
    workspace. Owner-only, audited. Body: {"panel": true|false} -- a literal
    boolean, so a client that sends "false" as a string switches nothing on.

    OFF is the default for every tenant (widget_boundary.py). The assistant's
    boundary (T2144) is not behind this switch."""
    require_owner(current)
    want = body.get("panel")
    if not isinstance(want, bool):
        raise HTTPException(422, "panel must be true or false")
    from . import audit as _audit, widget_boundary
    tenant_id = current.get("tenant_id")
    before = _panel_enforced_or_503(tenant_id)      # also: never overwrite a file we cannot read
    after = widget_boundary.set_panel(tenant_id, want)
    if before != after:
        _audit.log_change("widget_boundary.panel", None, None,
                          {"panel": {"from": before, "to": after}}, current)
    return {"panelEnforced": after}


@router.get("/api/row-scope-identity/me")
def get_my_person(current=Depends(get_current_user)):
    """T1931: {"tableId", "rowId", "state"} -- the declared people table and the
    CALLER's own row in it (people_map.person_of names the states). For any signed-in user: a create form
    shows the person the server is about to write, and the form designer learns
    which link fields may carry that default. It answers about the caller only
    and returns no field value; the name comes from the link options endpoint,
    under that endpoint's own gates."""
    tenant_id = current.get("tenant_id")
    table_id = _people.mapping_for(tenant_id).get("tableId")
    if not table_id:
        return {"tableId": None, "rowId": None, "state": "unknown"}
    conn = pg_connect()
    try:
        state, rid = _people.person_of(conn.cursor(), tenant_id, current)
    finally:
        conn.close()
    return {"tableId": int(table_id), "rowId": rid, "state": state}


@router.put("/api/row-scope-identity")
def put_identity_map(body: dict = Body(...), current=Depends(get_current_user)):
    """Declare which table holds people and which column of it carries the
    address they log in with. Body: {"tableId": <id>|null, "emailField":
    "field_<id>"}; tableId null clears it.

    WHY THIS IS DECLARED AND NOT DETECTED. Finding "the people table" by looking
    for a table with an e-mail column, or by its name, is a guess -- and a wrong
    guess does not fail here, it scopes rows by the wrong person. There is no
    external signal for which of a customer's tables MEANS people, so it has to
    be recorded.

    Validated against the real catalogue: the table must belong to the tenant
    and the column must exist ON it. An owner meets a mistake here, while
    looking at the picker -- the alternative is every link rule refusing later
    for a reason that points at the rule rather than at this setting."""
    require_owner(current)
    tenant_id = current.get("tenant_id")
    raw_tid = body.get("tableId")
    if raw_tid is None:
        set_identity_map(tenant_id, None, None)
        _people.clear_cache(tenant_id)
        return _payload(tenant_id)

    tid = request_int(raw_tid, "tableId")
    require_table_in_tenant(tid, tenant_id)
    col = str(body.get("emailField") or "").strip()
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cols = {"field_%d" % fid: model for fid, _n, model in field_catalog(cur, tid)}
    finally:
        conn.close()
    if col not in cols:
        raise HTTPException(
            422, "%r is not a field of that table -- pick the column that holds "
                 "the e-mail address each person logs in with." % col)
    try:
        ident = set_identity_map(tenant_id, tid, col)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    # The cache answers "who is this account", so a changed mapping must not be
    # served from it for even one request.
    _people.clear_cache(tenant_id)
    return _payload(tenant_id)
