#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1418 regression: an attachment may never be served as a document that runs
# script on the panel's own origin.
#
# The bug this pins was not a missing check but a MISPLACED TRUST: both the
# stored type (`upload.content_type`) and the served type (`?mime_type=`) came
# from the client, and `inline=true` then asked the browser to render it. So
# the cases below are written as the attacker writes them -- a claim about
# bytes -- and assert on what leaves the process, not on how it got there.
#
# The control cases matter as much as the attacks: `inline` exists so PDFs open
# in the browser instead of downloading, and the raw-bytes thumbnail fallback
# exists so a raster PIL cannot decode still renders. A fix that broke either
# would pass an attack-only test. Auto-discovered by edablo-build-ok.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.router_files import _safe_serving, _stored_mime      # noqa: E402
from backend.router_thumbnail import _safe_raw_media              # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


# --- /api/file: the type the client asks for never becomes a document -------
for claimed in ("text/html", "text/html; charset=utf-8", "image/svg+xml",
                "application/xhtml+xml", "text/xml", "application/xml",
                "application/javascript", "text/javascript",
                "application/ecmascript", "APPLICATION/JAVASCRIPT"):
    ct, inline = _safe_serving(claimed, True)
    check(f"/api/file refuses to render {claimed!r}",
          ct == "application/octet-stream" and inline is False)

# A type nobody has thought of yet is refused too -- allow-list, not deny-list.
ct, inline = _safe_serving("application/x-shockwave-flash", True)
check("/api/file: unknown type -> opaque download",
      ct == "application/octet-stream" and inline is False)

# CONTROL: the working feature the fix must not break.
check("/api/file: PDF still opens inline",
      _safe_serving("application/pdf", True) == ("application/pdf", True))
check("/api/file: PDF asked as download stays a download",
      _safe_serving("application/pdf", False) == ("application/pdf", False))
for ok in ("image/png", "image/jpeg", "image/gif", "image/webp",
           "video/mp4", "audio/mpeg"):
    check(f"/api/file: {ok} still renders inline",
          _safe_serving(ok, True) == (ok, True))
check("/api/file: charset parameter does not smuggle a type past equality",
      _safe_serving("application/pdf; charset=binary", True)[0] == "application/pdf")

# --- upload: magic bytes outrank the claim ---------------------------------
check("upload: PNG bytes claimed as text/html are stored as PNG",
      _stored_mime(b"\x89PNG\r\n\x1a\n" + b"rest", "text/html") == "image/png")
check("upload: JPEG bytes claimed as HTML are stored as JPEG",
      _stored_mime(b"\xff\xd8\xff\xe0" + b"rest", "text/html") == "image/jpeg")
check("upload: PDF bytes win over a lying claim",
      _stored_mime(b"%PDF-1.7 rest", "image/svg+xml") == "application/pdf")
check("upload: WEBP signature outranks the claim",
      _stored_mime(b"RIFF" + b"\x00\x00\x00\x00" + b"WEBPVP8 ", "text/html") == "image/webp")
check("upload: HTML claimed as HTML is stored nameless",
      _stored_mime(b"<html><script>alert(1)</script>", "text/html")
      == "application/octet-stream")
check("upload: SVG claim is refused a name",
      _stored_mime(b"<svg xmlns='http://www.w3.org/2000/svg'>", "image/svg+xml")
      == "application/octet-stream")
# CONTROL: types with no signature here must survive -- CAD/STEP uploads are
# recognised downstream by extension, and clobbering them would break DXF.
check("upload: DXF claim survives untouched",
      _stored_mime(b"0\nSECTION\n2\nHEADER\n", "image/vnd.dxf") == "image/vnd.dxf")
check("upload: empty claim falls back to octet-stream",
      _stored_mime(b"\x00\x01\x02", "") == "application/octet-stream")

# --- thumbnail raw fallback: provenance, not value -------------------------
check("thumbnail: caller-supplied text/html is clamped",
      _safe_raw_media("text/html") == "application/octet-stream")
check("thumbnail: caller-supplied svg is clamped (the one scriptable image)",
      _safe_raw_media("image/svg+xml") == "application/octet-stream")
check("thumbnail: 'image/svg' without the +xml suffix is clamped too",
      _safe_raw_media("image/svg") == "application/octet-stream")
# CONTROL: the fallback's reason for existing.
for raster in ("image/png", "image/jpeg", "image/heic", "image/avif", "image/tiff"):
    check(f"thumbnail: {raster} still served from the raw fallback",
          _safe_raw_media(raster) == raster)
check("thumbnail: parameters stripped before the decision",
      _safe_raw_media("image/png; charset=binary") == "image/png")

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all T1418 serving-type assertions passed")
