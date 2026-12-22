# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2512 (R3-03-04) -- one lock per config file for a read-change-write.

write_json_atomic makes a single WRITE whole; it does nothing for two people who
both read, both change one entry and both write: the second write drops the first
change. For a permission file the dropped change is a restriction.

flock on `.<name>.lock` next to the file, like interface_lock: it holds across
threads, worker processes and the two serving trees (beta and LIVE share the
tenant folder), and the kernel drops it when the process dies.

    with config_write_lock(path):
        data = read(path); change(data); write_json_atomic(path, data)
"""
import fcntl
import os
import time
from contextlib import contextmanager

from fastapi import HTTPException

WAIT_SECONDS = 10.0          # a settings write takes milliseconds
_POLL = 0.02


@contextmanager
def config_write_lock(path, wait=WAIT_SECONDS):
    """Hold the write lock of the config file `path`; 409 after `wait` seconds.
    NOT reentrant: do not take it again for the same file inside the block."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd = os.open(os.path.join(folder, ".%s.lock" % os.path.basename(path)), os.O_CREAT | os.O_RDWR, 0o600)
    deadline = time.monotonic() + max(0.0, wait)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise HTTPException(status_code=409,
                                        detail="These settings are being saved by someone else. Try again in a moment.")
                time.sleep(_POLL)
        yield
    finally:
        os.close(fd)         # closing the descriptor releases the lock
