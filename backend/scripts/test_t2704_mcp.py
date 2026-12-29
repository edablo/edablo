#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2704 -- the MCP server answers others while one call works; workbooks are read apart.
    python3 backend/scripts/test_t2704_mcp.py
"""
import asyncio
import importlib.util
import io
import os
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from skip_policy import skip_import  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "mcp"))
try:
    import openpyxl
    spec = importlib.util.spec_from_file_location("edablo_mcp_server", os.path.join(ROOT, "mcp", "server.py"))
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
except ImportError as e:
    skip_import("test_t2704_mcp", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def slow():
    """Slow."""
    time.sleep(1)
    return "slow"


def quick():
    """Quick."""
    return srv._request_token.get()


check("the plain function is left as it was", srv._tool(srv.RO)(slow) is slow)
srv._tool(srv.RO)(quick)


async def side_by_side():
    srv._request_token.set("edpat_test")
    done = []

    async def call(name):
        out = await srv.mcp.call_tool(name, {})
        done.append(name)
        return out

    first = asyncio.ensure_future(call("slow"))
    await asyncio.sleep(0.1)
    out = await call("quick")
    await first
    return done, "edpat_test" in str(out)


done, token = asyncio.run(side_by_side())
check("a quick call is not held up by a slow one", done, ["quick", "slow"])
check("the call's token reaches the thread", token)

wb = openpyxl.Workbook()
wb.active.append(["Name", "żółć"])
buf = io.BytesIO()
wb.save(buf)
check("an ordinary workbook is read", "Name\tżółć" in srv._xlsx_apart(buf.getvalue()))
if srv.resource is not None:
    big = io.BytesIO()
    with zipfile.ZipFile(buf) as src, zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as out:
        for n in src.namelist():
            if n == "xl/styles.xml":
                xml = src.read(n).decode()
                head, rest = xml.split("<cellXfs", 1)
                out.writestr(n, head + "<cellXfs>" + "<xf/>" * 3_000_000 + "</cellXfs>" + rest.split("</cellXfs>", 1)[1])
            else:
                out.writestr(n, src.read(n))
    srv._XLSX_MEMORY = 400 * 1024 * 1024
    check("the reader has a memory limit", srv._limit_reader is not None)
    check("a workbook that needs too much is refused",
          srv._xlsx_apart(big.getvalue()).startswith("[the workbook is too large"))

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
