# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/app_template_ops.py -- T2294: the Baserow side of app-template apply.
#
# app_template_apply.py decides WHAT to create and how to undo it; this object
# is the only place that talks to Baserow, the table-access file and the people
# mapping. It is a class so the engine can be driven by an in-memory fake in
# tests -- and so "structural operations go through the apply mechanism" has
# one small surface to audit.
#
# Admin JWT throughout (`_br_j`): schema edits need it, and sample rows are
# written by the template, not typed by a person -- attributing them to the
# applying user's token would put thirty invented rows into their history.
import time

from fastapi import HTTPException

from .baserow_admin import _br_j as _admin_call
from .outbound_http import store_file
from .pg import pg_connect
from .rawdata_common import invalidate_schema_cache
from .tenant_manager import tenant_app_ids
from . import file_tokens
from . import table_access
from . import people_map
from .row_scope_store import identity_map, set_identity_map

_BATCH = 200          # Baserow's batch limit per request
_LOCK_WAITS = (0.3, 0.7, 1.5, 3, 6)     # seconds between the tries of a refused change


def _br_j(path, *args, **kwargs):
    """_br_j, patient with Baserow's table lock (T2381). Baserow indexes a new table
    for its search in the background and answers 409 to a schema change that falls into
    that moment: 3 of 22 applies of the CRM template were rolled back for it.

    The general rule stays "never retry by yourself" (T2269: the refusal may mean that the
    caller's own timed-out change is still running). Here it cannot mean that: a timeout
    ends the apply, and nobody else changes tables that are seconds old. A 409 wrote
    nothing, and the lock is the only thing _br_j reports as 409."""
    for wait in _LOCK_WAITS:
        try:
            return _admin_call(path, *args, **kwargs)
        except HTTPException as e:
            if e.status_code != 409:
                raise
        time.sleep(wait)
    return _admin_call(path, *args, **kwargs)


def _is_gone(exc):
    """_br_j reports a Baserow 404 as 502 "Baserow 404: ..." -- for a delete that
    is the state we wanted, not a failure."""
    return 'Baserow 404' in str(getattr(exc, 'detail', ''))


class BaserowOps:
    # ------------------------------------------------------------- lookups --
    def table_names(self, tenant_id):
        """Casefolded names of every live table in the tenant's bases."""
        app_ids = tenant_app_ids(tenant_id)
        if not app_ids:
            return set()
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM database_table "
                        "WHERE database_id = ANY(%s) AND trashed = false", (list(app_ids),))
            return {str(r[0]).strip().casefold() for r in cur.fetchall()}
        finally:
            conn.close()

    def max_table_id(self, app_id):
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT COALESCE(MAX(id), 0) FROM database_table")
            return int(cur.fetchone()[0])
        finally:
            conn.close()

    def list_tables(self, app_id):
        return [{'id': int(t['id']), 'name': t['name']}
                for t in _br_j(f"/api/database/tables/database/{int(app_id)}/")]

    def table_alive(self, tenant_id, table_id):
        app_ids = tenant_app_ids(tenant_id)
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM database_table WHERE id = %s AND trashed = false "
                        "AND database_id = ANY(%s)", (int(table_id), list(app_ids)))
            return cur.fetchone() is not None
        finally:
            conn.close()

    # -------------------------------------------------------------- tables --
    def create_table(self, app_id, name, primary_name):
        """A new table holding ONLY its primary text field, named. Baserow seeds
        a fresh table with example columns and rows unless initial data is sent,
        so one header row is sent -- and whatever it made anyway is normalised:
        the list read back below is the truth, not the request."""
        made = _br_j(f"/api/database/tables/database/{int(app_id)}/", "POST",
                     {"name": name, "data": [[primary_name]], "first_row_header": True},
                     raise_400_as_422=True, timeout=120)
        tid = int(made["id"])
        try:
            fields = _br_j(f"/api/database/fields/table/{tid}/")
            primary = next(f for f in fields if f.get("primary"))
            if primary.get("name") != primary_name or primary.get("type") != "text":
                _br_j(f"/api/database/fields/{primary['id']}/", "PATCH",
                      {"name": primary_name, "type": "text"}, timeout=120)
            for f in fields:
                if not f.get("primary"):
                    _br_j(f"/api/database/fields/{f['id']}/", "DELETE")
            rows = _br_j(f"/api/database/rows/table/{tid}/?size=200").get("results") or []
            if rows:
                _br_j(f"/api/database/rows/table/{tid}/batch-delete/", "POST",
                      {"items": [r["id"] for r in rows]})
        except Exception:
            # The table exists but is not the shape the plan assumes. Hand the id
            # back through the exception so the caller's journal can still own it.
            invalidate_schema_cache(tid)
            raise _HalfMadeTable(tid)
        invalidate_schema_cache(tid)
        return tid, int(primary["id"])

    def restrict_table(self, tenant_id, table_id, actor=None):
        """T2060: a table the panel creates is born owner-only, templates
        included -- fail closed (the table is dropped if the entry cannot be
        written)."""
        table_access.born_owner_only(tenant_id, int(table_id),
                                     lambda: self.delete_table(table_id), actor)

    def forget_table_access(self, tenant_id, table_id, actor=None):
        if int(table_id) in table_access.load(tenant_id):
            table_access.set_table_roles(tenant_id, int(table_id), [], actor)

    def delete_table(self, table_id):
        """Trash delete (restorable in Workspace > Recovery). 404 = already gone."""
        try:
            _br_j(f"/api/database/tables/{int(table_id)}/", "DELETE")
        except HTTPException as e:
            if not _is_gone(e):
                raise
        finally:
            invalidate_schema_cache(int(table_id))

    # -------------------------------------------------------------- fields --
    def create_field(self, table_id, body):
        made = _br_j(f"/api/database/fields/table/{int(table_id)}/", "POST", body,
                     raise_400_as_422=True, timeout=120)
        invalidate_schema_cache(int(table_id))
        if body.get("link_row_table_id"):
            invalidate_schema_cache(int(body["link_row_table_id"]))   # int-ok: our own field definition
        return made

    def rename_field(self, field_id, name):
        _br_j(f"/api/database/fields/{int(field_id)}/", "PATCH", {"name": name}, timeout=120)

    def set_select_default(self, field_id, option_id):
        _br_j(f"/api/database/fields/{int(field_id)}/", "PATCH",
              {"single_select_default": int(option_id)}, raise_400_as_422=True, timeout=120)

    def schema_changed(self, table_id):
        invalidate_schema_cache(int(table_id))

    # --------------------------------------------------------------- files --
    def upload_file(self, tenant_id, path, name):
        """One file of a template into Baserow's file store -> its stored name."""
        with open(path, "rb") as f:
            r = store_file(name, f)
        if not r.ok:
            raise RuntimeError(f"the file {name} was not stored ({r.status_code})")
        made = r.json()["name"]
        file_tokens.register(tenant_id, [made], "template")    # so a page may show it
        return made

    # ---------------------------------------------------------------- rows --
    def create_rows(self, table_id, items):
        out = []
        for i in range(0, len(items), _BATCH):
            r = _br_j(f"/api/database/rows/table/{int(table_id)}/batch/", "POST",
                      {"items": items[i:i + _BATCH]}, raise_400_as_422=True, timeout=150)
            out += [int(it["id"]) for it in (r.get("items") or [])]
        return out

    def date_field_ids(self, table_id):
        return [int(f['id']) for f in _br_j(f"/api/database/fields/table/{int(table_id)}/")
                if f.get('type') == 'date' and not f.get('read_only')]

    def read_rows(self, table_id, ids, field_ids):
        """{row id: {field id: ISO text or None}} of these rows, as far as they still exist."""
        cols = ', '.join(f'field_{int(f)}' for f in field_ids)
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT id, {cols} FROM database_table_{int(table_id)} "
                        "WHERE id = ANY(%s) AND trashed = false", ([int(i) for i in ids],))
            return {int(r[0]): {f: (v.isoformat() if v else None) for f, v in zip(field_ids, r[1:])}
                    for r in cur.fetchall()}
        finally:
            conn.close()

    def update_rows(self, table_id, items):
        for i in range(0, len(items), _BATCH):
            _br_j(f"/api/database/rows/table/{int(table_id)}/batch/", "PATCH",
                  {"items": items[i:i + _BATCH]}, raise_400_as_422=True, timeout=150)

    def delete_rows(self, table_id, ids):
        """Trash delete of exactly these row ids. Baserow refuses a whole batch
        for one missing row (somebody deleted a sample row by hand), so a
        refused batch is retried row by row and a 404 there means "already
        gone", which is the state we wanted."""
        ids = [int(i) for i in ids]
        done = 0
        for i in range(0, len(ids), _BATCH):
            chunk = ids[i:i + _BATCH]
            try:
                _br_j(f"/api/database/rows/table/{int(table_id)}/batch-delete/", "POST",
                      {"items": chunk}, timeout=150)
                done += len(chunk)
                continue
            except HTTPException:
                pass                # fall through to the row-by-row pass below
            for rid in chunk:
                try:
                    _br_j(f"/api/database/rows/table/{int(table_id)}/{rid}/", "DELETE")
                    done += 1
                except HTTPException as e:
                    if not _is_gone(e):
                        raise
        return done

    # -------------------------------------------------------------- people --
    def has_people_map(self, tenant_id):
        return bool(identity_map(tenant_id))

    def set_people_map(self, tenant_id, table_id, email_field):
        set_identity_map(tenant_id, int(table_id), email_field)
        people_map.clear_cache(tenant_id)

    def clear_people_map(self, tenant_id, table_id):
        """Only if it still points at the table this apply set it to."""
        current = identity_map(tenant_id) or {}
        if current and int(current.get("tableId") or 0) == int(table_id):
            set_identity_map(tenant_id, None, None)
            people_map.clear_cache(tenant_id)


class _HalfMadeTable(Exception):
    """create_table made a table but could not normalise it; carries the id."""

    def __init__(self, table_id):
        super().__init__(f"table {table_id} was created but could not be prepared")
        self.table_id = int(table_id)
