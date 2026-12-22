# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/usage_traffic.py -- T723 S5: requests and bytes per tenant, from the
# edge access log.
#
# NO CADDY CHANGE WAS NEEDED. Measured 2026-10-24 on production: every tenant host
# already imports `(access_log)` (T1799), which writes Caddy's default JSON
# encoder -- one object per line with `ts`, `request.host`, `size` (response
# body bytes) and `bytes_read` (request body bytes). Rotation is Caddy's own
# (20 MiB, 14 days -- the maintainer's GDPR decision of 2026-09-20), rotated files are
# `access-<time>.log.gz` next to `access.log`.
#
# WHAT IS READ: the timestamp, the host and the two byte counts. The client
# address, the URI and the headers are never kept, aggregated or written
# anywhere -- the output is two numbers per tenant per interval.
#
# INCREMENTAL BY TIME, NOT BY OFFSET. A window [since, until) is counted from
# access.log plus every rotated file written at or after `since`; an entry
# outside the window is ignored, so a rotation inside the window and a rerun of
# the same window both give the same answer. The caller persists `until`.
#
# Traffic = response bytes + request bytes (`size` + `bytes_read`), i.e. both
# directions at the edge. Host -> tenant through the registry subdomain
# (`dev` -> sandbox); hosts that are no tenant (www, the apex, baserow, errors)
# are dropped.
from __future__ import annotations

import gzip
import json
import os

from .tenant_context import root_domain

LOG_DIR = os.environ.get(
    "EDABLO_ACCESS_LOG_DIR", "/var/lib/docker/volumes/edablo-prod_caddy_data/_data/logs")


def log_files(log_dir: str, since_ts: float) -> list:
    """access.log and the rotated files that may hold entries >= since_ts,
    oldest first. A rotated file's mtime is its last write, so one older than
    `since` cannot hold anything in the window."""
    out = []
    try:
        names = os.listdir(log_dir)
    except FileNotFoundError:
        return out
    for n in names:
        if not n.startswith("access"):
            continue
        p = os.path.join(log_dir, n)
        try:
            mt = os.path.getmtime(p)
        except OSError:
            continue
        if n == "access.log" or (n.endswith(".log.gz") and mt >= since_ts):
            out.append((mt, p))
    return [p for _, p in sorted(out)]


def _lines(path: str):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        yield from fh


def tenant_for_host(host: str, sub_to_tenant: dict):
    h = (host or "").split(":", 1)[0].strip().lower()
    suffix = "." + root_domain()
    if not h.endswith(suffix):
        return None
    return sub_to_tenant.get(h[: -len(suffix)])


def count_window(paths, since_ts: float, until_ts: float, sub_to_tenant: dict) -> dict:
    """{tenant: {"requests": n, "bytes": b}} for entries with since <= ts < until.
    Malformed lines are counted in "_skipped", never raised."""
    out: dict = {}
    skipped = 0
    for p in paths:
        for line in _lines(p):
            try:
                d = json.loads(line)
                ts = float(d["ts"])
                size = int(d.get("size") or 0) + int(d.get("bytes_read") or 0)   # T2513: inside, or one odd line ends the count
                host = (d.get("request") or {}).get("host")
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                skipped += 1
                continue
            if ts < since_ts or ts >= until_ts:
                continue
            t = tenant_for_host(host, sub_to_tenant)
            if not t:
                continue
            agg = out.setdefault(t, {"requests": 0, "bytes": 0})
            agg["requests"] += 1
            agg["bytes"] += size
    if skipped:
        out["_skipped"] = skipped
    return out
