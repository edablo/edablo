# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/sql_ident.py
# T140: uniform SQL-identifier coercion for the three Baserow-derived
# PostgreSQL identifier families this backend builds by hand: data tables
# (database_table_<id>), link junctions (database_relation_<id>), and columns
# (field_<id>).
#
# Audit finding (2026-07-10, C1): no raw-string injection exists today --
# every call site already receives an int-typed id (path params, DB-sourced
# ints, schema-derived), so nothing is exploitable right now. But the
# coercion is UNEVEN: some sites explicitly int()-cast before interpolating,
# others don't. That inconsistency is a latent injection -- a future refactor
# that redirects a request-derived string into one of the unguarded sites
# would silently reopen it. Defense-in-depth: coerce at EVERY boundary, not
# just the ones an audit happened to flag as reachable today.
#
# Usage: build the identifier through these helpers, never by hand --
#   tbl(table_id)     -> 'database_table_123'
#   rel(relation_id)  -> 'database_relation_45'
#   col(field_id)     -> 'field_6789'
# Callers still quote the result themselves where the surrounding SQL already
# double-quotes identifiers (f'"{tbl(tid)}"') -- these helpers only build the
# name, they don't add quoting (matches every existing call site's style).
import re
from fastapi import HTTPException


def _coerce_id(value, label: str) -> int:
    """int()-coerce an id destined for a hand-built SQL identifier. Rejects
    anything int() can't parse with a clean 422 instead of either a 500
    (uncaught ValueError) or -- if a future call site forgot to coerce --
    letting an arbitrary string reach the query string."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"Invalid id: {label}")


def tbl(table_id) -> str:
    """'database_table_<id>' -- int-coerced."""
    return f"database_table_{_coerce_id(table_id, 'table_id')}"


def rel(relation_id) -> str:
    """'database_relation_<id>' -- int-coerced."""
    return f"database_relation_{_coerce_id(relation_id, 'relation_id')}"


def mselect(field_id) -> str:
    """'database_multipleselect_<field id>' -- the junction holding ONE
    multiple-select field's chosen options, int-coerced. It exists for the same
    reason rel() does: the name is built from an id, so it has exactly one
    correct spelling and no call site should rediscover it (T1748).
    """
    return f"database_multipleselect_{_coerce_id(field_id, 'field_id')}"


def mcollab(field_id) -> str:
    """The junction of ONE collaborator field (T2436); columns: mcollab_cols."""
    return f"database_multiplecollaborators_{_coerce_id(field_id, 'field_id')}"


def mcollab_cols(field_id, table_id):
    """(row column, user column) of a collaborator junction."""
    return (f"table{_coerce_id(table_id, 'table_id')}model_id",
            f"multiplecollaboratorsfield{_coerce_id(field_id, 'field_id')}user_id")


def mselect_cols(field_id, table_id):
    """(row column, option column) of a multiple-select junction -- the pair
    link_relation_cols() is for links. No self-referential case here: the two
    sides are a ROW and a SELECT OPTION, never two rows of one table, so the
    ambiguity that forces from_/to_ on a self-link cannot arise (T1748).
    """
    return (f"table{_coerce_id(table_id, 'table_id')}model_id",
            f"multipleselectfield{_coerce_id(field_id, 'field_id')}selectoption_id")


def col(field_id) -> str:
    """'field_<id>' -- int-coerced."""
    return f"field_{_coerce_id(field_id, 'field_id')}"


def link_relation_cols(table_id, related_table_id, field_id=None, related_field_id=None):
    """T1153: the (source, target) junction columns of ONE link field.

    A cross-table link junction names its sides after the two tables
    (table<A>model_id / table<B>model_id); a SELF-REFERENTIAL one cannot -- both
    sides would be the same name -- so Baserow prefixes them from_/to_ instead.
    Four call sites had each rediscovered that (row rendering, Raw Data field
    ops, the T111 source-row read, and -- until this fix -- NOT the filter
    compiler, where the missing case turned a self-referential picker filter into
    `column r.table938model_id does not exist`). One rule, one place.

    `source` is the side that OWNS the field value, `target` the side holding the
    ids it points at: `SELECT target WHERE source = <row>` reads a row's links.
    On a self-link the direction is decided by field id vs its twin, which is how
    the three older copies do it; a self-link with no twin (the only kind this
    app creates -- Baserow rejects a related field on one) takes the from_/to_
    orientation.
    """
    tid = _coerce_id(table_id, 'table_id')
    rtid = _coerce_id(related_table_id, 'related_table_id')
    if rtid != tid:
        return f"table{tid}model_id", f"table{rtid}model_id"
    fid = _coerce_id(field_id, 'field_id') if field_id is not None else None
    twin = _coerce_id(related_field_id, 'related_field_id') if related_field_id is not None else None
    forward = fid is None or twin is None or fid < twin
    return ((f"from_table{tid}model_id", f"to_table{tid}model_id") if forward
            else (f"to_table{tid}model_id", f"from_table{tid}model_id"))


def live_link_target(alias, target_col, related_table_id):
    """` AND EXISTS(...)` that keeps a junction row only while its TARGET row is
    out of the trash (T2432). Baserow keeps the junction when the target is
    trashed (so a restore brings the link back) and the grid shows the cell as
    empty, so "is empty", "is not empty" and the Filled / Empty footer have to
    look through the junction to a live row. `alias` names the junction in the
    caller's query; every part is validated before it reaches SQL."""
    if not re.fullmatch(r"[a-z]", str(alias)):
        raise ValueError("junction alias must be one lower-case letter")
    if not re.fullmatch(r"(from_|to_)?table\d+model_id", str(target_col)):
        raise ValueError("not a junction column: %r" % (target_col,))
    return (' AND EXISTS (SELECT 1 FROM "%s" ch WHERE ch.id = %s."%s" AND NOT ch.trashed)'
            % (tbl(related_table_id), alias, target_col))
