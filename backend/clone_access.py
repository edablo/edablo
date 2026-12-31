# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2735 -- the access settings of a duplicated database.

Who may see a table, its fields and its rows is kept by table id, so the tables of a
copy have no settings of their own. A copy of a table that has any starts visible to
the owner only, like a duplicated single table; the owner opens it. Tables without
settings stay as they are."""
from fastapi import HTTPException

from . import row_scope_store, table_access
from .access_audit import FIELD_ROLE_KEYS
from .observability.swallow import swallow
from .permissions import _field_meta_fields
from .pg import pg_connect
from .provision_limits import refuse_control_base


def _tables(app_id):
    conn = pg_connect(connect_timeout=5)
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, name FROM database_table WHERE database_id = %s AND NOT trashed", (int(app_id),))   # int-ok: from Baserow
        return [(int(i), name) for i, name in cur.fetchall()]
    finally:
        conn.close()


def restricted(tenant_id, table_id) -> bool:
    """Does the table have a setting that says who sees the table, a field or a row?"""
    return bool(table_access.load(tenant_id).get(int(table_id))
                or row_scope_store.rules_for_table(tenant_id, table_id)
                or any(isinstance(e, dict) and any(e.get(k) for k in FIELD_ROLE_KEYS)
                       for e in _field_meta_fields(table_id, tenant_id).values()))


def prepare(tenant_id, source_app, copy_app, actor=None):
    """Everything a finished copy needs before it is attached."""
    refuse_control_base(tenant_id, source_app)
    close_copies(tenant_id, source_app, copy_app, actor)


def close_copies(tenant_id, source_app, copy_app, actor=None):
    """Call BEFORE the copy is attached; 503 (nothing attached) when it cannot be done."""
    try:
        source = [(name, restricted(tenant_id, t)) for t, name in _tables(source_app)]
        # T2741: the name is all that ties a copy to its source, and two tables may share one.
        # A name stays open only when no table that has it is restricted.
        open_names = {n for n, _r in source} - {n for n, r in source if r}
        for tid, name in _tables(copy_app):
            if name not in open_names:
                table_access.set_table_roles(tenant_id, tid, ["owner"], actor)
    except Exception as exc:
        swallow("clone_access.close_copies", tenant=str(tenant_id), app=str(copy_app))
        raise HTTPException(503, "The copy is ready, but its access settings could not be saved. Try again.") from exc
