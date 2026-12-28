# SPDX-License-Identifier: AGPL-3.0-or-later
"""Conditional visibility of record-FORM fields -- the SERVER twin.

Python mirror of frontend/src/utils/formVisibility.js (+ the leaf vocabulary of
frontend/src/utils/conditionEval.js). Both sides MUST stay in behavioural
lockstep: same operator tokens, same empty/number/text coercions, same
"a hidden controller's condition is NOT met" cascade, same fail-open on an
operator this build does not implement.

T152 stored the rule flat -- {logic, conditions:[{fieldId, op, value}]}. T947
replaced that private dialect with the condition TREE the table filters build --
{logicalOperator, conditions:[leaf|group]}, leaf {field, operator, value} -- and
this module upgrades the flat shape ON READ. Nothing is rewritten on disk here;
persisting the tree happens when the designer edits the rule.

The upgrade is SCHEMA-AWARE for the same reason as on the client: legacy
`contains` on a link field compared link LABELS, while the generic `contains` of
a tree compares the stringified cell -- for an array of chips that is JSON, so it
would match record ids. The Baserow field type therefore picks the token.

Used by router_recordform on submit: a hidden field's value is stripped and its
`required` is skipped.
"""

import json

from .date_tokens import (DATE_OP_BASE as _DATE_OP_BASE, cell_day, date_hit,
                          is_day, resolve_date_range, resolve_within_range)   # T1073

# The tokens both twins implement. Deliberately a subset of what FilterControl
# can build -- an operator the evaluators do not know is exactly the shape of
# T874 (a condition that compiled to silence). The date operators are in (T953),
# but for the FORM target only with an EXACT day (is_exact_day_value): a relative
# token asks whose clock is right, browser or server, and that is still open
# (T947 S4). The SECTION target answers it differently; see
# SECTION_VISIBILITY_OPS below (T1073).
VISIBILITY_OPS = {
    "equal", "not_equal",
    "contains", "contains_not",
    "higher_than", "higher_than_or_equal", "lower_than", "lower_than_or_equal",
    "empty", "not_empty",
    "boolean",
    "single_select_is_any_of", "single_select_is_none_of",
    "multiple_select_has", "multiple_select_has_not",
    "link_row_has", "link_row_has_not", "link_row_contains", "link_row_not_contains",
    "date_is", "date_is_not",
    "date_is_before", "date_is_on_or_before",
    "date_is_after", "date_is_on_or_after",
}

# T1073: the DATE family, and why it is a SECOND set rather than an addition to
# the one above. The clock question T947 S4 parked is really two questions with
# very different blast radii. For a FORM FIELD the server twin runs at SUBMIT and
# is security-bearing -- it strips the value of a hidden field and skips its
# `required` -- so a browser that says "today" and a server that says "yesterday"
# reject a legitimate submission. For a SECTION the only server-side twin is the
# PDF renderer, which runs on the server clock and is authoritative there by
# construction; the worst a disagreement can do is print a section the screen had
# hidden. Same tokens, so the form target keeps waiting and the section target
# does not.
#
# Whitelist ONLY what eval_leaf below actually executes: an operator that can be
# stored but not evaluated is T874 again, one layer up. `has_date_equal` (the
# element-wise lookup variant the client knows) is deliberately absent for that
# reason.
DATE_VISIBILITY_OPS = {
    "date_is", "date_is_not",
    "date_is_before", "date_is_on_or_before",
    "date_is_after", "date_is_on_or_after",
    "date_is_within",
}

SECTION_VISIBILITY_OPS = VISIBILITY_OPS | DATE_VISIBILITY_OPS


def is_exact_day_value(operator, value):
    """T953: may a FORM rule store this value? Any value for a non-date operator;
    for a date operator only `exact_date::<a real day>`, which both twins read
    without a clock."""
    if operator not in DATE_VISIBILITY_OPS:
        return True
    head, _, day = str(value or "").partition("::")
    return head == "exact_date" and is_day(day)


# T1076: the operators a STAT-sourced section rule may use. The subject there is
# a single number (an aggregate), not a cell, so the vocabulary collapses to the
# numeric comparisons plus presence -- a select or link operator would have
# nothing to bite on. Deliberately a SUBSET of VISIBILITY_OPS rather than a new
# dictionary: same tokens, same evaluator, so "higher_than" cannot come to mean
# two different things in two corners of the same feature.
STAT_RULE_OPS = {
    "equal", "not_equal",
    "higher_than", "higher_than_or_equal", "lower_than", "lower_than_or_equal",
    "empty", "not_empty",
}

_LEGACY_VALUELESS = {"empty", "not_empty"}

# Baserow field type -> the family the upgrade cares about. The client reads the
# panel's `uidt` (SingleSelect / MultiSelect / Links / Checkbox); the raw Baserow
# field this module gets carries `type`.
_BR_MULTI = {"multiple_select"}
_BR_LINK = {"link_row"}
_BR_BOOL = {"boolean"}


def _field_type(fld):
    return (fld or {}).get("type") if isinstance(fld, dict) else None


# ── legacy -> tree ──────────────────────────────────────────────────────────
def _legacy_operator(op, value, ftype):
    if op in ("empty", "not_empty"):
        return op
    if op in ("eq", "neq"):
        positive = op == "eq"
        if isinstance(value, bool) or ftype in _BR_BOOL:
            return "boolean"
        if ftype in _BR_MULTI or isinstance(value, list):
            return "multiple_select_has" if positive else "multiple_select_has_not"
        if ftype in _BR_LINK:
            return "link_row_contains" if positive else "link_row_not_contains"
        return "equal" if positive else "not_equal"
    if op in ("contains", "not_contains"):
        positive = op == "contains"
        if ftype in _BR_LINK:
            return "link_row_contains" if positive else "link_row_not_contains"
        if ftype in _BR_MULTI:
            return "multiple_select_has" if positive else "multiple_select_has_not"
        return "contains" if positive else "contains_not"
    return {
        "gt": "higher_than",
        "gte": "higher_than_or_equal",
        "lt": "lower_than",
        "lte": "lower_than_or_equal",
        "has_any": "multiple_select_has",
        "has_none": "multiple_select_has_not",
    }.get(op)


def _legacy_value(value, operator):
    if operator == "boolean":
        return "true" if (value is True or str(value) == "true") else "false"
    if isinstance(value, list):
        return ",".join(_scalar_str(v) for v in value)
    if value is None:
        return ""
    return _scalar_str(value)


def _upgrade_leaf(c, by_id):
    fid, op = c.get("fieldId"), c.get("op")
    if not isinstance(fid, str) or not fid or not op:
        return None
    ftype = _field_type((by_id or {}).get(fid))
    operator = _legacy_operator(op, c.get("value"), ftype)
    if not operator:
        return None
    leaf = {"field": fid, "operator": operator}
    if op not in _LEGACY_VALUELESS:
        leaf["value"] = _legacy_value(c.get("value"), operator)
    return leaf


def _upgrade_node(node, by_id):
    raw = node.get("conditions") if isinstance(node, dict) else None
    conditions = []
    for c in (raw if isinstance(raw, list) else []):
        if not isinstance(c, dict):
            continue
        if c.get("type") == "group":
            g = _upgrade_node(c, by_id)
            if g["conditions"]:
                merged = dict(c)
                merged.update(g)
                conditions.append(merged)
            continue
        if c.get("field") is None and c.get("fieldId") is not None:
            leaf = _upgrade_leaf(c, by_id)
            if leaf:
                conditions.append(leaf)
            continue
        conditions.append(c)
    logical = node.get("logicalOperator") if isinstance(node, dict) else None
    if logical is None and isinstance(node, dict):
        logical = node.get("logic")
    return {"logicalOperator": "or" if str(logical or "and").lower() == "or" else "and",
            "conditions": conditions}


def upgrade_visible_when(vw, by_id=None):
    """Either dialect -> canonical tree, or None when nothing evaluable remains
    (which means ALWAYS VISIBLE, never hidden)."""
    if not isinstance(vw, dict) or not isinstance(vw.get("conditions"), list) or not vw["conditions"]:
        return None
    tree = _upgrade_node(vw, by_id)
    return tree if tree["conditions"] else None


def visible_when_field_ids(node, out=None):
    """Every field id a rule READS, in either dialect (leaves + nested groups).
    The reverse index (dependencies.py) and the designer badge ask this."""
    if out is None:
        out = []
    conds = node.get("conditions") if isinstance(node, dict) else None
    for c in (conds if isinstance(conds, list) else []):
        if not isinstance(c, dict):
            continue
        if c.get("type") == "group":
            visible_when_field_ids(c, out)
        else:
            fid = c.get("field") if c.get("field") is not None else c.get("fieldId")
            if fid is not None:
                out.append(fid)
    return out


# ── leaf evaluation (mirror of conditionEval.evalLeaf, visibility subset) ────
def _scalar_str(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _obj_label(x):
    if not isinstance(x, dict):
        return _scalar_str(x)
    for k in ("value", "title", "name", "label"):
        val = x.get(k)
        if val is not None:
            return _obj_label(val) if isinstance(val, dict) else _scalar_str(val)
    return ""


def _as_number(v):
    if isinstance(v, (bool, list, tuple, dict)):   # never a number; do not print them to find out
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except Exception:
        return None


def _elem_labels(raw):
    arr = raw if isinstance(raw, (list, tuple)) else ([] if raw is None else [raw])
    return [_obj_label(x) if isinstance(x, dict) else _scalar_str(x) for x in arr]


def _truthy(v):
    return v is True or v == 1 or str(v).lower() == "true"


def eval_leaf(leaf, raw, unknown_op="drop"):
    """One leaf against one raw cell value. Returns True/False, or None when the
    leaf is incomplete or (with unknown_op='drop') carries an operator this build
    does not implement -- the parent then ignores it, so a rule written by a newer
    build can never blank a field here."""
    if not isinstance(leaf, dict):
        return None
    operator = leaf.get("operator")
    field = leaf.get("field") if leaf.get("field") is not None else leaf.get("fieldId")
    if not field or not operator:
        return None
    value = leaf.get("value")

    is_list = isinstance(raw, (list, tuple))
    # T2691: these read a list entry by entry, so it is not turned into one text for them.
    by_entry = operator in ("empty", "not_empty", "boolean", "multiple_select_has",
                            "multiple_select_has_not", "link_row_contains", "link_row_not_contains")
    if raw is None or (is_list and by_entry):
        raw_str = ""
    elif isinstance(raw, dict):
        raw_str = _obj_label(raw)
    elif is_list:
        raw_str = json.dumps(raw, ensure_ascii=False)
    else:
        raw_str = _scalar_str(raw)
    raw_num, val_num = _as_number(raw), _as_number(value)
    val_str = _scalar_str(value)
    num_eq = raw_num is not None and val_num is not None and raw_num == val_num
    opts = [o.strip() for o in val_str.split(",") if o.strip()]

    if operator == "equal":
        return raw_str == val_str or num_eq
    if operator == "not_equal":
        return raw_str != val_str and not num_eq
    if operator == "contains":
        return val_str.lower() in raw_str.lower()
    if operator == "contains_not":
        return val_str.lower() not in raw_str.lower()
    if operator in ("higher_than", "higher_than_or_equal", "lower_than", "lower_than_or_equal"):
        if raw_num is None or val_num is None:
            return False
        return {
            "higher_than": raw_num > val_num,
            "higher_than_or_equal": raw_num >= val_num,
            "lower_than": raw_num < val_num,
            "lower_than_or_equal": raw_num <= val_num,
        }[operator]
    if operator == "empty":
        return len(raw) == 0 if is_list else raw_str in ("", "null", "undefined")
    if operator == "not_empty":
        return len(raw) > 0 if is_list else raw_str not in ("", "null", "undefined")
    # T1073: the DATE family. A relative token resolves on the SERVER clock, and
    # only a SECTION rule can carry one (its server-side reader is the PDF
    # renderer, and a document is authored here). A FORM rule stores exact days
    # only (T953, is_exact_day_value), so it never touches the clock.
    if operator in _DATE_OP_BASE:
        lo, hi = (resolve_within_range(val_str or "today")
                  if operator == "date_is_within"
                  else resolve_date_range(val_str or "today"))
        if not lo or not hi:
            return False
        day = cell_day(raw)
        hit = date_hit(day, _DATE_OP_BASE[operator], lo, hi)
        # "is not" on an empty cell stays FALSE rather than flipping to true:
        # an absent date is SQL NULL, and NULL fails a negation too.
        return (bool(day) and not hit) if operator == "date_is_not" else hit
    if operator == "boolean":
        on = any(_truthy(x) for x in _elem_labels(raw)) if is_list else _truthy(raw)
        return (val_str == "true") == bool(on)
    if operator in ("single_select_is_any_of", "single_select_is_none_of"):
        hit = raw_str != "" and any(o.lower() == raw_str.lower() for o in opts)
        if operator == "single_select_is_any_of":
            return hit
        return raw_str != "" and not hit
    if operator in ("multiple_select_has", "multiple_select_has_not"):
        titles = [t for t in _elem_labels(raw) if t]
        hit = any(o.lower() == t.lower() for o in opts for t in titles)
        return (bool(opts) and hit) if operator == "multiple_select_has" else not hit
    if operator in ("link_row_contains", "link_row_not_contains"):
        titles = _elem_labels(raw)
        hit = any(val_str.lower() in t.lower() for t in titles)
        return hit if operator == "link_row_contains" else not hit
    if operator in ("link_row_has", "link_row_has_not"):
        try:
            cond_ids = [str(x.get("id")) for x in json.loads(val_str)]
        except Exception:
            cond_ids = []
        row_ids = [str(r.get("id")) for r in (raw if is_list else []) if isinstance(r, dict)]
        hit = any(cid in row_ids for cid in cond_ids)
        if operator == "link_row_has":
            return bool(cond_ids) and hit
        return not hit
    return None if unknown_op == "drop" else False


def eval_node(node, value_of, is_hidden=None, unknown_op="drop"):
    """Recursively evaluate a node. `value_of(field_id)` hands back the raw cell;
    `is_hidden(field_id)` marks a controller that is itself hidden, whose
    condition counts as NOT met (False -- not dropped, which is why no operator
    can express it). Returns None when nothing evaluable is left."""
    conds = node.get("conditions") if isinstance(node, dict) else None
    if not isinstance(conds, list) or not conds:
        return None
    results = []
    for c in conds:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "group":
            r = eval_node(c, value_of, is_hidden, unknown_op)
        else:
            fid = c.get("field") if c.get("field") is not None else c.get("fieldId")
            if is_hidden is not None and fid is not None and is_hidden(fid):
                r = False
            else:
                r = eval_leaf(c, value_of(fid), unknown_op)
        if r is None:
            continue
        results.append(bool(r))
    if not results:
        return None
    return any(results) if str(node.get("logicalOperator") or "and").lower() == "or" else all(results)


def eval_visible_when(vw, value_of, by_id=None, is_hidden=None):
    tree = upgrade_visible_when(vw, by_id)
    if tree is None:
        return True
    res = eval_node(tree, value_of, is_hidden)
    return True if res is None else bool(res)   # nothing evaluable == visible


def hidden_field_ids(widgets, data, by_id, max_iter=10):
    """Set of 'field_XXXX' ids hidden by visibleWhen, given the flat widget map,
    the (title-keyed) submitted data and the field_<id> -> raw-field map. A
    condition referencing a controller that is itself hidden counts as NOT met
    (fixpoint, capped)."""
    rules = {}
    for w in (widgets or {}).values():
        if not isinstance(w, dict) or w.get("type") != "field":
            continue
        cfg = w.get("config") or {}
        fid = cfg.get("fieldId")
        tree = upgrade_visible_when(cfg.get("visibleWhen"), by_id) if fid else None
        if tree:
            rules[fid] = tree
    hidden = set()
    if not rules:
        return hidden

    def value_of(fid):
        fld = (by_id or {}).get(fid)
        title = fld.get("name") if isinstance(fld, dict) else None
        return data.get(title) if title else None

    for _ in range(max_iter):
        changed = False
        for fid, tree in rules.items():
            # T1501: this used to inline the two lines eval_visible_when already is,
            # which left the "nothing evaluable == visible" rule written twice in one
            # module -- and made eval_visible_when look dead, when what was actually
            # missing was its caller. The JS twin has always routed hiddenFieldIds
            # through evalVisibleWhen; this restores the same shape on our side, so
            # the fail-open rule has ONE home and both mirrors have the same one.
            # `tree` is already upgraded here, and upgrade_visible_when is idempotent
            # on a tree, so passing it through costs nothing.
            vis = eval_visible_when(tree, value_of, None, lambda c: c in hidden)
            if not vis and fid not in hidden:
                hidden.add(fid)
                changed = True
            elif vis and fid in hidden:
                hidden.discard(fid)
                changed = True
        if not changed:
            break
    return hidden
