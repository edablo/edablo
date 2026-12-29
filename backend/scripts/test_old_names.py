#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2568: the program is edablo, and what was made under its earlier names keeps working:
request headers, the session cookie, automation keys. Old names and new, side by side."""
import asyncio
import atexit
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
_DIR = tempfile.mkdtemp(prefix="old_names_")
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
os.environ.setdefault("SESSION_FILE", os.path.join(_DIR, "sessions.json"))

from backend.legacy_names import OldHeaderNames      # noqa: E402
from backend import session_cookie                   # noqa: E402

failed = 0


def check(name, ok):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name)


def seen(headers, kind="http"):
    """The headers the application behind the middleware gets."""
    got = {}

    async def app(scope, receive, send):
        got.update(scope["headers"])

    asyncio.run(OldHeaderNames(app)({"type": kind, "headers": headers}, None, None))
    return got


old = b"x-" + b"edablo-"
for tail in (b"session", b"read-draft", b"snapshot", b"origin", b"origin-proposal"):
    new = b"x-edablo-" + tail
    check("old %s is read under the new name" % tail.decode(), seen([(old + tail, b"1")]) == {new: b"1"})
    check("new %s stays" % tail.decode(), seen([(new, b"2")]) == {new: b"2"})
    check("new %s wins over the old one" % tail.decode(), seen([(old + tail, b"1"), (new, b"2")]) == {new: b"2"})
check("other headers are untouched", seen([(b"cookie", b"a=b"), (b"x-other", b"c")]) == {b"cookie": b"a=b", b"x-other": b"c"})
check("websockets too", seen([(old + b"session", b"1")], "websocket") == {b"x-edablo-session": b"1"})

import backend.legacy_names as names   # noqa: E402

keep, names.OLD = names.OLD, names.NEW
check("with one word for old and new, no header is lost",
      seen([(b"x-edablo-session", b"1"), (b"x-edablo-origin", b"2")]) == {b"x-edablo-session": b"1", b"x-edablo-origin": b"2"})
names.OLD = keep

main = open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8").read()
check("the middleware is added after every other one, so it runs first",
      main.rindex("app.add_middleware(") == main.index("app.add_middleware(OldHeaderNames)"))

import auth                                          # noqa: E402

live = {"new-token", "old-token"}
auth.get_session = lambda t: {"login": "a"} if t in live else None
NEW, OLD = session_cookie.COOKIE, session_cookie.OLD_COOKIE
check("a cookie under the new name signs in", auth.session_token(NEW + "=new-token") == "new-token")
if NEW != OLD:   # the published copy has one name only
    check("a cookie under the earlier name signs nobody in (T2572)",
          auth.session_token(OLD + "=old-token") is None)
    check("a dead new cookie does not fall back to a live old one",
          auth.session_token(NEW + "=gone; " + OLD + "=old-token") == "gone")
    check("a dead old cookie does not hide a live new one",
          auth.session_token(OLD + "=gone; " + NEW + "=new-token") == "new-token")
    check("when both live, the current name decides",
          auth.session_token(OLD + "=old-token; " + NEW + "=new-token") == "new-token")
check("no cookie, no token", auth.session_token("") is None)

keys = open(os.path.join(ROOT, "backend", "router_automation_keys.py"), encoding="utf-8").read()
check("a key is looked up by the digest of the whole key, whatever it starts with",
      "(_key_sha(raw), str(scope or" in keys and "startswith(" not in keys)

sys.exit(1 if failed else 0)
