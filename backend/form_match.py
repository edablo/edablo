# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697: what a form may write into the record it matched.

Used by the signed-in form (router_recordform) and by the public link
(router_public_form), so that both answer a blank required box the same way whether
a record matched or a new one would be made."""
from fastapi import HTTPException

from .permissions_common import refuse_unreadable
from .upsert import filled_only
from .validate import validate_write


def blank_required(tid: int, values: dict, tenant_id: str) -> dict:
    """{title: error} for the blank boxes a NEW record would be refused for. A value
    that is None never reaches that check on create, so it does not here."""
    blanks = {k: v for k, v in (values or {}).items() if v is not None and not filled_only({k: v})}
    if not blanks:
        return {}
    errors = validate_write(tid, blanks, tenant_id, roles=None)
    return {k: e for k, e in errors.items() if isinstance(e, dict) and e.get("code") == "required"}


def placed_only(widgets: dict, tid: int, data: dict) -> dict:
    """The part of `data` whose field is placed on the form. What the form fills by
    itself (locked and default values, the parent record) is a placed field too."""
    from .router_baserow import _br_read
    placed = {str((w.get("config") or {}).get("fieldId") or "") for w in widgets.values()
              if isinstance(w, dict) and w.get("type") == "field"}
    try:
        cols = {f.get("name"): "field_%s" % f.get("id") for f in _br_read(f"/api/database/fields/table/{tid}/") or []}
    except Exception:   # noqa: BLE001 -- saving "nothing" would look like a save
        refuse_unreadable("form_match.placed_only", tid=tid)
    return {k: v for k, v in data.items() if cols.get(k) in placed}


def on_match(widgets: dict, tid: int, data: dict, tenant_id: str) -> dict:
    """What a signed-in form writes into the record it matched, or 422."""
    data = placed_only(widgets, tid, data)
    blank = blank_required(tid, data, tenant_id)
    if blank:
        raise HTTPException(status_code=422, detail=blank)
    return data
