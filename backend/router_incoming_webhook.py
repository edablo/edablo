# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_incoming_webhook.py
# T2504: the public address of an automation's HTTP trigger on a self-hosted installation.
#
#   <any method> /api/webhooks/{uid}/     no sign-in: the uid IS the secret (122 random bits)
#
# On our own servers the trigger is called at the public address of Baserow, with the same
# path and the same secret. A self-hosted Baserow is closed to the outside on purpose, so
# there the panel takes the call and hands on this ONE path, never anything else of Baserow.
# The route does not exist (404) on our servers: see `_SINGLE_ONLY` in main.py.
#
# Limits: the body by body_limit.ANONYMOUS, the calls per trigger and per caller here.
import http.client
import os
import re
import urllib.parse

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .baserow_net import br_host_headers, _br_internal_url
from .edablo_mode import is_self_hosted
from .limits import RateLimiter, ip_key
from .mailer import panel_base_url

router = APIRouter()

_UID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
_TIMEOUT_S = 30
_MAX_ANSWER = 1024 * 1024
# An address that turns out not to exist counts against the caller only, so nobody can
# fill the window of a trigger they do not know.
_PER_CALLER = RateLimiter("incoming webhook, caller", 300, 60)
_PER_TRIGGER = RateLimiter("incoming webhook, trigger", 120, 60)
# The sender's headers reach the automation ("Request data"), as they do on our servers,
# except: the panel's own cookie, what describes this connection, and what proxies added.
_DROP = re.compile(r"^(cookie|host|content-length|connection|keep-alive|transfer-encoding|te|trailer|upgrade|"
                   r"expect|accept-encoding|proxy-.*|forwarded|x-forwarded-.*|x-real-ip)$")
# The answer is shown on the panel's own address, so a page an automation returns must
# never be opened there as a page.
_PLAIN = {"application/json", "text/plain"}


def trigger_address(tenant_id):
    """The host the editor puts before /api/webhooks/<uid>/. Our servers: Baserow's public
    one. Self-hosted: the company's own panel; empty when no public address is set, and the
    editor then uses the address it was opened at (`onPanel`)."""
    if is_self_hosted():
        return {"baserowPublicUrl": panel_base_url(tenant_id), "onPanel": True}
    return {"baserowPublicUrl": (os.environ.get("BASEROW_URL") or "").rstrip("/")}


def _call(method, uid, query, headers, body):
    """(status, content type, bytes) from Baserow's trigger. http.client, because a redirect
    must be handed back and never followed."""
    base = urllib.parse.urlsplit(_br_internal_url())
    kind = http.client.HTTPSConnection if base.scheme == "https" else http.client.HTTPConnection
    conn = kind(base.hostname, base.port, timeout=_TIMEOUT_S)
    try:
        path = "/api/webhooks/%s/" % uid + ("?" + query if query else "")
        conn.request(method, path, body=body or None, headers=headers)
        r = conn.getresponse()
        return r.status, r.getheader("Content-Type") or "", r.read(_MAX_ANSWER)
    finally:
        conn.close()


@router.api_route("/api/webhooks/{uid}/", methods=_METHODS, include_in_schema=False)
@router.api_route("/api/webhooks/{uid}", methods=_METHODS, include_in_schema=False)
async def incoming_webhook(uid: str, request: Request):
    _PER_CALLER.require(ip_key(request))
    uid = uid.lower()
    if not _UID.fullmatch(uid):
        raise HTTPException(status_code=404, detail="No automation at this address.")
    headers = br_host_headers(**{k: v for k, v in request.headers.items() if not _DROP.match(k.lower())})
    body = await request.body()
    _PER_TRIGGER.require(uid)
    try:
        status, ctype, answer = await run_in_threadpool(
            _call, request.method, uid, request.url.query, headers, body)
    except (OSError, http.client.HTTPException) as e:
        print("[webhook] automation engine unreachable: %s" % type(e).__name__, flush=True)
        raise HTTPException(status_code=502, detail="The automation could not be started. Try again.")
    if status == 404:
        raise HTTPException(status_code=404, detail="No automation at this address.")
    if status == 204 or not answer:
        return Response(status_code=status)
    if ctype.split(";")[0].strip().lower() not in _PLAIN:
        ctype = "text/plain; charset=utf-8"
    return Response(answer, status_code=status, media_type=ctype)
