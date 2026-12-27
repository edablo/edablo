#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_static_brotli (T2647): a build file goes out as its brotli copy to a browser that
takes brotli, and as before to everyone else.

A real uvicorn on a loopback port, with the gzip layer of main.py around the files.

    python3 backend/scripts/test_static_brotli.py
"""
import gzip
import http.client
import os
import socket
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402

from backend.static_assets import FOREVER, BuildFiles, takes_brotli  # noqa: E402

FAILS = []


def ok(label, cond, extra=None):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  => %r" % (extra,)))
    if not cond:
        FAILS.append(label)


ok("br is read from the header", takes_brotli("gzip, deflate, br, zstd") and takes_brotli("br;q=0.5"))
ok("no br, or br refused", not any(map(takes_brotli, ["", "gzip", "br;q=0, gzip", "brx", "*"])))

PLAIN = b"export const text = 'the plain file';\n" * 200
COPY = b"not real brotli: the test only looks at which file was sent"

with tempfile.TemporaryDirectory() as tmp:
    for name, body in (("a-1.js", PLAIN), ("a-1.js.br", COPY), ("only-2.js", PLAIN), ("s-3.css", PLAIN), ("s-3.css.br", COPY)):
        with open(os.path.join(tmp, name), "wb") as handle:
            handle.write(body)
    app = FastAPI()
    app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=6)
    app.mount("/panel/assets", BuildFiles(directory=tmp))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)

    def get(name, method="GET", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(method, "/panel/assets/" + name, headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = conn.getresponse()
        out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        conn.close()
        return out

    st, h, body = get("a-1.js", Accept_Encoding="gzip, deflate, br, zstd")
    ok("a browser gets the copy", st == 200 and body == COPY and h.get("content-encoding") == "br", (st, h))
    ok("...with the type of the file itself", "javascript" in h.get("content-type", ""), h)
    ok("...kept for good, and apart from the gzip answer", h.get("cache-control") == FOREVER and "accept-encoding" in h.get("vary", "").lower(), h)
    etag = h.get("etag")
    st, h, _ = get("s-3.css", Accept_Encoding="br")
    ok("a style too, with its charset", h.get("content-type") == "text/css; charset=utf-8", h)
    st, h, body = get("a-1.js", Accept_Encoding="gzip")
    ok("without br: gzip of the plain file", h.get("content-encoding") == "gzip" and gzip.decompress(body) == PLAIN, h)
    ok("the two answers have different ETags", etag and etag != h.get("etag"), (etag, h.get("etag")))
    st, h, body = get("only-2.js", Accept_Encoding="gzip, br")
    ok("no copy on the disk: gzip, as before", h.get("content-encoding") == "gzip" and gzip.decompress(body) == PLAIN, h)
    st, h, body = get("a-1.js", Accept_Encoding="br", Range="bytes=0-9")
    ok("a range is a range of the plain file", st == 206 and body == PLAIN[:10] and "content-encoding" not in h, (st, h, body))
    st, h, _ = get("a-1.js", Accept_Encoding="br", If_None_Match=etag or "")
    ok("304 for a copy the browser has", st == 304, (st, h))
    st, h, body = get("a-1.js", method="HEAD", Accept_Encoding="br")
    ok("HEAD says br and sends nothing", st == 200 and h.get("content-encoding") == "br" and body == b"", (st, h))
    ok("a missing file is 404", get("none.js", Accept_Encoding="br")[0] == 404)
    ok("no way out of the folder", get("..%2f..%2fetc%2fpasswd", Accept_Encoding="br")[0] == 404)
    server.should_exit = True
    thread.join(5)

print("\n%s" % ("OK" if not FAILS else "%d FAILED" % len(FAILS)))
sys.exit(1 if FAILS else 0)
