# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/observability/rejected_write.py -- T2063.
#
# GlitchTip EDABLO-FRONTEND-34: a row PATCH (LIVE northwind, table 875) came back 422
# "Date has wrong format. Use one of these formats instead: YYYY-MM-DD." and the
# cause could not be named -- the backend logged timing, never what it had SENT,
# and the frontend stack ended in the generic apiPatch. Every user write to
# Baserow goes through baserow_client._br_user_write, which calls this on a 400
# (Baserow's field-validation answer, translated to 422 for the panel).
#
# One line per refusal: the method + path, Baserow's error body (truncated) and
# the value we sent for the REFUSED fields only -- never the rest of the row.
# Diagnostics must never turn a refusal into a 500, so everything is guarded.
import json

from .swallow import swallow

_MAX_ERR = 400
_MAX_VAL = 80
_MAX_FIELDS = 10


def _sent_for(detail, body):
    """{field: repr(sent value)} for the fields Baserow named, single row or batch."""
    sent = {}
    if not isinstance(detail, dict) or not isinstance(body, dict):
        return sent
    items_err, items_body = detail.get("items"), body.get("items")
    if isinstance(items_err, dict) and isinstance(items_body, list):   # batch: {"items": {"0": {field: [...]}}}
        for idx, ferr in items_err.items():
            try:
                row = items_body[int(idx)]
            except (ValueError, IndexError, TypeError):
                continue
            for k in (ferr if isinstance(ferr, dict) else {}):
                if len(sent) < _MAX_FIELDS and isinstance(row, dict):
                    sent["items[{}].{}".format(idx, k)] = repr(row.get(k))[:_MAX_VAL]
        return sent
    for k in detail:
        if len(sent) < _MAX_FIELDS and k in body:
            sent[k] = repr(body.get(k))[:_MAX_VAL]
    return sent


def log_rejected_write(method, path, body, raw):
    """Print one [T2063] line for a Baserow 400 on a write. Never raises."""
    try:
        try:
            j = json.loads(raw)
        except Exception:
            j = None
        detail = j.get("detail") if isinstance(j, dict) else None
        print("[T2063] baserow {} {} refused: {} sent={}".format(
            method, str(path).split("?")[0], str(raw)[:_MAX_ERR].replace("\n", " "),
            json.dumps(_sent_for(detail, body), ensure_ascii=False)))
    except Exception:
        swallow("observability.rejected_write.log_rejected_write", path=str(path)[:80])
