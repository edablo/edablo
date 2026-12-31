# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/link_reverse.py -- T2713: the picker filter of a link field, asked from the other side.
#
# Orders.Machine offers only machines that are ready. Its reverse field, Machines.Orders,
# writes the same link, so adding an order THERE must follow the same filter: the record on
# screen (the machine) has to pass it. link_scope adds this clause for every caller, so the
# list a person picks from and the check of a write (link_targets) cannot differ.
#
# Only the field's own filter (field_meta.linkFilter). A widget's filter belongs to its widget.
# The record on screen is read as it is stored. A record that is being created has no stored
# values yet, so it is not judged: "+ New" in a linked list keeps working.
import json
from collections import defaultdict

from . import sql_ident as _sid
from .filters_sql import _build_where_from_br_filters
from .permissions_linkfilter import (_collect_dynamic_filter_refs, _field_link_filter,
                                     _link_filter_has_conditions, _resolve_dynamic_filter_values)
from .row_scope import settle_me
from .schema_lookup import field_catalog, link_meta, link_meta_many, select_options_many

# A filter that compares with the candidate ("the same customer") is asked once per different
# value. Beyond this many a LIST is not narrowed by it; a write names its few ids and always is.
MAX_ASKED = 500


def reverse_filter(cur, current, table_id, fid):
    """(the other table, the filter of the link's other side), or None."""
    meta = link_meta(cur, fid)
    twin = meta and meta[2]
    if not twin or int(twin) == int(fid):
        return None
    tree = _field_link_filter(meta[0], f"field_{twin}", (current or {}).get("tenant_id"))
    return (int(meta[0]), tree) if tree else None


def _values(cur, table_id, cols, only):
    """{row id: {field_<n>: value}} of the candidates, in the shapes a dynamic filter value
    has (permissions_linkfilter._source_row_values): a link as a JSON list of {id}, a select
    as its label."""
    here = {f"field_{f[0]}": f[0] for f in field_catalog(cur, table_id)}
    nums = {c: here[c] for c in sorted(cols) if c in here}   # a field that is gone has no value
    links = link_meta_many(cur, list(nums.values()))
    plain = [c for c, n in nums.items() if n not in links]
    names = {n: {o[0]: o[1] for o in rows} for n, rows in select_options_many(cur, [nums[c] for c in plain]).items()}
    where, params = ("AND id = ANY(%s)", [list(only)]) if only is not None else ("", [])
    cur.execute(f"SELECT {', '.join(['id', *(_sid.col(nums[c]) for c in plain)])} FROM {_sid.tbl(table_id)} "
                f"WHERE NOT trashed {where}", params)
    out = {r[0]: {c: names.get(nums[c], {}).get(v, v) if isinstance(v, int) else v for c, v in zip(plain, r[1:])}
           for r in cur.fetchall()}
    for c, n in nums.items():
        if n not in links:
            continue
        target, relation, twin = links[n][:3]
        src, dst = _sid.link_relation_cols(table_id, target, n, twin)
        linked = defaultdict(list)
        cur.execute(f'SELECT "{src}", "{dst}" FROM "{_sid.rel(relation)}" WHERE "{src}" = ANY(%s) ORDER BY 1, 2', (list(out),))
        for row_id, other in cur.fetchall():
            linked[row_id].append({"id": other})
        for row_id, values in out.items():
            values[c] = json.dumps(linked[row_id])
    return out


def reverse_clause(cur, current, table_id, fid, row_id, only=None):
    """(sql, params, True when the answer depends on the record on screen). The sql narrows
    the candidates (`id`) of link field `fid` for the stored record `row_id`; `only` = the
    ids a write adds."""
    found = reverse_filter(cur, current, table_id, fid)
    if not found:
        return "", [], False
    if not row_id:
        return "", [], True
    other, tree = found
    rows = field_catalog(cur, table_id)

    def passes(settled):
        """The condition "the record on screen passes this filter"."""
        if not _link_filter_has_conditions(settled):
            return None                     # nothing left to ask: everything passes
        frag, params = _build_where_from_br_filters(
            cur, table_id, settle_me(cur, table_id, json.dumps(settled), current, rows), rows, current["tenant_id"])
        return (f"EXISTS (SELECT 1 FROM {_sid.tbl(table_id)} t WHERE t.id = %s AND NOT t.trashed{frag})",
                [int(row_id), *params]) if frag else None

    cols, uses_self = _collect_dynamic_filter_refs(tree)
    if not cols and not uses_self:
        asked = passes(tree)
        return (f" AND {asked[0]}", asked[1], True) if asked else ("", [], True)
    groups = defaultdict(list)
    for cid, values in _values(cur, other, cols, only).items():
        groups[(cid if uses_self else None, json.dumps(values, default=str, sort_keys=True))].append((cid, values))
    if len(groups) > MAX_ASKED and only is None:
        return "", [], True
    good = []
    for members in groups.values():
        cid, values = members[0]
        asked = passes(_resolve_dynamic_filter_values(tree, values, cid))
        if asked:
            cur.execute(f"SELECT {asked[0]}", asked[1])
        if not asked or cur.fetchone()[0]:
            good += [m[0] for m in members]
    return " AND id = ANY(%s)", [good], True
