#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_access_log (T2605): a key in an address does not reach the server log, and the
line keeps the shape its readers expect.

A real uvicorn on a loopback port serves a small app; its log output is read back.

    python3 backend/scripts/test_access_log.py
"""
import glob
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.access_log import HIDDEN, safe_address  # noqa: E402

FAILS = []
TOKEN = "TESTTOKEN"            # short on purpose: only the named routes can hide it
LONG = "Zm9vYmFy-12345_abcdefGHIJ"


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


print("addresses")
for address, want in (
    ("/api/public-form/" + TOKEN, "/api/public-form/[hidden]"),
    ("/api/public-form/" + TOKEN + "/upload", "/api/public-form/[hidden]/upload"),
    ("/f/" + TOKEN + "?embed=1", "/f/[hidden]?[hidden]"),
    ("/panel/invite/" + TOKEN, "/panel/invite/[hidden]"),
    ("/api/webhooks/" + TOKEN + "/", "/api/webhooks/[hidden]/"),
    ("/newsletter/unsubscribe/7.1798364000." + TOKEN, "/newsletter/unsubscribe/[hidden]"),
    ("/api/file?name=a.jpg&sig=" + TOKEN + "&exp=1", "/api/file?[hidden]"),
    ("/some/new/route/" + LONG, "/some/new/route/[hidden]"),
    ("/api/baserow/tables/2755/data/1?widgetId=w_a&q=" + TOKEN + "&pageId=x_1",
     "/api/baserow/tables/2755/data/1?widgetId=w_a&pageId=x_1&[hidden]"),
    ("/api/x?widgetId=a%20b", "/api/x?[hidden]"),
    ("/panel/assets/ExcelImportModal-B1x9Zk3Q.js", "/panel/assets/ExcelImportModal-B1x9Zk3Q.js"),
    ("/api/health", "/api/health"),
):
    check(want, safe_address(address) == want, safe_address(address))

print("every route with a secret in its path is covered")
seen = 0
for f in glob.glob(os.path.join(ROOT, "backend", "*.py")):
    text = open(f, encoding="utf-8").read()
    prefix = (re.search(r'APIRouter\([^)]*prefix\s*=\s*"([^"]*)"', text) or [None, ""])[1]
    for m in re.finditer(r'@\w*(?:router|app)\.\w+\(\s*"([^"]*\{(?:token|uid|secret|key)\}[^"]*)"', text):
        if m[1] == "/{key}" and "ui_prefs" in f:
            continue                       # the name of a setting, not a secret
        seen += 1
        route = prefix + m[1]
        check(route, TOKEN not in safe_address(re.sub(r"\{\w+\}", TOKEN, route)))
check("such routes were found", seen >= 5, seen)

print("a running server")
APP = """
import sys
sys.path.insert(0, %r)
from backend.access_log import install
install()
async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            m = await receive()
            await send({"type": m["type"] + ".complete"})
            if m["type"] == "lifespan.shutdown":
                return
    code = 404 if "missing" in scope["path"] else 200
    await send({"type": "http.response.start", "status": code, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})
""" % ROOT
with tempfile.TemporaryDirectory() as tmp:
    with open(os.path.join(tmp, "logapp.py"), "w") as fh:
        fh.write(APP)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    out = open(os.path.join(tmp, "out"), "w+")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "logapp:app", "--port", str(port)],
                         cwd=tmp, stdout=out, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2).read()
                break
            except OSError:
                time.sleep(0.1)
        for path in ("/api/public-form/" + TOKEN, "/api/auth/invite/" + TOKEN, "/api/webhooks/" + TOKEN,
                     "/api/file?name=x&sig=" + TOKEN, "/missing/f/" + TOKEN,
                     "/api/baserow/tables/7/data?widgetId=w1&pageId=p1&q=" + TOKEN):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5).read()
            except urllib.error.HTTPError:
                pass
    finally:
        p.terminate()
        p.wait(10)
    out.seek(0)
    log = out.read()
    out.close()
check("the token is not in the output", log and TOKEN not in log, log)
for line in ('"GET /api/public-form/[hidden] HTTP/1.1" 200 OK', '"GET /api/auth/invite/[hidden] HTTP/1.1" 200 OK',
             '"GET /api/webhooks/[hidden] HTTP/1.1" 200 OK', '"GET /api/file?[hidden] HTTP/1.1" 200 OK',
             '"GET /missing/f/[hidden] HTTP/1.1" 404 Not Found', '"GET /api/health HTTP/1.1" 200 OK'):
    check("line: " + line, line in log, log)

print("the reader of these lines still understands them")
src = open(os.path.join(ROOT, "backend", "scripts", "check_widget_gates_tenant.py"), encoding="utf-8").read()
LINE = re.compile(re.search(r"^LINE = re\.compile\(r'(.*)'\)$", src, re.M)[1])
m = next((LINE.search(x) for x in log.splitlines() if "widgetId=" in x), None)
check("method, address with widget and page, status",
      m and m.groups() == ("GET", "/api/baserow/tables/7/data?widgetId=w1&pageId=p1&" + HIDDEN, "200"), m and m.groups())

main = open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8").read()
check("main.py installs it before the first start step",
      0 < main.find("_install_access_log()") < main.find("\n_ensure_installation()"))

if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_access_log: all checks passed")
