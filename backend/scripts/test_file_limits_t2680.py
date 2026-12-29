#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2680 -- sizes a file states about itself: the page of a PDF that is drawn as a picture,
and what a copy of a company holds once unpacked.
    python3 backend/scripts/test_file_limits_t2680.py
"""
import json
import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend.scripts.skip_policy import skip_env, skip_import      # noqa: E402

try:
    from backend import image_limits as L, copy_import as ci
    from backend.copy_package import CopyError
except ImportError as e:
    skip_import("test_file_limits_t2680", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  " + repr(detail)[:300]))
    if not cond:
        FAILS.append(name)


def refused(fn):
    try:
        fn()
    except CopyError:
        return True
    return False


def pdf(w, h):
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]>>" % (w, h)]
    out, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 4\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in off)
    return out + b"trailer\n<</Size 4/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x


tmp = tempfile.mkdtemp(prefix="t2680-")


def args(w, h):
    path = os.path.join(tmp, "p.pdf")
    with open(path, "wb") as f:
        f.write(pdf(w, h))
    return L.pdf_page_args(path)


# ── the page of a PDF ────────────────────────────────────────────────────────
if shutil.which("pdfinfo"):
    ok("an A4 page is drawn as before", args(595, 842) == ["-r", "72"], args(595, 842))
    ok("an A0 drawing is drawn as before", args(3370, 2384) == ["-r", "72"], args(3370, 2384))
    ok("a far larger page is scaled down", args(14400, 14400) == ["-scale-to", "3400"], args(14400, 14400))
    ok("an unreadable file gets the fixed size", L.pdf_page_args(os.path.join(tmp, "none")) == ["-scale-to", "3400"])
else:
    skip_env("test_file_limits_t2680", "pdfinfo is not installed")


# ── a copy of a company ──────────────────────────────────────────────────────
def package(rows=b'{"id": 1, "fields": {}}\n'):
    path = os.path.join(tmp, "copy.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"format": 1, "tables": [{"id": 1, "file": "data/1"}]}))
        z.writestr("schema.json", json.dumps({"tables": [{"id": 1, "fields": []}]}))
        z.writestr("data/1.jsonl", rows)
    return path


ok("an ordinary copy opens", list(ci.Package(package()).rows(1)) == [{"id": 1, "fields": {}}])
floor, times, entry = ci.UNPACKED_FLOOR, ci.UNPACKED_TIMES, ci.MAX_ENTRY
ci.UNPACKED_FLOOR, ci.UNPACKED_TIMES = 100_000, 10
ok("a copy that unpacks to far more than its size is refused", refused(lambda: ci.Package(package(b" " * 1_000_000))))
ci.UNPACKED_FLOOR = 2_000_000
ok("a small copy may always unpack to the floor", not refused(lambda: ci.Package(package(b" " * 1_000_000))))
ci.MAX_ENTRY = 1000
ok("a record of any length is not read into memory", refused(lambda: list(ci.Package(package(b" " * 5000)).rows(1))))
ci.UNPACKED_FLOOR, ci.UNPACKED_TIMES, ci.MAX_ENTRY = floor, times, entry

shutil.rmtree(tmp)
print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
