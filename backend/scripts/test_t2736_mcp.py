#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2736 -- the MCP server reads pictures (and PDFs without pdftotext) in a process of its own.
    python3 backend/scripts/test_t2736_mcp.py
"""
import importlib.util
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from skip_policy import skip_import  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "mcp"))


def server(name, **env):
    os.environ.update(env)
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "mcp", "server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    from PIL import Image
    srv = server("edablo_mcp_server")
except ImportError as e:
    skip_import("test_t2736_mcp", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def picture(fmt, size=(40, 30), **kw):
    b = io.BytesIO()
    Image.new("RGB", size, "red").save(b, fmt, **kw)
    return b.getvalue()


def shown(data, mime="image/png"):
    """(format, size) of what the client gets, or the refusal."""
    try:
        out = srv._as_image(data, mime)
    except srv.EbError as e:
        return str(e)
    return out._format, Image.open(io.BytesIO(out.data)).size


check("an ordinary picture", shown(picture("PNG")), ("jpeg", (40, 30)))
exif = Image.Exif()
exif[0x0112] = 6
check("a photo is turned and made smaller", shown(picture("JPEG", (6000, 4000), exif=exif), "image/jpeg"), ("jpeg", (1067, 1600)))
check("a picture of 58 million pixels fits", shown(picture("PNG", (7600, 7600)))[0], "jpeg")
ico = picture("ICO", (64, 64))
check("another format is passed on as it is", srv._as_image(ico, "image/x-icon").data == ico)
if srv.resource is not None:
    srv._IMAGE_MEMORY = 120 * 1024 * 1024
    check("the reader has a memory limit", "too long or too much memory" in str(shown(picture("PNG", (7600, 7600)))))
    srv._IMAGE_MEMORY = 900 * 1024 * 1024
real, srv.READ_SECONDS = srv.READ_SECONDS, -14.99
check("the reader has a time limit", "too long or too much memory" in str(shown(picture("PNG"))))
srv.READ_SECONDS = real

try:
    import pypdf
    w = pypdf.PdfWriter()
    w.add_blank_page(100, 100)
    b = io.BytesIO()
    w.write(b)
    check("a PDF is read without pdftotext", srv._pdf_apart(b.getvalue()).strip(), "")
    check("a damaged one gives a sentence", srv._pdf_apart(b"%PDF-1.4 x")[:12], "[the documen")
except ImportError as e:
    print("  SKIP pypdf:", e)

shared = server("edablo_mcp_shared", EDABLO_MCP_TRANSPORT="http", EDABLO_MCP_FILES_DIR="/tmp", EDABLO_TOKEN="")
check("a server for many clients reads no local folder", (shared.PASS_THROUGH, shared.FILES_DIR), (True, ""))
own = server("edablo_mcp_own", EDABLO_MCP_TRANSPORT="stdio", EDABLO_MCP_FILES_DIR="/tmp", EDABLO_TOKEN="edpat_x")
check("a person's own server still does", own.FILES_DIR, "/tmp")

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
