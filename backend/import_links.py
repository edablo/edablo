# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/import_links.py
"""T2626 -- the second half of an import whose rows link to each other.

A parts list names the assembly each part belongs to. Such a link can only be written
once both rows exist, so the importer sends it after the run, as a bulk-patch, and that
route asks for "Bulk edit selected rows". A role that may import but not bulk edit got
the rows and lost every link between them.

What is granted here is exactly that write, all of it or nothing:
  * the request names a finished import of the CALLER, into this table, a moment ago;
  * the widget still lets the caller import into this table (403 when it does not);
  * every row is one that import added or updated;
  * every field is a link from the table to itself.
Anything else is False, and the ordinary Bulk edit switch decides as before. The other
gates of the route (rows in reach, hidden and read-only fields) do not move.
"""
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from . import write_jobs
from .audit import _actor
from .baserow_client import _pg
from .baserow_rows_common import _require_widget_op
from .bulk_guard import is_token
from .schema_lookup import field_catalog, link_meta_many

WINDOW = timedelta(minutes=15)      # the importer sends the links right after the run
_NOT_FIELDS = ("id", "Id", "order")


def _own_run(current, table_id, job_id):
    """The rows the caller's import wrote, or an empty set."""
    job = write_jobs.get_job(job_id, current["tenant_id"])
    if not job or job["kind"] != "bulk-create" or str(job["table_id"]) != str(table_id) \
            or not job["created_by"] or job["created_by"] != _actor(current) or not job["finished_at"]:
        return set()
    if datetime.now(timezone.utc) - datetime.fromisoformat(job["finished_at"]) > WINDOW:
        return set()
    res = job["result"] or {}
    return set(res.get("created_ids") or []) | set(res.get("updated_ids") or [])


def _self_links(table_id):
    """Titles of the link fields that point at their own table."""
    conn = _pg()
    try:
        cur = conn.cursor()
        links = {fid: title for fid, title, model in field_catalog(cur, table_id) if model == "linkrowfield"}
        meta = link_meta_many(cur, list(links)) if links else {}
        return {t for fid, t in links.items() if fid in meta and str(meta[fid][0]) == str(table_id)}
    finally:
        conn.close()


def grants(current, page_id, widget_id, table_id, items, job_id, record_table_id=None):
    """True = this bulk-patch only links the rows of the caller's own import."""
    if type(job_id) is not int or is_token(current) or not all(isinstance(it, dict) for it in items):
        return False
    if any(type(it.get("id")) is not int for it in items):
        raise HTTPException(status_code=422, detail="Every item must be an object with an integer id")
    rows = _own_run(current, table_id, job_id)
    if not rows or any(it.get("id") not in rows for it in items):
        return False
    if not {k for it in items for k in it if k not in _NOT_FIELDS} <= _self_links(table_id):
        return False
    _require_widget_op(current, page_id, widget_id, [("allowImport", None)], recordTableId=record_table_id, table_id=table_id)
    return True
