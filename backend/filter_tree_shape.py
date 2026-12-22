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
"""
from fastapi import HTTPException

_LEAF_KEYS = ("filters", "conditions")
MAX_FILTER_DEPTH = 8      # T2430: LIVE max is 2 levels; deeper is a RecursionError waiting to be sent


def _bad(path, what):
    raise HTTPException(status_code=422, detail={
        "error": "Malformed filter tree: %s at %s." % (what, path),
        "expected": '{"filter_type": "AND"|"OR", "filters": [ {condition} | '
                    '{"type": "group", ...} ], "groups": [ {group} ]}'})


def _check_group(node, path, depth=1):
    if depth > MAX_FILTER_DEPTH:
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
                _check_group(item, where, depth + 1)
            elif not isinstance(item, dict):
                _bad(where, "a condition must be an object, got %s" % type(item).__name__)


def normalized_filter_tree(tree):
    """-> a dict the compiler can read ({} = no filter); 422 on any other shape."""
    if tree is None or tree == [] or tree == {}:
        return {}
    _check_group(tree, "filters")
    return tree


def parse_filters(raw):
    """json.loads + normalized_filter_tree. A tree nested past the interpreter's own
    limit is a 400 (T2430), not a RecursionError that reads as a server fault."""
    import json
    try:
        return normalized_filter_tree(json.loads(raw))
    except RecursionError:
        raise HTTPException(status_code=400, detail="This filter is nested too deeply (limit %d levels)." % MAX_FILTER_DEPTH)
