# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1109 -- the ONE way to group by a LINKED field and put conditions on it.

Three widgets reach through a link_row field to group by the target table's
primary value: the chart's X axis, the chart's stacking group, and both pivot
dimensions. Every one of them needs the same four things:

  1. resolve the relation (junction table, target table, primary field),
  2. build the two JOINs,
  3. role-gate the target table's primary field AND every field the filter
     touches,
  4. compile a SECOND filter tree against the TARGET table and inject it into
     the query's shared WHERE.

Before this module (1)-(3) lived twice (router_chart inline, router_pivot's
_dim_sql) and (4) lived twice more (router_pivot's x_filter and g_filter
blocks, 25 near-identical lines each) -- and the chart, the widget users reach
for first, had none of (4) at all. The maintainer 2026-08-22: a chart whose X axis links
to Pracownicy could not say "only the people I actually book time for"; the
only workaround the product offered was materialising a lookup column across
50 000 time-entry rows so the front end could filter on it -- to answer a
question the JOIN that is ALREADY THERE answers for free.

So: resolve_link_dim() owns (1)-(3), link_dim_filter_sql() owns (4), and a new
surface (List Levels, Timeline swimlanes, Kanban's secondary axis) is two calls
rather than a block to re-derive. backend/scripts/check_link_dim_filter.py
fails the lint gate if a link-dimension subquery is hand-rolled outside here --
writing the shared function was never the hard part, reaching for it is
(T1101's lesson, applied before the third copy instead of after it).

SHAPE OF THE FILTER, and why it is a subquery rather than a predicate on the
join alias: the fragment is applied as

    AND <alias>.id IN (SELECT t.id FROM "database_table_<ltid>" t
                       WHERE NOT t.trashed <fragment>)

Inside that subquery the filter compiler runs in its NATIVE world -- one table
aliased `t`, the inner `t` shadowing the outer scan -- so every branch it can
emit works by construction, link and multiselect conditions included. Compiling
it against the outer alias would work for scalar columns and quietly break on
exactly the conditions a linked table is most likely to carry.

SEMANTICS the callers must surface in their UI: the fragment narrows the
SHARED where, so a source row whose linked record fails the conditions leaves
the aggregation entirely -- categories, subtotals and grand totals move
together, which is the only way a footer cannot drift from its matrix. On a
MULTI-link field the join fans out and only the failing branch drops, so a
"Sum" over a row linked to two records is still counted once per surviving
branch. That is inherited from the pivot (T1031 S10 / T1095), not new here.
"""
from fastapi import HTTPException

from .permissions import blocked_cols_for_request as _blocked_cols
from . import sql_ident as _sid   # T1347
from .schema_lookup import field_catalog, primary_field, link_meta   # T1347
from .row_scope import row_scope_where, settle_me   # T2444, T2667
from .tenant_context import require_table_in_tenant
from .filters_sql import _build_where_from_br_filters
from .filter_field_gate import blocked_token_hits   # T1869: one token gate (field_<id> scan + designer exemption)


def junction_cols(tid, ltid, fid=None, twin_fid=None):
    """The two id columns of a Baserow link junction: (this side, linked side).

    T1347: a thin name over sql_ident.link_relation_cols (T1153) -- the two
    used to be independent canons (this one introspected information_schema
    per call) and router_aggregate bypassed both with a string that broke on
    self-links. One rule now; this module keeps owning link-relation
    mechanics end to end (T1157), the rule itself lives with the identifiers."""
    return _sid.link_relation_cols(tid, ltid, fid, twin_fid)


def resolve_link_dim(cur, current, tid, fid, jalias, talias, what="dimension"):
    """Resolve a link_row field USED AS A GROUPING DIMENSION.

    Returns (label_expr, join_sql, ltid) where label_expr is the linked table's
    PRIMARY field (the categories a link dimension produces ARE the linked
    rows' labels) and join_sql is the junction + target join, aliased so two
    link dimensions can coexist in one FROM (chart X + chart group, pivot rows
    + pivot group). `t` is assumed to be the source table's alias.

    Raises 400 when the relation cannot be resolved and 403 when the reader's
    role cannot see the linked table's primary field -- E18-S3: a blocked field
    must not leak its values as axis labels.

    The ROW boundary of the linked table is not in join_sql: it has parameters,
    and they belong after the caller's own. link_dim_filter_sql adds it, so a
    caller appends that fragment for EVERY link dimension, filter or not.
    """
    lr = link_meta(cur, fid)   # T1347
    if not lr or not lr[0] or not lr[1]:
        raise HTTPException(400, what + ": link field is not resolvable")
    ltid, rel_id, twin_fid = int(lr[0]), int(lr[1]), lr[2]
    require_table_in_tenant(ltid, (current or {}).get("tenant_id"))   # T2444
    lpfid, _lpname = primary_field(cur, ltid)
    if not lpfid:
        raise HTTPException(400, what + ": linked table has no primary field")
    if ("field_%d" % lpfid) in _blocked_cols(current, ltid):
        raise HTTPException(status_code=403, detail="No access to this field")
    jt = _sid.rel(rel_id)
    tcol, lcol = junction_cols(tid, ltid, fid, twin_fid)
    if not tcol or not lcol:
        raise HTTPException(400, what + ": link junction columns not found")
    join_sql = (
        ' JOIN "' + jt + '" ' + jalias + ' ON ' + jalias + '."' + tcol + '" = t.id'
        ' JOIN "database_table_' + str(ltid) + '" ' + talias
        + ' ON ' + talias + '.id = ' + jalias + '."' + lcol + '" AND NOT ' + talias + '.trashed'
    )
    return talias + '."field_' + str(lpfid) + '"', join_sql, ltid


def link_dim_filter_sql(cur, current, ltid, filter_str, talias, tenant_id,
                        what="dimension", exempt=None):
    """Compile a filter tree against the LINKED table -> (' AND ...', params).

    `filter_str` is the SAME serialized tree the widget filters use (the front
    end sends it through toWhereString, never a raw object). The caller appends
    the answer unconditionally: with no filter it is the linked table's row
    boundary (T2444), and '' when the caller is not restricted there.

    Raises 400 when a filter is supplied for a dimension that is not a link
    (ltid is None) -- silently ignoring it would show unfiltered numbers under
    a UI that says they are filtered.

    T1869: `exempt` = widget_config_filter_keys of the calling widget. A
    condition the DESIGNER put on the linked table (pivot rows.filter: "only
    employees shown in leave") is configuration, so a viewer who may not see
    that field still gets the matrix; the gate lives in link_target_filter_sql.
    """
    frag = str(filter_str or "")
    if ltid is None:
        if not frag:
            return "", []
        raise HTTPException(400, what + " requires a link dimension")
    return link_target_filter_sql(cur, current, ltid, frag, talias + ".id",
                                  tenant_id, what=what, exempt=exempt)


def _outside_reach(current, ltid):
    """True when nothing on the caller's pages leads to table `ltid`."""
    from .table_reach import reachable_tables
    reach = reachable_tables(current)
    return reach is not None and int(ltid) not in reach


def link_target_filter_sql(cur, current, ltid, filter_str, id_expr, tenant_id,
                           what="dimension", exempt=None, stored=False):
    """The same conditions, applied to ANY expression holding a linked row id.

    T1157: a grouping dimension is not the only place a link filter belongs. The
    Levels tree counts children straight off the junction table, where the id to
    test is a junction COLUMN (`j."table1099model_id"`), not `<alias>.id` of a
    joined table -- and the ratchet this module owns exists precisely so that
    case does not grow its own copy of the subquery. So the SQL lives here once,
    `link_dim_filter_sql` passes `<alias>.id`, and the counter passes its column.

    Same role gate, same containment: the conditions compile against the LINKED
    table with bare column names and are evaluated inside a subquery over that
    table alone, so they can never bind to a column of whatever the caller is
    joining them into.

    T2444: the linked table's ROW BOUNDARY is part of the answer, with or without
    a filter. A chart grouped by customer used to name customers the role may not
    see, and a level count used to count them.

    T2692: on a table the caller cannot reach, only the conditions the designer
    stored on the widget (`exempt`) are answered. `stored=True` says the whole
    tree was read by the server from the workspace's own settings.
    """
    frag = str(filter_str or "")
    if ltid is None:
        if not frag:
            return "", []
        raise HTTPException(400, what + " requires a link dimension")
    require_table_in_tenant(ltid, tenant_id)
    lfields = field_catalog(cur, ltid)   # T1347
    if blocked_token_hits(frag, _blocked_cols(current, ltid), exempt, lfields):   # T1869
        raise HTTPException(status_code=403, detail="No access to this field")
    if frag and not stored and _outside_reach(current, ltid) and blocked_token_hits(
            frag, {"field_%d" % f[0] for f in lfields}, exempt, lfields):
        raise HTTPException(status_code=403, detail="This table is not available for your role")
    sql, params = _build_where_from_br_filters(
        cur, ltid, settle_me(cur, ltid, frag, current, lfields), lfields, tenant_id) if frag else ("", [])   # T1744, T2667
    rows_sql, rows_params = row_scope_where(cur, ltid, current, lfields)
    sql, params = sql + rows_sql, [*params, *rows_params]
    if not sql:
        return "", []
    return (
        ' AND %s IN (SELECT t.id FROM "database_table_%d" t'
        ' WHERE NOT t.trashed%s)' % (id_expr, int(ltid), sql)
    ), list(params)
