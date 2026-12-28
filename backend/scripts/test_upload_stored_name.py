#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2693: the name a file is sent to the storage under, on every upload path.

Run: python3 backend/scripts/test_upload_stored_name.py   (no database, no network)
"""
import io
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend.router_files import _MultipartStream, stored_name  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


for n in ("page.html", "A.HTM", "x.svg", "feed.xml", "y.xhtml. "):
    check("%r is stored as text" % n, stored_name(n).endswith(".txt"), stored_name(n))
for n in ("photo.jpg", "offer.pdf", "sheet.xlsx", "letter.docx", "part.step", "noext", "a.html.zip"):
    check("%r keeps its name" % n, stored_name(n) == n)
head = _MultipartStream(io.BytesIO(b"x"), 1, "page.html", "text/plain")._head
check("the streamed upload uses it", b'filename="page.html.txt"' in head, head)
for path in ("router_public_upload.py", "router_baserow_write.py"):
    src = open(os.path.join(ROOT, "backend", path), encoding="utf-8").read()
    check("%s sends the stored name" % path, '"file": (stored_name(' in src)

if FAILS:
    sys.exit(1)
print("all passed")
