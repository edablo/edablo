# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2402 -- shape limits and the no-widget rule of the bulk-* row routes.

Kept out of router_baserow_write.py (file-size baseline). Two things:
  * a row cap for BROWSER sessions (a personal token already has 200, see
    personal_tokens.batch_guard): generous for a real import, bounded for a
    crafted body. Duplicate is lower because every source row is one
    synchronous REST read plus an attachment copy;
  * who may bulk-create WITHOUT naming a widget. With no widget there is no
    allowImport switch to read, so the gate fails closed: only a caller no
    widget switch binds (owner, designer as themselves) may do it, or an API
    token whose role is offered it on that table somewhere (T2473, R2-42).
"""
from fastapi import HTTPException

from .personal_tokens import batch_guard as _pat_batch_guard

SESSION_BULK_MAX = 20000
SESSION_DUP_MAX = 2000


def bulk_guard(current, body, count: int, cap: int = SESSION_BULK_MAX) -> None:
    _pat_batch_guard(current, body, count)   # T2315
    if count > cap:
        raise HTTPException(status_code=422,
                            detail=f"At most {cap} rows per request (got {count}); split the batch.")


def is_token(current) -> bool:
    return bool(((current or {}).get("session") or {}).get("pat"))


def create_open_without_widget(current) -> bool:
    from . import table_reach as _tr
    return is_token(current) or bool(_tr.unrestricted(current))


def bulk_create_open(current, table_id, upsert=False) -> bool:
    """T2473 (R2-42): create_open_without_widget for the routes that WRITE -- a token
    also needs its role to be offered the operation on this table somewhere.
    `upsert`: the rows may land on existing ones (a key column, or the match
    preview of an import) -- that is Import. A batch of plain creates is what the
    same token may do one row at a time, so Add opens it too."""
    from . import op_reach
    if not is_token(current):
        return create_open_without_widget(current)
    ops = [("allowImport", None)]
    if not upsert:
        ops += [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
    return op_reach.may_write_rows(current, table_id, ops)
