# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2439 p.1 -- what a row-write body may name, and the one id it may carry.

Shared by every row write in router_baserow_write (create, update, bulk create,
bulk patch). Lives apart so the router stays under its size cap."""
from fastapi import HTTPException

from .baserow_rows_common import _field_title_to_col
from .validate import ROW_META_KEYS   # one list for the gates and the judge


# T2439 p.1: the only non-field keys our own clients put in a row body. Every
# gate below (_reject_hidden_write, validate_write, _enforce_form) looks a field
# up by its TITLE, so a key that is not a title -- "field_9999", a stale name --
# passed every one of them untouched and reached Baserow as-is. Measured
# inventory 2026-12-17: frontend api/baserow.js (titles + __before_id), record
# and public forms (titles), bulk import (titles), automations/timeline (titles),
# edablo-mcp connector (_field_once resolves field_<id> to the TITLE before it
# posts). Nothing legal sends anything else.


def refuse_unknown_keys(tid, keys, title_to_col=None):
    """422 when a row body names a key that is not a live field title of `tid`.
    A schema read that comes back empty refuses (503) instead of waving the
    body through: an empty map would turn this gate into a no-op (T1422)."""
    keys = [k for k in keys if k not in ROW_META_KEYS]
    if not keys:
        return
    known = title_to_col if title_to_col is not None else _field_title_to_col(tid)
    if not known:
        raise HTTPException(status_code=503, detail="The field list of this table could not be read - try again")
    bad = [str(k) for k in keys if k not in known]
    if bad:
        raise HTTPException(status_code=422, detail="Unknown field(s) for this table: " + ", ".join(bad[:10]))


def before_row_id(raw):
    """T2439 p.1: __before_id is a row id or nothing -- never text that reaches a URL."""
    if raw in (None, "", 0, "0"):
        return None
    if isinstance(raw, bool):
        raise HTTPException(status_code=422, detail="__before_id must be a row id")
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="__before_id must be a row id")
    if v <= 0 or str(raw).strip() != str(v):
        raise HTTPException(status_code=422, detail="__before_id must be a row id")
    return v
