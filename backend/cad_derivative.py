# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/cad_derivative.py
# Server-side 3D derivative of a large STEP attachment: state, cache and queue. [T2321]
#
# WHY IT EXISTS. The viewer tessellates STEP in the browser (occt wasm) and refuses a file
# over 20 MB -- a 148 MB assembly took ~20 min and 2.3 GB of tab heap (T116-S11). A whole
# machine is 300+ MB, so the files people most want to open and MEASURE were download-only.
# The derivative is the same model as a meshopt-compressed GLB, produced once on the server:
#     STEP --OpenCascade (scripts/cad_step_to_glb.py)--> GLB --gltfpack -cc -kn -noq--> GLB
# Measured 2026-12-04 on the production box: a 330 MB STEP becomes a few tens of MB that
# the viewer loads in seconds, and measuring works on it exactly as on a small STEP, because the
# viewer has always measured on triangles (see DOCS_architektura.md, "Pochodna 3D").
#
# THREE PARTIES, ONE DIRECTORY. This module is the only thing they share:
#   * router_cad.py        -- the panel asks "is it ready?" and, if not, queues the job
#   * cad_convert_worker.py-- a systemd unit OUTSIDE the API worker drains the queue, one
#                             job at a time, under MemoryMax and a low CPU weight
#   * thumbnail_prewarm.py -- queues large STEPs nobody opened yet, prunes orphans
# so it is pure stdlib and importable both as `backend.cad_derivative` and as a top-level
# module from a script (the same dual import as atomic_json, T801). It never imports OCP:
# the converter is a subprocess with its own PYTHONPATH (scripts/edablo-cad-setup).
#
# ONE CACHE FOR BOTH TREES. $EDABLO_CAD_DIR (default /path/to/edablo-cad) sits outside
# the LIVE and beta trees, unlike thumbnail_cache/. A conversion costs minutes and
# gigabytes; doing it once per tree for the same bytes would double that for nothing.
#
# THE KEY IS THE CONTENT. Baserow stores an upload as "<unique>_<sha256>.<ext>", so the
# file's own SHA-256 is in its name. The cache is keyed by that hash (plus the pipeline
# version), which gives invalidation for free: a new version of a drawing is new bytes,
# hence a new name and a new key, and the old derivative simply stops being referenced
# (prewarm prunes it, the nightly evict removes anything unread for 180 days). The same
# bytes attached to ten rows are converted once. A name without a hash (not a Baserow
# name) falls back to a hash of the name itself.
#
# ACCESS is NOT decided here. Like thumbnails, the cache is global and the caller checks
# the tenant-bound file token for `name` before asking anything of this module.
import hashlib
import json
import os
import re
import time

try:
    from .atomic_json import write_json_atomic          # imported as backend.cad_derivative
    from .compose_profiles import previews_off
except ImportError:                                     # run from a script / top-level import
    import sys
    _PKG_DIR = os.path.dirname(os.path.abspath(__file__))
    if _PKG_DIR not in sys.path:
        sys.path.insert(0, _PKG_DIR)
    from atomic_json import write_json_atomic
    from compose_profiles import previews_off

MB = 1024 * 1024

CAD_DIR = os.environ.get("EDABLO_CAD_DIR") or "/srv/edablo-cad"
CACHE_DIR = os.path.join(CAD_DIR, "cache")
QUEUE_DIR = os.path.join(CAD_DIR, "queue")
WORK_DIR = os.path.join(CAD_DIR, "work")
# T2531: where OpenCascade (py/) and gltfpack (node/) are. The same directory on our
# servers; in the self-hosted converter image they are part of the image, not of the volume.
TOOLS_DIR = os.environ.get("EDABLO_CAD_TOOLS") or CAD_DIR
# T2531: self-hosted, the converter runs in a container of its own, so the panel cannot see
# its tools. The worker touches this file (cad_convert_worker --watch) instead.
HEARTBEAT = os.path.join(CAD_DIR, "worker.alive")
HEARTBEAT_MAX_AGE_S = 120

# Bump when the pipeline's OUTPUT changes for the same input (tessellation defaults,
# gltfpack flags, a converter upgrade that alters geometry): every existing derivative
# then misses and is rebuilt on its next view, and the old files age out.
PIPELINE_VERSION = 1

# Below this the browser opens the STEP itself, as it always has. One number with
# router_thumbnail._STEP_MAX_BYTES / thumbnail_prewarm / StepView BLOCK_BYTES.
MIN_BYTES = int(os.environ.get("THUMB_STEP_MAX_MB", "20")) * MB
# Above this the file is skipped WITH A MESSAGE instead of being attempted. Memory, not
# patience, is the limit: peak RSS grows with the source (measured figures in
# DOCS_infra.md), and the unit's MemoryMax has to hold on a box that also runs Postgres.
MAX_BYTES = int(os.environ.get("CAD_DERIVATIVE_MAX_MB", "600")) * MB

# Tessellation. Linear deflection = the largest distance between the mesh and the true
# surface, in mm; it bounds the error of a measurement snapped to an EDGE or a surface
# point (a snap to a VERTEX or a hole CENTRE is exact at any deflection -- those points
# are on the model itself). Fine up to FINE_MAX_BYTES, coarser above, because triangle
# count and conversion memory grow steeply with fineness on a whole-machine assembly.
# The angular deflection stays under the viewer's 20 degree feature-edge threshold
# (stepMeasure.EDGE_ANGLE): at 0.4 rad (22.9 deg) neighbouring facets of a cylinder are
# drawn as edges, which also breaks hole-centre detection.
FINE_MAX_BYTES = int(os.environ.get("CAD_DERIVATIVE_FINE_MAX_MB", "100")) * MB
DEFLECTION_FINE = float(os.environ.get("CAD_DERIVATIVE_DEFLECTION_FINE", "0.1"))
DEFLECTION_COARSE = float(os.environ.get("CAD_DERIVATIVE_DEFLECTION_COARSE", "0.5"))
ANGLE = float(os.environ.get("CAD_DERIVATIVE_ANGLE", "0.3"))

# A failed conversion is not retried on every view -- a file that ran out of memory
# would take the queue hostage. After this long the next view queues it again.
RETRY_FAILED_S = float(os.environ.get("CAD_DERIVATIVE_RETRY_H", "24")) * 3600

_VALID_NAME = re.compile(r"^[A-Za-z0-9_.-]{10,300}$")       # same rule as router_thumbnail
_NAME_SHA = re.compile(r"_([0-9a-f]{64})\.")

_KEY_RE = re.compile(r"^[0-9a-f]{32}-v\d+$")            # a queue marker / cache stem

STEP_EXTS = (".step", ".stp")


def valid_name(name: str) -> bool:
    return bool(_VALID_NAME.match(name or "")) and ".." not in name


def is_step_label(*labels) -> bool:
    """True when any of the given names ends in .step/.stp. Baserow's internal name is
    often extensionless and its mime octet-stream, so the caller passes the attachment's
    visible_name too -- the same signal the frontend and prewarm key on."""
    return any((s or "").lower().endswith(STEP_EXTS) for s in labels)


def cache_key(name: str) -> str:
    m = _NAME_SHA.search(name or "")
    digest = m.group(1) if m else hashlib.sha256((name or "").encode()).hexdigest()
    return f"{digest[:32]}-v{PIPELINE_VERSION}"


def glb_path(name: str) -> str:
    return os.path.join(CACHE_DIR, cache_key(name) + ".glb")


def state_path(name: str) -> str:
    return os.path.join(CACHE_DIR, cache_key(name) + ".json")


def thumb_path(name: str) -> str:
    return os.path.join(CACHE_DIR, cache_key(name) + ".jpg")


def marker_path(name: str) -> str:
    return os.path.join(QUEUE_DIR, cache_key(name))


def deflection_for(size_bytes: int) -> float:
    return DEFLECTION_FINE if size_bytes <= FINE_MAX_BYTES else DEFLECTION_COARSE


def toolchain_ready() -> bool:
    """The converter's dependencies are an out-of-repo install (scripts/edablo-cad-setup).
    Where they are missing -- a rebuilt machine, a developer laptop -- the panel says
    "unavailable" and keeps offering the download, instead of queueing jobs nothing
    will ever run."""
    return (os.path.isdir(os.path.join(TOOLS_DIR, "py", "OCP"))
            and os.path.isdir(os.path.join(TOOLS_DIR, "node", "node_modules", "gltfpack"))
            and os.path.isdir(QUEUE_DIR) and os.path.isdir(CACHE_DIR))


def worker_alive() -> bool:
    try:
        return time.time() - os.path.getmtime(HEARTBEAT) < HEARTBEAT_MAX_AGE_S
    except OSError:
        return False


def refusal():
    """Why nothing can be converted here, or None. `disabled` / `down` exist only in a
    self-hosted installation (the image sets EDABLO_SELF_HOSTED)."""
    if os.environ.get("EDABLO_SELF_HOSTED") == "1":
        if "cad" in previews_off():
            return "disabled"
        return None if worker_alive() else "down"
    return None if toolchain_ready() else "unavailable"


def read_state(name: str) -> dict:
    try:
        with open(state_path(name)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(name: str, state: dict) -> dict:
    write_json_atomic(state_path(name), state)
    return state


def queued_keys() -> list:
    """Queue markers, oldest first. Only names shaped like a cache key count: the atomic
    writer drops a temp file into this directory for an instant, and the worker must
    not mistake it for a job."""
    try:
        entries = [(e.stat().st_mtime, e.name) for e in os.scandir(QUEUE_DIR)
                   if e.is_file() and _KEY_RE.match(e.name)]
    except OSError:
        return []
    return [n for _, n in sorted(entries)]


MAX_WAITING = 20      # T2734: models of one company in the queue at a time (opened by people)


def _waiting_of(owner) -> int:
    n = 0
    for key in queued_keys():
        try:
            with open(os.path.join(QUEUE_DIR, key), encoding="utf-8") as f:
                n += (json.load(f) or {}).get("owner") == owner
        except (OSError, ValueError, AttributeError):
            continue      # taken by the worker meanwhile, or a marker without content
    return n


def queue_position(name: str):
    """1-based place in the queue (1 = next or running), or None when not queued."""
    key = cache_key(name)
    for i, n in enumerate(queued_keys()):
        if n == key:
            return i + 1
    return None


def status(name: str) -> dict:
    """What the panel may tell a user about this file's derivative, without changing
    anything. `ready` is decided by the GLB being on disk, not by the state file: the
    GLB is published by an atomic rename, the state is written after it."""
    st = read_state(name)
    if os.path.exists(glb_path(name)):
        try:
            size = os.path.getsize(glb_path(name))
        except OSError:
            size = st.get("glb_bytes")
        return {"status": "ready", "glb_bytes": size, "deflection": st.get("deflection"),
                "src_bytes": st.get("src_bytes")}
    s = st.get("status")
    if s in ("queued", "running"):
        if not os.path.exists(marker_path(name)):
            # The marker is the queue. A state that still says "queued" without one was
            # orphaned (a cleared queue directory, a restore) -- report it as absent so
            # the next ensure() queues it again instead of waiting forever.
            return {"status": "none"}
        out = {"status": s, "stage": st.get("stage"), "queued_at": st.get("queued_at"),
               "started_at": st.get("started_at"), "src_bytes": st.get("src_bytes"),
               "position": queue_position(name)}
        return out
    if s == "failed":
        return {"status": "failed", "error": st.get("error") or "conversion failed",
                "failed_at": st.get("finished_at"), "src_bytes": st.get("src_bytes")}
    if s == "too_large":
        return {"status": "too_large", "src_bytes": st.get("src_bytes"),
                "max_mb": MAX_BYTES // MB}
    return {"status": "none"}


def ensure(name: str, size_bytes, label: str = "", source: str = "view", owner: str = "") -> dict:
    """Make sure this file's derivative exists or is on its way; return its status.

    `size_bytes` is the SOURCE size as the caller knows it (Baserow attachment metadata,
    core_userfile.size, a Content-Length). It only routes the request -- too small, too
    large, which deflection -- and the worker re-checks the real byte count when it
    downloads, so a wrong number cannot make it convert something it should not.
    Idempotent: a second call while queued or running changes nothing."""
    cur = status(name)
    s = cur["status"]
    if s in ("ready", "queued", "running"):
        return cur
    why = refusal()
    if why:
        return {"status": why}
    try:
        size = int(size_bytes)
    except (TypeError, ValueError):
        return {"status": "unknown_size"}
    now = time.time()
    if size > MAX_BYTES:
        # Recorded, so the prewarm pass does not look this file up again every hour.
        write_state(name, {"status": "too_large", "name": name, "label": label,
                           "src_bytes": size, "finished_at": now})
        return {"status": "too_large", "src_bytes": size, "max_mb": MAX_BYTES // MB}
    if size <= MIN_BYTES:
        return {"status": "not_needed"}
    if s == "failed":
        st = read_state(name)
        if now - float(st.get("finished_at") or 0) < RETRY_FAILED_S:
            return cur
    state = {"status": "queued", "name": name, "label": label, "src_bytes": size,
             "queued_at": now, "source": source, "attempts": 0,
             "deflection": deflection_for(size), "angle": ANGLE,
             "pipeline": PIPELINE_VERSION}
    if owner and _waiting_of(owner) >= MAX_WAITING:
        # T2734: this company has enough in the queue. Nothing is written: the viewer asks
        # again every few seconds and gets its place as soon as one of them is done.
        # T2741: `full` says so. A place in the queue would promise that the model gets its
        # turn also after the window is closed.
        return {"status": "queued", "position": None, "full": True}
    write_state(name, state)
    # Marker LAST: the path unit starts the worker the moment the queue directory is
    # non-empty, and the worker must find the state already written.
    write_json_atomic(marker_path(name), {"name": name, "label": label, "owner": owner})
    out = status(name)
    return out if out["status"] != "none" else {"status": "queued", "position": None}


def trim_cache(max_bytes: int) -> int:
    """T2531: keep the finished models under `max_bytes`, dropping the ones not opened for
    the longest time. Self-hosted only: there is no nightly evict there. A dropped model is
    converted again when somebody opens it."""
    rows = []
    for e in os.scandir(CACHE_DIR):
        if e.name.endswith(".glb"):
            st = e.stat()
            rows.append((max(st.st_atime, st.st_mtime), st.st_size, e.name[:-4]))
    total, removed = sum(r[1] for r in rows), 0
    for _, size, key in sorted(rows)[:-1]:          # the newest always stays
        if total <= max_bytes:
            break
        for ext in (".glb", ".json", ".jpg"):
            try:
                os.remove(os.path.join(CACHE_DIR, key + ext))
            except FileNotFoundError:
                pass
        total -= size
        removed += 1
    return removed


def prune_orphans(valid_names, dry: bool = False) -> int:
    """Remove derivatives whose source is no longer a live attachment. `valid_names` is
    the set of names that still exist; anything in the cache not keyed by one of them
    goes (GLB, state and thumbnail together). Jobs still in the queue are left alone.
    The caller guards against an empty/partial registry read, as prewarm does for
    thumbnails."""
    keep = {cache_key(n) for n in valid_names}
    try:
        queued = {e.name for e in os.scandir(QUEUE_DIR)}
        files = os.listdir(CACHE_DIR)
    except OSError:
        return 0
    removed = 0
    for f in files:
        key, _, ext = f.partition(".")
        if ext not in ("glb", "json", "jpg") or key in keep or key in queued:
            continue
        if not dry:
            try:
                os.remove(os.path.join(CACHE_DIR, f))
            except OSError:
                continue
        removed += 1
    return removed
