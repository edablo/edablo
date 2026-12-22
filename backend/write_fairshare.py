# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1002: per-tenant fair-share guard for heavy Baserow writes.

WHY THIS EXISTS. All tenants share ONE Baserow instance running SIX gunicorn
workers, one PostgreSQL and one database. There is no per-tenant knob anywhere
below us -- `work_mem`, connection limits and worker pools are all global,
because every tenant connects as the same PG user through the same Baserow.
Isolation therefore has to come from above, from the panel: it is the only layer
that knows whose request this is.

The number that motivates this (measured under T1000, 2026-08-11): a single
fill-handle drag over 436 rows on a formula-heavy table held one Baserow
connection for 114 seconds (three chunks: 41.6 s + 54.0 s + 18.1 s). Enough
concurrent operations like that occupy every Baserow worker, and then even a
tenant who is only READING gets nothing. One customer can starve all the others.

Load testing on 2026-08-11 put numbers on that. Read throughput saturates at
concurrency == worker count and then only the queue grows: on the formula-heavy
table 2.1 req/s and a 29 s median at 50 concurrent readers, versus 25 req/s and
under 2 s on an ordinary table. The pool is small and shared, which is exactly
why one tenant must not be able to own all of it.

WHAT THIS IS NOT. This does not make any single write faster -- not by one
millisecond. Throughput is bounded by Baserow's per-call cost, which lives in
the data model (T1000 S6), not here. This is about blast radius.

THE ADMISSION RULE (S2). A flat per-tenant cap of two rewards whoever starts
first: tenant A grabs 2 of the 3 global slots, B is left with 1 and C waits --
"fair" only in the sense that nobody is permanently blocked. So the two slots a
tenant may hold are NOT equal:

  * the FIRST slot is guaranteed -- a tenant with nothing running only ever
    waits for the global pool, never for another tenant's second slot;
  * the SECOND is opportunistic -- granted only while the pool still keeps a
    cushion free, so taking it can never be the reason someone else's first
    write has to wait.

With one active tenant this behaves exactly like a flat cap of two (fill and
import can run side by side). As soon as a second tenant shows up it degrades to
"one each" on its own, with nothing to re-tune.

IMPLEMENTATION NOTE. This is one Condition rather than two semaphores, because
the rule above is a statement about the pool as a whole ("is there a cushion
left after I take this?") and a semaphore cannot express it. A single lock also
removes the acquire-ordering question entirely -- with two nested semaphores a
fixed tenant-then-global order is mandatory or two waiters deadlock each other.
"""
import threading
import time

from fastapi import HTTPException

# Baserow's gunicorn worker count is 6 (T1002 raised it from the 3 that Baserow
# defaults to; verified 2026-08-11 as 7 processes = 1 master + 6 workers). A
# global cap of 3 therefore leaves HALF the pool for reads no matter how many
# bulk writes queue up.
#
# CORRECTION, worth keeping: an earlier version of this comment claimed 4
# workers, because `ps | grep gunicorn` returned 4 and the master was counted as
# one of them. The master accepts no requests. With the real count of 3, this
# cap of 3 reserved nothing at all -- the guard would have let heavy writes take
# the entire pool while its own comment promised otherwise. When a limit is
# derived from a process count, count the WORKERS, not the processes.
HEAVY_PER_TENANT = 2
HEAVY_GLOBAL = 3

# Free slots that must REMAIN after a tenant takes a second one. 1 means: never
# spend the last slot on somebody's extra write, keep it for a tenant who has
# nothing running at all.
OPPORTUNISTIC_CUSHION = 1

# How long a caller waits before being told to retry. Generous on purpose: a
# legitimate 200-row batch can itself run 40-55 s, so a shorter timeout would
# reject callers who were about to be served anyway.
HEAVY_WAIT_S = 120

_cv = threading.Condition()
_global_in_use = 0
_by_tenant = {}          # tenant_id -> slots currently held


def _may_start(tenant):
    """Admission test. Caller must hold _cv."""
    mine = _by_tenant.get(tenant, 0)
    if mine >= HEAVY_PER_TENANT:
        return False
    if _global_in_use >= HEAVY_GLOBAL:
        return False
    if mine >= 1 and (HEAVY_GLOBAL - _global_in_use) <= OPPORTUNISTIC_CUSHION:
        return False          # second slot, and the cushion would be gone
    return True


class heavy_write_slot:
    """Hold a fair-share slot for the duration of a heavy Baserow write.

    Raises 503 (with Retry-After) rather than queueing forever, so a
    pathological backlog surfaces as a clear, retryable answer instead of a hung
    request.
    """

    def __init__(self, tenant_id, what="bulk write"):
        self.tenant = str(tenant_id)
        self.what = what

    def __enter__(self):
        global _global_in_use
        t0 = time.monotonic()
        deadline = t0 + HEAVY_WAIT_S
        with _cv:
            while not _may_start(self.tenant):
                if not _cv.wait(timeout=max(0.0, deadline - time.monotonic())):
                    raise HTTPException(
                        status_code=503,
                        detail="The database is busy with bulk operations. "
                               "Please wait a moment and try again.",
                        headers={"Retry-After": "30"},
                    )
            _global_in_use += 1
            _by_tenant[self.tenant] = _by_tenant.get(self.tenant, 0) + 1
        waited = (time.monotonic() - t0) * 1000
        # Only interesting when there was REAL contention; an immediately
        # available slot takes microseconds and would just be log noise.
        if waited >= 250:
            print(f"[T1002] {self.what} tenant={self.tenant} waited {waited:.0f}ms for a slot")
        return self

    def __exit__(self, *exc):
        global _global_in_use
        with _cv:
            _global_in_use = max(0, _global_in_use - 1)
            left = _by_tenant.get(self.tenant, 1) - 1
            if left > 0:
                _by_tenant[self.tenant] = left
            else:
                _by_tenant.pop(self.tenant, None)
            # notify_all, not notify: waiters are not interchangeable -- the one
            # this frees up may be a tenant waiting for a FIRST slot while the
            # thread at the head of the queue only qualifies for a second one.
            _cv.notify_all()
        return False


def stats():
    """Snapshot for the dev-stats panel: how much of the pool is in use."""
    with _cv:
        return {
            "global_in_use": _global_in_use,
            "global_max": HEAVY_GLOBAL,
            "per_tenant_max": HEAVY_PER_TENANT,
            "in_use_by_tenant": dict(_by_tenant),
        }
