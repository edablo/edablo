#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2704 -- total time limits and turns for slow or heavy requests.
    python3 backend/scripts/test_t2704_waits.py
"""
import os
import socket
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    import requests
    from backend import outbound_http as OH
    from backend import router_codes as RC
    from backend import body_limit as BL
    from backend import image_proxy as IP
except ImportError as e:
    skip_import("test_t2704_waits", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def trickle(head, drip):
    """A server that sends `head`, then `drip` byte by byte, 0.2 s apart, for 6 s."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)

    def run():
        c, _ = s.accept()
        try:
            c.recv(4096)
            c.sendall(head)
            for _i in range(30):
                c.sendall(drip)
                time.sleep(0.2)
        except OSError:
            pass
        c.close()

    threading.Thread(target=run, daemon=True).start()
    return "http://127.0.0.1:%d/x" % s.getsockname()[1]


def timed(fn):
    t = time.monotonic()
    try:
        fn()
        got = "answered"
    except Exception as e:   # noqa: BLE001
        got = type(e).__name__
    return got, time.monotonic() - t


for name, head in (("with a length", b"HTTP/1.1 200 OK\r\nContent-Length: 65536\r\n\r\n"),
                   ("without a length", b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")):
    r = requests.get(trickle(head, b"a"), stream=True, timeout=5)
    got, took = timed(lambda: OH.read_capped(r, 10 ** 6, 1))
    check("a trickled body %s stops at the limit" % name, (got, took < 2.5), ("TooBig", True))

# the header phase, on the connection class public_get uses (the address check is for public hosts)
from urllib3.connection import HTTPConnection   # noqa: E402


class Conn(OH._Checked, HTTPConnection):
    def _new_conn(self):
        return HTTPConnection._new_conn(self)


OH.HEADER_SECONDS = 1
port = int(trickle(b"HTTP/1.1 200 OK\r\nX-A: ", b"a").split(":")[2].split("/")[0])
conn = Conn("127.0.0.1", port, timeout=5)
conn.request("GET", "/x")
got, took = timed(conn.getresponse)
check("trickled headers stop at the limit", (got != "answered", took < 2.5), (True, True))


def turns(router, path):
    for route in router.routes:
        if route.path.endswith(path):
            return [d.dependency.__name__ for d in route.dependencies]
    return None


check("remote pictures take turns", "_turn" in turns(IP.router, "/image-proxy"))
check("code sheets take turns", "_turn" in turns(RC.router, "/codes/qr"))
body = RC.CodeBody(items=[{}] * 100000)
check("only one item past the limit is built", len(body.items), RC.MAX_ITEMS + 1)
check("the code route has a smaller body ceiling", BL.CEILING["/api/codes/qr"] < BL.SIGNED_IN)

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
