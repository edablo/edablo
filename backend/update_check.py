# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/update_check.py -- T2343 (epic T719): "a newer version of EDABLO is
# available", for a self-hosted installation (EDABLO_MODE=single).
#
# Source: the tags of the image in its container registry (the same place
# `docker compose pull` reads). Only release tags X.Y.Z count; `stable`, `beta`
# and pre-releases are ignored. While the package is private the registry asks
# for credentials: EDABLO_UPDATE_TOKEN (a GitHub token with read:packages) is
# used when set. Without it, or on any failure at all, the answer is simply
# "nothing newer known" -- the panel stays quiet, it never shows an error.
#
#   EDABLO_UPDATE_CHECK=off   no request is ever made
#
# The registry is asked at most once a day (once an hour after a failure), in a
# background thread: no request of a user ever waits for it.
#
# `multi` (our own servers) never calls into this module (router_health).
# Standard library only.
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from .version import APP_VERSION

REGISTRY = "ghcr.io"
# The one place that names our image; the image carries the file.
ENV_EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "selfhosted", ".env.example")
CHECK_EVERY = 24 * 3600
RETRY_AFTER = 3600
TIMEOUT = 10
MAX_PAGES = 20

_RELEASE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_lock = threading.Lock()
_state = {"next": 0.0, "latest": None, "running": False}


def enabled() -> bool:
    return (os.environ.get("EDABLO_UPDATE_CHECK") or "").strip().lower() not in ("off", "0", "false", "no")


def default_image() -> str:
    """EDABLO_IMAGE as released (selfhosted/.env.example)."""
    with open(ENV_EXAMPLE, encoding="utf-8") as f:
        return re.search(r"^EDABLO_IMAGE=(\S+)$", f.read(), re.M).group(1)


def repository() -> str:
    """The repository asked, without the registry name. Follows EDABLO_IMAGE when
    it names another ghcr.io package; an own build (EDABLO_IMAGE=edablo) is told about
    our releases. The token is only ever sent to ghcr.io."""
    image = (os.environ.get("EDABLO_IMAGE") or "").strip().lower()
    if not image.startswith(REGISTRY + "/"):
        image = default_image().lower()
    return image[len(REGISTRY) + 1:].split("@")[0].split(":")[0]


def release_tuple(tag: str):
    m = _RELEASE.match((tag or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def newest_release(tags) -> str | None:
    found = [(release_tuple(t), t) for t in tags if release_tuple(t)]
    return max(found)[1] if found else None


def is_newer(latest: str | None, current: str) -> bool:
    """A beta of X.Y.Z (the file VERSION of a beta image reads X.Y.Z too, or
    carries a suffix) is not offered its own number again."""
    a = release_tuple(latest or "")
    b = release_tuple(re.split(r"[-+]", current or "")[0])
    return bool(a and b and a > b)


def _get(url: str, headers: dict):
    req = urllib.request.Request(url, headers={"User-Agent": "edablo-update-check", **headers})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:   # https://ghcr.io only
        return json.load(res), res.headers.get("Link") or ""


def fetch_tags(repo: str, token: str = "") -> list:
    """Every tag of ghcr.io/<repo>. Raises on any failure."""
    base = f"https://{REGISTRY}"
    auth = {}
    if token:
        auth["Authorization"] = "Basic " + base64.b64encode(f"token:{token}".encode()).decode()
    q = urllib.parse.urlencode({"service": REGISTRY, "scope": f"repository:{repo}:pull"})
    bearer = _get(f"{base}/token?{q}", auth)[0]["token"]
    url, tags = f"{base}/v2/{repo}/tags/list?n=1000", []
    for _ in range(MAX_PAGES):
        body, link = _get(url, {"Authorization": f"Bearer {bearer}"})
        tags += body.get("tags") or []
        nxt = re.search(r'<([^>]+)>\s*;\s*rel="next"', link)
        if not nxt:
            break
        url = urllib.parse.urljoin(base, nxt.group(1))
        if not url.startswith(base + "/"):
            break
    return tags


def check_now() -> None:
    """One round. Never raises."""
    try:
        latest = newest_release(fetch_tags(repository(), (os.environ.get("EDABLO_UPDATE_TOKEN") or "").strip()))
        wait = CHECK_EVERY
    except Exception as e:   # noqa: BLE001 -- no registry, no token, no network: all mean "unknown"
        # The class and HTTP status only: an error text could echo a header.
        print(f"[update-check] no answer from {REGISTRY} ({type(e).__name__} "
              f"{getattr(e, 'code', '')}); next try in {RETRY_AFTER // 60} min", flush=True)
        latest, wait = None, RETRY_AFTER
    with _lock:
        # A failed round keeps what an earlier one learnt.
        _state["latest"] = latest or _state["latest"]
        _state["next"] = time.time() + wait
        _state["running"] = False


def refresh_in_background() -> None:
    """Start a round when one is due and none is running."""
    if not enabled():
        return
    with _lock:
        if _state["running"] or time.time() < _state["next"]:
            return
        _state["running"] = True
    threading.Thread(target=check_now, name="update-check", daemon=True).start()


def status() -> dict | None:
    """{"latest": "1.2.0"} when a newer release is known, else None. A one-file installation
    (selfhosted/easy) says so too: it is updated by another command than the folder one."""
    if not enabled():
        return None
    refresh_in_background()
    latest = _state["latest"]
    if not is_newer(latest, APP_VERSION):
        return None
    one_file = os.environ.get("EDABLO_SETUP") == "browser" or bool(os.environ.get("EDABLO_SECRETS_DIR"))
    return {"latest": latest, "one_file": True} if one_file else {"latest": latest}
