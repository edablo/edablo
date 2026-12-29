# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2385 (the maintainer 2026-12-15) -- images from other websites, through our own server.

The browser's content policy (img-src) stays strict: a page never loads an image from another
site directly. The owner of a workspace lists the sites whose images are welcome
(Workspace > API access > Allowed image domains); for those, the SERVER fetches the image and
serves it from our own origin. The outside site sees our server, never the people who view
the page.

  GET /api/image-domains   any signed-in user (the page needs the list to pick the address)
  PUT /api/image-domains   owner only
  GET /api/image-proxy?url=...   signed in; the host must be on the tenant's list

What the proxy refuses: a host that is not on the list (also after a redirect), a target that
resolves to a private or internal address (ssrf_guard), anything that is not an image, SVG
(it can carry script), and a body over MAX_BYTES.
"""
import re
from urllib.parse import urljoin, urlsplit

import requests as _requests
from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from .deps import get_current_user
from .permissions import effective_role
from . import public_demo
from .outbound_http import TooBig, public_get, read_capped
from .turn_gates import REMOTE_PICTURE, company_turn
from .ssrf_guard import check_public_url
from .tenant_settings import _read_raw, _write_raw

router = APIRouter()

_KEY = "image_domains"
MAX_DOMAINS = 50
MAX_BYTES = 15 * 1024 * 1024
MAX_HOPS = 3
_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def normalize_domain(raw):
    """'https://Cdn.Example.com/path' -> 'cdn.example.com'; '' when it is not a host name."""
    s = str(raw or "").strip().lower()
    s = re.sub(r"^[a-z]+://", "", s).split("/")[0].split("?")[0].split("#")[0]
    s = s.rsplit("@", 1)[-1]
    s = s.lstrip("*.")
    if ":" in s:
        return ""
    return s if _HOST_RE.match(s) else ""


def load_image_domains(tenant_id):
    raw = _read_raw(tenant_id).get(_KEY)
    out = []
    for d in (raw if isinstance(raw, list) else []):
        n = normalize_domain(d)
        if n and n not in out:
            out.append(n)
    return out


def host_allowed(host, domains):
    h = (host or "").lower().rstrip(".")
    return any(h == d or h.endswith("." + d) for d in domains)


class DomainsUpdate(BaseModel):
    domains: list


@router.get("/image-domains")
def get_image_domains(current=Depends(get_current_user)):
    return {"domains": load_image_domains(current.get("tenant_id"))}


@router.put("/image-domains")
def put_image_domains(req: DomainsUpdate, current=Depends(get_current_user)):
    if effective_role(current) != "owner":
        raise HTTPException(403, "Owner only")
    bad = [str(d) for d in req.domains if str(d).strip() and not normalize_domain(d)]
    if bad:
        raise HTTPException(422, "Not a website address: " + ", ".join(bad[:5]))
    clean = []
    for d in req.domains:
        n = normalize_domain(d)
        if n and n not in clean:
            clean.append(n)
    if len(clean) > MAX_DOMAINS:
        raise HTTPException(422, f"At most {MAX_DOMAINS} websites")
    tid = current.get("tenant_id")
    data = _read_raw(tid)
    data[_KEY] = clean
    _write_raw(tid, data)
    return {"domains": clean}


def fetch_allowed_image(url, domains, get=public_get):   # T2443: connects to the address that was checked
    """(content_type, bytes) of an image on an allowed host. Raises HTTPException."""
    cur = url
    for _ in range(MAX_HOPS + 1):
        parts = urlsplit(cur)
        if parts.scheme not in ("http", "https") or not host_allowed(parts.hostname, domains):
            raise HTTPException(403, "This website is not on the list of allowed image domains")
        reason = check_public_url(cur)
        if reason:
            raise HTTPException(400, "URL rejected: " + reason)
        try:
            r = get(cur, stream=True, timeout=(5, 15), allow_redirects=False,
                    headers={"User-Agent": "edablo-image-proxy", "Accept": "image/*",
                             "Accept-Encoding": "identity"})
        except _requests.RequestException as e:
            raise HTTPException(502, "Could not fetch the image: " + type(e).__name__)
        try:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                cur = urljoin(cur, r.headers["Location"])
                continue
            if not r.ok:
                raise HTTPException(502, f"The website answered {r.status_code}")
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not ctype.startswith("image/") or "svg" in ctype:
                raise HTTPException(415, "Not a picture we can show (SVG and other files are refused)")
            try:
                return ctype, read_capped(r, MAX_BYTES)
            except TooBig:
                raise HTTPException(413, "The image is larger than 15 MB, or could not be read in time")
            except _requests.RequestException as e:
                raise HTTPException(502, "Could not fetch the image: " + type(e).__name__)
        finally:
            r.close()
    raise HTTPException(502, "Too many redirects")


@router.get("/image-proxy", dependencies=[company_turn(REMOTE_PICTURE)])
async def image_proxy(url: str, current=Depends(get_current_user)):
    public_demo.refuse_outbound(current)   # T2458
    domains = load_image_domains(current.get("tenant_id"))
    ctype, body = await run_in_threadpool(fetch_allowed_image, url, domains)
    return Response(body, media_type=ctype, headers={
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    })
