# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_thumbnail.py
# GET /api/thumbnail?name=<baserow_file_name>&mime_type=<mime>
# Attachment thumbnail. Disk cache keyed by SHA256(name).
#   PDF -> page-1 JPEG (pdftoppm)
#   DXF -> vector SVG (ezdxf native drawing backend; no matplotlib)   [T116]
# Fetches the file from Baserow public media (same server, no auth needed).
import os
import resource   # T2448: used in preexec_fn, so imported here
import sys, hashlib, re, subprocess, tempfile, threading
from urllib.request import build_opener, HTTPRedirectHandler, Request
import urllib.error
from fastapi import APIRouter, Query, HTTPException, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .public_errors import log_answer, upstream_error   # T2513
from .deps import get_current_user
from .observability.swallow import swallow
from .xlsx_fit import fit_spreadsheet_width   # T2513
from .atomic_json import write_bytes_atomic   # T2404
from .scoped_cache import ScopedTTLCache
from . import file_tokens as _ft
from . import cad_derivative as _cad
from .cad_result_file import read_picture as _cad_picture
from . import compose_profiles, office_convert   # T2531
from .scripts.dxf_thumb_render import VERDICTS as _DXF_VERDICTS

from .turn_gates import preview_turn, thumbnail_turn
router = APIRouter()


def _check_thumb_token(name: str, sig: str, exp, current, endpoint: str, hard: bool = False):
    """T137 S2: tenant gate (see router_files._check_file_token). `hard`
    forces 403 regardless of the grace flag -- used by /thumbnail/capture,
    where an unauthorised write swaps a picture other people see
    (audit 2026-07-10 finding A2)."""
    tenant = (current or {}).get("tenant_id") or ""
    if _ft.verify(name, tenant, sig or "", exp):
        return
    if hard and _ft._key() is not None:
        raise HTTPException(403, "Invalid or missing file token")
    if _ft.enforce_mode():
        raise HTTPException(403, "Invalid or missing file token")
    print(f"[FILE-TOKEN] WARN {endpoint} without valid token: tenant={tenant} "
          f"name={str(name)[:60]} sig={'yes' if sig else 'no'}")

from .baserow_client import BASEROW_MEDIA   # T1347: one definition, derived from BASEROW_URL

_HERE  = os.path.dirname(os.path.abspath(__file__))
# T2342: THUMB_CACHE_DIR, the variable thumbnail_prewarm.py already reads -- in the Docker
# image the code directory is read-only and the cache lives on the data volume.
_CACHE = os.environ.get("THUMB_CACHE_DIR") or os.path.join(_HERE, "..", "thumbnail_cache")
os.makedirs(_CACHE, exist_ok=True)

# Baserow internal names: <prefix>_<sha256>[.<ext>] -- ext may be empty or absent.
# Safety: allow only alphanumeric + underscore + hyphen + dot; block traversal.
_VALID_NAME = re.compile("^[A-Za-z0-9_.-]{10,300}$")

# DXF often arrives with an unreliable/absent Baserow mime; the frontend sends a
# hint and we fall back to the visible extension.
_DXF_MIMES = {
    "image/vnd.dxf", "application/dxf", "application/x-dxf", "image/x-dxf",
    "application/x-autocad", "image/x-autocad", "drawing/x-dxf",
}

# STEP thumbnails are rendered AHEAD of the request by thumbnail_prewarm.py (headless
# Chromium + occt wasm, T1294) and served from cache here; a file the warm job hasn't
# reached yet still gets captured client-side after the first 3D render (POST
# /thumbnail/capture, T116-S7). This endpoint deliberately does NOT render one on
# demand: the cost is a 6-15s occt parse, which is a request nobody should wait on and
# a CPU burst on the shared server -- exactly what prewarm exists to prevent.
# Detection is mostly by extension (Baserow mime is often octet-stream).
_STEP_MIMES = {
    "application/step", "application/stp", "model/step", "model/x-step", "application/x-step",
}


def _thumb_kind(mime_type: str, name: str) -> str | None:
    m = (mime_type or "").lower()
    n = (name or "").lower()
    if m == "application/pdf" or n.endswith(".pdf"):
        return "pdf"
    if m in _DXF_MIMES or n.endswith(".dxf"):
        return "dxf"
    if m in _STEP_MIMES or n.endswith(".step") or n.endswith(".stp"):
        return "step"
    if m in _OFFICE_MIMES or n.endswith(_OFFICE_EXTS):
        return "office"
    # Raster images: ratio-preserving downscale (see _render_image). SVG lands
    # here too but PIL bails on it -> the original bytes are served as-is.
    if m.startswith("image/") or n.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff", ".heic")):
        return "image"
    return None



def _safe_raw_media(declared: str) -> str:
    """T1418: clamp a CALLER-SUPPLIED media type for the raw-bytes fallback.

    The distinction that matters here is provenance, not the value: a type WE
    derived (`_THUMB_SPEC`, including the DXF renderer's own image/svg+xml)
    describes bytes we produced and stays untouched. `mime_type` arrives from
    outside -- the /thumbnail query string, or a row's stored file.mime_type,
    which the upload path took verbatim from the client -- and the fallback
    below returns it alongside the ORIGINAL bytes. So `mime_type=text/html`
    with any *.png name reached this line (PIL bails on HTML), and the reply
    rendered as a document on the panel's origin.

    image/* survives, minus svg: the fallback exists so an exotic raster PIL
    cannot decode (heic, avif, a broken jpeg) still renders in the cell, and
    clamping those to octet-stream would break a working feature. SVG is the
    one image type that is a script host, and no caller needs it here -- a DXF
    thumbnail is svg by OUR spec, never by this path.
    """
    ct = (declared or "").split(";")[0].strip().lower()
    if ct.startswith("image/") and "svg" not in ct:
        return ct
    return "application/octet-stream"


class _NoRedirect(HTTPRedirectHandler):
    """T2458 (R2-22): a 30x becomes an HTTPError instead of a request elsewhere."""
    def redirect_request(self, *a, **kw):
        return None


urlopen = build_opener(_NoRedirect).open      # urllib's own, minus the redirects


def _fetch_media(name: str, max_bytes: int) -> bytes:
    """Fetch source bytes, REFUSING anything larger than max_bytes instead of silently
    truncating it. [T228]

    `resp.read(max_bytes)` used to cap the read, which quietly handed a half-file to the
    renderer: a 44MB DXF fetched under the 30MB cap parsed into ZERO entities and died
    with ezdxf's "empty bounding box" -- a message that reads like a broken drawing, but
    the drawing was fine (45603 entities) and the fetch was the bug. Reading one byte
    past the cap detects the overflow even when the server sends no Content-Length."""
    url = f"{BASEROW_MEDIA}/{name}"
    req = Request(url, headers={"User-Agent": "edablo/1.0"})
    with urlopen(req, timeout=20) as resp:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise HTTPException(
                413, f"File too large to render ({int(declared)} > {max_bytes} bytes)")
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"File too large to render (> {max_bytes} bytes)")
    return data


def _sniff_kind(data: bytes, declared: str) -> str:
    """Correct `declared` from the container's magic bytes when the two disagree. [T228]

    Only ever swaps between pdf and office, the pair that actually gets mislabelled:
    two live attachments named `.pdf` with mime application/pdf turned out to be real
    DOCX files (`PK\\x03\\x04`, full word/document.xml inside), so pdftoppm choked on
    every render with "Couldn't read xref table". Routing on content instead of on the
    filename renders them correctly through the existing office path. Anything we can't
    positively identify keeps the declared kind."""
    if declared not in ("pdf", "office"):
        return declared
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):       # OOXML / ODF are ZIP containers
        return "office"
    return declared


def _render_pdf(data: bytes, dest: str):
    with tempfile.TemporaryDirectory() as tmp:
        pdf_in     = os.path.join(tmp, "in.pdf")
        out_prefix = os.path.join(tmp, "pg")
        with open(pdf_in, "wb") as f:
            f.write(data)
        subprocess.run(
            ["pdftoppm", "-jpeg", *pdf_page_args(pdf_in), "-f", "1", "-l", "1", pdf_in, out_prefix],
            check=True, capture_output=True, timeout=30, preexec_fn=_limit_pdf_memory,
        )
        candidates = sorted(
            f for f in os.listdir(tmp) if f.startswith("pg") and f.endswith(".jpg")
        )
        if not candidates:
            raise HTTPException(500, "pdftoppm produced no output")
        with open(os.path.join(tmp, candidates[0]), "rb") as _f:
            write_bytes_atomic(dest, _f.read())   # T2404: a half-copied file was visible in the cache


# DXF source cap. Real drawings from CAD exporters routinely exceed 30MB (a live one
# is 44MB); the old cap silently truncated them into an unparseable fragment. [T228]
_DXF_MAX_BYTES = int(os.environ.get("THUMB_DXF_MAX_MB", "64")) * 1024 * 1024
# Time limit for the DXF subprocess. 60s against a measured 37.4s worst case under the
# 64MB cap -- headroom for a slower box, still short enough that one bad drawing cannot
# sit on a render slot. Mirrors thumbnail_prewarm._DXF_TIMEOUT (parity test). [T1294]
_DXF_TIMEOUT = int(os.environ.get("THUMB_DXF_TIMEOUT", "60"))
_DXF_RENDERER = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "scripts", "dxf_thumb_render.py")


def _render_dxf(data: bytes, dest: str):
    """DXF -> SVG through scripts/dxf_thumb_render.py, so the parse has its own PID.

    It used to run in-process, which made it the ONLY render path here with no time
    limit -- pdftoppm and unoconvert are subprocesses and get subprocess.run(timeout=),
    while an in-process ezdxf parse cannot be interrupted from a threadpool thread. The
    largest live drawing under the cap (43.1MB) takes 37.4s and peaks at ~420MB, both
    of which belonged to uvicorn until now. [T1294]"""
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.dxf")
        with open(src, "wb") as f:
            f.write(data)
        try:
            proc = subprocess.run(
                [sys.executable, _DXF_RENDERER, src, dest],
                capture_output=True, timeout=_DXF_TIMEOUT,
                preexec_fn=_limit_child_memory,   # T2404
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(504, f"DXF render timed out after {_DXF_TIMEOUT}s")
        if proc.returncode in _DXF_VERDICTS:
            # T2325/T2599: the ATTACHMENT (nothing to draw, or a damaged file), like the
            # pdftoppm refusal (T2040) -- 4xx stays out of the error tracker and the cell
            # falls back to the generic icon.
            log_answer("router_thumbnail.dxf", proc.returncode, proc.stderr.decode(errors="replace"))
            raise HTTPException(422, _DXF_VERDICTS[proc.returncode])
        if proc.returncode != 0:
            raise RuntimeError(
                f"dxf render failed: {proc.stderr.decode(errors='replace')[:160]}")

# T984: ceiling on the DECODED bitmap, separate from the 30MB source-byte cap --
# a 30MB JPEG can decode to a >200MB RGBA buffer (the 2026-08-10 pmap showed a
# single 266MB mapping, the exact shape of a ~66MP decode). 40MP admits every
# real camera/phone photo; anything above falls into ensure_thumbnail's
# raw-bytes escape hatch (the cell still renders, the browser downscales).
# T1340: the number moved to image_limits.py so the PRINT path shares it -- until
# then pdf_images had no ceiling at all and fell back on Pillow's bomb guard at
# ~178 Mpx. Alias keeps this file's readers unchanged.
from .image_limits import MAX_DECODE_PIXELS as _MAX_DECODE_PIXELS, decode_formats, pdf_page_args  # noqa: E402
# Restored 2026-09-01: 44df1ef4 replaced the in-process ezdxf block that sat just
# above this and took the constant with it, leaving line 190 a NameError. [T1297]

def _render_image(data: bytes, dest: str):
    # Ratio-preserving downscale for compact (grid) thumbnails. Baserow's own
    # `small` preset is a 48x48 CROP (square), which defeats the natural-ratio
    # thumbnail display; this keeps the file's real aspect at a bounded size.
    # Only small surfaces hit this endpoint -- large previews fetch the original
    # (imageProxyUrl above the size threshold), so transparency/full-res there is
    # untouched. Alpha is flattened onto white to match the light thumbnail box.
    import io
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data), formats=decode_formats(data)) as im:
        if (im.format or "").upper() == "JPEG":
            # T984: DCT pre-scale -- decode at 1/2..1/8 of full size, never below
            # 2x the (1024, 160) target box, so LANCZOS keeps quality headroom
            # while a large photo's decode buffer shrinks by up to 64x.
            im.draft(None, (2048, 320))
        w, h = im.size                             # post-draft size for JPEGs
        if w * h > _MAX_DECODE_PIXELS:
            raise ValueError(f"image too large to thumbnail ({w}x{h})")
        im = ImageOps.exif_transpose(im)           # honour EXIF orientation
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg.convert("RGB")
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.thumbnail((1024, 160), Image.LANCZOS)   # fits within box, never upscales
        _buf = io.BytesIO()
        im.save(_buf, "JPEG", quality=82, optimize=True)
    write_bytes_atomic(dest, _buf.getvalue())  # atomic publish into cache


# ---- Office documents (docx/xlsx/xlsm/pptx/odf/rtf) --------------------------- [T163]
# Rendered via LibreOffice headless (unoserver) to PDF, then the existing PDF path
# (pdftoppm) rasters page 1 -> JPEG. The intermediate PDF is cached as
# {key}.preview.pdf and doubles as the full in-app preview served by /api/preview.
# SECURITY: headless convert does NOT run document macros (no AutoOpen/Basic exec);
# the unoserver systemd unit hardens the LO instance further (PrivateNetwork, macro
# security high). Serialized + timed out to protect the single-server CPU/RAM budget.
_OFFICE_EXTS = (
    ".docx", ".doc", ".xlsx", ".xlsm", ".xls",
    ".pptx", ".ppt", ".odt", ".ods", ".odp", ".rtf",
)
_OFFICE_MIMES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel.sheet.macroenabled.12",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-powerpoint",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.presentation",
    "application/rtf", "text/rtf",
}

# unoserver client; serialize conversions (single LO instance) so a gallery burst of
# cold office cells never queues N heavy converts and OOMs the box.
_UNOCONVERT = os.environ.get("UNOCONVERT_BIN", "unoconvert")
_OFFICE_TIMEOUT = int(os.environ.get("OFFICE_CONVERT_TIMEOUT", "90"))
_OFFICE_SEM = threading.Semaphore(1)


def _office_pdf_path(name: str) -> str:
    key = hashlib.sha256(name.encode()).hexdigest()[:32]
    return os.path.join(_CACHE, f"{key}.preview.pdf")


# T2404: the DXF renderer is a child process so it can be time-limited; it gets a
# memory ceiling too, so a small crafted drawing that explodes while parsing is killed
# (MemoryError in the child) instead of taking the panel's RAM. The biggest real drawing
# (43 MB) peaks at ~420 MB; 3 GiB of address space is 7x that.
_DXF_MAX_AS = 3072 * 1024 * 1024


# T2704: pdftoppm of an ordinary page peaks near 300 MB
_PDF_MAX_AS = 1536 * 1024 * 1024


def _limit_pdf_memory():
    resource.setrlimit(resource.RLIMIT_AS, (_PDF_MAX_AS, _PDF_MAX_AS))


def _limit_child_memory():
    # T2448: `resource` is imported at module top -- an import inside preexec_fn runs in the forked
    # child of a threaded process and can wait forever on an import lock another thread held at fork.
    resource.setrlimit(resource.RLIMIT_AS, (_DXF_MAX_AS, _DXF_MAX_AS))


def _fit_spreadsheet_width(data: bytes) -> bytes:
    """T2513: the shared one (xlsx_fit), with this process's own way of counting a fallback."""
    return fit_spreadsheet_width(data, lambda _e: swallow("router_thumbnail._fit_spreadsheet_width"))


# T2531: the format of a file whose name carries no extension, from the mime the frontend sends.
_OFFICE_EXT_BY_MIME = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel.sheet.macroenabled.12": ".xlsm",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.presentation": ".odp",
    "application/rtf": ".rtf", "text/rtf": ".rtf",
}


def _office_ext(*hints) -> str:
    """The first of the given names / mimes that says which Office format this is."""
    for h in hints:
        h = (h or "").lower()
        if h in _OFFICE_EXT_BY_MIME:
            return _OFFICE_EXT_BY_MIME[h]
        for ext in _OFFICE_EXTS:
            if h.endswith(ext):
                return ext
    return ".docx"


def _office_switched_off() -> bool:
    return "office" in compose_profiles.previews_off()


def _office_by_service(pdf_input: bytes, ext: str) -> bytes:
    """T2531: the self-hosted way (compose profile `office`)."""
    try:
        return office_convert.to_pdf(pdf_input, ext, _OFFICE_TIMEOUT)
    except TimeoutError:
        raise HTTPException(504, "Office conversion timed out")
    except office_convert.OfficeUnavailable as e:
        log_answer("router_thumbnail.office", 503, str(e)); raise HTTPException(503, "The Office preview service does not answer")
    except office_convert.OfficeRefused as e:
        log_answer("router_thumbnail.office", 422, str(e)); raise HTTPException(422, "This document could not be converted")


# T2672: (what, file name) -> (status, sentence) of a preview that could not be made. The
# answer is repeated for ten minutes instead of making the picture again on every view.
_FAILED = ScopedTTLCache("preview_failed", 600, maxsize=5000)


def _refuse_known_failure(what: str, name: str):
    known = _FAILED.get((what, name))
    if known:
        raise HTTPException(*known)


def _remember_failure(what: str, name: str, exc: HTTPException):
    """Not kept: 404 (no source file) and 502/503 (a service that is away for a moment)."""
    if exc.status_code not in (404, 502, 503):
        _FAILED.put((what, name), (exc.status_code, exc.detail))


def _ensure_office_pdf(name: str, data: bytes, ext: str = "") -> str:
    """The converted PDF of an Office file (_convert_office), or the failure of a moment ago."""
    try:
        return _convert_office(name, data, ext)
    except HTTPException as e:
        _remember_failure("office", name, e)
        raise


def _convert_office(name: str, data: bytes, ext: str = "") -> str:
    """Convert office bytes -> PDF via unoserver and cache as {key}.preview.pdf.
    Idempotent; returns the cached path. 503 when unoserver isn't installed (the
    endpoint degrades gracefully, like a missing ezdxf -- never a boot failure).

    Streams the document over unoconvert's stdin/stdout (`- -`) instead of passing a
    path: the unoserver systemd unit runs with PrivateTmp, so any path written here
    is invisible in the daemon's private /tmp. Streaming ships the bytes over the
    XML-RPC wire, so no shared filesystem is required."""
    dest = _office_pdf_path(name)
    if os.path.exists(dest):
        return dest
    with _OFFICE_SEM:
        if os.path.exists(dest):            # converted while we waited on the lock
            return dest
        _refuse_known_failure("office", name)
        pdf_input = _fit_spreadsheet_width(data)
        if office_convert.url():
            write_bytes_atomic(dest, _office_by_service(pdf_input, ext or _office_ext(name)))
            return dest
        try:
            proc = subprocess.run(
                [_UNOCONVERT, "--convert-to", "pdf", "-", "-"],
                input=pdf_input, capture_output=True, timeout=_OFFICE_TIMEOUT,
            )
        except FileNotFoundError:
            raise HTTPException(503, "Office conversion unavailable (unoserver not installed)")
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "Office conversion timed out")
        if proc.returncode != 0:
            log_answer("router_thumbnail.office", proc.returncode, proc.stderr.decode(errors="replace")); raise HTTPException(500, "Office conversion failed")
        pdf = proc.stdout
        if not pdf.startswith(b"%PDF"):
            raise HTTPException(500, "Office conversion produced no PDF")
        write_bytes_atomic(dest, pdf)        # atomic publish into cache
    return dest


def _render_office(data: bytes, dest: str, name: str, ext: str = ""):
    pdf_path = _ensure_office_pdf(name, data, ext)
    with open(pdf_path, "rb") as f:
        _render_pdf(f.read(), dest)          # PDF -> page-1 JPEG (shared path)


# STEP source cap. One decision, three places that must agree: SOURCE_CAPS in
# thumbnail_prewarm.py (which does the rendering) and BLOCK_BYTES in
# frontend/src/widgets/CadViewer/StepView.jsx, where the viewer has refused to open a
# STEP over 20MB since T116-S11. Above it there is no thumbnail and no 3D view, and the
# cell says so instead of showing an empty tile. [T1294]
_STEP_MAX_BYTES = int(os.environ.get("THUMB_STEP_MAX_MB", "20")) * 1024 * 1024

# PDF source cap. 128MB is not a guess and not a cost limit -- it is the size a user can
# actually PUT here: Caddy caps a request body at 128MB on every panel host, and Baserow
# itself does not limit (BASEROW_FILE_UPLOAD_SIZE_LIMIT_MB defaults to 1TB). So the rule
# is "if it can be uploaded, it gets a thumbnail". The old 30MB was inherited, never
# measured, and sat uncomfortably close to real data: the largest live PDF is 23.3MB and
# the maintainer's offers are already 20MB. Cost measured 2026-09-01: a 122.5MB PDF renders its
# first page in 0.3s at 309MB peak RSS -- pdftoppm reads page 1, not the document, so the
# only thing that grows with size is the bytes held in memory (two concurrent renders max,
# against the panel's 3G ceiling). Files bigger than 128MB do exist (a 339MB STEP) because
# server-side importers reach Baserow inside the docker network, bypassing Caddy. [T1294]
_PDF_MAX_BYTES = int(os.environ.get("THUMB_PDF_MAX_MB", "128")) * 1024 * 1024

# Per kind: (cache extension, media type, source size cap).
# step — cache-only here; the bytes are rendered by the warm job, never by this request.
_THUMB_SPEC = {
    "pdf":    ("jpg", "image/jpeg",    _PDF_MAX_BYTES),
    "office": ("jpg", "image/jpeg",    60 * 1024 * 1024),
    "dxf":    ("svg", "image/svg+xml", _DXF_MAX_BYTES),
    # image stays at 30MB deliberately: unlike a PDF, decoding cost scales with PIXELS,
    # not bytes, so a small file can still be a huge bitmap (PIL's own bomb guard sits at
    # ~89 megapixels). Largest live image is 5.9MB, so nothing is pressing against it.
    "image":  ("jpg", "image/jpeg",    30 * 1024 * 1024),
    "step":   ("jpg", "image/jpeg",    _STEP_MAX_BYTES),
}


def thumbnail_cache_path(name: str, ext: str) -> str:
    """Cached artifact for one attachment. Key = sha256(name)[:32] — the SAME key
    thumbnail_prewarm.py writes, so a pre-warmed file is a hit here."""
    return os.path.join(_CACHE, f"{hashlib.sha256(name.encode()).hexdigest()[:32]}.{ext}")


def _capture_path(tenant_id: str, name: str, ext: str) -> str:
    """T2458 (R2-20): a picture captured in a BROWSER is that workspace's word, so it is
    kept per workspace and beside the shared cache (thumbnail_prewarm.py prunes only
    that). The same Baserow file can belong to two workspaces; a capture in the shared
    cache was shown to both, and kept prewarm from ever rendering the real picture."""
    key = hashlib.sha256(f"{tenant_id}\0{name}".encode()).hexdigest()[:32]
    return os.path.join(_CACHE, "captured", f"{key}.{ext}")


# T984: at most 2 concurrent cold fetch+renders across ALL kinds (office keeps
# its own inner Semaphore(1) on top). Cache hits never touch this. Without it a
# screen full of cold attachments decoded in as many threadpool threads at
# once; each decode's peak landed in that thread's private glibc arena and
# never returned to the OS (2026-08-10: RSS ratcheted 128MB -> 1.9G, the
# MemoryHigh throttle + swap froze the loop, dev answered nothing). Two keeps a
# cold grid filling visibly while capping the transient peak.
_RENDER_SEM = threading.Semaphore(int(os.environ.get("THUMB_RENDER_CONCURRENCY", "2")))


def ensure_thumbnail(name: str, mime_type: str = "", label: str = "", render: bool = True,
                     tenant_id: str | None = None):
    """Cache-or-render the thumbnail for ONE Baserow attachment. [T799]

    -> (path, media_type, raw_bytes) with exactly one of path / raw_bytes set; raw is
    the escape hatch for a raster PIL cannot process (exotic/broken image, SVG), which
    never lands in the cache and is streamed as-is. None when the kind has no
    server-side render at all (STEP before its client capture) or when render=False
    and the cache is cold.

    ONE dispatch, two callers: GET /thumbnail below, and the server-side page PDF
    (pdf_render._inline_thumb) — paper must print the SAME picture the cell shows, and
    a second copy of the cache-key + render dispatch is exactly how the two drift
    apart. NOTE: authorisation belongs to the caller; there is no token check in here.

    `label` is the attachment's visible_name: Baserow stores DXF/office files as
    octet-stream under an extensionless internal name, so the extension only survives
    there -- the frontend derives its mime hint from it, and prewarm enumerates its
    queue by it. Callers that already resolved a mime hint may leave it empty.
    """
    kind = _thumb_kind(mime_type, name) or (_thumb_kind(mime_type, label) if label else None)
    if kind is None:
        return None
    ext, media, _max_bytes = _THUMB_SPEC[kind]
    dest = thumbnail_cache_path(name, ext)
    if os.path.exists(dest):
        return (dest, media, None)
    if kind == "step" or not render:
        # step is warmed ahead of time (thumbnail_prewarm.py) or captured client-side
        # after a 3D view (POST /thumbnail/capture); never rendered inside a request.
        if kind == "step":
            # T2321: a STEP over the 20MB cap has no thumbnail of its own -- neither
            # prewarm nor the browser opens it. Its picture is rendered from the
            # server-side GLB derivative by the conversion worker and lives next to
            # that derivative, in a cache both trees share.
            derived = _cad_picture(_cad.thumb_path(name))      # T2734: the bytes, the folder is another service's
            if derived:
                return (None, media, derived)
            for cap_ext, cap_media in (("jpg", "image/jpeg"), ("png", "image/png")):
                captured = _capture_path(tenant_id, name, cap_ext) if tenant_id else ""
                if captured and os.path.exists(captured):
                    return (captured, cap_media, None)
        return None
    if kind == "office" and _office_switched_off() and not os.path.exists(_office_pdf_path(name)):
        return None   # T2531: no service, no picture; the cell shows the file's icon
    _refuse_known_failure("picture." + kind, name)   # T2718: per kind, a false mime_type spoils only its own
    try:
        return _render_thumbnail(name, mime_type, label, kind, dest)
    except HTTPException as e:
        _remember_failure("picture." + kind, name, e)
        raise


def _render_thumbnail(name, mime_type, label, kind, dest):
    """The cold half of ensure_thumbnail: fetch the file and draw it. Same answer."""
    _ext, media, max_bytes = _THUMB_SPEC[kind]
    try:
        with _RENDER_SEM:
            if os.path.exists(dest):
                # Lost the race to a concurrent request for the SAME cold file:
                # it rendered while we waited -- serve its result, skip the work.
                return (dest, media, None)
            _refuse_known_failure("picture." + kind, name)   # it failed while we waited
            data = _fetch_media(name, max_bytes)
            render_kind = _sniff_kind(data, kind)   # trust content over filename [T228]
            if render_kind == "office" and _office_switched_off() and not os.path.exists(_office_pdf_path(name)):
                return None   # T2672: the same answer as for a file that is named as Office
            if render_kind == "pdf":
                _render_pdf(data, dest)
            elif render_kind == "dxf":
                _render_dxf(data, dest)
            elif render_kind == "office":
                _render_office(data, dest, name, _office_ext(name, label, mime_type))
            else:  # image
                # T1312: imported HERE, not at module scope. This router is imported by
                # main.py at boot, so a top-level PIL import turns a missing/broken
                # Pillow into "the panel does not start" instead of "image thumbnails
                # fail" -- and Pillow is pinned in neither requirements file, so it is
                # exactly the kind of transitive that vanishes on a rebuilt venv. Every
                # other PIL import in backend/ is in-function for this reason. Named
                # before the try because the except clause is evaluated when the
                # exception fires, with Image a local by then (same shape as
                # pdf_images._shrink_image). A missing Pillow raises ImportError here,
                # which the outer handler answers as a 500 on this endpoint alone.
                from PIL import Image
                try:
                    _render_image(data, dest)
                except (OSError, ValueError, Image.DecompressionBombError):
                    # T1300: the escape hatch below is for a raster PIL cannot process.
                    # Every such case is UnidentifiedImageError (an OSError), the 40MP
                    # ceiling's own ValueError, or the bomb guard. A NameError in
                    # _render_image now reaches the outer handler and answers 500 --
                    # the signal that was missing for three weeks in T1297.
                    # PIL can't process this (exotic/broken raster, or SVG): fall back to
                    # the original bytes so the cell still renders.
                    return (None, _safe_raw_media(mime_type), data)   # T1418
    except subprocess.CalledProcessError as e:
        # T2040: pdftoppm refusing the bytes ("May not be a PDF file", illegal
        # characters in a hex string) is the ATTACHMENT, not the panel: a
        # truncated or mislabelled upload. 422 keeps it out of the error tracker
        # (4xx are not reported) and the cell falls back to the generic icon,
        # exactly as it does for a source Baserow no longer has (404 below).
        # A missing or crashing pdftoppm is a different error (FileNotFoundError,
        # OSError) and still answers 500 through the generic handler.
        log_answer("router_thumbnail.pdf", e.returncode, e.stderr.decode(errors="replace")); raise HTTPException(422, "This PDF could not be drawn")
    except HTTPException:
        raise
    except urllib.error.HTTPError as e:
        # Source file missing/moved in Baserow (attachment deleted after a card
        # still references it): expected & benign. Return 4xx (not reported to the
        # error tracker) instead of masking as 500; non-4xx stays 502 (real outage).
        if e.code and 400 <= e.code < 500:
            raise HTTPException(404, "Thumbnail source not available")
        raise HTTPException(502, f"Thumbnail upstream error: {e.code}")
    except Exception as e:
        raise upstream_error(e, "The thumbnail could not be made", "router_thumbnail.thumbnail", 500)
    return (dest, media, None)


@router.get("/thumbnail", dependencies=[thumbnail_turn])
def get_thumbnail(
    name: str = Query(...),        # Baserow internal file name
    mime_type: str = Query(""),    # hint; may be empty -> fall back to extension
    sig: str = Query(""),          # T137 signed file token
    exp: str = Query(""),
    current=Depends(get_current_user),
):
    # Block path traversal and invalid chars
    if not _VALID_NAME.match(name) or ".." in name:
        raise HTTPException(400, "Invalid file name")
    from . import template_files   # T2593: a picture of a template's preview
    own = template_files.answer(name)
    if own is not None:
        return own
    _check_thumb_token(name, sig, exp, current, "GET /api/thumbnail")   # T137 S2

    if _thumb_kind(mime_type, name) is None:
        raise HTTPException(400, "Unsupported thumbnail type")

    res = ensure_thumbnail(name, mime_type, tenant_id=(current or {}).get("tenant_id"))
    if res is None:                 # step, not warmed or captured yet; office, switched off (T2531)
        raise HTTPException(404, "No thumbnail of this file")
    path, media, raw = res
    headers = {
        "Cache-Control": _ft.cache_control(exp),
        # T1418: keep the browser from re-interpreting these bytes as a type
        # nobody served. Absent from the whole backend before this ticket.
        "X-Content-Type-Options": "nosniff",
    }
    # A DXF thumbnail really is an SVG, and an SVG really can carry script.
    # It is ours (rendered from the drawing, not echoed from an upload), so it
    # keeps rendering -- sandboxed, which costs an inert picture nothing.
    if str(media or "").lower().startswith("image/svg"):
        headers["Content-Security-Policy"] = "sandbox"
    # The clamp above answers unknown content with octet-stream; say plainly
    # that it is a download rather than leaving the browser to decide.
    if str(media or "").lower() == "application/octet-stream":
        headers["Content-Disposition"] = "attachment"
    if raw is not None:
        from fastapi import Response
        return Response(content=raw, media_type=media, headers=headers)
    return FileResponse(path, media_type=media, headers=headers)


class _ThumbCapture(BaseModel):
    name: str
    image: str  # data URL, e.g. "data:image/jpeg;base64,...."
    sig: str = ""   # T137 signed file token (hard-required when a key is set)
    exp: str = ""


_MAX_CAPTURE_BYTES = 4 * 1024 * 1024
_DATA_URL = re.compile(r"^data:image/(png|jpeg);base64,(.+)$", re.DOTALL)


@router.post("/thumbnail/capture")
def capture_thumbnail(payload: _ThumbCapture, current=Depends(get_current_user)):
    # STEP (and other client-rendered) thumbnails: the viewer captures its canvas
    # after the first successful render and POSTs it here, so grids can show a
    # preview without a headless 3D pipeline on the (GPU-less) server.  [T116-S7]
    # T137 (audit finding A2): only the holder of a tenant-bound token may write;
    # T2458: and only into this workspace's own captures (_capture_path).
    # Hard-enforced from day one (no grace): the capturing viewer always holds
    # a freshly-served file object, so its token is present by construction.
    import base64
    name = payload.name or ""
    if not _VALID_NAME.match(name) or ".." in name:
        raise HTTPException(400, "Invalid file name")
    _check_thumb_token(name, payload.sig, payload.exp, current,
                       "POST /thumbnail/capture", hard=True)
    # T2406: a viewer captures STEP models, nothing else. A name whose extension says
    # PDF, image, office or DXF is rendered by the server, and a capture used to be
    # able to replace that picture for every workspace that holds the same file.
    # T2458 (R2-20): a name WITHOUT an extension says nothing about the file, so it is
    # refused too; prewarm renders such a model from its visible name.
    if _thumb_kind("", name) != "step":
        raise HTTPException(400, "Thumbnails are captured for STEP models only")
    m = _DATA_URL.match(payload.image or "")
    if not m:
        raise HTTPException(400, "Expected a PNG or JPEG data URL")
    ext = "jpg" if m.group(1) == "jpeg" else "png"
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except Exception:
        raise HTTPException(400, "Invalid base64 image")
    if not raw or len(raw) > _MAX_CAPTURE_BYTES:
        raise HTTPException(413, "Thumbnail too large or empty")
    if not (raw[:8] == b"\x89PNG\r\n\x1a\n" or raw[:3] == b"\xff\xd8\xff"):
        raise HTTPException(400, "Not a valid image")
    tenant = (current or {}).get("tenant_id") or ""
    if not tenant:
        raise HTTPException(403, "No workspace")
    dest = _capture_path(tenant, name, ext)
    if os.path.exists(thumbnail_cache_path(name, "jpg")) or os.path.exists(dest):
        return {"ok": True, "ext": ext, "kept": True}   # T2406: the first picture of a file stays
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    write_bytes_atomic(dest, raw)   # T2404: own temp name per call, two captures cannot collide
    return {"ok": True, "ext": ext}


@router.get("/preview", dependencies=[preview_turn])
def get_office_preview(
    name: str = Query(...),
    mime_type: str = Query(""),
    sig: str = Query(""),
    exp: str = Query(""),
    current=Depends(get_current_user),
):
    """Full in-app preview for office documents: the LibreOffice-converted PDF,
    served for an <iframe> (same UX as a native PDF). Rendered on demand and cached
    as {key}.preview.pdf (shared with the thumbnail path). [T163]"""
    if not _VALID_NAME.match(name) or ".." in name:
        raise HTTPException(400, "Invalid file name")
    _check_thumb_token(name, sig, exp, current, "GET /api/preview")

    if _thumb_kind(mime_type, name) != "office":
        raise HTTPException(400, "Preview only available for office documents")

    dest = _office_pdf_path(name)
    if not os.path.exists(dest):
        if _office_switched_off():
            raise HTTPException(404, "Previews of Office files are switched off on this installation")
        _refuse_known_failure("office", name)
        try:
            data = _fetch_media(name, 60 * 1024 * 1024)
            _ensure_office_pdf(name, data, _office_ext(name, mime_type))
        except HTTPException:
            raise
        except urllib.error.HTTPError as e:
            if e.code and 400 <= e.code < 500:
                raise HTTPException(404, "Preview source not available")
            raise HTTPException(502, f"Preview upstream error: {e.code}")
        except Exception as e:
            raise upstream_error(e, "The preview could not be made", "router_thumbnail.preview", 500)

    return FileResponse(
        dest, media_type="application/pdf",
        headers={"Cache-Control": _ft.cache_control(exp)},
    )
