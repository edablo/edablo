# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697: how many live streams one login may hold.

A login with a row rule on it costs a scan per stream, so it gets fewer. A login
shared by many screens is usual, so not few. A refused stream leaves that window on
the ordinary refresh."""
import asyncio

from .limits import LIVE_STREAMS, caller_key
from .row_scope import rules_for_request
from .row_scope_store import load
from .observability.swallow import swallow

WITH_ROW_RULE = 60


def _has_row_rule(current) -> bool:
    try:
        tenant = (current or {}).get("tenant_id")
        return any(rules_for_request(current, tid)[0] != "open" for tid in load(tenant)) if tenant else False
    except Exception:   # noqa: BLE001 -- rules that will not read: the lower number
        swallow("live_limit.has_row_rule")
        return True


async def open_stream(current):
    """A place for one more stream of this login, or 429. The rules are read off the
    event loop: after a change they come from the file again."""
    ruled = await asyncio.to_thread(_has_row_rule, current)
    return LIVE_STREAMS.open(caller_key(current), limit=WITH_ROW_RULE if ruled else None)
