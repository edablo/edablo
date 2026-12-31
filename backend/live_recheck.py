# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2736: an open live stream follows the person's rights.

A stream is checked once when it opens and can then stay open for days. About once a
minute the same check runs again, off the event loop, before the next frame goes out. When
the person is signed out or their rights changed, the stream ends; the browser connects
again (state/streamReconnect.js) and passes the ordinary check with today's rights."""
import asyncio
import time

from fastapi import HTTPException

from .deps import get_current_user
from .observability.swallow import swallow

EVERY_S = 60.0


def _rights(current):
    user, session = (current or {}).get("user") or {}, (current or {}).get("session") or {}
    return (current.get("tenant_id"), session.get("login"), current.get("role"), user.get("role"),
            sorted(user.get("roles") or []), bool(user.get("designer")), bool(user.get("developer")),
            repr(session.get("view_as")))


def _still(request, began, may):
    """Blocking. False = end the stream. Rules that cannot be read now are asked again later."""
    try:
        current = get_current_user(request)
        return _rights(current) == began and (may is None or bool(may(current)))
    except HTTPException as e:
        return e.status_code >= 500
    except Exception:   # noqa: BLE001 -- a check that failed says nothing about the person
        swallow("live_recheck.still")
        return True


async def while_allowed(chunks, request, current, may=None):
    """The frames of `chunks` for as long as the caller is who they were at the start and
    may(current) holds."""
    began, asked = _rights(current), time.monotonic()
    async for chunk in chunks:
        if time.monotonic() - asked >= EVERY_S:
            if not await asyncio.to_thread(_still, request, began, may):
                return
            asked = time.monotonic()
        yield chunk
