# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/dim_sql.py  (T1483)
# ONE resolution of "a field chosen as a dimension" into SQL, for the pivot and
# the chart.
#
# The two routers are twins by construction -- resolve dimension, build SQL,
# format labels -- and this was the last piece of the resolve step still living
# in both: the same type dispatch, written out twice, with the date bucket
# expression (`to_char(date_trunc(...))`) duplicated character for character.
# Two copies of a rule means every fix has to be made twice, and the audit found
# cases where it had been made once.
#
# The constants live HERE rather than in router_chart because that is what the
# import graph already wanted: router_pivot imported them FROM router_chart, so
# the chart was a de-facto shared module that also happened to serve HTTP. Both
# routers now import from a leaf that serves nothing.
from .link_dim_filter import resolve_link_dim as _resolve_link_dim   # T1109

_SELECT_MODEL = "singleselectfield"
_LINK_MODEL = "linkrowfield"
# T2396: a formula has ONE field model whatever it returns, so a formula that returns a
# date fell through to "raw": the setup panel offered "Date grouping: Month" for it and
# the pivot still drew one row per day.
_FORMULA_MODELS = {"formulafield", "rollupfield", "lookupfield"}
_DATE_MODELS = {"datefield", "lastmodifiedfield", "createdonfield"}
# T1527: "quarter" joined the four originals because the StatTile sparkline draws
# 12 buckets of whatever period its comparison chapter compares, and quarter is one
# of the three periods the maintainer chose. Folding three monthly buckets client-side was
# the alternative and it is WRONG for avg/median -- the average of three monthly
# averages is not the quarter's average unless every month holds the same number of
# rows. date_trunc does it correctly for every aggregation.
# The label is 'YYYY-Qn', which sorts chronologically as a string exactly like the
# other four, so nothing downstream needs to learn a new ordering.
_DATE_FMT = {"day": "YYYY-MM-DD", "week": "YYYY-MM-DD", "month": "YYYY-MM",
             "quarter": 'YYYY"-Q"Q', "year": "YYYY"}


def _returns_date(cur, fid):
    cur.execute("SELECT formula_type FROM database_formulafield WHERE field_ptr_id = %s", (int(fid),))
    row = cur.fetchone()
    return bool(row) and row[0] == "date"


def dim_sql(cur, current, tid, fid, fmodel, bucket, jalias, talias, what):
    """Resolve ONE dimension to (expr, kind, join_sql, ltid).

    `kind` is what the CALLER needs to know about the value it will get back:
    "select" means the column holds option ids that still need their labels
    looked up, "date" means the expression already produced a bucket string,
    "text" means a linked record's primary field came through the join, "raw"
    means the column speaks for itself. Only "select" changes what the SQL
    means; the rest are hints for labelling.

    The link branch resolves through link_dim_filter, which owns the role gate
    on the linked primary field and both JOINs -- so a dimension can never
    expose a field its reader may not see, and the caller gets the linked table
    id back to compile a group filter against.
    """
    model = fmodel[fid]
    if model == _LINK_MODEL:
        expr, join_sql, ltid = _resolve_link_dim(cur, current, tid, fid, jalias, talias, what)
        return expr, "text", join_sql, ltid
    if model == _SELECT_MODEL:
        return 't."field_' + str(fid) + '"', "select", "", None
    if model in _DATE_MODELS or (model in _FORMULA_MODELS and _returns_date(cur, fid)):
        expr = ("to_char(date_trunc('" + bucket + "', t.\"field_"
                + str(fid) + "\"), '" + _DATE_FMT[bucket] + "')")
        return expr, "date", "", None
    return 't."field_' + str(fid) + '"', "raw", "", None
