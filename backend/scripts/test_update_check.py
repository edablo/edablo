#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_update_check.py -- T2343: the "new version" check of a
# self-hosted installation. The registry is stubbed: no network, no database.
#
# What it guards: only release tags count; no token / refused / no network means
# silence, never an error; EDABLO_UPDATE_CHECK=off makes no request at all; and
# `multi` (our servers) never carries the field.
import io
import json
import os
import sys
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
for k in ("EDABLO_MODE", "EDABLO_UPDATE_CHECK", "EDABLO_UPDATE_TOKEN", "EDABLO_IMAGE"):
    os.environ.pop(k, None)

from backend import update_check as U   # noqa: E402

DEFAULT = U.default_image()[len("ghcr.io/"):].lower()   # T2356: read from selfhosted/.env.example

passed = failed = 0


def check(label, good, detail=""):
    global passed, failed
    passed, failed = passed + bool(good), failed + (not good)
    print(("ok    " if good else "FAIL  ") + label + ("" if good else f"  {detail}"))


print("[1] tags")
check("only X.Y.Z counts", U.newest_release(["stable", "beta", "2.0.0-beta.1", "1.9.0", "1.10.0", "v3.0.0"]) == "1.10.0")
check("no release tag -> none", U.newest_release(["stable", "beta"]) is None and U.newest_release([]) is None)
check("newer / same / older", U.is_newer("1.1.0", "1.0.0") and not U.is_newer("1.0.0", "1.0.0")
      and not U.is_newer("0.9.0", "1.0.0"))
check("a beta build is not offered its own number", not U.is_newer("1.1.0", "1.1.0-beta.2"))
check("repository: default, override, and never another host",
      U.repository() == DEFAULT
      and (os.environ.__setitem__("EDABLO_IMAGE", "ghcr.io/Acme/panel:1.0") or U.repository() == "acme/panel")
      and (os.environ.__setitem__("EDABLO_IMAGE", "evil.example/x/y") or U.repository() == DEFAULT))
os.environ.pop("EDABLO_IMAGE")


class Res(io.BytesIO):
    def __init__(self, body, link=""):
        super().__init__(json.dumps(body).encode())
        self.headers = {"Link": link} if link else {}


calls = []


def registry(tags_pages, status=None, need_auth=False):
    def open_(req, timeout=None):
        calls.append((req.full_url, req.get_header("Authorization")))
        if status:
            raise urllib.error.HTTPError(req.full_url, status, "no", {}, None)
        if "/token?" in req.full_url:
            if need_auth and not req.get_header("Authorization"):
                raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)
            return Res({"token": "bearer-x"})
        page = 1 if "last=" in req.full_url else 0
        link = f"</v2/{DEFAULT}/tags/list?last=a&n=1000>; rel=\"next\"" if page + 1 < len(tags_pages) else ""
        return Res({"tags": tags_pages[page]}, link)
    return open_


def fresh(opener):
    calls.clear()
    U._state.update(next=0.0, latest=None, running=False)
    U.urllib.request.urlopen = opener


real_open = U.urllib.request.urlopen
U.APP_VERSION = "1.0.0"

print("[2] the registry")
fresh(registry([["stable", "1.0.0"], ["1.2.0"]]))
U.check_now()
check("all pages are read, the newest wins", U._state["latest"] == "1.2.0", U._state)
check("status offers it", U.status() == {"latest": "1.2.0"}, U.status())
for name, value in (("EDABLO_SETUP", "browser"), ("EDABLO_SECRETS_DIR", "/run/secret-panel")):
    os.environ[name] = value
    check(f"a one-file installation says so ({name})", U.status() == {"latest": "1.2.0", "one_file": True}, U.status())
    del os.environ[name]
check("and asks again only after a day", not U._state["running"] and len(calls) == 3, calls)

fresh(registry([["9.0.0"]], need_auth=True))
U.check_now()
check("private package, no token -> silent", U._state["latest"] is None and U.status() is None)

os.environ["EDABLO_UPDATE_TOKEN"] = "secret-token"
fresh(registry([["9.0.0"]], need_auth=True))
U.check_now()
check("with a token it answers; the token goes only to ghcr.io/token",
      U._state["latest"] == "9.0.0" and calls[0][1].startswith("Basic ")
      and all(u.startswith("https://ghcr.io/") for u, _ in calls) and calls[1][1] == "Bearer bearer-x", calls)
os.environ.pop("EDABLO_UPDATE_TOKEN")

import contextlib   # noqa: E402

os.environ["EDABLO_UPDATE_TOKEN"] = "secret-token"
for label, opener in (("403", registry([], status=403)),
                      ("no network", lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError("down")))):
    fresh(opener)
    U._state["latest"] = "1.5.0"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        U.check_now()
    check(f"{label}: no error, earlier answer kept, token not logged",
          U._state["latest"] == "1.5.0" and "secret-token" not in out.getvalue())
os.environ.pop("EDABLO_UPDATE_TOKEN")

print("[3] switched off")
fresh(registry([["9.0.0"]]))
os.environ["EDABLO_UPDATE_CHECK"] = "off"
U._state["latest"] = "9.0.0"
U.refresh_in_background()
check("off: no request, no banner", U.status() is None and not calls and not U._state["running"])
os.environ.pop("EDABLO_UPDATE_CHECK")

print("[4] /api/version")
from backend import migrations as M, router_health as rh   # noqa: E402

M.report = lambda *a, **k: None
rh._from_inside = lambda r: False
rh._optional_user = lambda r: {"user": {}}
fresh(registry([["9.0.0"]]))
U.check_now()
calls.clear()
rh._is_operator = lambda u: True
check("multi: no `update` field", "update" not in rh.version(object()))
os.environ["EDABLO_MODE"] = "single"
check("single, owner: the newer version", rh.version(object()).get("update") == {"latest": "9.0.0"})
rh._is_operator = lambda u: False
check("single, ordinary user: only the version", set(rh.version(object())) == {"version"})
U.urllib.request.urlopen = real_open

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
