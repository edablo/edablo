#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/thumbnail_prewarm.py
# Background pre-warm of PDF/DXF/OFFICE attachment thumbnails + orphan cache cleanup. [T130,T163]
#
# WHY: /api/thumbnail renders on demand (pdftoppm / ezdxf / unoserver) on the first
# view. A burst of cold cells in a table/gallery competes for CPU on this single server;
# some renders time out and get hidden by the frontend's onError. This job warms the
# disk cache ahead of time so views hit a warm cache and appear instantly.
#
# WHAT GETS WARMED:
#   PDF  -> detected from core_userfile (mime application/pdf, incl. the many that are
#           extensionless on disk), then INTERSECTED with attachments actually linked
#           from a live cell: core_userfile retains rows whose binary is gone and which
#           no cell references, and warming those is a guaranteed 404 per run. [T227]
#   DXF  -> CANNOT be detected from core_userfile: those rows carry mime
#           application/octet-stream, an empty extension and a random original_name.
#           The real ".dxf" lives ONLY in each attachment's visible_name inside table
#           cells (Baserow file fields). So DXF is enumerated by scanning every file
#           field for visible_name ending .dxf -- exactly what the frontend keys on.
#   OFFICE -> docx/doc/xlsx/xlsm/xls/pptx/ppt/odf/rtf: converted to PDF via unoserver
#           (LibreOffice headless, no macros), cached as {key}.preview.pdf (shared with
#           /api/preview), then page 1 -> JPEG through the shared PDF path. Enumerated
#           from visible_name like DXF -- core_userfile is frequently extensionless /
#           octet-stream for these too. [T163]
#   STEP -> rendered headlessly (occt wasm + three.js in Chromium via
#           scripts/step_thumb_render.cjs) and enumerated from visible_name like DXF.
#           Until T1294 this said "not warmable: GPU-less server" -- that was measured to
#           be wrong: Chromium here has WebGL 2.0 through SwiftShader and genuinely
#           rasterises. Cost is the occt PARSE, not the draw: ~2.5s + 1.55s/MB, against
#           50-200ms to render. Client-side capture after a 3D view stays as the
#           fallback for anything this job hasn't reached yet.
#
# ON-DISK NAME = "{unique}_{sha256_hash}.{original_extension}" -- Baserow ALWAYS
# appends the dot, so an empty extension yields a trailing dot ("{unique}_{sha}.").
# That exact string is the `name` the frontend passes to /api/thumbnail, and the cache
# key is sha256(name)[:32] -- the trailing dot is significant and must be preserved.
#
# MEDIA SOURCE: if THUMB_MEDIA_DIR is set AND readable, the source file is read from
# disk (bypasses Baserow/Caddy -- fast, zero load on the live stack; used for the bulk
# PDF warm as root). Otherwise fetched over HTTP from Baserow public media (used by the
# hourly timer as ubuntu, and for DXF which needs ezdxf that only ubuntu has). Disk
# read transparently falls back to HTTP when the file isn't readable/found.
#
# SYNC NOTE: cache-key + render logic MUST stay in sync with backend/router_thumbnail.py
# (kept standalone here so this job never boots the app / auth / tenant stack). The
# office path mirrors router_thumbnail's _ensure_office_pdf / _render_office so a warmed
# {key}.preview.pdf + {key}.jpg are byte-for-byte what the on-demand endpoint produces.
# A comment cannot enforce that, so the guard is scripts/test_thumbnail_sniff_and_cap.py:
# it compares SOURCE_CAPS + cache_dest() here against router_thumbnail._THUMB_SPEC +
# thumbnail_cache_path() there, and fails when the endpoint grows a kind this job cannot
# warm. Both sides therefore keep their mapping as DATA, never as inline literals. [T799]
#
# Sequential + paced; idempotent (already-cached skipped); safe to re-run on a timer.
# Orphan cleanup removes cache entries whose source is no longer a live core_userfile
# row -- guarded against empty/partial registry reads; skipped in shard mode.
#
# Usage:
#   python3 backend/thumbnail_prewarm.py               # warm PDF+DXF+OFFICE+STEP + prune
#   python3 backend/thumbnail_prewarm.py --dry-run     # report only
#   python3 backend/thumbnail_prewarm.py --shard 0/5   # shard the queue (no prune)
#   python3 backend/thumbnail_prewarm.py --only office  # warm only pdf|dxf|office|step
# Env: THUMB_CACHE_DIR, THUMB_MEDIA_DIR, THUMB_PREWARM_SLEEP (0=bulk),
#      THUMB_PREWARM_MAX (0=unlimited), BASEROW_CONTAINER,
#      UNOCONVERT_BIN, OFFICE_CONVERT_TIMEOUT, THUMB_STEP_MAX_MB, NODE_BIN.

import os
import resource   # T2448: used in preexec_fn, so imported here
import sys
import time
import json
# T801: this module has NO parent package in either of its two run modes -- systemd
# starts it as a script (`python3 backend/thumbnail_prewarm.py`, WorkingDirectory =
# the edit tree) and its test imports it top-level -- so a relative import raises
# ImportError before main() ever runs, and the hourly warm silently stops. The shared
# atomic writer (T793) stays shared; only the way in is made mode-agnostic. Keep it
# that way: atomic_json is pure stdlib, which is what lets this job hold its own rule
# of never booting the app / auth / tenant stack.
try:
    from .atomic_json import write_json_atomic, write_bytes_atomic          # imported as backend.thumbnail_prewarm
except ImportError:                                     # run as a script / imported top-level
    _PKG_DIR = os.path.dirname(os.path.abspath(__file__))
    if _PKG_DIR not in sys.path:
        sys.path.insert(0, _PKG_DIR)
    from atomic_json import write_json_atomic, write_bytes_atomic
# T2321: the 3D derivative of a large STEP (queue + cache) -- same dual import, same rule:
# cad_derivative is pure stdlib, so this job still never boots the app stack.
try:
    from . import cad_derivative as _cad
except ImportError:
    import cad_derivative as _cad
# T2513: same dual import, same rule (stdlib + a lazy openpyxl).
try:
    from .xlsx_fit import fit_spreadsheet_width
except ImportError:
    from xlsx_fit import fit_spreadsheet_width
# T2680: the size arguments of pdftoppm, shared with the endpoint (pure stdlib).
try:
    from .image_limits import pdf_page_args
except ImportError:
    from image_limits import pdf_page_args
# T1010: the record of the last run that Server stats shows; pure stdlib, same rule.
try:
    from . import prewarm_status as _status
except ImportError:
    import prewarm_status as _status
# T2599: the renderer's verdicts on a file, the same list the endpoint answers 422 from.
try:
    from .scripts.dxf_thumb_render import VERDICTS as _DXF_VERDICTS
except ImportError:
    from scripts.dxf_thumb_render import VERDICTS as _DXF_VERDICTS
import hashlib
import shutil
import subprocess
import tempfile
import urllib.error
from urllib.request import urlopen, Request

# T1486: derived, not typed. baserow_client.py builds the same value from
# BASEROW_URL; this script runs OUTSIDE the package (no relative import), so it
# reads the same environment variable instead of repeating the host. A staging
# Baserow then moves both together -- the literal moved neither.
BASEROW_MEDIA = (os.environ.get("BASEROW_URL")
                 or "http://baserow").rstrip("/") + "/media/user_files"
_HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.environ.get("THUMB_CACHE_DIR") or os.path.join(_HERE, "..", "thumbnail_cache")
MEDIA_DIR = os.environ.get("THUMB_MEDIA_DIR")

SLEEP_BETWEEN = float(os.environ.get("THUMB_PREWARM_SLEEP", "0.5"))
MAX_RENDER = int(os.environ.get("THUMB_PREWARM_MAX", "0"))
# STEP gets its OWN per-run budget on top of MAX_RENDER, because one STEP costs 6-15s
# against ~0.3s for a PDF page: without it a single hourly run would spend hours in the
# browser and the fast kinds would queue up behind it. 40/run drains the live corpus
# (~1230 files) in about a day and a half of background ticks, which is the trade the
# feature was asked for ("it doesn't have to be fast"). 0 = unlimited, for a manual
# bulk pass. [T1294]
STEP_MAX_PER_RUN = int(os.environ.get("THUMB_PREWARM_STEP_MAX", "40"))
# T2321: STEPs OVER the cap are not rendered here at all -- they get a server-side GLB
# derivative (cad_derivative.py), converted by its own unit, and their thumbnail is a
# picture of that. This job only QUEUES the ones nobody has opened yet, a few per run:
# each is minutes of CPU and gigabytes of memory for the converter, and a backlog of
# them should drain over hours, behind whatever a user is waiting for right now.
CAD_QUEUE_PER_RUN = int(os.environ.get("CAD_DERIVATIVE_PREWARM_MAX", "3"))
BASEROW_CONTAINER = os.environ.get("BASEROW_CONTAINER", "baserow")

# DXF source cap; mirrors router_thumbnail._DXF_MAX_BYTES. Real CAD exports routinely
# exceed 30MB (a live drawing is 44MB) and the old cap truncated them silently. [T228]
# NOT raised alongside the PDF cap in T1294, and the reason is arithmetic: ezdxf costs
# ~1s per 1.15MB (measured 43.1MB -> 37.4s), so 64MB is ~56s -- right up against the 60s
# render timeout. A bigger cap would only buy files that are then killed for timing out.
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

_DXF_MAX_BYTES = int(os.environ.get("THUMB_DXF_MAX_MB", "64")) * 1024 * 1024
# Mirrors router_thumbnail._DXF_TIMEOUT; the parity test compares them. [T1294]
_DXF_TIMEOUT = int(os.environ.get("THUMB_DXF_TIMEOUT", "60"))
_DXF_RENDERER = os.path.join(_HERE, "scripts", "dxf_thumb_render.py")

# Negative cache of names that failed to render (audit 2026-07-17, code report 7.7):
# known-bad sources (e.g. 0-byte uploads from the Airtable sync) are skipped for a
# retry window instead of being re-fetched + re-failed on every timer run.
FAILED_STATE = os.path.join(CACHE_DIR, ".prewarm_failed.json")
RETRY_FAILED_S = float(os.environ.get("THUMB_PREWARM_RETRY_FAILED_H", "168")) * 3600
# SHA-256 of an EMPTY file: the Airtable sync can insert core_userfile rows whose
# binary was never uploaded (T153). Deterministic from the registry row itself, so
# these are dropped BEFORE any fetch or retry-window bookkeeping -- no first-run
# grind and no 168h wait; they simply vanish from the queue while the row lives.
_EMPTY_SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

# STEP source cap. THREE things must agree on this number, and they are one decision:
# router_thumbnail._STEP_MAX_BYTES (endpoint), and BLOCK_BYTES in
# frontend/src/widgets/CadViewer/StepView.jsx, which has refused to open a STEP over
# 20MB in the browser since T116-S11. Warming above the viewer's own limit would put a
# picture on a file that cannot be opened by clicking it. Measured 2026-08-31 on the
# live corpus (1253 files): 20MB covers 98.9% of them, and raising it buys almost
# nothing because the cost is dominated by the number of files, not their size. [T1294]
_STEP_MAX_BYTES = int(os.environ.get("THUMB_STEP_MAX_MB", "20")) * 1024 * 1024
_STEP_EXTS = (".step", ".stp")
# Mirrors router_thumbnail._STEP_MIMES; the parity test compares kind detection.
_STEP_MIMES = {
    "application/step", "application/stp", "model/step", "model/x-step", "application/x-step",
}
_STEP_MAGIC = b"ISO-10303-21"     # first line of every ISO 10303 part-21 file
_NODE_BIN = os.environ.get("NODE_BIN", "node")
_STEP_RENDERER = os.path.join(_HERE, "scripts", "step_thumb_render.cjs")

_DXF_MIMES = {
    "image/vnd.dxf", "application/dxf", "application/x-dxf", "image/x-dxf",
    "application/x-autocad", "image/x-autocad", "drawing/x-dxf",
}

# Office source extensions warmed via unoserver. Mirrors router_thumbnail._OFFICE_EXTS. [T163]
_OFFICE_EXTS = (
    ".docx", ".doc", ".xlsx", ".xlsm", ".xls",
    ".pptx", ".ppt", ".odt", ".ods", ".odp", ".rtf",
)
_UNOCONVERT = os.environ.get("UNOCONVERT_BIN", "unoconvert")
_OFFICE_TIMEOUT = int(os.environ.get("OFFICE_CONVERT_TIMEOUT", "90"))

# Source size cap per warmed kind. Data, not literals inside the warm loop, so the
# parity guard has something to READ: scripts/test_thumbnail_sniff_and_cap.py compares
# this dict against router_thumbnail._THUMB_SPEC (caps + cache extensions), which is the
# only thing keeping the two implementations from drifting. `image` and `step` are
# absent on purpose -- an image is a cheap on-demand downscale. `step` joined this
# table in T1294, when the "no server-side STEP render" assumption was measured false.
# [T799]
SOURCE_CAPS = {
    "pdf":    _PDF_MAX_BYTES,
    "office": 60 * 1024 * 1024,
    "dxf":    _DXF_MAX_BYTES,
    "step":   _STEP_MAX_BYTES,
}


def thumb_kind(mime_type: str, label: str):
    m = (mime_type or "").lower()
    n = (label or "").lower()
    if m == "application/pdf" or n.endswith(".pdf"):
        return "pdf"
    if m in _DXF_MIMES or n.endswith(".dxf"):
        return "dxf"
    if m in _STEP_MIMES or n.endswith(_STEP_EXTS):
        return "step"
    return None


def disk_name(unique: str, sha: str, ext: str) -> str:
    # Baserow always appends the dot; empty ext -> trailing dot (part of the cache key).
    return f"{unique}_{sha}.{ext}"


def cache_key(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:32]


def cache_dest(name: str, kind: str) -> str:
    # dxf -> svg; pdf, office and step -> jpg (office rasters its converted PDF, step
    # its WebGL canvas).
    ext = "svg" if kind == "dxf" else "jpg"
    return os.path.join(CACHE_DIR, f"{cache_key(name)}.{ext}")


def _load_failed():
    try:
        with open(FAILED_STATE) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_status(d):
    try:
        write_json_atomic(os.path.join(CACHE_DIR, _status.FILE), d)
    except OSError as e:
        print(f"[warn] could not save the run summary: {e}")


def _save_failed(d):
    try:
        write_json_atomic(FAILED_STATE, d)
    except OSError:
        pass


def fetch_media(name: str, max_bytes: int = 30 * 1024 * 1024) -> bytes:
    """Source bytes, REFUSING anything over max_bytes rather than truncating it. [T228]

    Both legs used to cap the read, silently handing a partial file to the renderer: a
    44MB DXF read under the 30MB cap parsed into ZERO entities and failed with ezdxf's
    "empty bounding box", which looks like a broken drawing but was a broken fetch (the
    drawing has 45603 entities). Reading one byte past the cap catches the overflow on
    the HTTP leg even without a Content-Length header."""
    if MEDIA_DIR:
        path = os.path.join(MEDIA_DIR, name)
        if os.path.exists(path):
            if os.path.getsize(path) > max_bytes:
                raise RuntimeError(f"file too large to render (> {max_bytes} bytes)")
            with open(path, "rb") as f:
                return f.read(max_bytes)
    req = Request(f"{BASEROW_MEDIA}/{name}", headers={"User-Agent": "edablo-prewarm/1.0"})
    with urlopen(req, timeout=20) as resp:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise RuntimeError(
                f"file too large to render ({int(declared)} > {max_bytes} bytes)")
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise RuntimeError(f"file too large to render (> {max_bytes} bytes)")
    return data


def sniff_kind(data: bytes, declared: str) -> str:
    """Correct `declared` from the container's magic bytes. Mirrors
    router_thumbnail._sniff_kind -- see there for the full rationale. Only swaps between
    pdf and office: two live attachments named `.pdf` are in fact DOCX files. [T228]"""
    if declared not in ("pdf", "office"):
        return declared
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):       # OOXML / ODF are ZIP containers
        return "office"
    return declared


def render_pdf(data: bytes, dest: str):
    with tempfile.TemporaryDirectory() as tmp:
        pdf_in = os.path.join(tmp, "in.pdf")
        prefix = os.path.join(tmp, "pg")
        with open(pdf_in, "wb") as f:
            f.write(data)
        subprocess.run(
            ["pdftoppm", "-jpeg", *pdf_page_args(pdf_in), "-f", "1", "-l", "1", pdf_in, prefix],
            check=True, capture_output=True, timeout=30, preexec_fn=_limit_pdf_memory,
        )
        cand = sorted(f for f in os.listdir(tmp) if f.startswith("pg") and f.endswith(".jpg"))
        if not cand:
            raise RuntimeError("pdftoppm produced no output")
        with open(os.path.join(tmp, cand[0]), "rb") as _f:
            write_bytes_atomic(dest, _f.read())


# T2704: pdftoppm of an ordinary page peaks near 300 MB
_PDF_MAX_AS = 1536 * 1024 * 1024


def _limit_pdf_memory():
    resource.setrlimit(resource.RLIMIT_AS, (_PDF_MAX_AS, _PDF_MAX_AS))


def _limit_child_memory():
    # T2448: `resource` is imported at module top -- an import inside preexec_fn runs in the forked
    # child of a threaded process and can wait forever on an import lock another thread held at fork.
    resource.setrlimit(resource.RLIMIT_AS, (3072 * 1024 * 1024, 3072 * 1024 * 1024))


def render_dxf(data: bytes, dest: str):
    """DXF -> SVG through scripts/dxf_thumb_render.py (one implementation, shared with
    router_thumbnail). Subprocess so it can be time-limited and so a runaway parse
    cannot grow THIS process -- see the script's header. [T1294]"""
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.dxf")
        with open(src, "wb") as f:
            f.write(data)
        try:
            proc = subprocess.run(
                [sys.executable, _DXF_RENDERER, src, dest],
                capture_output=True, timeout=_DXF_TIMEOUT,
                preexec_fn=_limit_child_memory,   # T2404, same ceiling as router_thumbnail
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"DXF render timed out after {_DXF_TIMEOUT}s")
        if proc.returncode in _DXF_VERDICTS:
            # Still counted and remembered as `broken` (prewarm_status), with a reason.
            raise RuntimeError(_DXF_VERDICTS[proc.returncode])
        if proc.returncode != 0:
            raise RuntimeError(
                f"dxf render failed: {proc.stderr.decode(errors='replace')[:160]}")


# --- STEP -> WebGL JPEG via a headless Chromium held open across the queue --- [T1294]
# The renderer is scripts/step_thumb_render.cjs (see there for why a browser). It is
# spoken to over stdin/stdout, one JSON job per line, and kept ALIVE for the whole run:
# launching a browser costs ~1s, and the STEP queue is ~1200 files, so a process per
# file would add 20 minutes to a pass that is otherwise pure parse time.
_STEP_PROC = None


def _step_worker():
    """The live renderer process, started on first use. Raises with a plain message when
    it cannot start -- Playwright is an out-of-repo install (infra/README.md in the operations repository), so on a
    rebuilt server this is the failure that must be loud rather than silently thumbnail-less."""
    global _STEP_PROC
    if _STEP_PROC is not None and _STEP_PROC.poll() is None:
        return _STEP_PROC
    _STEP_PROC = subprocess.Popen(
        [_NODE_BIN, _STEP_RENDERER, "--serve"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
    )
    hello = _STEP_PROC.stdout.readline()
    if not hello.strip():
        rc = _STEP_PROC.wait(timeout=10)
        _STEP_PROC = None
        raise RuntimeError(f"STEP renderer failed to start (exit {rc}) -- see stderr above")
    if not json.loads(hello).get("ready"):
        _STEP_PROC = None
        raise RuntimeError(f"STEP renderer said {hello.strip()[:120]}")
    return _STEP_PROC


def _stop_step_worker():
    global _STEP_PROC
    if _STEP_PROC is None:
        return
    try:
        _STEP_PROC.stdin.close()
        _STEP_PROC.wait(timeout=30)
    except Exception:
        _STEP_PROC.kill()
    _STEP_PROC = None


def render_step(data: bytes, dest: str, name: str):
    """STEP bytes -> 512px JPEG at dest, rendered in the shared browser.

    Bytes go through a temp FILE rather than the job line: a 20MB model inlined into
    JSON on a pipe is a 27MB base64 line, and the browser side already reads its own
    input. The renderer writes dest atomically, so a half-written thumbnail can never
    be served."""
    if _STEP_MAGIC not in data[:512]:
        # Cheap and worth it: Baserow mime/extension for these files is unreliable
        # (octet-stream, no extension), so a .step that is really something else would
        # otherwise cost a full browser round-trip to find out.
        raise RuntimeError("not an ISO 10303 STEP file")
    proc = _step_worker()
    tmp_dir = tempfile.mkdtemp(prefix="stepthumb-")
    try:
        src = os.path.join(tmp_dir, "in.step")
        with open(src, "wb") as f:
            f.write(data)
        proc.stdin.write(json.dumps({"src": src, "dest": dest}) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line.strip():                       # renderer died mid-queue
            _stop_step_worker()
            # Most likely cause on this box: the cgroup memory ceiling on the unit
            # killed the browser (one near-cap file peaks around 1.45GB). The next
            # file starts a fresh worker, so a run survives it.
            raise RuntimeError(
                "STEP renderer exited mid-job (out of memory under the unit's "
                "MemoryMax, or the browser crashed)")
        res = json.loads(line)
        if not res.get("ok"):
            raise RuntimeError(str(res.get("err") or "unknown renderer error")[:160])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- Office (docx/xls*/ppt*/odf/rtf) -> PDF -> page-1 JPEG -------------------- [T163]
# Mirrors backend/router_thumbnail.py: convert to PDF via unoserver over unoconvert's
# stdin/stdout (`- -`), so nothing is written under the daemon's PrivateTmp; cache that
# PDF as {key}.preview.pdf (the same artifact /api/preview serves), then raster page 1
# to JPEG through the shared render_pdf path. Standalone: raises RuntimeError instead of
# HTTPException, and skips openpyxl fit-to-width gracefully if the dep is absent.
def _office_pdf_dest(name: str) -> str:
    return os.path.join(CACHE_DIR, f"{cache_key(name)}.preview.pdf")


def _fit_spreadsheet_width(data: bytes) -> bytes:
    """T2513: the shared one (xlsx_fit: size cap, charts, T1967). This script never boots
    the app stack (T801), so a fallback goes to its own journal line, not to swallow()."""
    return fit_spreadsheet_width(data, lambda e: print(
        f"[warn] fit-to-width fell back to the original workbook: {str(e)[:140]}"))


def render_office(data: bytes, dest: str, name: str):
    """office bytes -> cached {key}.preview.pdf (unoconvert streaming) -> page-1 JPEG at
    dest. Reuses an already-cached preview PDF if present (warms the thumbnail without
    re-converting, and vice versa)."""
    pdf_dest = _office_pdf_dest(name)
    if os.path.exists(pdf_dest):
        with open(pdf_dest, "rb") as f:
            pdf = f.read()
    else:
        pdf_input = _fit_spreadsheet_width(data)
        try:
            proc = subprocess.run(
                [_UNOCONVERT, "--convert-to", "pdf", "-", "-"],
                input=pdf_input, capture_output=True, timeout=_OFFICE_TIMEOUT,
            )
        except FileNotFoundError:
            raise RuntimeError("unoconvert not installed")
        if proc.returncode != 0:
            raise RuntimeError(
                f"unoconvert rc={proc.returncode}: {proc.stderr.decode(errors='replace')[:120]}"
            )
        pdf = proc.stdout
        if not pdf.startswith(b"%PDF"):
            raise RuntimeError("office conversion produced no PDF")
        write_bytes_atomic(pdf_dest, pdf)    # atomic publish (shared with /api/preview)
    render_pdf(pdf, dest)                     # PDF -> page-1 JPEG (shared path)


def _psql_cell(v) -> str:
    """One value the way `psql -At` prints it, which is what the callers parse."""
    if v is None:
        return ""
    if v is True:
        return "t"
    if v is False:
        return "f"
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return str(v)


def _run_sql_direct(sql: str, timeout: int = 180) -> str:
    """The same query over a plain connection, formatted like `psql -At`.

    T2364: the pre-warm reads files uploaded by users, so it runs as the panel's
    own system user, which has no docker socket to `exec` into the Baserow
    container with. THUMB_PREWARM_DB=direct switches to the connection settings
    the panel itself uses (PG_HOST / PG_PORT / PG_DB / PG_USER / PG_PASS from the
    unit's EnvironmentFile). Read-only session: nothing here writes."""
    import psycopg2
    conn = psycopg2.connect(
        host=os.environ["PG_HOST"], port=int(os.environ.get("PG_PORT") or 5432),
        dbname=(os.environ.get("PG_DB") or "").strip() or "baserow",
        user=os.environ.get("PG_USER", "baserowuser"), password=os.environ.get("PG_PASS", ""),
        connect_timeout=10,
        options="-c statement_timeout=%d -c default_transaction_read_only=on" % (timeout * 1000),
    )
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            return "\n".join("|".join(_psql_cell(c) for c in row) for row in cur.fetchall())
    finally:
        conn.close()


def _run_psql(sql: str, timeout: int = 180) -> str:
    """Run SQL inside the baserow container; creds never leave the container.
    (THUMB_PREWARM_DB=direct: over the panel's own connection settings instead.)"""
    if os.environ.get("THUMB_PREWARM_DB") == "direct":
        return _run_sql_direct(sql, timeout)
    inner = (
        'DBURL="postgresql://$DATABASE_USER:$DATABASE_PASSWORD@'
        '$DATABASE_HOST:$DATABASE_PORT/$DATABASE_NAME"\n'
        'psql "$DBURL" -At -f -\n'
    )
    return subprocess.run(
        ["docker", "exec", "-i", BASEROW_CONTAINER, "bash", "-lc", inner],
        input=sql, check=True, capture_output=True, timeout=timeout, text=True,
    ).stdout


def fetch_registry():
    """All live files as dicts {u,s,e,m,n} (drives PDF detection + orphan valid-keys)."""
    sql = (
        "SELECT json_agg(json_build_object("
        "'u', \"unique\", 's', sha256_hash, 'e', original_extension, "
        "'m', mime_type, 'n', original_name, 'z', size)) "
        "FROM core_userfile WHERE deleted_at IS NULL;"
    )
    return json.loads(_run_psql(sql).strip() or "[]")


def _filefield_columns():
    """(table_id, field_id) for every existing, non-trashed Baserow file field."""
    return _run_psql(
        "SELECT f.table_id, f.id FROM database_field f "
        "JOIN django_content_type ct ON ct.id = f.content_type_id "
        "JOIN information_schema.columns c "
        "  ON c.table_name = 'database_table_' || f.table_id "
        "  AND c.column_name = 'field_' || f.id "
        "WHERE ct.model = 'filefield' AND f.trashed = false;"
    ).split("\n")


def fetch_linked_attachments() -> list:
    """(on-disk name, lowercased visible_name) for every attachment REFERENCED BY A LIVE
    TABLE CELL, across all file-field columns.

    One scan drives all three warm paths:
      * PDF  -- gates the queue: core_userfile also holds rows nothing links to, whose
                binary is long gone (see the `linked` gate in main() for why).
      * DXF / OFFICE -- enumerated from visible_name, their only reliable signal
                (core_userfile is extensionless / octet-stream for them).
    Previously DXF and OFFICE each ran their own full scan of the same tables; a single
    pass is cheaper and keeps the three lists consistent with one another."""
    parts = []
    for line in _filefield_columns():
        line = line.strip()
        if not line or "|" not in line:
            continue
        t, fid = line.split("|")
        parts.append(
            f"SELECT elem->>'name' AS n, elem->>'visible_name' AS v "
            f"FROM database_table_{t}, jsonb_array_elements(field_{fid}) elem "
            f"WHERE jsonb_typeof(field_{fid}) = 'array'"
        )
    if not parts:
        return []
    sql = ("SELECT DISTINCT n, v FROM (" + " UNION ALL ".join(parts)
           + ") q WHERE n IS NOT NULL;")
    out = []
    for ln in _run_psql(sql, timeout=300).split("\n"):
        if "|" not in ln:
            continue
        # split once from the LEFT: `name` never contains '|', visible_name might.
        n, v = ln.split("|", 1)
        if n.strip():
            out.append((n, v.lower()))
    return out


def _arg_val(flag):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def main():
    dry = "--dry-run" in sys.argv
    only = _arg_val("--only")  # None | "pdf" | "dxf" | "office"
    shard_i, shard_n = 0, 1
    shard = _arg_val("--shard")
    if shard:
        a, b = shard.split("/")
        shard_i, shard_n = int(a), int(b)

    os.makedirs(CACHE_DIR, exist_ok=True)

    failed_state = _load_failed()
    now = time.time()
    skipped_failed = skipped_empty = skipped_unlinked = 0
    universe = set()

    rows = fetch_registry()
    if not rows:
        print("[prewarm] registry returned 0 rows -- aborting (no warm, no prune)")
        return 1

    # Attachments actually referenced by a live cell. core_userfile keeps rows around
    # after the attachment is detached from every cell AND its binary is gone from
    # media/user_files -- 13831 such rows as of 2026-07-24, 7327 of them PDFs from the
    # May/June Airtable import. Warming those is pure waste: every one is a guaranteed
    # HTTP 404, and they alone accounted for the "rendered=0 failed=7330" alert. Nothing
    # can ever display them (no cell points at them), so nothing should try to warm them.
    linked = fetch_linked_attachments()
    linked_names = {n for n, _ in linked}

    valid_keys = set()
    todo = []
    for r in rows:
        name = disk_name(r.get("u") or "", r.get("s") or "", r.get("e") or "")
        valid_keys.add(cache_key(name))
        universe.add(name)
        if only in ("dxf", "office", "step"):
            continue
        if thumb_kind(r.get("m"), r.get("n")) == "pdf":
            if (r.get("s") or "") == _EMPTY_SHA:
                skipped_empty += 1
                continue
            if name not in linked_names:
                skipped_unlinked += 1
                continue
            dest = cache_dest(name, "pdf")
            if not os.path.exists(dest):
                fs = failed_state.get(name)
                if fs and now - float(fs.get("ts", 0)) < RETRY_FAILED_S:
                    skipped_failed += 1
                else:
                    todo.append((name, "pdf", dest))

    n_pdf = len(todo)
    n_dxf = 0
    if only in (None, "dxf"):
        for name in [n for n, v in linked if v.endswith(".dxf")]:
            valid_keys.add(cache_key(name))  # live row; also keeps it from being pruned
            universe.add(name)
            if f"_{_EMPTY_SHA}." in name:
                skipped_empty += 1
                continue
            dest = cache_dest(name, "dxf")
            if not os.path.exists(dest):
                fs = failed_state.get(name)
                if fs and now - float(fs.get("ts", 0)) < RETRY_FAILED_S:
                    skipped_failed += 1
                else:
                    todo.append((name, "dxf", dest))
                    n_dxf += 1

    n_step = 0
    step_deferred = 0
    if only in (None, "step"):
        for name in [n for n, v in linked if v.endswith(_STEP_EXTS)]:
            valid_keys.add(cache_key(name))  # live row; keeps its .jpg from being pruned
            universe.add(name)
            if f"_{_EMPTY_SHA}." in name:
                skipped_empty += 1
                continue
            dest = cache_dest(name, "step")
            if not os.path.exists(dest):
                fs = failed_state.get(name)
                if fs and now - float(fs.get("ts", 0)) < RETRY_FAILED_S:
                    skipped_failed += 1
                elif STEP_MAX_PER_RUN and n_step >= STEP_MAX_PER_RUN:
                    # Never silent: a truncated queue that says nothing reads exactly
                    # like "everything is warmed".
                    step_deferred += 1
                else:
                    todo.append((name, "step", dest))
                    n_step += 1

    # T2321: large STEPs -> queue their GLB derivative (never rendered by this job).
    cad_queued = cad_waiting = 0
    if only in (None, "step") and not dry and _cad.toolchain_ready():
        sizes = {disk_name(r.get("u") or "", r.get("s") or "", r.get("e") or ""): r.get("z")
                 for r in rows}
        for name, label in [(n, v) for n, v in linked if v.endswith(_STEP_EXTS)]:
            size = sizes.get(name)
            if not isinstance(size, int) or size <= _cad.MIN_BYTES:
                continue
            st = _cad.status(name)["status"]
            if st in ("queued", "running"):
                cad_waiting += 1
            elif st == "none" and size <= _cad.MAX_BYTES:
                if cad_queued >= CAD_QUEUE_PER_RUN:
                    cad_waiting += 1          # said out loud below, like step_deferred
                else:
                    _cad.ensure(name, size, label=label, source="prewarm")
                    cad_queued += 1

    n_office = 0
    if only in (None, "office"):
        for name in [n for n, v in linked if v.endswith(_OFFICE_EXTS)]:
            valid_keys.add(cache_key(name))  # live row; keeps its .jpg from being pruned
            universe.add(name)
            if f"_{_EMPTY_SHA}." in name:
                skipped_empty += 1
                continue
            dest = cache_dest(name, "office")
            if not os.path.exists(dest):
                fs = failed_state.get(name)
                if fs and now - float(fs.get("ts", 0)) < RETRY_FAILED_S:
                    skipped_failed += 1
                else:
                    todo.append((name, "office", dest))
                    n_office += 1

    if shard_n > 1:
        todo = [t for idx, t in enumerate(todo) if idx % shard_n == shard_i]

    tag = f"shard {shard_i}/{shard_n} " if shard_n > 1 else ""
    src = "disk" if MEDIA_DIR else "http"
    print(f"[prewarm] {tag}live={len(rows)} linked={len(linked_names)} "
          f"to_render={len(todo)} "
          f"(pdf={n_pdf} dxf={n_dxf} office={n_office} step={n_step}"
          f"{f'+{step_deferred} deferred to later runs' if step_deferred else ''} "
          f"skipped_failed={skipped_failed} "
          f"skipped_empty={skipped_empty} skipped_unlinked={skipped_unlinked}) "
          f"src={src} cache={CACHE_DIR}")

    if cad_queued or cad_waiting:
        print(f"[prewarm] {tag}large STEP derivatives: queued={cad_queued} "
              f"waiting_or_deferred={cad_waiting}")

    rendered = failed = 0
    for name, kind, dest in todo:
        if MAX_RENDER and rendered >= MAX_RENDER:
            print(f"[prewarm] hit THUMB_PREWARM_MAX={MAX_RENDER}, stopping early")
            break
        if dry:
            print(f"[dry] would render {kind}: {name}")
            continue
        try:
            cap = SOURCE_CAPS.get(kind, SOURCE_CAPS["pdf"])
            data = fetch_media(name, cap)
            if not data:
                raise RuntimeError("empty source file (0 bytes)")
            kind = sniff_kind(data, kind)     # trust content over filename [T228]
            if kind == "pdf":
                render_pdf(data, dest)
            elif kind == "dxf":
                render_dxf(data, dest)
            elif kind == "step":
                render_step(data, dest, name)
            else:  # office
                render_office(data, dest, name)
            rendered += 1
            failed_state.pop(name, None)
        except urllib.error.HTTPError as e:
            failed += 1
            failed_state[name] = {"ts": now, "err": f"http {getattr(e, 'code', '?')}"}
        except Exception as e:
            failed += 1
            failed_state[name] = {"ts": now, "err": str(e)[:80]}
            print(f"[warn] {kind} {name[:48]}: {str(e)[:140]}")
        if SLEEP_BETWEEN:
            time.sleep(SLEEP_BETWEEN)

    _stop_step_worker()     # release the headless browser as soon as the queue is done
    print(f"[prewarm] {tag}rendered={rendered} failed={failed}")

    if not dry:
        failed_state = {k: v for k, v in failed_state.items() if k in universe}
        _save_failed(failed_state)
        if shard_n == 1 and only is None:      # a partial run would report a partial picture
            _save_status(_status.summary(failed_state, rendered=rendered, failed=failed,
                                         waiting=max(0, len(todo) - rendered - failed) + step_deferred))

    if shard_n > 1:
        print("[prewarm] shard mode: skipping orphan prune")
        return 0

    cache_files = [f for f in os.listdir(CACHE_DIR) if f.endswith((".jpg", ".svg"))]
    orphans = [f for f in cache_files if f.rsplit(".", 1)[0] not in valid_keys]
    limit = max(50, len(cache_files) // 2)
    if orphans and len(orphans) > limit and "--force-prune" not in sys.argv:
        print(f"[prewarm] REFUSING to prune {len(orphans)}/{len(cache_files)} entries "
              f"(> {limit}); re-run with --force-prune if this is expected")
        return 0

    removed = 0
    for f in orphans:
        if not dry:
            try:
                os.remove(os.path.join(CACHE_DIR, f))
            except OSError:
                continue
        removed += 1
    print(f"[prewarm] orphans_{'would_remove' if dry else 'removed'}={removed}")

    # T2321: derivatives whose source attachment is gone (a replaced drawing leaves the
    # old one unreferenced). `universe` already holds every live file name; the registry
    # read above aborted the run if it came back empty, so an empty set cannot reach this.
    if only is None:
        cad_removed = _cad.prune_orphans(universe, dry=dry)
        if cad_removed:
            print(f"[prewarm] cad_derivative_orphans_{'would_remove' if dry else 'removed'}={cad_removed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
