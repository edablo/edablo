# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- how often, and how many at once. ONE implementation of both.

Nine routers each kept their own dict of timestamps. The copies differed only in
their numbers and in what happened when the dict filled up (mostly: it was
cleared, so whoever could invent 5000 keys reset everybody's window).

  RateLimiter   N calls per window per key. `take` answers, `require` raises 429.
                `count` / `add` are for "only failures count" (wrong tokens).
  StreamSlots   N open streams per key.
  caller_key / ip_key   the two keys worth using.

In-process on purpose, like the copies it replaces: one uvicorn process serves the
panel. Sign-in keeps attempt_guard.AttemptGuard (lockouts that grow).
"""
import threading
import time

from fastapi import HTTPException

TOO_MANY = "Too many requests. Try again in a minute."


def caller_key(current):
    """(tenant, login) of the signed-in caller."""
    cur = current or {}
    return (cur.get("tenant_id"), (cur.get("session") or {}).get("login") or cur.get("email") or "?")


def ip_key(request):
    """The caller's address: the hop our proxy wrote, never the client's claim."""
    from .attempt_guard import client_ip
    return client_ip(request)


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

    def open(self, key, detail="Too many open windows for this account. Close some and reload."):
        with self._lock:
            n = self._open.get(key, 0)
            if n >= self.limit:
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
