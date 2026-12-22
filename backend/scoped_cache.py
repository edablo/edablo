# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- a small cache that knows about snapshots.

While somebody browses a snapshot, the SAME query reads the frozen copy
(pg.pg_connect switches the search path). A module-level dict does not know
that: what the snapshot answered was then served as live data, to everybody,
until the entry expired -- and the other way round. Here the snapshot in scope is
part of every key, so the caller cannot forget it.

Entries expire, the size is bounded (idle first, then oldest), and clear_all()
empties every cache of this kind.

What the CALLER still has to put in the key: the tenant, and the person or role
when the value depends on who is asking.
"""
import threading
import time

from .snapshot_ctx import get_snapshot_schema

_MISSING = object()
_ALL = []


class ScopedTTLCache:
    def __init__(self, name, ttl_s, maxsize=1000):
        self.name, self.ttl_s, self.maxsize = name, float(ttl_s), maxsize
        self._data = {}                 # (snapshot, key) -> (expires_at, value)
        self._lock = threading.Lock()
        _ALL.append(self)

    def get(self, key, default=None):
        with self._lock:
            hit = self._data.get((get_snapshot_schema(), key))
        return hit[1] if hit and hit[0] > time.monotonic() else default

    def put(self, key, value):
        now = time.monotonic()
        with self._lock:
            if len(self._data) >= self.maxsize:
                self._data = {k: v for k, v in self._data.items() if v[0] > now}
                for k in list(self._data)[:max(0, len(self._data) - self.maxsize * 3 // 4)]:
                    del self._data[k]
            self._data[(get_snapshot_schema(), key)] = (now + self.ttl_s, value)
        return value

    def get_or_load(self, key, load):
        """The cached value, or load() -- whose failure is raised and never kept."""
        hit = self.get(key, _MISSING)
        return self.put(key, load()) if hit is _MISSING else hit

    def pop(self, key):
        """Forget the key, live and in every snapshot."""
        with self._lock:
            for k in [k for k in self._data if k[1] == key]:
                del self._data[k]

    def pop_where(self, match):
        """Forget every entry whose key `match(key)` accepts, live and in snapshots."""
        with self._lock:
            for k in [k for k in self._data if match(k[1])]:
                del self._data[k]

    def clear(self):
        with self._lock:
            self._data.clear()

    def __len__(self):
        return len(self._data)


def clear_all():
    for cache in _ALL:
        cache.clear()


def clear_named(name):
    """Empty the cache of this name, without importing the module that owns it."""
    for cache in _ALL:
        if cache.name == name:
            cache.clear()
