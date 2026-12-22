# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/geo_common.py -- T1425: the leaf every outbound geo path shares.
#
# Three things used to live twice, once in router_geo (geocoding + route
# planning) and once in pdf_map (the printed map's tiles): the User-Agent that
# both Nominatim's and OSM's policies require, the per-provider pacing, and a
# disk cache. pdf_map even carried the comment "the one router_geo sends" beside
# its own copy of the string -- a comment is not an import, and its tile fetch
# was never paced at all despite a file header promising it was.
#
# This module holds NO router and NO Pillow on purpose: it is a leaf, so both
# callers import it without an import cycle and without dragging FastAPI's
# routing or an imaging stack behind them.
#
# Two mechanisms, both about staying a good citizen of a public service without
# falling over when the traffic arrives:
#
#   pace(provider) RESERVES this call's outbound slot and then waits for it
#       OUTSIDE the lock. The shape it replaces slept while HOLDING the provider
#       lock, so callers serialised on the lock AND each held a token of the
#       shared thread pool for the length of the whole queue: measured in the
#       2026-09-02 audit, 40 parallel /geo/search calls kept the pool busy ~40 s
#       and no other synchronous route got a thread in that window. Reserving is
#       exactly as polite to the provider and has none of the convoy. A queue
#       longer than MAX_WAIT is REFUSED (429) instead of parked -- excess traffic
#       has to bounce, because queueing it is what turns one slow dependency into
#       a server-wide outage.
#
#   cached()/sweep() bound a disk cache. One file per key, and WITHOUT a cap a
#       logged-in user can fill the server disk by varying the key: /geo/route used
#       to key on the raw request body, so float coordinates gave an infinite key
#       space. Rounding the key (the caller's job) raises the hit rate; the cap
#       here is what actually bounds the disk.

import hashlib
import json
import os
import threading
import time

from fastapi import HTTPException

from .edablo_mode import is_self_hosted

# Identify the app: Nominatim's usage policy and OSM's tile policy both block
# anonymous User-Agents, and both watch this string rather than the IP alone.
UA = "EDABLO-panel/1.0 (+https://example.com)"


def _language():
    """Accept-Language for the address services. Our servers: as always. Self-hosted
    (T2357): GEO_LANGUAGE, else the installation's own language -- an address in Germany
    must not come back with Polish country names."""
    own = (os.environ.get("GEO_LANGUAGE") or "").strip().lower()
    if not own and is_self_hosted():
        own = (os.environ.get("EDABLO_LANGUAGE") or "en").strip().lower()
    if not own:
        return "pl,en"
    return own if own.startswith("en") else own + ",en"


LANG = _language()

# Where the shared network caches live: OUTSIDE any repo tree, so the three trees
# (edit, serve-dev, LIVE) warm ONE cache instead of geocoding the same addresses
# three times, and so a deploy's `reset --hard` never has an opinion about them.
# Nothing tenant-scoped is stored here -- these are answers from public services,
# keyed by what was asked -- which is why this is not tenant_paths.DATA_ROOT.
CACHE_ROOT = os.environ.get("EDABLO_GEO_CACHE_ROOT") or "/srv/edablo-data"

# Outbound pacing per provider. Nominatim's public policy is 1 request/second for
# the whole application; keyed providers allow far more, so they only get a
# courtesy gap. OSM tiles get a small one of their own rather than reusing
# 'nominatim': the policy there forbids bulk download, but one printed sheet is
# up to 24 tiles, and a 1.05 s gap would add 25 s to every cold print.
# 'photon' (T2010): komoot's public instance is fair-use with no fixed rate; it
# is asked only when the main geocoder found nothing, so a modest gap is plenty.
MIN_GAP = {"nominatim": 1.05, "locationiq": 0.55, "geoapify": 0.1,
           "osrm": 0.5, "osm_tile": 0.1, "photon": 0.3}
DEFAULT_GAP = 1.05

# How long a caller may be held waiting for its slot before it is refused. Past
# this the honest answer is "busy, retry": waiting longer holds a thread of the
# shared pool, and those are what every other synchronous route needs too.
MAX_WAIT = 3.0

# One guard for every provider, not a lock each: the critical section is now O(1)
# arithmetic with no sleeping inside it, so there is nothing left to contend for.
_slot_guard = threading.Lock()
_next_slot = {}


class PacingBusy(HTTPException):
    """429 -- the outbound queue for this provider is longer than the caller's
    patience. A distinct type so a caller that would rather degrade than fail
    (a printed tile becomes grey) can tell it apart from a provider error."""

    def __init__(self, provider, wait):
        super().__init__(status_code=429,
                         detail="Geocoding service busy, retry in a moment")
        self.provider = provider
        self.wait = wait


def pace(provider, max_wait=MAX_WAIT):
    """Reserve this call's outbound slot, then sleep until it arrives -- outside
    the lock. Returns the seconds waited.

    Raises PacingBusy when the queue ahead is longer than `max_wait`. The slot is
    NOT taken in that case, so a refusal costs the next caller nothing."""
    gap = MIN_GAP.get(provider, DEFAULT_GAP)
    now = time.monotonic()
    with _slot_guard:
        slot = max(now, _next_slot.get(provider, 0.0))
        if slot - now > max_wait:
            raise PacingBusy(provider, slot - now)
        _next_slot[provider] = slot + gap
    wait = slot - now
    if wait > 0:
        time.sleep(wait)
    return wait


def sweep(root, max_files=None, max_bytes=None):
    """Evict entries until the tree under `root` is inside both caps. Returns how
    many files were removed.

    Oldest-WRITTEN first, not least-recently-used: a read deliberately does not
    touch mtime, because doing so would turn every cache hit into a disk write
    and, worse, would stop TTLs from ever expiring an entry that is still being
    read. For a cache of answers from a public service that trade is right.

    Never raises. A cache that cannot be tidied is still a cache, and no request
    should fail over housekeeping."""
    entries, total = [], 0
    try:
        for dirpath, _dirnames, filenames in os.walk(root):
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    continue    # vanished under us (another process swept it)
                entries.append((st.st_mtime, st.st_size, p))
                total += st.st_size
    except OSError:
        return 0
    over_n = (len(entries) - max_files) if max_files else 0
    over_b = (total - max_bytes) if max_bytes else 0
    if over_n <= 0 and over_b <= 0:
        return 0
    entries.sort()
    removed = 0
    for _mtime, size, p in entries:
        if over_n <= 0 and over_b <= 0:
            break
        try:
            os.remove(p)
        except OSError:
            continue
        removed += 1
        over_n -= 1
        over_b -= size
    return removed


# Sweeping walks the whole tree, so it runs on the first write of the process
# (which also catches a directory that was already over its cap at startup) and
# every SWEEP_EVERY writes after that. The bound that matters is therefore
# `cap + SWEEP_EVERY` files, not `cap` exactly -- and the counters are per
# process, which is fine: sweep() is idempotent, so two processes sharing a
# directory simply tidy it twice.
SWEEP_EVERY = 200
_sweep_guard = threading.Lock()
_writes = {}


def sweep_periodically(root, max_files, max_bytes):
    """sweep() on the first write into `root` and every SWEEP_EVERY after it --
    what a cache calls instead of walking its own tree on every miss."""
    if not max_files and not max_bytes:
        return
    with _sweep_guard:
        n = _writes.get(root, 0) + 1
        _writes[root] = n
    if (n % SWEEP_EVERY) == 1:
        sweep(root, max_files, max_bytes)


def cached(root, key, fetch, ttl=None, max_files=None, max_bytes=None):
    """Disk cache for JSON-able values: one file per key, named by its digest.

    `ttl` in seconds, or None for "never goes stale" -- street coordinates do not
    move, so geocoding entries have no TTL and are refreshed by deleting a file;
    a road plan does age, so the route caller passes one.

    A fetch returning None is NOT stored. None means "the provider declined to
    answer", and caching that would pin a transient failure to a key for the
    lifetime of the entry; an empty list or a {"label": None} IS an answer and is
    stored, which is what keeps a typo from hammering the provider."""
    p = os.path.join(root, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")
    try:
        st = os.stat(p)
        if ttl is None or (time.time() - st.st_mtime) < ttl:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass        # missing, unreadable or corrupt -> refetch below
    data = fetch()
    if data is None:
        return None
    try:
        os.makedirs(root, exist_ok=True)
        # The temp name carries the pid: two processes writing the same key at
        # once would otherwise share one .tmp and os.replace() could publish a
        # half-written file.
        tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
    except OSError:
        return data     # a full or read-only disk must not fail the request
    sweep_periodically(root, max_files, max_bytes)
    return data
