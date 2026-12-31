# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/filter_field_gate.py  (T1423)
# Which fields a saved filter tree FILTERS BY, and the gate that refuses when
# one of them is hidden from the caller's role.
#
# The leak this closes: the server strips hidden COLUMNS from what it returns,
# but never looked at what the client filters ON. A role that cannot see
# "Stawka" could still ask `Stawka > 1000` and read the answer off the count.
# That is an oracle: repeat with a different bound and the value falls out by
# bisection, so roleAccess stopped hiding the value and only hid the column.
#
# Kept OUT of filters_sql.py deliberately, for two reasons. The compiler is
# shared with trees the OWNER configured -- link filters, link dimension
# filters -- where filtering on a field the viewer cannot see is legitimate
# narrowing, not an attack; the gate belongs where the tree arrives FROM THE
# CLIENT. (filters_sql.py also sits exactly on its size cap, so the choice was
# not free either way.)
import json
import re

from fastapi import HTTPException


def _tree_of(filters):
    """The filter as a dict, or None when there is nothing to gate."""
    if not filters:
        return None
    try:
        tree = json.loads(filters) if isinstance(filters, str) else filters
    except (ValueError, TypeError):
        # The compiler answers "" (no filter) for a malformed tree, so there is
        # nothing to gate -- and refusing here would turn a client typo into a
        # 403 on a request that filters nothing.
        # deny-ok: no filter is compiled, so no field is asked about
        return None
    return tree if isinstance(tree, dict) else None


def filter_leaves(tree):
    """Every condition of a filter tree, at any depth.

    T2391: ONE walk for both readers below, and a SUPERSET of what any evaluator
    reads. It used to take "filters" OR ELSE "conditions" (as the SQL compiler
    does) and to stop at depth 20. The Python evaluator of the stat tile reads
    "conditions" only and has no depth limit, so {"filters": [], "conditions":
    [<a hidden field>]} -- or the same condition wrapped in 21 groups -- passed
    the gate and was evaluated. Both lists are walked now, with no limit (an
    explicit stack: json.loads has already bounded the depth)."""
    stack, out = [tree], []
    while stack:
        group = stack.pop()
        if not isinstance(group, dict):
            continue
        for key in ("filters", "conditions"):
            items = group.get(key)
            for cond in items if isinstance(items, list) else []:
                if not isinstance(cond, dict):
                    continue
                if cond.get("type") == "group":
                    stack.append(cond)
                else:
                    out.append(cond)
        subs = group.get("groups")
        stack.extend(subs if isinstance(subs, list) else [])
    return out


def field_col(name, name_to_fid=None):
    """'field_N' behind a condition's field (an id or a TITLE), or None.

    Canonical: `field_0012` is field_12 to the compiler, so it is here (T2391).
    A title is tried as sent AND stripped -- the SQL compiler strips it, the
    Python evaluator does not, and a title may really end in a space."""
    raw = str(name or "")
    fname = raw.strip()
    if fname.startswith("field_"):
        try:
            return "field_%d" % int(fname.split("_", 1)[1])
        except (ValueError, IndexError):
            pass                       # a title that merely starts like an id
    names = name_to_fid or {}
    fid = names.get(raw, names.get(fname))
    return None if fid is None else "field_%d" % fid


def _names(field_rows):
    return {fname: fid for fid, fname, _fmodel in (field_rows or [])}


def filter_field_cols(filters, field_rows) -> set:
    """The set of 'field_N' columns a filter tree actually filters by.

    A column this misses is a condition an evaluator still applies -- the gate
    would pass and the oracle would stay open -- so it reads every shape any of
    them reads (filter_leaves). A title that does not resolve is dropped by the
    evaluators too: it filters nothing and leaks nothing. A title is read as sent
    and stripped, for the two evaluators (field_col): when they differ, both count."""
    names = _names(field_rows)
    said = [str(leaf.get("field") or "") for leaf in filter_leaves(_tree_of(filters))]
    return {c for s in said for c in (field_col(s, names), field_col(s.strip(), names)) if c}


def _norm_value(v):
    """One spelling per value, so a config `true` and a client "true" compare equal."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):    # T2391: {kind:'field', fieldId} -- key order is not a difference
        return json.dumps(v, sort_keys=True)
    return str(v).strip()


def leaf_key(cond, name_to_fid=None):
    """(col, canonical op, value) of one condition, or None for an unknown field."""
    from .filter_ops import canonical_op
    col = field_col(cond.get("field"), name_to_fid)
    if col is None:
        return None
    op = cond.get("operator") or cond.get("type") or ""
    return (col, canonical_op("" if op == "condition" else op), _norm_value(cond.get("value")))


def filter_leaf_keys(filters, field_rows=None) -> set:
    """(col, canonical op, value) for every condition of a filter tree.

    Reads BOTH shapes: the client/br shape (`filters`, `type` = the operator)
    and the designer FilterControl shape (`conditions`, `type` = "condition",
    `operator`). The same walk as `filter_field_cols`, so a column can never be
    seen by one and missed by the other."""
    names = _names(field_rows)
    return {k for k in (leaf_key(leaf, names) for leaf in filter_leaves(_tree_of(filters))) if k}


def _is_filter_tree(d) -> bool:
    """A dict shaped like a stored filter tree: the designer FilterControl shape
    ({logicalOperator, conditions:[...]}) or the serialized br shape
    ({filter_type, filters:[...]})."""
    if not isinstance(d, dict):
        return False
    for key in ("conditions", "filters"):
        items = d.get(key)
        if isinstance(items, list) and any(
                isinstance(c, dict) and ("field" in c or c.get("type") == "group")
                for c in items):
            return True
    return False


# Conditions that paint a row and filter nothing; the panel never sends one as a filter.
_PAINT_KEYS = ("colorRules",)
_BUTTON_KEYS = ("buttons", "recordButtons")


def _widget_config_trees(w, current=None):
    """Every filter tree a DESIGNER stored anywhere on a widget.

    T1869 (the maintainer 2026-10-13: whatever the designer put in a widget's filter must
    never stop the viewer from seeing the data): a GENERIC walk over the whole
    widget dict, not a list of known paths. T1858 listed five paths (developer
    filter, view userFilter, envelope user tabs, flat config.filters) and the
    pivot's own trees -- rows.filter, rows.group.filter, metrics[].filter,
    config.userTabs[].filters -- were not on it, so Biuro > Urlopy went to a 403
    for every non-owner role. A list of paths goes stale with the next widget
    type; the shape of a filter tree does not. Over-collecting is bounded: an
    exemption only ever admits a client condition that EQUALS one the designer
    stored (field + operator + value), so a tree found by this walk can at most
    let the viewer repeat a condition the designer already applies.

    T2444: with `current`, only what that caller is SHOWN lends its conditions --
    not a tab or chip limited to another role, not a button they may not press,
    and not a colour rule."""
    from .permissions import button_pressable
    from .permissions_common import can_access_widget, gate_roles
    roles = None if current is None else gate_roles(current)
    trees = []

    def shown(node):
        return roles is None or can_access_widget(roles, {
            "visibleTo": node.get("visibleTo"), "ownerOnly": bool(node.get("ownerOnly"))})

    def walk(node, depth=0):
        if depth > 40:
            return
        if isinstance(node, dict):
            if not shown(node):
                return
            if _is_filter_tree(node):
                trees.append(node)   # its nested groups are walked by filter_leaf_keys
                return
            for k, v in node.items():
                if roles is not None and k in _PAINT_KEYS:
                    continue
                if roles is not None and k in _BUTTON_KEYS and isinstance(v, list):
                    v = [b for b in v if button_pressable(b, current)]
                walk(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                walk(v, depth + 1)

    walk(w)
    return trees


def widget_config_filter_keys(current, page_id, widget_id, table_id) -> set:
    """T1858: the condition keys the widget's DESIGNER configured. Empty without a
    widget context or when the page/widget cannot be resolved -- the gate then
    refuses every condition on a hidden field.

    T2444: from the interface the caller is served -- the draft only for a
    designer (widget_context.namespaces). It used to read the draft for everyone,
    so a condition a designer was still trying out could already be asked by any
    role. And only from a widget that reads `table_id`, the table asked about."""
    if not page_id or not widget_id:
        return set()
    # T1869: the exemption is borrowed from a widget the CALLER names, and more
    # endpoints now name one (List Levels, stat multi). A widget the role may not
    # open lends nothing -- checked here, once, instead of trusting every caller
    # to have run the widget gate first.
    from .permissions import is_widget_accessible
    if not is_widget_accessible(current, page_id, widget_id):
        return set()
    from .permissions_common import _load_page_config, _find_widget
    from .widget_context import namespaces, reads_table
    tenant_id = (current or {}).get("tenant_id")
    keys = set()
    for ns in namespaces(current):
        w = _find_widget(_load_page_config(page_id, tenant_id, ns), widget_id)
        if w is None or not reads_table(w, table_id):
            continue
        for tree in _widget_config_trees(w, current):
            keys |= filter_leaf_keys(tree)
    return keys


_FIELD_TOKEN_RE = re.compile(r"field_(\d+)")


def blocked_token_hits(filter_str, blocked_cols, exempt=None, field_rows=None) -> set:
    """T1869: the blocked columns a filter string touches that the designer did
    NOT configure -- the ONE token gate for the raw-scan callers (pivot metric
    filters, link-dimension filters, List Levels filters).

    Those callers scan the serialized string for `field_<id>` tokens anywhere
    (over-blocking a literal that merely looks like a token is the safe
    direction) rather than walking the tree, and until now each kept its own
    copy of the loop with no notion of a designer exemption. Same rule as
    `reject_blocked_filter_fields`: a blocked column passes only when EVERY
    condition on it is an exact (field, op, value) match of one in `exempt`; a
    blocked token that is not a condition's field at all (a value, a stray
    literal) still counts -- fail-closed."""
    blocked = set(blocked_cols or ())
    if not blocked or not filter_str:
        return set()
    frag = filter_str if isinstance(filter_str, str) else json.dumps(filter_str)
    hit = ({"field_" + t for t in _FIELD_TOKEN_RE.findall(frag)}
           | filter_field_cols(frag, field_rows)) & blocked
    if not hit or not exempt:
        return hit
    leaves = filter_leaf_keys(frag, field_rows)
    keyed = {c for (c, _o, _v) in leaves}
    bad = {c for (c, o, v) in leaves if c in hit and (c, o, v) not in exempt}
    return bad | (hit - keyed)


def reject_blocked_filter_fields(filters, field_rows, blocked_cols, where: str = "filter",
                                 exempt=None):
    """403 if a CLIENT-supplied filter tree touches a field the role may not see.

    Refuses rather than silently dropping the condition: dropping would WIDEN
    the result set (the caller gets MORE rows than they asked for and no way to
    know), which is the exact silence T1155 catalogued for dropped conditions.
    A refusal is also the honest answer -- the caller asked about a field that,
    as far as their role is concerned, does not exist.

    T1858: `exempt` = condition keys the widget's DESIGNER configured
    (widget_config_filter_keys). Those conditions are configuration, not a
    question the viewer asked: a list that merely filters on a hidden field must
    not go empty for the role it hides the field from. Only an EXACT match
    (field + operator + value) is exempt, so a viewer still cannot ask their own
    question about a hidden field -- the oracle T1423 closes stays closed.
    """
    if not blocked_cols:
        return
    blocked = set(blocked_cols)
    if exempt:
        hit = {col for (col, op, val) in filter_leaf_keys(filters, field_rows)
               if col in blocked and (col, op, val) not in exempt}
        # a blocked field the leaf walk could not key (no field match) still
        # counts through the column walk -- fail-closed.
        hit |= (filter_field_cols(filters, field_rows) & blocked) - {
            k[0] for k in filter_leaf_keys(filters, field_rows)}
    else:
        hit = filter_field_cols(filters, field_rows) & blocked
    if hit:
        raise HTTPException(
            status_code=403,
            detail="No access to one or more fields used in the %s" % where)


def field_rows_from_cols(cols) -> list:
    """`field_rows` shape (fid, title, model) from a {title: "field_N"} map.

    Lets a caller that already holds a cached column map gate TITLE-keyed
    conditions exactly as the compiler resolves them, without a second schema
    query.
    """
    out = []
    for name, col in (cols or {}).items():
        if isinstance(col, str) and col.startswith("field_"):
            try:
                out.append((int(col.split("_", 1)[1]), name, ""))
            except (ValueError, IndexError):
                continue
    return out
