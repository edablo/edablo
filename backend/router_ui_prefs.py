# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ui_prefs.py -- T1526: the caller's own UI preferences.
#
# No owner gate and no role gate on purpose: these are one user's own screen
# settings, and (tenant_id, login) come from the SESSION on every call, so a
# caller can neither read nor write anybody else's row. That is the same
# boundary router_notifications draws for the same reason.
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .deps import get_current_user
from . import ui_prefs

router = APIRouter(prefix="/api/ui-prefs", tags=["ui-prefs"])
MAX_KEY_LEN, MAX_VALUE_BYTES, MAX_KEYS = 128, 32 * 1024, 200


def _me(current: dict):
    """(login, tenant_id) of the caller, lowercased -- router_notifications._me."""
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    tid = ((current.get("tenant_id") or "").strip().lower()) or None
    return login, tid


class PrefIn(BaseModel):
    value: object = None


@router.get("")
def get_prefs(current: dict = Depends(get_current_user)):
    """Every preference this user has set, as {key: value}. Missing = not set."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return ui_prefs.get_all(tid, login)


@router.put("/{key}")
def put_pref(key: str, req: PrefIn, current: dict = Depends(get_current_user)):
    """Set one preference of the CALLER. `stored` says whether it reached the
    database -- the client keeps its optimistic value either way, but a false
    here is the difference between "on this screen" and "on your account"."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    # T2404: limits from the LIVE maximum (key 25 characters, value 1.6 KB, 6 keys per
    # person) -- 5x, 20x and 33x above it. A refusal says which limit, nothing is cut.
    if len(key) > MAX_KEY_LEN:
        raise HTTPException(status_code=422, detail=f"Preference name is too long (limit {MAX_KEY_LEN} characters).")
    if len(json.dumps(req.value)) > MAX_VALUE_BYTES:
        raise HTTPException(status_code=413, detail=f"Preference value is too large (limit {MAX_VALUE_BYTES // 1024} KB).")
    existing = ui_prefs.get_all(tid, login)
    if key not in existing and len(existing) >= MAX_KEYS:
        raise HTTPException(status_code=422, detail=f"Too many saved preferences (limit {MAX_KEYS}).")
    return {"ok": True, "stored": ui_prefs.set_pref(tid, login, key, req.value)}
