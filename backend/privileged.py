# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/privileged.py  (T2364, audit F-05)
# The ONE door between the web process and anything that needs more than the
# panel's own user: starting the deploy / publish / recovery units, the handful
# of fixed `docker exec` calls Recovery makes, and every GitHub operation.
#
# Why a door at all: until T2364 the panel ran as `ubuntu`, which is in the
# `docker` group and has passwordless sudo, so a hole in the application was
# root on the server. The panel now runs as its own system user with no sudo,
# no docker socket and no GitHub token. What it still legitimately needs is a
# short list of FIXED operations, and those are served by a root-owned broker
# on a unix socket (the operations repository: infra/edablo-broker/). The broker validates
# every argument itself; nothing in this file is trusted by it.
#
# Two modes, chosen by the environment and by nothing else:
#   EDABLO_BROKER_SOCK set   -> talk to the broker (our servers after T2364).
#   unset                    -> the legacy direct calls (sudo / docker / git),
#                               exactly as before. A tree that runs this code
#                               before the broker is installed, the development machine,
#                               CI and the self-hosted image all stay here.
#
# Wire format, deliberately dumb: one request line `verb arg arg\n`, answer
# `rc <int>\n` followed by the operation's stdout. Free text travels as
# urlsafe base64 so a line is always a line.
import base64
import os
import socket
import subprocess

_SOCK_ENV = "EDABLO_BROKER_SOCK"
_MAX_REPLY = 8 * 1024 * 1024


def enabled() -> bool:
    return bool((os.environ.get(_SOCK_ENV) or "").strip())


def b64(text) -> str:
    """Free text as one token. '-' stands for empty: an empty argument would
    vanish from a space-separated line and shift the ones after it."""
    raw = str(text or "").encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii") if raw else "-"


class Result:
    """The slice of subprocess.CompletedProcess the callers read."""

    def __init__(self, returncode, stdout, stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def call(verb, *args, timeout=30) -> Result:
    """One broker operation. Never raises for an operation that failed -- that
    is `returncode`; raises OSError / TimeoutError only when the broker itself
    cannot be reached, so a caller's existing `except` treats it like a missing
    binary."""
    parts = [str(verb)] + [str(a) for a in args]
    # T2435: the broker reads ONE line split on whitespace, so a space or tab
    # inside an argument turned it into two tokens (and an empty one shifted
    # every argument after it). Free text travels through b64(); anything else
    # with whitespace is refused here, before it can mean something else there.
    for a in parts:
        if not a or any(c.isspace() for c in a):
            raise ValueError("broker arguments must be non-empty and contain no "
                             "whitespace (pass free text through privileged.b64)")
    line = " ".join(parts)
    path = os.environ[_SOCK_ENV].strip()
    chunks = []
    size = 0
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(path)
        s.sendall(line.encode("utf-8") + b"\n")
        s.shutdown(socket.SHUT_WR)
        while True:
            buf = s.recv(65536)
            if not buf:
                break
            size += len(buf)
            if size > _MAX_REPLY:
                raise OSError("broker reply too large")
            chunks.append(buf)
    text = b"".join(chunks).decode("utf-8", "replace")
    head, _, body = text.partition("\n")
    if not head.startswith("rc "):
        return Result(255, "", "broker: malformed reply %r" % head[:80])
    try:
        rc = int(head[3:].strip())
    except ValueError:
        return Result(255, "", "broker: malformed reply %r" % head[:80])
    return Result(rc, body, body if rc else "")


def run(verb, legacy_cmd, *args, timeout=30, **legacy_kw) -> Result:
    """`verb args` through the broker, or `legacy_cmd` directly when there is
    no broker. The legacy command is the exact line this call site ran before
    T2364, so an installation without the broker behaves as it always did."""
    if enabled():
        return call(verb, *args, timeout=timeout)
    legacy_kw.setdefault("capture_output", True)
    legacy_kw.setdefault("text", True)
    return subprocess.run(legacy_cmd, timeout=timeout, **legacy_kw)


def start_unit(kind, instance, timeout=30) -> Result:
    """Start one of the three fixed unit templates without blocking.
    kind: 'deploy' | 'publish' | 'recovery'. The instance is validated by the
    caller for the user's sake and by the broker for everyone else's."""
    unit = {"deploy": "edablo-deploy-dev", "publish": "edablo-publish-live",
            "recovery": "edablo-recovery"}[kind]
    return run("start-" + kind,
               ["sudo", "-n", "systemctl", "start", "--no-block",
                "%s@%s.service" % (unit, instance)],
               instance, timeout=timeout)


def start_unit_detached(kind, instance):
    """Start a fixed deploy/publish unit. Returns an error sentence, or None.
    Without a broker this is the fire-and-forget `sudo systemctl start` it always
    was (the exit code was never collected, so None). Behind the broker the start
    is synchronous and cheap (--no-block on the far side), which lets a refusal
    reach the operator as a sentence instead of a deploy that never happens."""
    if not enabled():
        unit = {"deploy": "edablo-deploy-dev", "publish": "edablo-publish-live"}[kind]
        # T2435: run, not a bare Popen. --no-block makes systemctl return at once,
        # so waiting costs nothing -- and a Popen nobody waits on stayed a zombie
        # in the web process until it exited. The exit code is now an answer too.
        try:
            r = subprocess.run(["sudo", "systemctl", "start", "--no-block",
                                "%s@%s.service" % (unit, instance)],
                               capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            # raw-error-ok: only the platform operator deploys (can_develop)
            return "Could not start the %s unit: %s" % (kind, e)
        if r.returncode != 0:
            return "The %s unit was not started: %s" % (
                kind, (r.stderr or r.stdout or "").strip()[:200] or "exit %d" % r.returncode)
        return None
    try:
        r = start_unit(kind, instance)
    except OSError as e:
        # raw-error-ok: only the platform operator deploys (can_develop)
        return "Could not reach the broker that starts the %s unit: %s" % (kind, e)
    if r.returncode != 0:
        return "The %s unit was not started: %s" % (
            kind, (r.stdout or "").strip()[:200] or "broker refused")
    return None


def git_fetch_refs(tree, timeout=20):
    """Refresh origin/dev and origin/main in the serving tree. Behind the broker
    the panel can neither write the tree's .git nor read the GitHub credentials,
    so the refresh is one fixed broker operation (on the tree the broker knows);
    without a broker it is the two fetches the Deploy screen always made.
    Best-effort either way -- a failed refresh means a slightly stale list,
    never an error."""
    if enabled():
        try:
            call("git-fetch", timeout=timeout * 2)
        except OSError as e:
            print("[privileged] git-fetch through the broker failed: %s" % e, flush=True)
        return
    for branch in ("dev", "main"):
        subprocess.run(["git", "fetch", "origin", branch], capture_output=True,
                       text=True, timeout=timeout, cwd=tree)
