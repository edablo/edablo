# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_net.py -- where Baserow is: its public URL, the Host header and
# the internal address the backend talks to. T2340 moved these VERBATIM out of
# baserow_client.py (which re-exports every name, so no importer changes) for one
# reason: the first-run bootstrap of a self-hosted installation has to talk to
# Baserow BEFORE the control-plane ids exist, and baserow_client imports
# tenant_manager, whose ids are fixed at import. This module is a leaf (os,
# urllib, pg.docker_host) so both can share one definition instead of two.
import os
import urllib.parse

from .pg import docker_host

# T1005: the ONE place the Baserow host is resolved. It used to be a bare literal
# here and a second, independent copy in router_stat.py -- both happened to match
# `.env`, so nothing was broken, but changing BASEROW_URL in `.env` would have
# silently left these two paths pointing at the old host, including the user-token
# write path below. Import this constant rather than re-declaring the address.
#
# NOT the same thing as BASEROW_PUBLIC_URL: the split is deliberate and explained
# in router_tokens._public_baserow_url() -- the backend's REST calls and the
# realtime websocket must stay on the legacy host because Baserow's websocket
# layer only completes the upgrade there, while the n8n-facing card advertises the
# branded host. Do not collapse the two; realtime breaks.
#
# This is also the seam for ever routing a tenant at a DIFFERENT Baserow
# instance: it becomes a per-tenant lookup here, in one function, instead of a
# hunt through modules. That is not done yet and is deliberately not stubbed --
# see T1005 for why a registry column with no reader was rejected.
BASEROW_URL = (os.environ.get("BASEROW_URL")
               or "http://baserow").rstrip("/")
# T1347: the public host, for the `Host:` header every direct call to the
# internal container must carry (without it the container answers the SPA's
# HTML for /media/* and refuses token endpoints). Fifteen call sites spelled
# the literal; they read these two now.
BASEROW_HOST = (urllib.parse.urlsplit(BASEROW_URL).hostname or "baserow")
BASEROW_MEDIA = BASEROW_URL + "/media/user_files"


def br_host_headers(**extra):
    """{'Host': <public Baserow host>, **extra} -- the header set for a request
    aimed at the internal container URL (_br_internal_url)."""
    h = {"Host": BASEROW_HOST}
    h.update(extra)
    return h
_BR_INTERNAL_URL_CACHE = None

def _br_internal_url():
    # NOTE: `baserow` = the APP container (not the PostgreSQL one). IP resolution lives in pg.docker_host (AUD-12, single source).
    global _BR_INTERNAL_URL_CACHE
    if _BR_INTERNAL_URL_CACHE:
        return _BR_INTERNAL_URL_CACHE
    # T2340: BASEROW_INTERNAL_URL wins when set (self-hosted: the compose service,
    # e.g. http://baserow -- there is no docker socket to inspect from inside the
    # panel's container). Unset -- our servers -- docker inspect, as before.
    _env = (os.environ.get("BASEROW_INTERNAL_URL") or "").strip().rstrip("/")
    _BR_INTERNAL_URL_CACHE = _env or f"http://{docker_host('baserow', 'baserow')}"
    print(f"[BASEROW] internal URL: {_BR_INTERNAL_URL_CACHE}")
    return _BR_INTERNAL_URL_CACHE
