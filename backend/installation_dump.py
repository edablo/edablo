# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/installation_dump.py -- T2361 (epic T719): the database copy a self-hosted
# panel takes BEFORE it switches from one company to many.
#
# A full `pg_dump` (custom format) of the installation's database, written to the data
# volume (`/data/backups/`). The switch does not start unless the dump is complete and
# `pg_restore --list` can read it. Uploaded files, pages and .env are NOT in it: that
# is what ./backup.sh is for.
#
# A dump is never overwritten and never deleted by the panel. Only the unfinished
# `.partial` of an attempt that failed is removed.
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time

from .pg import pg_conf

# The server's lock that pg_dump waits for at most (ms): a stuck migration or DDL must
# end in a message, not in a progress bar that never moves.
LOCK_WAIT_MS = 120_000
_PROGRESS_LINE = "dumping contents of table"
# T2435: a dump that stops making progress ends in a message, not in a worker
# held for ever. Generous on purpose: a large self-hosted database is minutes.
DUMP_TIMEOUT_S = int(os.environ.get("EDABLO_DUMP_TIMEOUT_S") or 14400)   # 4 h
LIST_TIMEOUT_S = 600
# Free space wanted before starting: a custom-format dump is compressed, so half
# the live database size plus a floor is a fair lower bound -- refusing early is
# better than a disk filled for every other writer of the same volume.
_FREE_FLOOR = 256 * 1024 * 1024


def _db_bytes(cur) -> int:
    cur.execute("SELECT pg_database_size(current_database())")
    row = cur.fetchone()
    return int(row[0]) if row and row[0] else 0


def _check_free_space(d: str, db_bytes: int) -> None:
    need = db_bytes // 2 + _FREE_FLOOR
    free = shutil.disk_usage(d).free
    if free < need:
        raise DumpError(
            "not enough free space in %s for the copy: about %d MB needed, %d MB free"
            % (d, need // 2**20, free // 2**20))
ERROR_CHARS = 300


class DumpError(RuntimeError):
    """The copy could not be made; the message says why, for the person who asked."""


def dump_dir() -> str:
    # The image: EDABLO_STATE_DIR=/data/state -> /data/backups, in the same volume.
    state = (os.environ.get("EDABLO_STATE_DIR") or "").strip().rstrip("/")
    if state:
        return os.path.join(os.path.dirname(state), "backups")
    from .tenant_paths import DATA_ROOT
    return os.path.join(DATA_ROOT, "_backups")


def _count_tables(cur) -> int:
    cur.execute(
        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema')")
    row = cur.fetchone()
    return int(row[0]) if row else 0


def _new_path(d: str) -> str:
    stem = os.path.join(d, time.strftime("before-many-companies-%Y%m%d-%H%M%S"))
    path, n = stem + ".dump", 2
    while os.path.exists(path) or os.path.exists(path + ".partial"):
        path, n = f"{stem}-{n}.dump", n + 1
    return path


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _remove_partial(path: str, log) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError as e:
        log(f"the unfinished file {path} could not be removed: {e}")


def _read_progress(p, partial, total, progress, errors) -> None:
    """Stream pg_dump's stderr: one progress tick per table, error lines kept."""
    done = 0
    for line in p.stderr:
        line = line.strip()
        if _PROGRESS_LINE in line:
            done += 1
            if progress:
                progress(done, max(total, done), _size(partial))
        elif "error:" in line:
            # pg_dump's "detail:" lines repeat the query (for a lock: the name
            # of every table) and would bury the reason.
            errors.append(line[:ERROR_CHARS])


def write_dump(cur, *, log=print, progress=None) -> str:
    """-> the path of the finished dump. `progress(done, total, bytes)` is called for
    every table. Raises DumpError; nothing but the unfinished file is touched then."""
    total = _count_tables(cur)
    conf = pg_conf()
    d = dump_dir()
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        path = _new_path(d)
        partial = path + ".partial"
        # Created here so that nobody else can read it at any moment: it holds the
        # whole database, password hashes included.
        os.close(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except OSError as e:
        raise DumpError(f"cannot write to {d}: {e.strerror or e}") from e
    try:
        _check_free_space(d, _db_bytes(cur))
    except DumpError:
        _remove_partial(partial, log)
        raise
    env = dict(os.environ, PGPASSWORD=str(conf.get("password") or ""), LC_MESSAGES="C",
               LC_ALL="C.UTF-8")
    cmd = ["pg_dump", "--format=custom", "--verbose", f"--lock-wait-timeout={LOCK_WAIT_MS}",
           "--host", str(conf["host"]), "--port", str(conf["port"]),
           "--username", str(conf["user"]), "--dbname", str(conf["dbname"]),
           "--file", partial]
    log(f"copying the database ({total} tables) to {path} ...")
    errors: list[str] = []
    ok = False
    try:
        if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
            raise DumpError("pg_dump is not available in this image; update to the current one")
        if progress:
            progress(0, total, 0)
        with subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              text=True, errors="replace") as p:
            # T2435: the loop below only ends when pg_dump closes stderr, so a
            # hung dump held this worker for ever. The timer kills it instead.
            fired = []
            timer = threading.Timer(DUMP_TIMEOUT_S, lambda: (fired.append(1), p.kill()))
            timer.daemon = True
            timer.start()
            try:
                _read_progress(p, partial, total, progress, errors)
            finally:
                timer.cancel()
        if fired:
            raise DumpError("the copy took longer than %d minutes and was stopped"
                            % (DUMP_TIMEOUT_S // 60))
        if p.returncode != 0:
            why = " / ".join(errors[-3:]) or f"pg_dump ended with code {p.returncode}"
            # --lock-wait-timeout reports itself as a statement timeout.
            if "statement timeout" in why:
                why = (f"another operation kept a table locked for more than "
                       f"{LOCK_WAIT_MS // 60_000} minutes; try again in a moment")
            raise DumpError(why)
        try:
            check = subprocess.run(["pg_restore", "--list", partial], env=env,
                                   capture_output=True, text=True, errors="replace",
                                   timeout=LIST_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise DumpError("the copy was written but reading it back took longer than "
                            "%d minutes" % (LIST_TIMEOUT_S // 60))
        if check.returncode != 0:
            raise DumpError("the copy was written but cannot be read back: "
                            + (check.stderr or "").strip()[-300:])
        os.replace(partial, path)
        ok = True
    except OSError as e:
        raise DumpError(f"the copy failed: {e.strerror or e}") from e
    finally:
        if not ok:
            _remove_partial(partial, log)
    log(f"database copy written: {path} ({_size(path)} bytes)")
    return path
