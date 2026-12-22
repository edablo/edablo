#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2400: the MCP designer server, in-process.
 1 proposal id is per request (two concurrent calls keep their own), 2 a proposal id that is
 not [A-Za-z0-9_-] never reaches a URL, 3 no shared cookie jar, 4 docx / image / base64 caps,
 5 DNS rebinding protection follows EDABLO_MCP_ALLOWED_HOSTS, 6 backup file is 0600 without umask.
"""
import contextvars
import io
import os
import stat
import sys
import tempfile
import threading
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from skip_policy import skip_import  # noqa: E402

os.environ.update(EDABLO_URL="http://127.0.0.1:1", EDABLO_TOKEN="edpat_" + "a" * 20)
os.environ["EDABLO_MCP_ALLOWED_HOSTS"] = "mcp.example.com"
try:
    sys.path.insert(0, os.path.join(ROOT, "mcp"))
    import builder  # noqa: E402
    import importlib.util
    spec = importlib.util.spec_from_file_location("edablo_mcp_server", os.path.join(ROOT, "mcp", "server.py"))
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
except Exception as e:  # noqa: BLE001
    skip_import("test_mcp_t2400", e)

passed = failed = 0


def check(name, ok):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name)


# 1 per-request proposal id
seen = {}
bar = threading.Barrier(2)


def worker(pid):
    def run():
        tok = builder.CURRENT_PROPOSAL.set(pid)
        bar.wait()
        seen[pid] = builder._pid({})
        builder.CURRENT_PROPOSAL.reset(tok)
    contextvars.copy_context().run(run)


ts = [threading.Thread(target=worker, args=(p,)) for p in ("p_one", "p_two")]
[t.start() for t in ts]
[t.join() for t in ts]
check("two concurrent calls keep their own proposal id", seen == {"p_one": "p_one", "p_two": "p_two"})
check("nothing leaks after reset", builder.CURRENT_PROPOSAL.get() is None)

# 2 proposal id validation
for bad in ("../../api/x", "a/b", "a?b", "", "a b", "x" * 65):
    try:
        srv._pid_ok(bad)
        check(f"refused {bad!r}", False)
    except srv.EbError:
        check(f"refused {bad!r}", True)
check("normal id passes", srv._pid_ok("prop_AB-12") == "prop_AB-12")

# 3 no shared cookie jar
check("no module-level Session", not hasattr(srv, "_HTTP"))

# 4 caps
def docx(n):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:p><w:t>hi</w:t></w:p>" + "a" * n)
    return b.getvalue()


check("small docx read", "hi" in srv._as_text(docx(10), "", "a.docx"))
big = srv._as_text(docx(srv.MAX_DOCX_XML + 10), "", "a.docx")
check("zip bomb docx refused, no read", "too large" in big)
try:
    srv._file_bytes("a", "A" * (srv.MAX_FILE * 4 // 3 + 100), "")
    check("oversize base64 refused before decode", False)
except srv.EbError:
    check("oversize base64 refused before decode", True)
try:
    from PIL import Image as PI
    b = io.BytesIO()
    PI.new("1", (9000, 9000)).save(b, "PNG")
    try:
        srv._as_image(b.getvalue(), "image/png")
        check("image over pixel cap refused", False)
    except srv.EbError:
        check("image over pixel cap refused", True)
except ImportError:
    pass

# 5 dns rebinding
ts_ = srv._kwargs["transport_security"]
check("rebinding protection on with allowed hosts", ts_.enable_dns_rebinding_protection
      and "mcp.example.com" in ts_.allowed_hosts and "localhost:*" in ts_.allowed_hosts)

# 6 backup mode
with tempfile.TemporaryDirectory() as d:
    builder.BACKUP_DIR = d
    old = os.umask(0o022)
    try:
        p = builder._save_backup("p1", 1, 2, "f", {1: "x"})
    finally:
        os.umask(old)
    check("backup is 0600", stat.S_IMODE(os.stat(p).st_mode) == 0o600)

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
