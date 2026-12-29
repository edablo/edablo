#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/cad_convert_worker.py
# Drains the STEP -> GLB derivative queue, ONE job at a time, then exits. [T2321]
#
# WHO RUNS IT: edablo-cad-convert.service (oneshot), started by edablo-cad-convert.path
# whenever $EDABLO_CAD_DIR/queue is non-empty. Both live outside the repo (mirror:
# infra/systemd/ in the operations repository). The panel never starts it and never needs sudo for it --
# the API process only drops a marker file (cad_derivative.ensure), which is the whole
# interface. That is deliberate: a conversion peaks at gigabytes and runs for minutes,
# and inside uvicorn it would be the panel's memory and the panel's event loop.
#
# WHY "ONE AT A TIME" NEEDS NO LOCK: a oneshot unit cannot be started twice, and this
# loop is sequential. Two 300 MB assemblies at once would be two multi-gigabyte peaks on
# a machine that also runs Postgres, Baserow and both panels.
#
# THE CEILING IS THE UNIT'S, NOT THIS FILE'S: MemoryMax / CPUWeight / Nice are set on the
# service, so the kernel kills the converter INSIDE this cgroup instead of choosing a
# victim on the box. The unit sets OOMPolicy=continue, so that kill ends one job, not the
# queue: the converter dies with SIGKILL, this loop records "ran out of memory" for that
# file and moves on. If this process itself is killed, the next start finds the job still
# marked "running" and fails it instead of retrying forever (see _recover).
#
# Standalone like thumbnail_prewarm.py: no app, no auth, no tenant stack -- stdlib plus
# cad_derivative. Run by hand for one pass:   python3 backend/cad_convert_worker.py
#
# SELF-HOSTED (T2531): the compose service `cad` runs this file with --watch. There is no
# systemd there, so the process stays and looks into the queue itself; the container's
# mem_limit takes the place of MemoryMax. `--healthy` is that container's health check.
# Env: EDABLO_CAD_TOOLS, CAD_CACHE_MAX_MB (--watch only), EDABLO_CAD_DIR, CAD_DERIVATIVE_* (see cad_derivative.py), CAD_DERIVATIVE_TIMEOUT_S,
#      BASEROW_URL, THUMB_MEDIA_DIR, NODE_BIN.
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.request import urlopen, Request

_HERE = os.path.dirname(os.path.abspath(__file__))
# Dual import, like thumbnail_prewarm (T801): systemd runs this file as a SCRIPT, with no
# parent package, while its test imports it as backend.cad_convert_worker.
try:
    from . import cad_derivative as cd
except ImportError:
    if _HERE not in sys.path:
        sys.path.insert(0, _HERE)
    import cad_derivative as cd

BASEROW_MEDIA = (os.environ.get("BASEROW_URL")
                 or "http://baserow").rstrip("/") + "/media/user_files"
MEDIA_DIR = os.environ.get("THUMB_MEDIA_DIR")
NODE_BIN = os.environ.get("NODE_BIN", "node")
PYTHON_BIN = os.environ.get("EDABLO_CAD_PYTHON") or sys.executable
# Wall-clock ceiling for ONE conversion. Generous on purpose: the unit runs at the lowest
# CPU weight, so under load the same file takes several times its idle figure, and a
# timeout that fires on a healthy slow run would fail exactly the files this exists for.
TIMEOUT_S = int(os.environ.get("CAD_DERIVATIVE_TIMEOUT_S", "5400"))
# T2531: after a reboot, an update or a backup this process is up minutes before Baserow is.
# A failed job is not tried again for a day, so it waits for the file server instead.
SOURCE_WAIT_S = 900

CONVERTER = os.path.join(_HERE, "scripts", "cad_step_to_glb.py")
THUMB_RENDERER = os.path.join(_HERE, "scripts", "step_thumb_render.cjs")
GLTFPACK = os.path.join(cd.TOOLS_DIR, "node", "node_modules", "gltfpack", "cli.js")
_STEP_MAGIC = b"ISO-10303-21"


class JobError(Exception):
    """A conversion that failed for a reason worth showing to the user as-is."""


def log(msg):
    print(f"[cad-convert] {msg}", flush=True)


def _download(name: str, dest: str) -> int:
    """Source bytes -> dest, streamed (a 330 MB file must not pass through this process's
    memory), refusing anything over the limit rather than truncating it."""
    if MEDIA_DIR:
        path = os.path.join(MEDIA_DIR, name)
        if os.path.exists(path) and os.access(path, os.R_OK):
            if os.path.getsize(path) > cd.MAX_BYTES:
                raise JobError(f"file is larger than the {cd.MAX_BYTES // cd.MB} MB limit")
            shutil.copyfile(path, dest)
            return os.path.getsize(dest)
    req = Request(f"{BASEROW_MEDIA}/{name}", headers={"User-Agent": "edablo-cad/1.0"})
    total = 0
    with urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(4 * cd.MB)
            if not chunk:
                break
            total += len(chunk)
            if total > cd.MAX_BYTES:
                raise JobError(f"file is larger than the {cd.MAX_BYTES // cd.MB} MB limit")
            out.write(chunk)
    return total


def _download_when_up(name: str, dest: str) -> int:
    """_download, trying again while the file server is starting (no connection, 5xx).
    Any other answer, a 404 say, is final at once."""
    until = time.time() + SOURCE_WAIT_S
    while True:
        try:
            return _download(name, dest)
        except (URLError, ConnectionError, TimeoutError, IncompleteRead) as e:
            if isinstance(e, HTTPError) and e.code < 500:
                raise
            if time.time() >= until:
                raise JobError("the file could not be fetched: Baserow did not answer") from e
            log(f"{cd.cache_key(name)}: the file server does not answer ({e!r}), trying again")
            time.sleep(10)


def _oom_first():
    """In the child, before exec: when memory runs out, the kernel is to end this program
    and not the worker that records why (T2712; without OOMPolicy=continue, a container,
    the worker's death takes the whole service down). Raising the score needs no right."""
    try:
        fd = os.open("/proc/self/oom_score_adj", os.O_WRONLY)
        try:
            os.write(fd, b"1000")
        finally:
            os.close(fd)
    except OSError:  # silent-ok: no /proc to write to; the conversion matters more than the hint
        pass


def _run_converter(src: str, raw: str, lin: float, ang: float, on_stage):
    """OpenCascade in its own process. -> (seconds, peak RSS in MB)."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.join(cd.TOOLS_DIR, "py")
    t0 = time.time()
    proc = subprocess.Popen(
        [PYTHON_BIN, CONVERTER, src, raw, str(lin), str(ang)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        preexec_fn=_oom_first,
    )
    # SIGALRM rather than a watcher thread: the read loop below blocks on the pipe, and
    # killing the child is what unblocks it.
    def _timeout(*_):
        proc.kill()
    signal.signal(signal.SIGALRM, _timeout)
    signal.alarm(TIMEOUT_S)
    try:
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("stage"):
                on_stage(msg["stage"])
        err = proc.stderr.read()
        _, wstatus, ru = os.wait4(proc.pid, 0)
    finally:
        signal.alarm(0)
    proc.returncode = os.waitstatus_to_exitcode(wstatus)
    secs = time.time() - t0
    if proc.returncode == -signal.SIGKILL:
        if secs >= TIMEOUT_S - 1:
            raise JobError(f"conversion timed out after {TIMEOUT_S // 60} min")
        raise JobError("conversion ran out of memory (the model is too complex for the "
                       "server-side limit)")
    if proc.returncode != 0:
        tail = (err or "").strip().splitlines()[-1:] or ["converter failed"]
        raise JobError(tail[0][:200])
    return secs, ru.ru_maxrss // 1024


def _run_gltfpack(raw: str, out: str) -> float:
    """-cc   meshopt compression (the viewer decodes it with three's MeshoptDecoder)
    -kn   keep named nodes: one node per part instance, with its name
    -noq  NO quantisation. This is the flag the measure tool depends on, and it is not
          the one the trial used (-vpf). Measured 2026-12-04 against the B-rep of a real
          assembly (24952 topological vertices): with -vpf gltfpack still rounds float
          positions to its default 14 bits and 16% of the vertices moved by more than
          0.01 mm, the worst by 1.07 mm; -vp 16 leaves 0.15 mm; -noq leaves 0.0017 mm
          (float32 itself). A user snaps to those vertices and reads the distance to
          three decimals, so the file is allowed to be ~2.3x larger for it.
    What gltfpack still does without quantisation is what makes the file small and the
    viewer fast: it welds vertices and merges the per-FACE meshes OpenCascade writes into
    per-part ones (17795 -> 361 on that assembly), which is also what closes the edge
    loops the hole-centre snap looks for."""
    t0 = time.time()
    try:
        p = subprocess.run([NODE_BIN, GLTFPACK, "-i", raw, "-o", out, "-cc", "-kn", "-noq"],
                           capture_output=True, text=True, timeout=TIMEOUT_S, preexec_fn=_oom_first)
    except subprocess.TimeoutExpired:
        raise JobError("mesh compression timed out")
    if p.returncode == -signal.SIGKILL:
        raise JobError("conversion ran out of memory (the model is too complex for the "
                       "server-side limit)")
    if p.returncode != 0 or not os.path.exists(out):
        raise JobError(("gltfpack: " + (p.stderr or p.stdout or "failed").strip())[:200])
    return time.time() - t0


def _publish(src: str, dest: str):
    """Put a finished file into the cache in one step. Under the systemd sandbox work/ and
    cache/ are separate mounts, where a rename between them fails with EXDEV (T2531): copy
    next to the target first, rename there."""
    part = dest + ".part"
    try:
        shutil.copyfile(src, part)
        os.replace(part, dest)
    finally:
        if os.path.exists(part):
            os.remove(part)


def _render_thumb(glb: str, dest: str):
    """Best effort: the thumbnail of a large STEP is a picture of its derivative. A
    failure here must not fail the conversion -- the viewer still captures one
    client-side after the first open (T116-S7)."""
    if not os.path.exists(THUMB_RENDERER):
        return False                # the self-hosted converter has no browser to draw with (T2531)
    try:
        p = subprocess.run([NODE_BIN, THUMB_RENDERER, glb, dest],
                           capture_output=True, text=True, timeout=300, preexec_fn=_oom_first)
        if p.returncode != 0:
            log(f"thumbnail not rendered: {(p.stderr or p.stdout).strip()[:160]}")
            return False
        return os.path.exists(dest)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"thumbnail not rendered: {str(e)[:160]}")
        return False


def convert(name: str, state: dict) -> dict:
    key = cd.cache_key(name)
    work = os.path.join(cd.WORK_DIR, key)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    try:
        def stage(s):
            state["stage"] = s
            cd.write_state(name, state)

        stage("downloading")
        src = os.path.join(work, "in.step")
        t0 = time.time()
        size = _download_when_up(name, src)
        with open(src, "rb") as f:
            if _STEP_MAGIC not in f.read(512):
                raise JobError("not an ISO 10303 STEP file")
        if size <= cd.MIN_BYTES:
            # The size the caller routed on was wrong. Nothing to do: the browser opens
            # this file directly.
            raise JobError("file is small enough to open directly")
        lin, ang = cd.deflection_for(size), cd.ANGLE
        state.update(src_bytes=size, deflection=lin, angle=ang)

        raw = os.path.join(work, "raw.glb")
        occ_s, peak_mb = _run_converter(src, raw, lin, ang, stage)
        os.remove(src)                                   # free the disk before packing
        stage("compressing")
        out = os.path.join(work, "out.glb")
        pack_s = _run_gltfpack(raw, out)
        raw_bytes = os.path.getsize(raw)
        glb_bytes = os.path.getsize(out)

        stage("thumbnail")
        thumb_tmp = os.path.join(work, "thumb.jpg")
        if _render_thumb(out, thumb_tmp):
            _publish(thumb_tmp, cd.thumb_path(name))
        # Publish LAST and atomically: cad_derivative.status() reads "the GLB exists" as
        # ready, so it must never see a partial file.
        _publish(out, cd.glb_path(name))
        state.update(status="ready", stage=None, finished_at=time.time(),
                     glb_bytes=glb_bytes, raw_bytes=raw_bytes,
                     convert_s=round(occ_s, 1), pack_s=round(pack_s, 1),
                     total_s=round(time.time() - t0, 1), peak_rss_mb=peak_mb)
        return state
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _recover(name: str, state: dict) -> bool:
    """A job found already "running" at start-up was interrupted: this process was
    killed (the whole unit hit its memory ceiling, a reboot, a stop). One more try is
    fair -- a reboot is not the file's fault -- a second interruption is the file."""
    if state.get("status") != "running":
        return True
    if int(state.get("attempts") or 0) >= 2:
        state.update(status="failed", stage=None, finished_at=time.time(),
                     error="conversion was interrupted twice (most likely the memory limit)")
        cd.write_state(name, state)
        return False
    return True


def run_one(key: str):
    marker = os.path.join(cd.QUEUE_DIR, key)
    try:
        with open(marker) as f:
            name = (json.load(f) or {}).get("name") or ""
    except (OSError, ValueError):
        name = ""
    try:
        if not cd.valid_name(name) or cd.cache_key(name) != key:
            log(f"dropping malformed queue entry {key}")
            return
        state = cd.read_state(name) or {"name": name}
        if os.path.exists(cd.glb_path(name)):
            return                                        # converted meanwhile
        if not _recover(name, state):
            log(f"{key}: {state['error']}")
            return
        state.update(status="running", started_at=time.time(),
                     attempts=int(state.get("attempts") or 0) + 1)
        cd.write_state(name, state)
        log(f"{key}: start ({(state.get('src_bytes') or 0) // cd.MB} MB, "
            f"{state.get('label') or name[:40]})")
        try:
            state = convert(name, state)
            cd.write_state(name, state)
            log(f"{key}: ready in {state['total_s']}s -- GLB {state['glb_bytes'] / cd.MB:.1f} MB, "
                f"deflection {state['deflection']} mm, peak {state['peak_rss_mb']} MB")
        except JobError as e:
            state.update(status="failed", stage=None, finished_at=time.time(), error=str(e))
            cd.write_state(name, state)
            log(f"{key}: FAILED -- {e}")
        except Exception as e:   # anything unexpected still has to release the queue
            state.update(status="failed", stage=None, finished_at=time.time(),
                         error="unexpected error; the server log says what happened")
            cd.write_state(name, state)
            log(f"{key}: FAILED (unexpected) -- {e!r}")
    finally:
        # ALWAYS remove the marker of a job that reached a verdict. The path unit
        # restarts this service for as long as the queue directory is non-empty, so a
        # marker left behind is an endless restart loop on the same file.
        try:
            os.remove(marker)
        except OSError:
            pass


def _beat():
    while True:
        with open(cd.HEARTBEAT, "w") as f:
            f.write(str(int(time.time())))
        time.sleep(20)


def watch():
    """The queue as a service: one job at a time, for as long as the container lives."""
    for d in (cd.CACHE_DIR, cd.QUEUE_DIR, cd.WORK_DIR):
        os.makedirs(d, exist_ok=True)
    if not cd.toolchain_ready():
        log(f"toolchain missing under {cd.TOOLS_DIR}")
        return 3
    cache_max = int(os.environ.get("CAD_CACHE_MAX_MB", "5000")) * cd.MB
    threading.Thread(target=_beat, daemon=True).start()
    log(f"waiting for models over {cd.MIN_BYTES // cd.MB} MB (up to {cd.MAX_BYTES // cd.MB} MB)")
    while True:
        keys = cd.queued_keys()
        if not keys:
            time.sleep(2)
            continue
        run_one(keys[0])
        dropped = cd.trim_cache(cache_max)
        if dropped:
            log(f"cache over {cache_max // cd.MB} MB: {dropped} old model(s) removed")


def main():
    if "--healthy" in sys.argv[1:]:
        return 0 if cd.worker_alive() else 1
    if "--watch" in sys.argv[1:]:
        return watch()
    if not cd.toolchain_ready():
        log(f"toolchain missing under {cd.CAD_DIR} -- run backend/scripts/edablo-cad-setup")
        # Exit 0 with the queue emptied would lose jobs; exit non-zero leaves the unit
        # failed and visible in `systemctl --failed`, which is the right alarm.
        return 3
    done = 0
    while True:
        keys = cd.queued_keys()
        if not keys:
            break
        run_one(keys[0])
        done += 1
    log(f"queue empty after {done} job(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
