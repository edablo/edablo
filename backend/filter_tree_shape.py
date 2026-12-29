# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/filter_tree_shape.py -- T2317 (GlitchTip 357).

The filter compiler (filters_sql.build_group) reads a decoded filter tree as a
dict all the way down. A caller that sent `filters=[]` (python-requests,
2026-12-03) reached it with a LIST and the read answered 500 with
AttributeError. Every caller of _build_where_from_br_filters -- table data,
stat, aggregate, row scope -- shares that one entry, so the shape is settled
there, once, before any compiling:

- an EMPTY tree (`[]`, `{}`, `null`) means "no filter", exactly like an absent
  parameter -- normalised to `{}`;
- any other shape the compiler cannot read is the caller's error and answers
  422 naming where the tree went wrong. Never a guess at what a list "meant":
  ANDing a bare list would be a silent reinterpretation on a path that also
  carries row-scope rules.

T2659 (GlitchTip 468-470): the check goes down to the condition. `field` and the
operator are TEXT; a number, a list or an object there crashed the compiler (500).
A null field is refused, never skipped: a skipped condition would widen the answer.
"""
import json

from fastapi import HTTPException

_LEAF_KEYS = ("filters", "conditions")
MAX_FILTER_DEPTH = 8      # T2430: LIVE max is 2 levels; deeper is a RecursionError waiting to be sent


def _bad(path, what):
    raise HTTPException(status_code=422, detail={
        "error": "Malformed filter tree: %s at %s." % (what, path),
        "expected": '{"filter_type": "AND"|"OR", "filters": [ {condition} | '
                    '{"type": "group", ...} ], "groups": [ {group} ]}'})


def _check_leaf(leaf, path, stored):
    """T2659: field and operator are text. `stored`: the raw tree of a stat tile, where
    a condition without a field yet is a normal editing state."""
    field = leaf.get("field", "")
    if not isinstance(field, str) and not (stored and field is None):
        _bad(path + ".field", "a field must be text, got %s" % type(field).__name__)
    for key in ("operator", "type"):
        if leaf.get(key) is not None and not isinstance(leaf[key], str):
            _bad("%s.%s" % (path, key), "an operator must be text, got %s" % type(leaf[key]).__name__)


def _check_group(node, path, depth=1, stored=False):
    if depth > MAX_FILTER_DEPTH and not stored:   # a stat tile's own tree never had the limit (T2391)
        raise HTTPException(status_code=400, detail="This filter is nested too deeply (limit %d levels)." % MAX_FILTER_DEPTH)
    if not isinstance(node, dict):
        _bad(path, "a group must be an object, got %s" % type(node).__name__)
    for key in _LEAF_KEYS + ("groups",):
        items = node.get(key)
        if items is None:
            continue
        if not isinstance(items, list):
            _bad("%s.%s" % (path, key), "expected a list, got %s" % type(items).__name__)
        for i, item in enumerate(items):
            where = "%s.%s[%d]" % (path, key, i)
            if key == "groups" or (isinstance(item, dict) and item.get("type") == "group"):
                _check_group(item, where, depth + 1, stored)
            elif not isinstance(item, dict):
                _bad(where, "a condition must be an object, got %s" % type(item).__name__)
            else:
                _check_leaf(item, where, stored)


def normalized_filter_tree(tree, stored=False):
    """-> a dict the compiler can read ({} = no filter); 422 on any other shape."""
    if tree is None or tree == [] or tree == {}:
        return {}
    try:
        _check_group(tree, "filters", stored=stored)
    except RecursionError:
        raise HTTPException(status_code=400, detail="This filter is nested too deeply.")
    return tree


def parse_filters(raw):
    """json.loads + normalized_filter_tree. A tree nested past the interpreter's own
    limit is a 400 (T2430), not a RecursionError that reads as a server fault."""
    try:
        return normalized_filter_tree(json.loads(raw))
    except RecursionError:
        raise HTTPException(status_code=400, detail="This filter is nested too deeply (limit %d levels)." % MAX_FILTER_DEPTH)


def require_tree_size(tree, limit):
    """400 when a tree holds more than `limit` groups and conditions. For the trees that
    are evaluated in Python; the SQL compiler counts as it builds (filter_limits)."""
    nodes, todo = 0, [tree]
    while todo:
        node = todo.pop()
        for key in _LEAF_KEYS + ("groups",):
            for item in (node.get(key) or []):
                nodes += 1
                if nodes > limit:
                    raise HTTPException(status_code=400, detail="This filter is too large (limit %d conditions)." % limit)
                if isinstance(item, dict) and (key == "groups" or item.get("type") == "group"):
                    todo.append(item)
    return tree


# -- T2659: the parts of a request body -----------------------------------------
def filter_text(raw, what="filters"):
    """A filter as a request body carries it: JSON TEXT of a tree, '' for none. 422 for
    any other type -- an object used to compile to NO filter, and the answer was the
    whole table. Text that is no JSON at all stays the compiler's business (T1300)."""
    if raw is None or raw == "" or raw == [] or raw == {}:
        return ""
    if not isinstance(raw, str):
        raise HTTPException(status_code=422, detail="%s must be the filter as JSON text, got %s." % (what, type(raw).__name__))
    try:
        parse_filters(raw)
    except ValueError:
        return raw
    return raw


def object_part(raw, what):
    """One part of a request body that must be an object; {} when absent."""
    if raw and not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail="%s must be an object, got %s." % (what, type(raw).__name__))
    return raw or {}


def object_list(raw, what):
    """A list of objects from a request body, unchanged (the caller judges an empty one)."""
    if isinstance(raw, list) and not all(m is None or isinstance(m, dict) for m in raw):
        raise HTTPException(status_code=422, detail="%s must be a list of objects." % what)
    return raw
