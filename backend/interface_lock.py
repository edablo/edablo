# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/interface_lock.py -- T2427 point 1 (and T2430 point 7).
#
# ONE lock per tenant for everything that swaps the draft/live interface
# directories wholesale: Publish and a version rollback. Two of those at once
# (a double click, two designers, a rollback during a publish) interleaved their
# rename(dst, backup) / rename(staging, dst) pairs and could leave live holding a
# mix of the two or no live directory at all.
#
# flock on a file in the tenant's data root: it holds across threads (every
# acquire opens its own file description), across uvicorn workers, and across the
# two serving trees on one machine (beta and LIVE share the tenant root).
# The kernel drops it when the process dies, so a crash cannot leave it stuck.
import fcntl
import os
import time
from contextlib import contextmanager

from fastapi import HTTPException

from .tenant_paths import tenant_data_root

WAIT_SECONDS = 20.0          # a publish copies a few MB; longer than this = something is wrong
_POLL = 0.05


@contextmanager
def interface_swap_lock(tenant_id, wait=WAIT_SECONDS):
    """Hold the tenant's interface lock. Waits up to `wait` seconds, then 409
    with a message the designer can act on (never a silent second swap)."""
    root = tenant_data_root(tenant_id)
    os.makedirs(root, exist_ok=True)
    fd = os.open(os.path.join(root, ".interface.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    deadline = time.monotonic() + max(0.0, wait)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise HTTPException(
                        status_code=409,
                        detail="Another Publish or rollback of this interface is still running. "
                               "Wait a moment and try again.")
                time.sleep(_POLL)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
