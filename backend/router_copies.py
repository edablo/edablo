# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- "Copy of my edablo": the owner downloads everything, encrypted.

  GET    /api/copies               the key in use and the copies
  POST   /api/copies/key           a new public key (password, and 2FA when it is on) -> a sample
  POST   /api/copies/key/confirm   the opened sample: from now on this key is used
  POST   /api/copies               make a copy now, or from {snapshot_id}
  GET    /api/copies/{id}/file     the encrypted file (Range: a broken download continues)
  DELETE /api/copies/{id}
  PUT    /api/copies/daily         the daily copy: on or off, at what hour
  POST   /api/copies/daily/token   a token for the program that fetches it

With a `backup` token (personal_tokens), for that program:
  GET    /api/copies/ready                       the newest daily copy
  GET    /api/copies/{id}/file
  GET    /api/copies/{id}/attachments            the names of its attachments
  GET    /api/copies/{id}/attachments/{name}     one of them, encrypted on the way

OWNER ONLY, not "owner or designer" like Snapshots: the file goes around roles, hidden
fields and row rules. Replacing the key is how somebody with a stolen session would take
the data out, so it asks for the password again and every owner gets a mail.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import copy_daily, copy_mail, copy_store as store
from .age_crypt import encrypt_stream, encrypted_size
from .admin_audit import admin_act, audited_routes
from .audit import log_change
from .deps import get_current_user
from .limits import RateLimiter
from .observability.swallow import swallow
from .permissions_common import require_owner

router = APIRouter(prefix="/api/copies", tags=["copies"], route_class=audited_routes(
    begin_key=None,            # nothing changes until the key is confirmed
    confirm_key=admin_act("copy.key"),
    make_copy=admin_act("copy.create", "snapshot_id"),
    delete_copy=admin_act("copy.delete"),
    save_daily=admin_act("copy.daily", "enabled", "hour"),
    make_token=None,           # personal_tokens.mint writes its own row
))
_PER_DAY = RateLimiter("copies", 10, 86400)


def _owner(current):
    require_owner(current)
    return current["tenant_id"], (current.get("session") or {}).get("login", "")


def _not_demo(current):
    from . import public_demo
    public_demo.refuse_for_demo_account(current, "download a copy")


class KeyRequest(BaseModel):
    recipient: str = Field(max_length=200)
    password: str = Field(max_length=500)
    code: str = Field(default="", max_length=40)


class ConfirmRequest(BaseModel):
    answer: str = Field(max_length=200)


class CopyRequest(BaseModel):
    snapshot_id: int | None = None


def _prove_identity(current, tenant_id, login, password, code):
    """The password again, and the second factor when the account has one."""
    from . import twofa
    from .attempt_guard import password_ok_guarded
    from .tenant_manager import get_tenant_user, verify_password
    user = get_tenant_user(login, tenant_id)
    if not user:
        raise HTTPException(400, "This account cannot set a key")
    key = "%s:%s" % (tenant_id, login.strip().lower())
    if not password_ok_guarded(key, lambda: verify_password(password, user["password_hash"])):
        raise HTTPException(403, "The password is incorrect")
    if twofa.totp_enabled(tenant_id, user["id"]) and not password_ok_guarded(
            key + ":2fa", lambda: twofa.verify_code(tenant_id, user["id"], code)):
        raise HTTPException(403, "The two-factor code is incorrect")


@router.get("")
def overview(current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    from . import twofa
    from .tenant_manager import get_tenant_user
    user = get_tenant_user(login, tenant_id)
    copies = store.list_copies(tenant_id)
    # A copy being made by hand: who gets the mail when it ends ("" = nobody, say no more).
    making = next((c for c in copies if c["with_files"] and c["status"] in ("queued", "running")), None)
    return {"key": store.key_info(tenant_id), "list": copies,
            "mail_to": copy_mail.address_for(tenant_id, making["created_by"]) if making else "",
            "daily": copy_daily.settings(tenant_id), "computers": _computers(tenant_id),
            "needs_code": bool(user and twofa.totp_enabled(tenant_id, user["id"]))}


@router.post("/key")
def begin_key(req: KeyRequest, current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    _prove_identity(current, tenant_id, login, req.password, req.code)
    try:
        return {"sample": store.begin_key(tenant_id, req.recipient, login)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/key/confirm")
def confirm_key(req: ConfirmRequest, current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    if not store.confirm_key(tenant_id, req.answer, login):
        raise HTTPException(409, "The key was not confirmed. Start again.")
    _tell_owners(tenant_id, login)
    return {"key": store.key_info(tenant_id)}


def _tell_owners(tenant_id, login):
    from .alert_recipients import active_owner_emails
    from .mailer import send_email
    from .public_demo import mail_blocked
    try:
        if mail_blocked(tenant_id):
            return
        for address in active_owner_emails(tenant_id):
            send_email(address, "edablo: the key for copies of your data was set",
                       text="%s set the key that encrypts copies of your company's data in edablo.\n\n"
                            "Every new copy can be opened only with this key. If nobody in your company did "
                            "this, change the password of that account now and set a new key in "
                            "Workspace > My copy." % login)
    except Exception as e:  # noqa: BLE001 -- the key is set; a mail server that is down does not undo it
        swallow("router_copies.tell_owners", tenant=tenant_id, reason=type(e).__name__)


@router.post("")
def make_copy(req: CopyRequest, current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    from .tenant_paths import tenant_data_root
    _PER_DAY.require(tenant_id, "Too many copies today. Try again tomorrow.")
    try:
        return store.start(tenant_id, login, tenant_data_root(tenant_id), req.snapshot_id)
    except store.CopyBusy as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


class DailyRequest(BaseModel):
    enabled: bool
    hour: int
    tz: str = Field(max_length=64)


def _computers(tenant_id):
    from . import personal_tokens as pt
    return [{"id": t["id"], "name": t["name"], "created_at": t["created_at"].isoformat(),
             "last_used_at": t["last_used_at"].isoformat() if t["last_used_at"] else None}
            for t in pt.list_tokens(tenant_id) if t["scope"] == "backup" and not t["revoked_at"]]


@router.put("/daily")
def save_daily(req: DailyRequest, current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    try:
        return copy_daily.save(tenant_id, req.enabled, req.hour, req.tz, login)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/daily/token")
def make_token(current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    from . import personal_tokens as pt
    _PER_DAY.require("token:" + tenant_id, "Too many programs today. Try again tomorrow.")
    if not store.key_info(tenant_id):
        raise HTTPException(400, "Create the key first: without it nobody could open the copy")
    try:
        token_id, token = pt.mint(tenant_id, login, "Daily copy to a computer", login, scope="backup", source="panel")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": token_id, "token": token}


@router.get("/ready")
def ready(current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    c = copy_daily.newest(tenant_id)
    if not c:
        return {"copy": None}
    return {"copy": {"id": c["id"], "created_at": c["created_at"], "size": c["size_bytes"], "sha256": c["sha256"],
                     "key": c["recipient"][-8:],      # which key it needs: the program keeps a folder per key
                     "name": _file_name(tenant_id, c["created_at"])}}


@router.get("/{copy_id}/attachments")
def attachments(copy_id: int, current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    names = copy_daily.attachment_names(tenant_id, copy_id)
    if names is None:
        raise HTTPException(404, "This copy is no longer on the server")
    return {"names": sorted(names)}          # noqa: collation -- stored file ids


@router.get("/{copy_id}/attachments/{name}")
def attachment(copy_id: int, name: str, current=Depends(get_current_user)):
    """Not audited one by one (thousands a night): the download of the copy is."""
    tenant_id, _ = _owner(current)
    _not_demo(current)
    recipient = copy_daily.belongs(tenant_id, copy_id, name)
    if not recipient:
        raise HTTPException(404, "This attachment is not part of the copy")
    from .copy_job import read_body
    from .outbound_http import stored_files
    r = stored_files()(name)
    if r.status_code != 200:
        r.close()
        raise HTTPException(404 if r.status_code in (404, 410) else 502, "The attachment cannot be read")
    headers = {"Cache-Control": "private, no-store"}
    if (r.headers.get("Content-Length") or "").isdigit():      # so that a cut download shows
        headers["Content-Length"] = str(encrypted_size(int(r.headers["Content-Length"])))
    return StreamingResponse(encrypt_stream(read_body(r), recipient), media_type="application/octet-stream",
                             headers=headers)


def _file_name(tenant_id, created_at):
    return "edablo-%s-%s.zip.age" % (tenant_id, created_at[:16].replace("T", "-").replace(":", ""))


@router.get("/{copy_id}/file")
def download(copy_id: int, request: Request, current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    found = store.file_of(tenant_id, copy_id)
    if not found:
        raise HTTPException(404, "This copy is no longer on the server")
    path, at, sha = found
    start = (request.headers.get("range") or "bytes=0-").replace(" ", "")
    if start.startswith("bytes=0-"):        # a continued download is the same download
        store.mark_downloaded(copy_id, login)
        log_change("copy.download", None, None, {"copy_id": copy_id}, current=current)
    return FileResponse(path, media_type="application/octet-stream",
                        filename=_file_name(tenant_id, at.isoformat()),
                        headers={"Cache-Control": "private, no-store", "X-Copy-Sha256": sha or ""})


@router.delete("/{copy_id}")
def delete_copy(copy_id: int, current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    _not_demo(current)
    try:
        if not store.delete(tenant_id, copy_id):
            raise HTTPException(404, "This copy does not exist")
    except store.CopyBusy as e:
        raise HTTPException(409, str(e))
    return {"ok": True}
