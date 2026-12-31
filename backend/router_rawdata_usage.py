# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawdata_usage.py -- T2101: "is this column empty?" for EVERY
# field kind, the proof the undo of field.create (field.delete_if_empty) needs.
#
# Its own module, not a route in router_rawdata_fields.py, because that file
# sits at its size cap -- and because this is a different kind of read: it
# executes the filter compiler's `not_empty` against the row table, where the
# fields router only talks to Baserow's schema API. Mounted by router_rawdata.py
# like the other split sub-routers, so the public /api/raw surface stays one.
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .baserow_admin import _br_j
from .deps import get_current_user
from .filters_sql import _build_where_from_br_filters
from .permissions import blocked_cols_for_request
from .pg import pg_connect
from .rawdata_common import _require_schema_edit, _require_field_in_table
from .schema_lookup import field_catalog
from .select_options_plan import removal_impact   # T2475
from . import sql_ident as _sid
from .tenant_context import require_table_in_tenant
from .user_tokens import resolve_filters, identity_of

router = APIRouter()


# T2101: field kinds that hold NO row data of their own -- deleting the column
# loses structure (a formula, a lookup), never a value somebody typed. The
# undo of field.create may remove them without a row count.
_COMPUTED_MODELS = ("formulafield", "lookupfield", "rollupfield", "countfield",
                    "createdonfield", "lastmodifiedfield", "createdbyfield",
                    "lastmodifiedbyfield", "autonumberfield", "uuidfield", "buttonfield")


@router.get("/api/raw/tables/{table_id}/fields/{field_id}/usage")
def field_usage(table_id: int, field_id: int, options: int = 0, _user=Depends(get_current_user)):
    """How many live rows hold a value in this column -- the emptiness proof the
    undo of field.create needs (T2101). Until T2101 both undo mirrors read
    distinct-values for it, which is a CONVERSION probe: for a select, boolean,
    link or file field it answers strategy=null by design, so a freshly created
    select field could never be undone. This route answers for EVERY kind by
    compiling the filter compiler's own `not_empty` (filters_sql: one builder
    per field kind -- a link is "the junction has rows", a file "the jsonb array
    is not []", a boolean "true"; false counts as EMPTY, the same reading the
    filter UI gives it). `checkable:false` is "I cannot tell", distinct from
    "it holds data" -- the two refusals read differently to the user.
    Same gates as distinct-values: schema-edit, tenant, field-in-table,
    role-blocked 404."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    out = usage_of(table_id, field_id, _user)
    fmodel = out["model"]
    if options and out.get("checkable") and not out["computed"] \
            and fmodel in ("singleselectfield", "multipleselectfield"):
        # T2450: which options cells use NOW -- the Undo of an AI option change
        # refuses to drop one (Baserow empties every cell of a removed option,
        # so a value somebody chose after the proposal would be lost).
        from .restore_undo import _used_option_ids
        c2 = pg_connect()
        try:
            out["used_option_ids"] = sorted(_used_option_ids(
                c2.cursor(), {"table_id": table_id, "field_id": field_id},
                "multiple_select" if fmodel == "multipleselectfield" else "single_select"))
        finally:
            c2.close()
    return JSONResponse(out)


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/options-impact")
def options_impact(table_id: int, field_id: int, body: dict, _user=Depends(get_current_user)):
    """T2475: which options saving {select_options} would delete and how many live
    records hold each: {removed: [{id, value, records}]}. Read only. The same
    matching as the save (select_options_plan.plan), so the warning counts what the
    save will empty. Gates as field_usage; unscoped for the same reason."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    wanted = body.get("select_options")
    if not isinstance(wanted, list):
        raise HTTPException(422, {"code": "select_options_must_be_list", "params": {"message": "select_options must be a list"}})
    before = _br_j(f"/api/database/fields/{field_id}/")
    return {"removed": removal_impact(table_id, field_id, before, wanted)}


def usage_of(table_id, field_id, _user):
    """The proof itself, with no gate of its own: {field_id, model, computed,
    rows_with_value, empty, checkable}. The route above gates it for a caller;
    pat_inverse_guard (T2456) asks it before a token may delete a field it
    created -- the caller there has already passed the route's gates."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        field_rows = field_catalog(cur, table_id, every=True)
        fmodel = next((m for fid, _n, m in field_rows if int(fid) == int(field_id)), None)
        if fmodel is None:
            raise HTTPException(404, "Field not found")
        out = {"field_id": field_id, "model": fmodel, "computed": fmodel in _COMPUTED_MODELS}
        if out["computed"]:
            out.update({"rows_with_value": 0, "empty": True, "checkable": True})
            return out
        dropped = []
        tree = json.dumps({"filter_type": "AND", "filters": [
            {"field": f"field_{field_id}", "operator": "not_empty", "value": ""}]})
        # Deliberately NOT scoped_where: the column is deleted for everybody, so
        # the count has to see every row, not the caller's role boundary -- a
        # scoped "empty" would be false for a designer who cannot see the rows
        # that hold the values. The tree is server-built and carries no
        # {{currentUser}}; resolve_filters is a pass-through that keeps the
        # direct compiler call honest with check_row_scope_coverage.
        tree = resolve_filters(tree, identity_of(_user))
        where_sql, params = _build_where_from_br_filters(cur, table_id, tree, field_rows,
                                                         _user["tenant_id"], dropped=dropped)
        if dropped or not where_sql:
            out.update({"rows_with_value": None, "empty": None, "checkable": False})
            return out
        cur.execute(f'SELECT COUNT(*) FROM {_sid.tbl(table_id)} t WHERE NOT t.trashed {where_sql}', params)
        n = int(cur.fetchone()[0])
    finally:
        conn.close()
    out.update({"rows_with_value": n, "empty": n == 0, "checkable": True})
    return out


# -- T2440: "has anyone touched it since the import?" ------------------------
# The import's Undo deletes a table it created (force) or fields it created.
# Both are safe only while the table still holds nothing but the file. Between
# the import and the click somebody may add a row, change one, add a field, or
# type into a new field -- in a second tab, through the API or a connector.
# The import takes a baseline (no `since`: the database clock and the field
# ids), the Undo asks again with `since` and refuses to delete silently when
# anything moved. Same gates as the usage proof above.
_ID_LIST_MAX = 200


def _parse_since(since):
    if since is None or since == "":
        return None
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(since).replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, {"code": "since_invalid", "message": "since must be an ISO time"})


def _parse_ids(raw):
    if not raw:
        return []
    try:
        ids = [int(x) for x in str(raw).split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, {"code": "fields_invalid", "message": "fields must be ids"})
    if len(ids) > _ID_LIST_MAX:
        raise HTTPException(422, {"code": "fields_too_many", "message": f"at most {_ID_LIST_MAX} fields"})
    return ids


def _values_entered(cur, table_id, fids, field_rows, since, user):
    """Live rows changed after `since` that hold a value in ANY of `fids` (the
    filter compiler's own not_empty, as in field_usage) -- one row counts once,
    however many of the new fields it fills. None = cannot tell."""
    dropped = []
    tree = json.dumps({"filter_type": "OR", "filters": [
        {"field": f"field_{fid}", "operator": "not_empty", "value": ""} for fid in fids]})
    tree = resolve_filters(tree, identity_of(user))
    where_sql, params = _build_where_from_br_filters(cur, table_id, tree, field_rows,
                                                     user["tenant_id"], dropped=dropped)
    if dropped or not where_sql:
        return None
    cur.execute(f'SELECT COUNT(*) FROM {_sid.tbl(table_id)} t WHERE NOT t.trashed AND t.updated_on > %s {where_sql}',
                [since, *params])
    return int(cur.fetchone()[0])


@router.get("/api/raw/tables/{table_id}/changes-since")
def changes_since(table_id: int, since: str = None, fields: str = None, _user=Depends(get_current_user)):
    """Baseline (no `since`): {now, rows, field_ids}. With `since`: also
    hidden_fields: the table also has fields hidden from this role (no ids, no
    names), so "nothing else was added" cannot be read out of field_ids. Also
    rows_added, rows_changed (rows that existed then and were edited or
    deleted after), and rows_with_new_values: rows edited after `since` that
    hold a value in any of the named fields (counted once), None = cannot tell. Not role-scoped, for
    the same reason as field_usage: the delete hits every row."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    t0, wanted = _parse_since(since), _parse_ids(fields)
    blocked = blocked_cols_for_request(_user, table_id)   # T2512: before the connection -- it takes its own
    conn = pg_connect()
    try:
        cur = conn.cursor()
        every = field_catalog(cur, table_id, every=True)
        field_rows = [r for r in every if f"field_{int(r[0])}" not in blocked]
        hidden_ids = {int(r[0]) for r in every} - {int(r[0]) for r in field_rows}
        live_ids = sorted(int(fid) for fid, _n, _m in field_rows)
        cur.execute("SELECT now()")
        now = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM {_sid.tbl(table_id)} t WHERE NOT t.trashed")
        out = {"table_id": table_id, "now": now.isoformat(), "rows": int(cur.fetchone()[0]), "field_ids": live_ids,
               "hidden_fields": bool(hidden_ids)}
        if t0 is not None:
            cur.execute(f"SELECT COUNT(*) FILTER (WHERE NOT t.trashed AND t.created_on > %s),"
                        f" COUNT(*) FILTER (WHERE t.created_on <= %s AND t.updated_on > %s)"
                        f" FROM {_sid.tbl(table_id)} t", [t0, t0, t0])
            added, changed = cur.fetchone()
            named = [fid for fid in wanted if fid in live_ids]
            # T2512: a hidden field named here is "cannot tell" (None), never 0 -- the
            # Undo that asks would delete a column somebody has filled in.
            unknown = any(fid in hidden_ids for fid in wanted)
            out.update({"rows_added": int(added), "rows_changed": int(changed),
                        "rows_with_new_values": None if unknown else
                        _values_entered(cur, table_id, named, field_rows, t0, _user) if named else 0})
    finally:
        conn.close()
    return JSONResponse(out)
