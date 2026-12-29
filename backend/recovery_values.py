# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2693: what a what-if edit of a recovery sandbox may put into a cell.

The sandbox is written with plain SQL, so the two kinds of value that point at
something shared by all workspaces -- a stored file and a select option -- are
checked here, as an ordinary row write checks them. What the sandbox cell holds
already may stay: it came from the recovery point or passed this check."""
import json

from psycopg2 import sql

from . import file_cell_guard as _fcg
from . import sql_ident as _sid
from .schema_lookup import field_catalog, select_options

NO_FILE = "This cell names a file that this workspace has no access to"
NO_OPTION = "This is not an option of the field"
NO_COLUMN = "This field no longer exists; its value can only be emptied"
_UNKNOWN = "?"


def _file_list(value):
    if isinstance(value, str) and value.lstrip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("Not a file cell value")
    out, fine = _fcg.as_written(value)
    if not fine:
        raise ValueError("Not a file cell value")
    return out


def _now(cur, snap_schema, table, fid, row_id):
    if row_id is None:
        return None
    cur.execute(sql.SQL("SELECT {} FROM {}.{} WHERE id = %s").format(
        sql.Identifier(_sid.col(fid)), sql.Identifier(snap_schema), sql.Identifier(table)), (int(row_id),))
    row = cur.fetchone()
    return row[0] if row else None


def _gone_model(cur, snap_schema, table, table_id, fid):
    """The kind of a column of the copy whose field the live table no longer has (T2697).
    Its field may still be in the trash. When nothing says what a file (jsonb) or select
    (integer) column held, it is _UNKNOWN: only what the cell holds, or nothing, goes in."""
    cur.execute("SELECT ct.model FROM database_field f JOIN django_content_type ct ON ct.id = f.content_type_id "
                "WHERE f.id = %s AND f.table_id = %s", (fid, int(table_id)))
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute("SELECT data_type FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s AND column_name=%s",
                (snap_schema, table, _sid.col(fid)))
    row = cur.fetchone()
    return _UNKNOWN if row and row[0] in ("jsonb", "integer") else None


def checked(cur, snap_schema, table, table_id, row_id, values, tenant_id, current):
    """`values` ({field id: value}) as they may be written; raises ValueError."""
    models = {fid: model for fid, _name, model in field_catalog(cur, table_id)}
    out = {}
    for key, value in (values or {}).items():
        fid = int(key)   # int-ok: _field_cols refuses the same key the same way
        model = models.get(fid) or _gone_model(cur, snap_schema, table, table_id, fid)
        if model == _UNKNOWN and value not in (None, "") and str(value) != str(_now(cur, snap_schema, table, fid, row_id)):
            raise ValueError(NO_COLUMN)
        if model == "filefield" and value is not None:
            items = _file_list(value) or []
            old = _fcg.names_in(_fcg._as_list(_now(cur, snap_schema, table, fid, row_id)))
            new = [i for i in items if i["name"] not in old]
            if new and _fcg.check(cur, table_id, None, tenant_id, current, {str(fid): (fid, new)}):
                raise ValueError(NO_FILE)
            value = json.dumps(items)
        elif model == "singleselectfield" and value not in (None, ""):
            allowed = {str(o[0]) for o in select_options(cur, fid)}
            if str(value) not in allowed and str(value) != str(_now(cur, snap_schema, table, fid, row_id)):
                raise ValueError(NO_OPTION)
        out[key] = value
    return out
