# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- how often, and how many at once. ONE implementation of both.

Nine routers each kept their own dict of timestamps. The copies differed only in
their numbers and in what happened when the dict filled up (mostly: it was
cleared, so whoever could invent 5000 keys reset everybody's window).

  RateLimiter   N calls per window per key. `take` answers, `require` raises 429.
  ByteBudget    N bytes per window per key (T2704: the shared file store).
                `count` / `add` are for "only failures count" (wrong tokens).
  StreamSlots   N open streams per key.
  caller_key / ip_key   the two keys worth using.

In-process on purpose, like the copies it replaces: one uvicorn process serves the
panel. Sign-in keeps attempt_guard.AttemptGuard (lockouts that grow).
"""
import asyncio
import contextlib
import threading
import time

from fastapi import HTTPException

TOO_MANY = "Too many requests. Try again in a minute."


def caller_key(current):
    """(tenant, login) of the signed-in caller."""
    cur = current or {}
    return (cur.get("tenant_id"), (cur.get("session") or {}).get("login") or cur.get("email") or "?")


def ip_key(request):
    """The caller's address: the hop our proxy wrote, never the client's claim.
    IPv6 counts per /64."""
    from .attempt_guard import address_group, client_ip
    return address_group(client_ip(request))


class RateLimiter:
    def __init__(self, name, limit, window_s, max_keys=5000):
        self.name, self.limit, self.window_s, self.max_keys = name, limit, float(window_s), max_keys
        self._hits = {}                 # key -> [monotonic timestamps], oldest first
        self._lock = threading.Lock()

    def _fresh(self, key, now):
        return [t for t in self._hits.get(key, ()) if now - t < self.window_s]

    def _make_room(self, now):
        """Forget idle keys first, then the oldest ones. Never all of them: that
        would hand every blocked caller a new window."""
        if len(self._hits) < self.max_keys:
            return
        self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < self.window_s}
        for k in list(self._hits)[:max(0, len(self._hits) - self.max_keys * 9 // 10)]:
            del self._hits[k]

    def take(self, key, limit=None):
        """Use one call. How many are left, or -1 when the window is already full
        (a refused call is not counted, so the window drains)."""
        limit = self.limit if limit is None else limit
        now = time.monotonic()
        with self._lock:
            hits = self._fresh(key, now)
            if len(hits) >= limit:
                self._hits[key] = hits
                return -1
            if key not in self._hits:
                self._make_room(now)
            hits.append(now)
            self._hits[key] = hits
            return limit - len(hits)

    def require(self, key, detail=TOO_MANY, limit=None, headers=None):
        if self.take(key, limit) < 0:
            raise HTTPException(status_code=429, detail=detail, headers=headers)

    def add(self, key):
        """Count an event that has already happened (a failed attempt)."""
        self.take(key, limit=1 << 30)

    def count(self, key):
        with self._lock:
            hits = self._fresh(key, time.monotonic())
            if not hits:
                self._hits.pop(key, None)
            return len(hits)

    def clear(self):
        with self._lock:
            self._hits.clear()


class _Slot:
    """One open stream. Freed by release() or, if the response never started (the
    browser left first, so the generator's `finally` never runs), with the object."""

    def __init__(self, owner, key):
        self._owner, self._key = owner, key

    def release(self):
        owner, self._owner = self._owner, None
        if owner is not None:
            owner._free(self._key)

    __del__ = release


class StreamSlots:
    def __init__(self, name, limit):
        self.name, self.limit = name, limit
        self._open = {}
        self._lock = threading.RLock()      # __del__ may run inside open()

    def open(self, key, detail="Too many open windows for this account. Close some and reload.", limit=None):
        with self._lock:
            n = self._open.get(key, 0)
            if n >= (limit or self.limit):
                raise HTTPException(status_code=429, detail=detail)
            self._open[key] = n + 1
        return _Slot(self, key)

    def _free(self, key):
        with self._lock:
            n = self._open.get(key, 0) - 1
            if n > 0:
                self._open[key] = n
            else:
                self._open.pop(key, None)

    def count(self, key):
        with self._lock:
            return self._open.get(key, 0)


# Live updates: two streams per browser tab. Generous on purpose -- a hall of
# kiosks signs in with ONE account, and each kiosk is a tab.
LIVE_STREAMS = StreamSlots("live updates", 200)


# T2406: PDF exports. Per person two at a time; in all, three at once (one Gotenberg
# renders them, and every export holds a database connection while it reads rows).
PDF_USER_SLOTS = StreamSlots("pdf exports", 2)
PDF_GLOBAL = threading.BoundedSemaphore(3)


class Turns:
    """T2696: at most `per_key` requests of one key and `total` of all run at once; the
    rest wait their turn ON THE EVENT LOOP, so a waiting request holds no worker
    thread. After `wait_s` seconds of waiting: 503. Attach with turn_gates."""

    def __init__(self, name, per_key, total, wait_s=60):
        self.name, self.per_key, self.total, self.wait_s = name, per_key, total, wait_s
        self._loops = {}                # event loop -> (Condition, {key: running})

    def running(self, key=None):
        return sum(n for _c, open_ in self._loops.values() for k, n in open_.items() if key in (None, k))

    @contextlib.asynccontextmanager
    async def hold(self, key):
        loop = asyncio.get_running_loop()
        if loop not in self._loops:
            self._loops = {k: v for k, v in self._loops.items() if not k.is_closed()}
            self._loops[loop] = (asyncio.Condition(), {})
        cond, open_ = self._loops[loop]

        def free():
            return open_.get(key, 0) < self.per_key and sum(open_.values()) < self.total

        async with cond:
            try:
                await asyncio.wait_for(cond.wait_for(free), self.wait_s)
            except asyncio.TimeoutError:
                raise HTTPException(status_code=503, detail="The server is busy. Try again in a moment.",
                                    headers={"Retry-After": "10"})
            open_[key] = open_.get(key, 0) + 1
        try:
            yield
        finally:
            open_[key] -= 1             # before any await: a cancelled request must free its turn
            if not open_[key]:
                del open_[key]
            async with cond:
                cond.notify_all()


class OpenJobs:
    """T2696: background jobs that run at once, per person and per company. take()
    raises 429 when full, else returns the decorator that frees the place when the
    job's function ends (or, if it never starts, with the object)."""

    def __init__(self, per_person, per_company):
        self.people = StreamSlots("jobs per person", per_person)
        self.companies = StreamSlots("jobs per company", per_company)

    def take(self, current):
        msg = "Too many bulk jobs are waiting. Try again when some have finished."
        mine = self.people.open(caller_key(current), msg)
        theirs = self.companies.open((current or {}).get("tenant_id"), msg)

        def run_then_free(fn):
            def run():
                try:
                    fn()
                finally:
                    mine.release()
                    theirs.release()
            return run
        return run_then_free


class ByteBudget:
    """N bytes per window per key, per process."""

    def __init__(self, limit, window_s):
        self.limit, self.window_s = limit, float(window_s)
        self._used = {}                 # key -> [(monotonic, bytes)], oldest first
        self._lock = threading.Lock()

    def take(self, key, n):
        """Count n bytes; False when they do not fit (nothing is counted then)."""
        now = time.monotonic()
        with self._lock:
            used = [(t, b) for t, b in self._used.get(key, ()) if now - t < self.window_s]
            fits = sum(b for _t, b in used) + n <= self.limit
            if fits:
                used.append((now, n))
            self._used[key] = used
            return fits

    def give_back(self, key, n):
        """Undo the newest take(key, n)."""
        with self._lock:
            used = self._used.get(key, [])
            for i in range(len(used) - 1, -1, -1):
                if used[i][1] == n:
                    del used[i]
                    return


# What one day may add to the file store all companies share. Far above ordinary work.
_STORE_PERSON = ByteBudget(20 * 1024 ** 3, 86400)
_STORE_COMPANY = ByteBudget(50 * 1024 ** 3, 86400)


def require_store_room(current, size):
    """429 when this person or company has added more files today than the day allows."""
    size, person = max(int(size or 0), 0), caller_key(current)
    fits = _STORE_PERSON.take(person, size)
    if fits and not _STORE_COMPANY.take((current or {}).get("tenant_id"), size):
        _STORE_PERSON.give_back(person, size)   # T2713: a refused file counts for nobody
        fits = False
    if not fits:
        raise HTTPException(429, "Very many files were added today. Try again tomorrow.",
                            headers={"Retry-After": "3600"})
