# SPDX-License-Identifier: AGPL-3.0-or-later
"""Upload + file-proxy endpoints (AUD-12 extraction from router_baserow.py).

upload_user_file (POST /api/upload-file) and proxy_file (GET /api/file).
Bodies byte-identical; route strings unchanged (legacy aliases consumed by
attachment cells, thumbnails and FilePreviewModal). requests / mimetypes /
urllib.parse.quote are lazy in-function imports that travel with the bodies.
"""
import json
import re
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.concurrency import run_in_threadpool
from .limits import require_store_room
from .observability.swallow import swallow
from .public_errors import log_answer, upstream_error   # T2513
from .public_demo import refuse_outbound   # T2513
from .deps import get_current_user
from .router_baserow import _br_internal_url, BASEROW_TOKEN, BASEROW_URL
from .baserow_client import br_host_headers   # T1347
from . import file_tokens as _ft
from .ssrf_guard import check_public_url
from .baserow_rows_common import _reject_hidden_write, _require_table_reach   # T1556 upload gate; T2402 reach
from .permissions import can_design                     # T1556 upload gate
from .tenant_context import require_table_in_tenant     # T1556 upload gate

router = APIRouter()



# T1418: attachments are served from the panel's OWN origin, so the content
# type decides whether a stored file becomes a document that runs script in
# the session of whoever opens it. BOTH candidate types are attacker supplied:
# `mime_type` is a query parameter, and the upload path below records
# `upload.content_type` verbatim. So the answer cannot be a deny-list of the
# types we currently consider dangerous -- it is an ALLOW-list of the types we
# are willing to render, with everything else handed over as an opaque
# download. `inline` exists so PDFs open in the browser instead of downloading
# (see the comment at the resolution order below), and that is preserved: pdf,
# raster images, video and audio still render exactly as before.
_INLINE_SAFE_EXACT = frozenset({
    "application/pdf",
    "image/png", "image/jpeg", "image/gif", "image/webp",
    "image/bmp", "image/tiff",
})
_INLINE_SAFE_PREFIX = ("video/", "audio/")


def _safe_serving(content_type: str, inline: bool):
    """Narrow (content_type, inline) to what is safe to render on this origin.

    Returns the pair to serve. Anything outside the allow-list -- text/html,
    image/svg+xml, */xml, */javascript, and every type nobody has thought of
    yet -- collapses to an octet-stream attachment, which the browser saves
    instead of parsing. Parameters (`; charset=...`) are dropped so that
    "text/html; charset=utf-8" cannot slip past an equality test.
    """
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in _INLINE_SAFE_EXACT or ct.startswith(_INLINE_SAFE_PREFIX):
        return ct, inline
    return "application/octet-stream", False


def _check_file_token(name: str, sig: str, exp, current, endpoint: str):
    """T137 S2: tenant gate on the file proxies. The Baserow media pool is
    global; before T137 any authenticated user of ANY tenant could fetch any
    file by its (leak-prone) internal name. A valid HMAC token proves the
    caller's tenant was served this name on a guarded row path.
    Grace window (FILE_TOKEN_ENFORCE unset/0): missing or invalid tokens are
    logged WARN and allowed -- old tabs / cached URLs keep working until the
    flag flips. Hard mode: 403 before any upstream fetch."""
    tenant = (current or {}).get("tenant_id") or ""
    if _ft.verify(name, tenant, sig or "", exp):
        return
    if _ft.enforce_mode():
        raise HTTPException(403, "Invalid or missing file token")
    print(f"[FILE-TOKEN] WARN {endpoint} without valid token: tenant={tenant} "
          f"name={str(name)[:60]!r} sig={'yes' if sig else 'no'}")


# T1223: cap the general upload proxy. Every OTHER file entrance already had a
# ceiling -- avatars (router_auth._AVATAR_MAX), sidebar logos
# (router_sidebar._MAX_LOGO_BYTES) and provisioning all stop at 2 MiB -- while
# this one read the whole body into RAM with no limit at all, so one
# authenticated user could pin memory equal to whatever they chose to send.
# The 2 MiB used elsewhere would be WRONG here: this proxy carries real
# attachments, and the DXF thumbnailer already expects files up to
# THUMB_DXF_MAX_MB (default 64), so a small cap would break CAD and PDF
# uploads that work today. Same env-configurable shape as that limit.
#
# T2322: the default is 600 MB (= CAD_DERIVATIVE_MAX_MB, the largest STEP the 3D
# preview takes), and raising it was only safe because the file no longer lives
# in RAM: the body is spooled to disk by the multipart parser, the cap is
# enforced on the RAW BODY while it arrives (_capped_receive), and the file is
# streamed on to Baserow from that spool (_MultipartStream). Before T2322 the
# proxy held up to three copies of the file in memory at once (joined chunks,
# requests' encoded body, the parser's spool), which is why 64 was the ceiling.
_MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "600")) * 1024 * 1024
# Multipart framing (boundaries, per-part headers) rides along in Content-Length
# on top of the file itself; allow a little slack so the early check rejects only
# bodies that cannot possibly fit, and let the exact accounting happen on read.
_MULTIPART_SLACK = 1024 * 1024


# T1418 (defence in depth for the serving allow-list above): the stored type
# comes straight from `upload.content_type`, i.e. from the client, and it is
# what every later reader believes -- the attachment cell, the thumbnailer,
# print. Magic bytes are the one part of an upload the uploader cannot lie
# about, so a recognised signature outranks the claim, and a claim that names
# a document the browser would execute is refused a name at all.
_UPLOAD_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff",         "image/jpeg"),
    (b"GIF87a",                "image/gif"),
    (b"GIF89a",                "image/gif"),
    (b"%PDF-",                 "application/pdf"),
)
_EXECUTABLE_CLAIMS = (
    "text/html", "application/xhtml+xml", "image/svg+xml", "text/xml",
    "application/xml", "text/javascript", "application/javascript",
    "application/x-javascript", "application/ecmascript", "text/ecmascript",
)


_MIME_RE = re.compile(r"^[a-z0-9][a-z0-9!#$&^_.+-]{0,63}/[a-z0-9][a-z0-9!#$&^_.+-]{0,126}$")


# T2693: the storage keeps a file's extension and serves it by it. These are the
# ones a browser would open as a document of its own.
_DOCUMENT_EXT = frozenset("html htm shtml xhtml xht svg svgz xml xsl xslt xsd rdf rss atom mht mhtml mathml mml wsdl".split())


def stored_name(filename: str) -> str:
    """The name a file is SENT to the storage under; people keep seeing the name they gave it."""
    ext = (filename or "").rstrip(". ").rpartition(".")[2].lower()
    return filename.rstrip(". ") + ".txt" if ext in _DOCUMENT_EXT else filename


_LINK_KIND_REFUSED = "For web pages, SVG and XML, upload the file from your computer."


def link_kind_refused(url: str, stored: dict | None = None) -> bool:
    """A link copy keeps the name from the address, so those kinds are not taken this way."""
    path = (url or "").split("?")[0].split("#")[0]
    names = [(url or "").split("/")[-1], path.split("/")[-1], str((stored or {}).get("name") or "")]
    return any(stored_name(n) != n for n in names) \
        or str((stored or {}).get("mime_type") or "").lower() in _EXECUTABLE_CLAIMS


def _stored_mime(data: bytes, declared: str) -> str:
    """Decide the type an upload is remembered by."""
    head = data[:16]
    for sig, real in _UPLOAD_MAGIC:
        if head.startswith(sig):
            return real
    # WEBP is RIFF....WEBP -- a signature split across a length field, so it
    # cannot live in the table above, but it ranks with it: bytes outrank the
    # claim, not the other way round.
    if head[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    ct = (declared or "").split(";")[0].strip().lower()
    if ct in _EXECUTABLE_CLAIMS:
        return "application/octet-stream"
    # T2403: the claim goes into a multipart header to Baserow ("Content-Type:
    # {mime}\r\n"). Only a plain type/subtype survives; a line break or anything
    # else would let the caller write headers of their own.
    if not _MIME_RE.match(ct):
        return "application/octet-stream"
    return ct


async def _read_capped(upload, limit: int) -> bytes:
    """Read an UploadFile in chunks, aborting the moment it exceeds `limit`.

    `await upload.read()` with no argument materialises the entire body at
    once, which is the behaviour this replaces: the point is to stop BEFORE
    the oversized part is resident, not to measure it afterwards.
    """
    chunks, total = [], 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                413, f"File too large (limit {limit // (1024 * 1024)} MB)")
        chunks.append(chunk)
    return b"".join(chunks)


def _too_large(limit: int) -> HTTPException:
    return HTTPException(413, f"File too large (limit {limit // (1024 * 1024)} MB)")


def _capped_receive(receive, limit: int):
    """Wrap an ASGI `receive` so the request body cannot exceed `limit` bytes.

    T2322: the multipart parser behind `request.form()` reads the WHOLE body
    before it returns, so a cap applied to the parsed file comes too late for a
    chunked request (no Content-Length): the disk would already hold whatever
    was sent. Counting here stops the stream the moment it passes the limit,
    whatever the client declared.
    """
    seen = 0

    async def wrapped():
        nonlocal seen
        message = await receive()
        if message.get("type") == "http.request":
            seen += len(message.get("body", b""))
            if seen > limit:
                raise _too_large(limit - _MULTIPART_SLACK)
        return message
    return wrapped


async def capped_body(request, limit: int) -> bytes:
    """`await request.body()` for an ANONYMOUS endpoint (T2442): the stream is
    cut the moment it passes `limit`, whatever Content-Length (or its absence,
    under chunked encoding) claimed. Raises 413."""
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > limit:
        raise HTTPException(413, "Request body too large")
    seen = 0
    chunks = []
    while True:
        message = await request.receive()
        if message.get("type") != "http.request":
            break
        part = message.get("body", b"")
        seen += len(part)
        if seen > limit:
            raise HTTPException(413, "Request body too large")
        chunks.append(part)
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


def _header_quote(value: str) -> str:
    # Same escaping urllib3 applies to a filename in a multipart header
    # (HTML5 form encoding): a quote or a line break must not end the header.
    return (value.replace("\\", "\\\\").replace('"', "%22")
                 .replace("\r", "%0D").replace("\n", "%0A"))


class _MultipartStream:
    """A one-file multipart/form-data body read lazily from a file object.

    T2322: `requests.post(files=...)` encodes the whole body into one bytes
    object, i.e. a second full copy of the file in RAM. This object has a
    __len__, so requests sends a real Content-Length (Baserow's Django reads
    it), and an __iter__ that hands out 1 MiB slices straight from the spool.
    """
    CHUNK = 1024 * 1024

    def __init__(self, fileobj, size: int, filename: str, mime_type: str):
        import uuid
        self.boundary = uuid.uuid4().hex
        self._file, self._size = fileobj, size
        self._head = (
            f"--{self.boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{_header_quote(stored_name(filename))}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8")
        self._tail = f"\r\n--{self.boundary}--\r\n".encode("ascii")

    @property
    def content_type(self) -> str:
        return f"multipart/form-data; boundary={self.boundary}"

    def __len__(self) -> int:
        return len(self._head) + self._size + len(self._tail)

    def __iter__(self):
        yield self._head
        self._file.seek(0)
        sent = 0
        while sent < self._size:
            chunk = self._file.read(min(self.CHUNK, self._size - sent))
            if not chunk:
                break
            sent += len(chunk)
            yield chunk
        if sent != self._size:
            # Content-Length already promised _size bytes; a short body would
            # leave Baserow waiting for the rest until its timeout.
            raise IOError(f"upload spool shrank: {sent} of {self._size} bytes")
        yield self._tail


# T1556 (point 2 of the T1418 tail; the maintainer's decision 2026-09-08 "po roli"):
# until now the ONLY condition on this proxy was "logged in", so the lowest-role
# account of any tenant could write into the shared Baserow media pool. After
# T1418 that is no longer stored XSS -- the type is sniffed on the way in and
# serving goes by allow-list -- but it stays a WRITABLE resource with no gate:
# disk cost, and a path for a read-only account to put bytes on our storage.
#
# The gate is the one the panel already has for writing data, applied to the
# field the upload is FOR: `field_meta.editRoles` (T112). Deliberately NOT a new
# permission axis and NOT a new per-tenant setting -- both were rejected in the
# decision -- so an owner who has already marked an attachment field read-only
# for a role gets the upload refused for free, with no extra configuration.
#
# WHY THE TARGET IS A PARAMETER AND NOT AN INFERENCE: this endpoint used to be
# context-free, and no context means no gate -- "may this user write?" has no
# answer without naming what is being written. So every caller now says where
# the file is going (tableId + field TITLE, in the QUERY so the multipart body
# is untouched), exactly as the row PATCH does. The two callers that upload
# something which is NOT a field value -- the widget-config image and the
# designer's default-value editor -- carry no target and are gated on the
# designer capability instead.
#
# Fail-CLOSED on purpose (the T1102 precedent): a request that names no target
# and is not a designer is refused rather than waved through, because a gate a
# caller can skip by omitting a parameter is not a gate. The cost of that choice
# is that a caller nobody updated breaks for low-privileged users first, which
# is the population this exists for -- so it is visible, not silent.
def _require_file_field(tid: int, field: str):
    """T2402: `field` (a title, user_field_names) must exist in table `tid` and be
    a file field. 404 for the table-scoped miss: one answer for 'no such field'
    and 'not a file field', so the route does not describe the schema."""
    from .pg import pg_connect
    from .schema_lookup import field_catalog
    conn = pg_connect()
    try:
        cur = conn.cursor()
        rows = field_catalog(cur, tid)
    finally:
        conn.close()
    for _fid, name, model in rows:
        if name == field and str(model or "").lower().startswith("file"):
            return
    raise HTTPException(404, "No such file field in this table.")


def _require_upload_right(request, current):
    """Raise 403 unless the caller may write the field this upload targets."""
    q = request.query_params
    table_id = (q.get("tableId") or "").strip()
    field    = (q.get("field") or "").strip()
    if table_id and field:
        try:
            tid = int(table_id)
        except ValueError:
            raise HTTPException(400, "tableId must be a table id")
        require_table_in_tenant(tid, current["tenant_id"])
        # T2402: the table must be one this caller has a way to, and the target
        # must be a real FILE field of it -- a nonexistent name matched no gate
        # below and stored up to 600 MB for the lowest role.
        _require_table_reach(current, tid)
        _require_file_field(tid, field)
        # Same predicate every row write runs. pageId/widgetId ride along when
        # the caller has them; the field-meta layers apply without them too.
        try:
            _reject_hidden_write(current, q.get("pageId"), q.get("widgetId"),
                                 tid, [field])
        except HTTPException as e:
            # Its own 403 says "No access to one or more fields", which is the
            # right sentence for a row write carrying many of them and the wrong
            # one here: an upload targets exactly ONE field, and the person
            # reading this is looking at a file that would not attach. Name the
            # field. Every other status (404 from the tenant guard, 503 from
            # T1422's refuse_unreadable) travels untouched -- rewriting those
            # would report the wrong cause.
            if e.status_code != 403:
                raise
            raise HTTPException(
                403, f"Your role may not add files to \"{field}\". "
                     "Uploading needs the same permission as editing the "
                     "field the file attaches to.") from e
        return
    if can_design(current):
        return
    raise HTTPException(
        403,
        "Your role may not upload files here. Uploading a file needs the same "
        "permission as editing the field it is attached to.")


def _register_upload(out, current):
    """T2434: the uploader's tenant owns the stored name, so a page-config image
    pointing at it is signed on GET (file_tokens.owned_names). A failure here is
    loud but does not fail the upload: the file is stored either way, and a row
    file is signed on the row path without this ledger."""
    try:
        _ft.register(current.get("tenant_id"), [(out or {}).get("name")], "upload")
    except Exception:   # noqa: BLE001 -- psycopg2/OS errors
        swallow("router_files.register_upload", tenant=current.get("tenant_id"))


# ── POST /api/upload-file ────────────────────────────────────────
@router.get("/api/upload-limits")
def upload_limits(current=Depends(get_current_user)):
    """T2705: the server's ceiling per file, which the field editor names."""
    return {"maxUploadMb": _MAX_UPLOAD_BYTES // (1024 * 1024)}


@router.post("/api/upload-file")
async def upload_user_file(
    request: Request,
    current=Depends(get_current_user)
):
    """
    Proxies a multipart file upload to Baserow /api/user-files/upload-file/.
    Keeps BASEROW_TOKEN server-side — frontend never sees it.
    Returns the Baserow file object: {name, url, thumbnails, mime_type, size, is_image, ...}
    """
    _require_upload_right(request, current)   # T1556
    out, _original = await store_upload(request, current)
    return JSONResponse(out)


async def store_upload(request, current):
    """(the stored file as Baserow describes it, the name it was sent under): the body of
    an upload whose sender the caller has checked. T2578: also the assistant's chat
    (ai_chat_files), so the limits and the handling of types are one."""
    import requests as _requests

    from . import public_demo   # T2386: a smaller ceiling on the public demo
    limit = public_demo.upload_cap(current.get("tenant_id"), _MAX_UPLOAD_BYTES)

    # Reject before parsing: request.form() is what starts spooling the body,
    # so a declared length that cannot fit is refused without touching it.
    _cl = request.headers.get("content-length")
    if _cl and _cl.isdigit() and int(_cl) > limit + _MULTIPART_SLACK:
        raise _too_large(limit)

    # Content-Length is absent under chunked transfer encoding and is client
    # supplied either way, so the cap is enforced again on the raw body while it
    # arrives (T2322) -- before the parser has written it all to its spool.
    capped = Request(request.scope,
                     _capped_receive(request.receive, limit + _MULTIPART_SLACK))
    # One file part and a handful of fields is all this route ever receives.
    form = await capped.form(max_files=1, max_fields=20)
    try:
        upload = form.get("file")
        if not upload or isinstance(upload, str):
            raise HTTPException(400, "No file provided")

        # The parser keeps the file in a SpooledTemporaryFile: 1 MiB in memory,
        # the rest on disk. Nothing below reads it whole.
        size = upload.size
        if size is None:
            upload.file.seek(0, os.SEEK_END)
            size = upload.file.tell()
        if size > limit:
            raise _too_large(limit)
        require_store_room(current, size)   # T2704
        upload.file.seek(0)
        head = upload.file.read(16)
        filename  = upload.filename or "upload"
        mime_type = _stored_mime(head, upload.content_type or "")   # T1418
        body = _MultipartStream(upload.file, size, filename, mime_type)

        internal = _br_internal_url()
        try:
            resp = await run_in_threadpool(
                lambda: _requests.post(
                    f"{internal}/api/user-files/upload-file/",
                    headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}",   # T1347
                                            **{"Content-Type": body.content_type}),
                    data=body,
                    # (connect, read): the read clock starts after the last byte
                    # is sent, and Baserow then stores 600 MB on its volume.
                    timeout=(10, 300),
                )
            )
        except Exception as e:
            raise upstream_error(e, "The file could not be uploaded", "router_files.upload")
    finally:
        await form.close()

    if not resp.ok:
        log_answer("router_files.upload", resp.status_code, resp.text)
        raise HTTPException(502, f"Baserow upload error {resp.status_code}")

    # T137 S1: the fresh file object is rendered immediately (attachment
    # editor preview) -- stamp it with the uploader's tenant token so it
    # keeps working once enforcement goes hard.
    _out = resp.json()
    if stored_name(filename) != filename:
        _out["original_name"] = filename   # T2693: shown and saved under the name it was sent with
    try:
        _ft.enrich_files(_out, current.get("tenant_id"))
    except Exception:   # the file is stored; only its preview link has no token
        swallow("router_files.store_upload.enrich")
    await run_in_threadpool(_register_upload, _out, current)   # T2434
    return _out, filename


# T2197: Baserow's refusals that describe the LINK the person pasted. Each is
# their data, not our fault, so it must read as a sentence and stay a 4xx (the
# backend SDK reports 5xx only). Anything else stays a 502: an unknown answer
# can still be ours.
_URL_UPLOAD_USER_ERRORS = {
    "ERROR_FILE_URL_COULD_NOT_BE_REACHED":
        "The link could not be opened: it must be public and point to the file.",
    "ERROR_INVALID_FILE_URL": "That link is not a valid file address.",
    "ERROR_FILE_SIZE_TOO_LARGE": "The file behind that link is too large to copy.",
}


def url_upload_user_error(status, body) -> str | None:
    """Readable message for a Baserow upload-via-url refusal caused by the URL, else None."""
    if not 400 <= int(status or 0) < 500:
        return None
    try:
        code = (json.loads(body or "") or {}).get("error")
    except (ValueError, AttributeError):   # not JSON / not an object
        return None
    return _URL_UPLOAD_USER_ERRORS.get(code)


# ── POST /api/upload-from-url ────────────────────────────────────
@router.post("/api/upload-from-url")
async def upload_user_file_from_url(
    request: Request,
    current=Depends(get_current_user)
):
    """
    Proxies a URL-based upload to Baserow /api/user-files/upload-via-url/.
    Baserow fetches the remote file server-side; BASEROW_TOKEN stays server-side.
    Body: {"url": "https://..."}
    Returns the same Baserow file object as /api/upload-file.
    """
    import requests as _requests

    # T1556: the same writable resource by a different door -- Baserow fetches
    # the bytes instead of the client sending them, but what lands in the media
    # pool is identical, so it carries the identical gate.
    _require_upload_right(request, current)
    refuse_outbound(current)   # T2513: the public demo fetches nothing from outside

    try:
        body = await request.json()
    except Exception:
        body = {}
    url = ((body or {}).get("url") or "").strip()
    if not url:
        raise HTTPException(400, "No url provided")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(400, "URL must start with http:// or https://")

    # T138: Baserow fetches this URL server-side from INSIDE the Docker
    # network -- block private / loopback / link-local / metadata targets
    # before the URL ever leaves the panel. getaddrinfo blocks -> threadpool.
    _ssrf_reason = await run_in_threadpool(check_public_url, url)
    if _ssrf_reason:
        raise HTTPException(400, f"URL rejected: {_ssrf_reason}")

    if link_kind_refused(url):
        raise HTTPException(422, _LINK_KIND_REFUSED)
    require_store_room(current, 1)   # T2704: the size is known only afterwards

    internal = _br_internal_url()
    try:
        resp = await run_in_threadpool(
            lambda: _requests.post(
                f"{internal}/api/user-files/upload-via-url/",
                headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}", **{"Content-Type": "application/json"}),   # T1347
                json={"url": url},
                timeout=60,
            )
        )
    except Exception as e:
        raise upstream_error(e, "The file could not be fetched from this link", "router_files.upload_from_url")

    if not resp.ok:
        _user = url_upload_user_error(resp.status_code, resp.text)
        if _user:   # T2197: the LINK is wrong, not the server -> 422, no GlitchTip issue (#214)
            raise HTTPException(422, _user)
        log_answer("router_files.upload_from_url", resp.status_code, resp.text)
        raise HTTPException(502, f"Baserow upload-via-url error {resp.status_code}")

    _out = resp.json()
    if link_kind_refused(url, _out):   # the address alone did not say; the answer does
        raise HTTPException(422, _LINK_KIND_REFUSED)
    require_store_room(current, _out.get("size"))   # T2704
    try:
        _ft.enrich_files(_out, current.get("tenant_id"))   # T137 S1
    except Exception:
        pass
    await run_in_threadpool(_register_upload, _out, current)   # T2434
    return JSONResponse(_out)


def _safe_media_name(name: str) -> bool:
    """A Baserow media file name: one path segment, no URL syntax, no control
    characters. Not a strict charset -- Baserow keeps the original extension."""
    n = name or ""
    return bool(n) and len(n) <= 255 and ".." not in n and not n.startswith(".") \
        and not any(c in n for c in "/\\?#%") and all(ord(c) >= 32 and c != "\x7f" for c in n)


@router.get("/api/file")
def proxy_file(
    name: str,
    filename: str = "",
    mime_type: str = "",
    inline: bool = False,
    thumb: bool = False,
    sig: str = "",
    exp: str = "",
    current=Depends(get_current_user),
):
    """
    Proxy a Baserow user-file through the panel backend.
    - name     : Baserow internal filename (hash.jpg etc.)
    - filename : original filename for Content-Disposition (optional)
    - inline   : True -> Content-Disposition: inline (PDF open in browser)
                 False -> Content-Disposition: attachment (download)
    - thumb    : True -> serve thumbnail (small) instead of original
    - sig/exp  : T137 signed file token binding name to the caller's tenant
    """
    import requests as _requests
    import mimetypes

    from . import template_files   # T2593: a picture of a template's preview
    own = template_files.answer(name)
    if own is not None:
        return own
    _check_file_token(name, sig, exp, current, "GET /api/file")   # T137 S2
    # T2403: the name becomes part of an address inside our network. The token
    # binds it when FILE_TOKEN_ENFORCE is on; this holds in the grace period too.
    if not _safe_media_name(name):
        raise HTTPException(400, "Invalid file name")
    from urllib.parse import quote as _q
    name = _q(name, safe="._-~")

    internal  = _br_internal_url()
    if thumb:
        # Baserow internal Docker IP does not serve /media/thumbnails/ - use external URL
        external = BASEROW_URL
        file_url = f"{external}/media/thumbnails/small/{name}"
    else:
        file_url  = f"{internal}/media/user_files/{name}"
    try:
        resp = _requests.get(
            file_url,
            headers=br_host_headers(),   # T1347
            stream=True,
            timeout=30,
            allow_redirects=False,       # T2458: Baserow answers a media file directly
        )
    except Exception as e:
        raise upstream_error(e, "File fetch failed", "router_files.file")

    # thumb fallback: Airtable-synced files often have NO Baserow-generated
    # thumbnail (their internal name lacks an extension, so is_image was false at
    # ingest and /media/thumbnails/small/ 404s). Serve the full original instead
    # so the cell still renders rather than showing a broken image. [T133]
    if thumb and resp.status_code != 200:
        try:
            resp.close()
        except Exception:
            pass
        file_url = f"{internal}/media/user_files/{name}"
        try:
            resp = _requests.get(
                file_url,
                headers=br_host_headers(),   # T1347
                stream=True,
                timeout=30,
                allow_redirects=False,
            )
        except Exception as e:
            raise upstream_error(e, "File fetch failed", "router_files.file")

    if 300 <= resp.status_code < 400:      # .ok is True for a redirect
        resp.close()
        raise HTTPException(502, "Baserow answered with a redirect")
    if not resp.ok:
        _code = resp.status_code
        resp.close()   # T2404: the connection to Baserow went back unread
        raise HTTPException(_code, f"Baserow returned {_code}")

    # Baserow's media server derives Content-Type from the file extension.
    # Airtable-synced files are stored WITHOUT an extension (internal name ends
    # in "."), so Baserow returns NO Content-Type and the proxy used to fall
    # back to octet-stream -> the browser downloaded PDFs instead of rendering
    # them inline. The panel already knows the real type (file.mime_type, sent
    # as the mime_type param). Resolution order: known mime_type -> upstream
    # (if meaningful) -> guess from the visible filename -> octet-stream.
    disp_name    = filename or name
    _upstream_ct = resp.headers.get("Content-Type", "") or ""
    def _weak_ct(ct):
        return (not ct) or ct == "application/octet-stream"
    if not _weak_ct(mime_type):
        content_type = mime_type
    elif not _weak_ct(_upstream_ct):
        content_type = _upstream_ct
    else:
        content_type = mimetypes.guess_type(disp_name)[0] or _upstream_ct or "application/octet-stream"
    # T1418: whatever the resolution order above concluded, only an
    # allow-listed type is echoed back, and only it may be shown inline.
    content_type, inline = _safe_serving(content_type, inline)

    # RFC 5987 — encode non-ASCII filenames (Polish chars etc.)
    from urllib.parse import quote as _quote
    # T2403: the plain filename="..." part is quoted like the upload's multipart
    # header, so a quote, a semicolon trick or a line break cannot add parameters.
    _ascii = _header_quote(disp_name.encode("ascii", "ignore").decode())
    _enc   = _quote(disp_name, safe="")
    if inline:
        disposition = f"inline; filename=\"{_ascii}\"; filename*=UTF-8{chr(39)}{chr(39)}{_enc}"
    else:
        disposition = f"attachment; filename=\"{_ascii}\"; filename*=UTF-8{chr(39)}{chr(39)}{_enc}"

    def _stream():
        # T2404: a closed tab or a video seek aborts the generator; without the
        # finally the socket to Baserow stayed open until garbage collection.
        try:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    yield chunk
        finally:
            resp.close()

    return StreamingResponse(
        _stream(),
        media_type=content_type,
        headers={
            "Content-Disposition": disposition,
            "Cache-Control": _ft.cache_control(exp),
            # T1418: without this the allow-list above can be undone by the
            # browser itself -- an octet-stream body that "looks like" HTML is
            # sniffed as HTML by some engines, which is exactly the document
            # this route must never hand back. There was no occurrence of this
            # header anywhere in backend/ before this ticket.
            "X-Content-Type-Options": "nosniff",
            # Defence in depth for the branch that carries unknown content:
            # even if a future change lets a parseable type through, a
            # sandboxed document has no script execution and no same-origin
            # privileges. Left off the allow-listed branch deliberately --
            # `sandbox` is reported to make Chrome download PDFs instead of
            # opening them, and inline PDF preview is a used feature.
            **({} if content_type != "application/octet-stream"
               else {"Content-Security-Policy": "sandbox"}),
        },
    )
