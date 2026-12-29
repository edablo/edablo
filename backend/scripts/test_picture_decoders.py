#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2695 -- which decoders an uploaded picture reaches.
    python3 backend/scripts/test_picture_decoders.py
"""
import io
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from PIL import Image
    from backend import image_limits as IL, router_auth as RA
except ImportError as e:
    skip_import("test_picture_decoders", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


def picture(fmt):
    out = io.BytesIO()
    Image.new("RGB", (32, 32)).save(out, fmt)
    return out.getvalue()


def icon(png):
    return (struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22) + png)


def opens(data):
    try:
        with Image.open(io.BytesIO(data), formats=IL.decode_formats(data)) as im:
            return im.format
    except OSError:
        return ""


for fmt in ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF"):
    ok("%s opens" % fmt, opens(picture(fmt)) == fmt)
ok("a small icon opens", opens(picture("ICO")) == "ICO")
ok("a big icon file does not", opens(icon(picture("PNG")) + b"\0" * 70_000) == "")
ok("an avatar of each allowed kind", all(RA._avatar_type(picture(f)) for f in ("PNG", "JPEG", "GIF", "WEBP")))
ok("an icon is no avatar", RA._avatar_type(picture("ICO")) == "")

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
