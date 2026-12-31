# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1744 -- THE ROW BOUNDARY. One function, AND-ed into every read of a table.

WHAT WAS WRONG. Before this module a role was a boundary around BUTTONS and
COLUMNS and nothing else. /api/baserow/tables/{id}/data took its `filters` FROM
THE CLIENT and compiled them to SQL; the designer's widget filter was assembled
in the browser (occurrences.py still says so: "toWhereString lives client-side
only -- T45 decision"); and no filter anywhere could say "the person asking".
So any user allowed to open a widget could re-issue its own request with
`filters=` empty and receive the WHOLE table, and the scenario a panel like this
exists for -- "a foreman sees their own jobs" -- could not be configured at all.
Everything the audit of 2026-09-19 listed under 5.1 poz. 1 follows from those
two sentences.

WHAT THIS IS. A rule per (TABLE, ROLE), stored by the owner, compiled HERE, on
the server, and AND-ed into the WHERE of every read. The client cannot send it,
cannot see it and cannot take it off, because it is never in the request.
the maintainer's decision of 2026-09-19 fixes the grain: per TABLE and ROLE, not per
widget -- a boundary that lives on the widget moves when a designer moves a
widget, and there are eleven surfaces that read a table without one. The
designer's widget filter stays exactly what it was, PRESENTATION.

THE FOUR RULES OF THE MODEL, and what each one is protecting against:

  1. NO RULE MEANS EVERY ROW. A table nobody has written a rule for is
     unrestricted, and a role with no rule on a table sees all of it. Absence of
     a rule is not absence of access. The opposite default would turn this
     ticket into a migration of every existing tenant, and a boundary that
     arrives by breaking working screens gets switched off.

  2. OWNER IS NEVER SCOPED. The owner is the one who writes the rules; a rule
     that can hide rows from the person maintaining it is a trap door. The one
     exception is View-As (T1857): an owner who PREVIEWS a role is scoped as
     that role (gate_roles), because a preview that shows rows the role is
     refused is a preview that lies. It only narrows -- the preview is honored
     solely for a real owner, and leaving View-As restores everything.

  3. MORE ROLES NEVER SEE LESS. A user's rules are OR-ed, and a role with no
     rule on the table opens it outright. This follows the rest of the system,
     where the role set is a SET and every gate passes when ANY role passes;
     the alternative (AND) would mean granting somebody an extra role could
     silently take rows away, which is the sort of thing nobody debugs twice.

  4. ANYTHING WE CANNOT RESOLVE DENIES. This is the whole reason the module is
     written the way it is, so it is worth listing the four ways a boundary like
     this fails OPEN if nobody stops it:
       a. the rules file is there and will not parse  -> RowScopeUnreadable,
          which the routers turn into 503, never a 200 with unscoped rows;
       b. the rule mentions a field that has been renamed or deleted. This
          one has TWO halves and the module knew only the first until the beta
          run measured the second. Named by TITLE: filters_sql drops the
          condition, so a one-condition rule compiles to an EMPTY fragment, and
          an empty fragment is "no restriction" -- a rule that HAS conditions
          and produced nothing is the signature, and it DENIES. Named by
          `field_<id>`, which is the DEFAULT keying: the condition is NOT
          dropped, the compiler trusts the id and emits SQL for a column that
          does not exist, so every read of that table 500s for that role.
          unknown_field_ids() catches that one, here and at save time;
       c. {{currentUser}} on a request whose identity will not resolve --
          substituted to '' it would match every unassigned row, so
          user_tokens.substitute refuses and we deny;
       d. the table has rules but the caller holds no role at all -> deny;
       e. no caller, or a caller with no tenant. This one is invisible without
          reading tenant_paths: a missing tenant id resolves to the DEFAULT
          tenant, so the permissive branch would answer with ANOTHER tenant's
          rules -- and with that tenant configuring none, with no restriction.
     Every one of those answers "no rows" rather than "all rows", and every one
     of them is loud: b through e go through swallow() so the owner can find out
     WHY a screen went empty instead of guessing.

WHERE IT IS CALLED FROM, and how it is kept called. Eleven read paths, listed in
backend/scripts/check_row_scope_coverage.py, which fails the lint when a module
grows a read of a table without going through here. The list is the gate: a new
read surface either joins it or explains itself in it.

HOW THE SQL FITS. The fragment this returns is shaped exactly like the one
_build_where_from_br_filters returns -- ' AND (...)' , with the base table
aliased `t`, because that is what the compiler emits (its EXISTS subqueries say
`mc."..."=t.id`). Every grid/aggregate/chart/pivot/stat query already aliases
its table `t`, so the fragment drops in next to the client filter. For the two
alias-free callers (the link picker's `WHERE NOT trashed AND (...)`), use
row_scope_id_clause(), which wraps the same fragment in `id IN (SELECT t.id ...)`
-- the shape link_scope already uses for the developer link filter.
"""
import json
import logging
import re

from .row_scope_options import gone_options, shown_options   # T2692
from .filters_sql import _build_where_from_br_filters
from .observability.swallow import swallow
from .permissions import gate_roles   # T1857
from .permissions_common import refuse_unreadable
from .pg import pg_connect
from .row_scope_store import RowScopeUnreadable, rules_for_table   # noqa: F401  (re-export: routers catch it)
from .schema_lookup import link_meta as _link_meta   # T1762: what a link points at
from .filter_ops import canonical_op   # T2659
from .filter_tree_shape import parse_filters   # T2659
from .scoped_cache import ScopedTTLCache   # T2659
from . import people_map as _people   # T1762: account -> the customer's own person row
from .schema_lookup import field_catalog
from . import user_tokens as _utok

_log = logging.getLogger("edablo.row_scope")


def denial_fallback(current, where, **ctx):
    """swallow() -- unless `current` is the owner's dry run (T2193).

    widget_scope_preview.measure() marks the session-shaped `current` it builds
    with widget_scope.DRY_RUN_KEY. There a denial is the MEASURED answer, not a
    fallback: a bare role set has no identity, so a {{currentUser}} rule cannot
    resolve, and the screen reports exactly that (`usable: false`,
    `admitted: 0`). swallow() turned each such measurement into an ERROR-level
    GlitchTip issue (#308-#310, 2026-11-06). Under the mark it logs at INFO;
    the same denial on a real read still goes through swallow()."""
    from .widget_scope import DRY_RUN_KEY
    if isinstance(current, dict) and current.get(DRY_RUN_KEY):
        bits = " ".join(f"{k}={v!r}" for k, v in ctx.items())
        _log.info("[dry-run] %s denied%s", where, f" {bits}" if bits else "")
        return
    swallow(where, **ctx)

# The fragment that hides everything. A bare `AND false`: PostgreSQL folds it,
# the row count is 0 and every aggregate is NULL -- which is the honest answer
# about a scope holding nothing, and is already how router_aggregate describes
# an empty id list.
DENY_SQL = " AND false"


def _has_conditions(node) -> bool:
    """True when a filter tree carries at least one real LEAF, at any depth.

    The empty envelope FilterControl seeds ({logic:'AND', conditions:[]}) is not
    a rule, and neither is a tree of empty groups. This is the test rule 4b
    stands on: a tree that HAS a leaf and compiled to nothing was silently
    dropped, and must deny."""
    if isinstance(node, list):
        return any(_has_conditions(x) for x in node)
    if not isinstance(node, dict):
        return False
    if node.get("type") == "condition" or node.get("field"):
        return True
    for key in ("filters", "conditions", "groups"):
        if _has_conditions(node.get(key)):
            return True
    return False


# Same scan the aggregation routers use to role-check field tokens inside a
# serialized tree (link_dim_filter, router_pivot): the ids are text in JSON, so
# a regex is the honest tool and over-matching costs nothing here.
_FIELD_TOKEN_RE = re.compile(r"field_(\d+)")


def unknown_field_ids(tree, field_rows):
    """The field ids a rule names that the table does NOT have. Sorted, unique.

    WHY THIS IS NOT COVERED BY "compiled to nothing" (rule 4b), which is what
    this module assumed until it was measured. The compiler drops a condition
    whose field is named by TITLE and not found -- that path yields an empty
    fragment and denies. But a condition keyed `field_<id>`, which is the
    DEFAULT keying (rename-safe, so it is what the editor writes), is NOT
    dropped: the compiler trusts the id and emits `"field_999999"::text = %s`.
    Postgres then raises `column does not exist` on EVERY read of that table
    for that role -- so the boundary does hold (no rows are served), but it
    holds as a 500 with a cause nobody can guess, and the realistic way to get
    there is not a typo: it is deleting a field months after the rule was
    written. Checked at save time (a clear 422) and again here (a deny)."""
    have = {fid for fid, _n, _m in (field_rows or [])}
    return sorted({int(t) for t in _FIELD_TOKEN_RE.findall(json.dumps(tree))} - have)


def leaves(node):
    """Every condition LEAF of a rule tree, at any depth."""
    out = []
    if isinstance(node, list):
        for x in node:
            out.extend(leaves(x))
        return out
    if not isinstance(node, dict):
        return out
    if node.get("field") and node.get("type") != "group":
        out.append(node)
        return out
    for key in ("filters", "conditions", "groups"):
        out.extend(leaves(node.get(key)))
    return out


# The (field kind, operator) pairs on which {{currentUser}} identifies a person
# EXACTLY. Everything else is a SUBSTRING or an id lookup that a name cannot
# satisfy, and neither is an identity test:
#   * text `eq`/`neq` -- plain equality on the stored string;
#   * a user-ish field with the user operators -- filters_user._user_ids
#     resolves the operand against `TRIM(first||' '||last) ILIKE` OR
#     `email ILIKE`, with no wildcards, so it matches one account.
# A LINK field is the one that looks usable and is not: the only link operator
# that accepts a name at all is link_row_contains, which is ILIKE %name% on the
# related table's primary -- "Anna Kowal" would match "Anna Kowalska", and a
# boundary that leaks on a name prefix is not a boundary. The exact form exists
# (Collaborator or CreatedBy with user_is) and the save path says so.
_USER_MODELS = ("multiplecollaboratorsfield", "createdbyfield", "lastmodifiedbyfield")
_EXACT_TEXT_OPS = ("eq", "neq", "equal", "not_equal")
_EXACT_USER_OPS = ("user_is", "user_is_not", "user_is_exactly", "eq", "neq", "equal", "not_equal")


def token_match_is_exact(fmodel, oper):
    """May {{currentUser}} be trusted to identify ONE person on this pair?"""
    op = str(oper or "").strip().lower()
    if fmodel in _USER_MODELS:
        return op in _EXACT_USER_OPS
    if fmodel == "linkrowfield":
        return False
    return op in _EXACT_TEXT_OPS


def account_tokens(tree, field_rows, ident):
    """T2717: on a person field {{currentUser}} means this account, and two accounts may
    share a display name -- so the token is resolved by the e-mail where there is one."""
    email = str((ident or {}).get("email") or "").strip()
    if not email or "," in email:
        return tree
    model = {("field_%d" % fid): m for fid, _n, m in (field_rows or [])}
    model.update({n: m for _f, n, m in (field_rows or [])})
    out = json.loads(json.dumps(tree))
    for leaf in leaves(out):
        if model.get(leaf.get("field")) in _USER_MODELS and _utok.has_token(leaf.get("value")):
            leaf["value"] = _utok.substitute(leaf["value"], {**ident, "name": email})[0]
    return out


def inexact_token_leaves(tree, field_rows):
    """Leaves that carry {{currentUser}} on a pair that cannot match exactly.
    -> [(field, operator)], for the message the owner reads."""
    model = {("field_%d" % fid): m for fid, _n, m in (field_rows or [])}
    model.update({n: m for _f, n, m in (field_rows or [])})
    bad = []
    for leaf in leaves(tree):
        if not _utok.has_token(leaf.get("value")):
            continue
        oper = leaf.get("operator") or leaf.get("type") or "eq"
        if not token_match_is_exact(model.get(leaf.get("field")), oper):
            bad.append((leaf.get("field"), oper))
    return bad


# T2669, T2730: the operators that say more than "this person is linked", by their
# canonical names, and what each becomes once the person is a row id. "not exactly"
# keeps its own meaning; the other negations -- by record and by name alike -- are "no
# link to that row", which an empty link satisfies too, as in Baserow. "Has only me" is
# "exactly me": with one person the two differ in the empty link alone, and a record of
# nobody is not mine. Every operator that is not here is link_row_has.
_ME_OPS = {"link_row_is_exactly": "link_row_is_exactly", "link_row_has_only": "link_row_is_exactly",
           "neq": "link_row_has_not", "nanyof": "link_row_has_not",
           "link_row_has_not": "link_row_has_not", "link_row_not_contains": "link_row_has_not",
           "unlike": "link_row_has_not", "unlike_word": "link_row_has_not",
           "link_row_is_not_exactly": "link_row_is_not_exactly"}


def resolve_identity_leaves(cur, tid, tree, current, field_rows, probe=False):
    """T1762 -- rewrite {{currentUser}} on a LINK to the tenant's people table
    into the ROW ID of the caller, before any text substitution runs.

    -> (tree, unresolved) where `unresolved` lists the (field, reason) pairs
    that could NOT be turned into an identity.

    `probe` is for the SAVE path, and the distinction it draws is one the read
    path does not need. Two different things can go wrong here: the link CANNOT
    EVER carry an identity (no mapping, or it points at another table), or it
    can but THIS caller has no person row. At read time both deny. At save time
    only the first is a defect in the RULE -- the second is a fact about the
    owner writing it, who has every reason not to be a row in the customer's
    staff table while writing a rule for technicians. Refusing there rejects a
    correct rule for an irrelevant reason, which is what the first version of
    this did. Under `probe` such a leaf resolves to a placeholder id so the
    tree can be COMPILED, and is not reported. A link leaf left unresolved must
    DENY: the plain substitution behind us would turn it into a NAME, and a
    name on a link is either dropped (widening the filter) or matched as a
    substring (leaking on a shared surname) -- the two failures T1744 refused
    this pair for.

    Why here and not in user_tokens: that module substitutes into a STRING and
    cannot know a field's type or what a link points at. Identity needs both,
    so it runs one level up, where the field catalogue is in hand -- and it
    produces the `[{"id": N}]` shape the compiler already reads, so filters_sql
    learns nothing.

    The operator keeps its meaning (_ME_OPS), in a filter that presents rows and in one
    that decides WHO MAY READ WHAT alike: a role rule "not me" is everybody else's rows
    (T2730, the maintainer's decision of 2026-12-30; until then a boundary read it as "me"). So an
    unresolved person must never pass as "nobody": every boundary denies on `unresolved`."""
    tenant_id = current.get("tenant_id") if isinstance(current, dict) else None
    model = {("field_%d" % fid): m for fid, _n, m in (field_rows or [])}
    model.update({n: m for _f, n, m in (field_rows or [])})
    # No mapping, nothing to resolve -- and, as importantly, NO QUERY. A tenant
    # that never declared a people table is the common case, and asking the
    # database what a link points at only to conclude "not applicable" would
    # put a lookup on every scoped read of every table for a feature nobody
    # here uses. The leaves are then left to the exactness check, which refuses
    # them exactly as it did before T1762.
    if not _people.mapping_for(tenant_id):
        return tree, []
    fid_of = {("field_%d" % fid): fid for fid, _n, _m in (field_rows or [])}
    fid_of.update({n: fid for fid, n, _m in (field_rows or [])})
    unresolved = []
    out = json.loads(json.dumps(tree))          # copy: the caller keeps its own
    for leaf in leaves(out):
        fname = leaf.get("field")
        if model.get(fname) != "linkrowfield" or not _utok.has_token(leaf.get("value")):
            continue
        target = None
        fid = fid_of.get(fname)
        if fid is not None:
            meta = _link_meta(cur, fid)          # (target_tid, rel, twin, multi)
            target = meta[0] if meta else None
        value = _people.link_leaf_identity(cur, tenant_id, current, target) if target else None
        if value is None:
            mapped = bool(target) and _people.is_people_table(tenant_id, target)
            if mapped and probe:
                # The rule is sound; the person saving it simply is not in the
                # people table. Compile against a placeholder so the SHAPE can
                # be checked, and let the read path resolve the real id per
                # caller. Id 0 matches no row, which is the honest stand-in.
                value = [{"id": 0}]
            else:
                unresolved.append((fname, "no people row" if mapped
                                   else "link does not point at the mapped people table"))
                continue
        leaf["value"] = json.dumps(value)        # the shape _link_ref_ids reads
        said = canonical_op(leaf.get("operator") or leaf.get("type"))
        leaf["operator"] = _ME_OPS.get(said, "link_row_has")   # always by row id
    return out, unresolved


def rules_for_request(current, table_id):
    """-> (mode, trees) for this caller and table.

    mode is one of:
      'open'  -- no restriction applies (owner, or no rule reaches this caller)
      'rules' -- `trees` is the non-empty list of trees to OR together
      'deny'  -- the table is scoped and nothing lets this caller through

    Pure apart from the rules file: no cursor, no SQL. Tested directly."""
    tenant_id = current.get("tenant_id") if isinstance(current, dict) else None
    if not tenant_id:
        # No caller, or a caller carrying no tenant. Denying looks harsh for
        # what is usually a test stub, and it is the only safe answer: tenant
        # paths resolve a missing id to the DEFAULT tenant (tenant_paths.
        # _resolve_tenant), so the permissive branch here would answer this
        # request with SOMEBODY ELSE'S rules -- and with northwind configuring none,
        # answer it with no restriction at all. A stub that wants the open path
        # passes an owner: {"tenant_id": ..., "user": {"roles": ["owner"]}}.
        swallow("row_scope.no_caller", table_id=str(table_id))
        return "deny", []
    try:
        per_role = rules_for_table(tenant_id, table_id)
    except RowScopeUnreadable:
        # Rule 4a, converted HERE rather than at each of the eleven call sites:
        # a gate that cannot read its rules answers 503, never 200 with rows.
        # (refuse_unreadable must run inside an except block -- it reads the
        # live exception for its breadcrumb.)
        refuse_unreadable("row_scope.rules_unreadable",
                          table_id=str(table_id), tenant=str(tenant_id))
    if not per_role:
        return "open", []                      # rule 1: unscoped table
    roles = gate_roles(current)   # T1857: an owner in View-As is scoped as the preview
    if "owner" in roles:
        return "open", []                      # rule 2
    if not roles:
        # Rule 4d. A scoped table and a caller whose role set is empty: the
        # widget gates already deny by absence, and so does this.
        swallow("row_scope.no_roles", table_id=str(table_id), tenant=str(tenant_id))
        return "deny", []
    trees = []
    for role in sorted(roles):
        if role not in per_role:
            return "open", []                  # rule 3: an unrestricted role opens the table
        tree = per_role.get(role)
        if tree is None or not _has_conditions(tree):
            return "open", []                  # an explicitly empty rule restricts nothing
        trees.append(tree)
    return "rules", trees


def _compile(cur, tid, tree, current, field_rows):
    """One rule tree -> (sql_fragment, params), or None when it must deny.

    The tokens are resolved BEFORE compilation (user_tokens.substitute_tree), so
    the compiler sees a literal and needs to know nothing about identity. The
    rule is NOT put through reject_blocked_filter_fields: that gate exists to
    stop a CLIENT filtering by a column its role may not see, and this tree was
    written by the owner precisely to filter on columns the role cannot see."""
    gone = unknown_field_ids(tree, field_rows)
    if gone:
        # Rule 4b, the half that does not announce itself: compiling this would
        # emit SQL for a column that is not there and 500 the whole read.
        denial_fallback(current, "row_scope.rule_names_missing_field", table_id=str(tid),
                fields=",".join("field_%d" % f for f in gone))
        return None
    tree, unresolved = resolve_identity_leaves(cur, tid, tree, current, field_rows)
    if unresolved:
        # T1762. A link leaf we could not turn into a row id must not fall
        # through to the text substitution -- that is the substring/drop pair
        # T1744 refused this field type for.
        denial_fallback(current, "row_scope.identity_unresolved", table_id=str(tid),
                leaves=";".join("%s/%s" % (f, why) for f, why in unresolved))
        return None
    inexact = inexact_token_leaves(tree, field_rows)
    if inexact:
        # Rule 4f. A stored rule from before this check, or one whose field
        # changed type since. Matching "roughly the right person" is not a
        # boundary, so it denies rather than approximating.
        denial_fallback(current, "row_scope.inexact_identity_match", table_id=str(tid),
                leaves=";".join("%s/%s" % (f, o) for f, o in inexact))
        return None
    ident = _utok.identity_of(current)
    resolved, ok = _utok.substitute_tree(account_tokens(tree, field_rows, ident), ident)
    if not ok:
        denial_fallback(current, "row_scope.unresolved_user_token", table_id=str(tid))
        return None                             # rule 4c
    stale = gone_options(cur, leaves(resolved), field_rows,
                         shown_options(tid, current.get("tenant_id") if isinstance(current, dict) else None))
    if stale:
        denial_fallback(current, "row_scope.rule_names_gone_option", table_id=str(tid),
                leaves=";".join(stale))
        return None                             # rule 4b, for an option (T2692)
    frag, params = _build_where_from_br_filters(
        cur, tid, json.dumps(resolved), field_rows,
        current.get("tenant_id") if isinstance(current, dict) else None)
    if not frag:
        # Rule 4b. filters_sql already warned about each dropped condition; this
        # says what the DROP cost, which is the part nobody could see before.
        denial_fallback(current, "row_scope.rule_compiled_empty", table_id=str(tid))
        return None
    # Rule 4g -- EVERY condition must survive, not just one. An empty fragment
    # is only the signature when the rule had a SINGLE condition; an AND of two
    # where one drops compiles fine and is then enforced WIDER than it was
    # written, silently. Measured 2026-09-19: "GoneTitle = x AND Owner = me"
    # compiled to `"field_201"::text = %s` alone.
    # RESOLVED leaves, not the raw ones: a leaf carrying {{currentUser}} on a
    # user field compiles through _user_ids, which resolves an ACCOUNT -- given
    # the literal token it finds nobody, returns None, and this check would
    # read a perfectly good rule as "lost a condition" and deny it. (Caught by
    # check_row_scope_coverage on the first run after writing this loop.)
    for leaf in leaves(resolved):
        one, _p = _build_where_from_br_filters(
            cur, tid, json.dumps({"logicalOperator": "and", "conditions": [leaf]}),
            field_rows, current.get("tenant_id") if isinstance(current, dict) else None)
        if not one:
            denial_fallback(current, "row_scope.rule_lost_a_condition", table_id=str(tid),
                    field=str(leaf.get("field")),
                    operator=str(leaf.get("operator") or leaf.get("type")))
            return None
    return frag, params


def row_scope_where(cur, table_id, current, field_rows=None):
    """THE boundary. -> (sql_fragment, params); '' when nothing restricts this
    caller on this table.

    T2144 / T2147: the WIDGET boundary is AND-ed in here as well -- the rows the
    role's own widgets show. Joined in THIS function, not beside it, so every
    read path that reaches the boundary gets both with one call. With the Ask
    marker (widget_scope.ask_current -- a read made on behalf of the in-panel
    assistant, and nothing else sets it) it is the assistant's boundary; for
    every other read, since T2147, the panel's (see the comment below) --
    except a personal token, which since T2229 gets the assistant's."""
    frag, params = _rules_where(cur, table_id, current, field_rows)
    if frag == DENY_SQL:
        return frag, params
    # T2147 (S-19, the maintainer's decision of 2026-11-05: "the widget filter is a
    # boundary everywhere"). Until now the widget boundary was AND-ed in only
    # for a read carrying the Ask marker; every other read -- /data with no
    # page, global search, a record opened from a link, a picker, an aggregate,
    # an export, a personal token -- returned the whole table to a role whose
    # every widget shows a filtered part of it (northwind, table 861: 3440 rows in
    # the role's widget, 7707 from a bare GET /data). Now every read gets one:
    # the assistant's (strict, a table with no widget is denied) on the marker,
    # the PANEL's otherwise (widget_scope.panel_boundary). The row-scope rules
    # above stay the layer underneath -- the two are AND-ed, neither replaces
    # the other.
    from .widget_scope import is_ask, widget_scope_where
    # T2229 (the maintainer 2026-11-15: "token tez ma je ukrywac. Wiersze"): a personal
    # token reads with the ASSISTANT's boundary, not the panel's -- strict, and
    # not behind the per-tenant widget_boundary.json switch (off on northwind). The
    # team connector then returns exactly the rows "Zapytaj" would return for
    # the same person. The owner's own token is unrestricted in boundary()
    # (table_reach.unrestricted), so nothing changes for it. A token's link
    # picker is strict too: is_picker() only relaxes the PANEL boundary.
    sess = (current or {}).get("session") or {}
    strict = is_ask(current) or bool(sess.get("pat"))
    wfrag, wparams = widget_scope_where(cur, table_id, current, field_rows, panel=not strict)
    if wfrag == DENY_SQL:
        return DENY_SQL, []
    return frag + wfrag, [*params, *wparams]


def _rules_where(cur, table_id, current, field_rows=None):
    """The row-scope RULES alone (owner-written, per table and role) -- the
    body row_scope_where had before T2144.

    The fragment starts with ' AND ' and assumes the base table is aliased `t`,
    the same contract _build_where_from_br_filters has. Pass `field_rows` when
    the caller already has the field catalogue (every one of them does) -- it
    saves the second lookup, nothing more.

    Raises RowScopeUnreadable when the tenant's rules file is present and will
    not read; routers turn that into 503 via permissions_common.refuse_unreadable
    (rule 4a). It does NOT raise for a rule that cannot be compiled -- that is a
    configuration error, not an outage, and it denies."""
    tid = int(table_id)
    mode, trees = rules_for_request(current, tid)
    if mode == "open":
        return "", []
    if mode == "deny":
        return DENY_SQL, []
    if field_rows is None:
        field_rows = field_catalog(cur, tid)
    parts, params = [], []
    for tree in trees:
        built = _compile(cur, tid, tree, current, field_rows)
        if built is None:
            return DENY_SQL, []                 # one unusable rule denies; see rule 4
        frag, p = built
        # _build_where_from_br_filters hands back ' AND (...)'; strip the AND so
        # the pieces can be OR-ed (rule 3) without nesting the connective.
        parts.append(frag[len(" AND "):] if frag.startswith(" AND ") else "(%s)" % frag)
        params.extend(p)
    if not parts:
        return DENY_SQL, []
    return " AND (%s)" % " OR ".join(parts), params


def row_scope_id_clause(cur, table_id, current, field_rows=None, id_expr="id"):
    """The same boundary for a query that does NOT alias its table `t`.

    The link pickers select `FROM "database_table_N" WHERE NOT trashed AND ...`
    with bare column names, so a fragment written against `t` cannot be spliced
    in directly. Wrapping it in `id IN (SELECT t.id FROM ... t WHERE ...)` gives
    the alias its own scope -- the shape link_scope already uses for the
    developer link filter, for the same reason."""
    tid = int(table_id)
    frag, params = row_scope_where(cur, tid, current, field_rows)
    if not frag:
        return "", []
    if frag == DENY_SQL:
        return DENY_SQL, []
    # NOT a grouping dimension, so link_dim_filter cannot express it: that
    # module joins a DIFFERENT (linked) table in order to narrow this one,
    # whereas the subquery below narrows THIS table by its own rule and exists
    # only to give the compiler's `t` alias a scope of its own -- the picker
    # queries select bare columns with no alias at all.
    return (' AND %s IN (SELECT t.id FROM "database_table_%d" t WHERE NOT t.trashed%s)'   # noqa: link-dim
            % (id_expr, tid, frag), params)


def row_scope_ids(table_id, current):
    """The boundary as a SET OF ROW IDS. -> set[int], or None when nothing
    restricts this caller on this table.

    For the reader that does NOT build one SQL statement it can splice a WHERE
    into. The StatTile path is the whole reason this exists: it fetches rows
    through the Baserow REST client and narrows them in Python, and it already
    speaks in id sets (`_record_scope_ids` for the record scope,
    `_sql_filter_ids` for the filter), so the boundary joins that vocabulary
    instead of inventing a second one there. The cost is one id scan of the
    table -- the same cost `_sql_filter_ids` already pays on every filtered
    tile, which is why this is acceptable HERE and would not be in the grid.

    Opens its own connection: the callers in router_stat do not hold one."""
    tid = int(table_id)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        frag, params = row_scope_where(cur, tid, current)
        if not frag:
            return None
        if frag == DENY_SQL:
            return set()
        cur.execute('SELECT t.id FROM "database_table_%d" t WHERE NOT t.trashed%s'
                    % (tid, frag), params)
        return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()


def narrow_ids(scope_ids, table_id, current):
    """`scope_ids` (a set or None) narrowed by the row boundary. -> set or None.

    The two-line idiom every StatTile call site needs, written once: None means
    "unrestricted" on BOTH sides, so the combination is an intersection where
    both are sets and a pass-through where either is None."""
    mine = row_scope_ids(table_id, current)
    if mine is None:
        return scope_ids
    return mine if scope_ids is None else (scope_ids & mine)


def scoped_where(cur, table_id, filters, field_rows, current, dropped=None):
    """The client's filter AND the boundary, in one call. -> (sql, params).

    Every grid-shaped read should use THIS rather than calling the compiler and
    the boundary separately: two calls is two chances to add the first and
    forget the second, and the whole class of bug this ticket is about is a read
    path that forgot. Parameter order matters -- the client fragment's params
    come first because its SQL comes first.

    `dropped` (T1999) is handed to the compiler for the CLIENT filter only; the
    boundary below never reports through it -- a rule that cannot compile
    denies instead (see _compile)."""
    tid = int(table_id)
    tenant_id = current.get("tenant_id") if isinstance(current, dict) else None
    filters = settle_me(cur, tid, filters, current, field_rows)
    where_sql, where_params = _build_where_from_br_filters(
        cur, tid, filters, field_rows, tenant_id, dropped=dropped)
    scope_sql, scope_params = row_scope_where(cur, tid, current, field_rows)
    return where_sql + scope_sql, [*where_params, *scope_params]


NO_PEOPLE_ROW = "no people row"


def widget_filter_identity(cur, tid, tree, current, field_rows):
    """A WIDGET filter's {{currentUser}} link leaves resolved for this caller. -> tree

    T2482. The two reasons resolve_identity_leaves can give are not the same
    kind of thing, and only one of them is a defect:

      * "link does not point at the mapped people table" -- T2659: a second list
        of people is no error; any other table is, see blank_unresolved_me.
      * "no people row" -- the filter is fine; THIS caller is simply not a row
        in the staff table (the owner, a designer, the public demo's visitor).
        That is a fact about the account, exactly as the `probe` docstring says
        for the save path, and reporting it filed three ERROR issues per page
        open (GlitchTip #388, #400-#403 on demo-rental, where "Mechanic = me OR
        Mechanic stand-in = my e-mail" is the designed way to serve the visitor).

    For the second, the leaf's value becomes EMPTY instead of falling to the
    text pass. The text pass would turn it into the caller's NAME ('Anna
    Lewis'), and _link_ref_ids then parsed a name as JSON (#388) and the
    compiler dropped the leaf as an unusable operand (#402). An empty operand
    compiles to exactly the same SQL in every link operator -- no ids either
    way -- so what the widget shows does not change by a single row; the
    compiler still drops the leaf and still lists it in `dropped`, it just
    does not file it (is_unset_operand, T2423)."""
    tree, unres = resolve_identity_leaves(cur, tid, tree, current, field_rows)
    return blank_unresolved_me(cur, tid, tree, unres, current, field_rows)


# T2659: (tenant, table, field) already said, so an open page says it once, not per read.
_ME_SAID = ScopedTTLCache("me on a link to another table", 24 * 3600, maxsize=2000)
# These compare the linked record's NAME as text; every other link operator needs row ids.
_LINK_NAME_OPS = frozenset(("link_row_contains", "link_row_not_contains", "like", "unlike", "like_word", "unlike_word"))


def blank_unresolved_me(cur, tid, tree, unres, current, field_rows):
    """The "me" leaves nobody could resolve, made EMPTY in place. -> tree

    T2659 (GlitchTip 451-466, 474, 475). A template installed in a workspace that has
    its own list of people brings its own staff table, and its pages say "me" on a link
    to THAT table. This is decided and told to the designer (use.ownPeople, T2593): until
    the people are linked, everybody's entries are shown. So the leaf ends like the one
    of a caller with no people row: empty, dropped, listed in `dropped`, an info line.
    An operator that compares the NAME keeps the name -- it filters by it today, and what
    a widget shows must not change here.

    A target table with no e-mail field is no list of people at all: that filter is built
    wrongly for every caller, and it is reported -- once per table and field."""
    why_of = dict(unres)
    for leaf in leaves(tree):
        why = why_of.get(leaf.get("field"))
        if why is None or not _utok.has_token(leaf.get("value")):
            continue
        if why == NO_PEOPLE_ROW or canonical_op(leaf.get("operator") or leaf.get("type")) not in _LINK_NAME_OPS:
            leaf["value"] = ""
    no_row = sorted(f for f, why in why_of.items() if why == NO_PEOPLE_ROW)
    if no_row:
        _log.info("[row_scope] widget filter 'me' has no people row for this caller: table=%s leaves=%s",
                  tid, ",".join(no_row))
    tenant_id = current.get("tenant_id") if isinstance(current, dict) else None
    fid_of = {k: fid for fid, name, _m in field_rows for k in (name, "field_%d" % fid)}
    for field, why in why_of.items():
        key = (tenant_id, int(tid), fid_of.get(field))
        if why == NO_PEOPLE_ROW or _ME_SAID.get(key):
            continue
        _ME_SAID.put(key, True)
        meta = _link_meta(cur, key[2]) if key[2] is not None else None
        if meta and meta[0] and any(m == "emailfield" for _f, _n, m in field_catalog(cur, meta[0])):
            _log.info("[row_scope] widget filter 'me' points at a list of people this workspace does not use: "
                      "table=%s field=%s", tid, field)
        else:
            swallow("row_scope.widget_filter_identity_unresolved", table_id=str(tid), leaves="%s/%s" % (field, why))
    return tree


def settle_me(cur, tid, filters, current, field_rows):
    """A WIDGET filter (JSON text) with "me" resolved for this caller. -> JSON text

    THE one answer to "whose rows does `me` mean" for a filter a widget sends
    (T2667). scoped_where uses it, and so does every reader that has to call the
    compiler itself: the stat tile, a pivot's metric filter, the filter of a linked
    dimension. Until T2667 those resolved "me" as TEXT only, so on a link to the
    people table the condition was dropped and the tile counted everybody, beside
    a table that showed only mine. Role RULES do not come here (see _compile)."""
    # The client's filter may itself carry {{currentUser}} -- a designer writing
    # "Assigned = me" on a widget is presentation, not a boundary, but it is the
    # same token and resolves the same way.
    #
    # T1762: identity FIRST, text second, and the order is the whole point. On a
    # link to the mapped people table the token must become a ROW ID; if the
    # text pass ran first it would already be a NAME, and a name on a link is
    # either dropped (the filter silently widens) or matched as a substring.
    # A link leaf that cannot be resolved is left alone deliberately: this is
    # PRESENTATION, so it degrades to the pre-T1762 behaviour rather than
    # emptying a widget the designer is looking at -- the boundary, which is
    # where being wrong matters, denies instead (see _compile).
    if filters and isinstance(current, dict):
        try:
            _tree = parse_filters(filters)   # T2659: a wrong shape is a 422 BEFORE it is walked
        except (ValueError, TypeError):
            _tree = None   # deny-ok: the widget's own filter; the row boundary is added below either way
        if _tree is not None:
            filters = json.dumps(widget_filter_identity(cur, tid, _tree, current, field_rows))
    return _utok.resolve_filters(filters, _utok.identity_of(current))
