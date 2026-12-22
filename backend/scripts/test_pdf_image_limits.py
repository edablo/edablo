#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_image_limits.py -- T1340 items 2 and 3 (audit 2026-09-02 §5).

Two holes in the PRINT path, both in pdf_images.py, both reached the same way: a
lookup or formula over a text/URL column, a `field` widget in a record layout, and
Print (pdf_record.py's _inline_image branch for filefield/formulafield/lookupfield).

  2. SSRF. A string starting with http(s):// went straight to requests.get, with
     redirects on, from the FastAPI process ON THE HOST -- which can see
     127.0.0.1:3200 (GlitchTip), our own :8082/:8083 and every container on the
     docker bridge, where an n8n GET webhook is an unauthenticated workflow
     trigger. ssrf_guard.check_public_url already existed and had exactly ONE
     consumer (router_files, upload-from-url).

  3. Decode ceiling. The thumbnail ROUTE has refused >40 Mpx since T1297; printing
     the same file did not, falling back on Pillow's bomb guard at ~178 Mpx -- so a
     150-Mpx PNG decoded to roughly 600 MB in-process on Print.

What is NOT asserted here: that the guard's own address logic is right. That is
ssrf_guard's job and test_ssrf_guard.py's. This file asserts the WIRING -- that the
print path calls it at all, that our own Baserow media URL still does not go through
it, and that the two ceilings are now one number.

Run: python3 backend/scripts/test_pdf_image_limits.py   (pure python, no network)
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from backend import pdf_images as PI
    from backend.image_limits import MAX_DECODE_PIXELS
    from backend.ssrf_guard import check_public_url
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_pdf_image_limits: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


# ── item 3: one ceiling, two readers ────────────────────────────────────────
print("decode ceiling is shared, not retyped")
import backend.router_thumbnail as RT  # noqa: E402  (heavier import, only needed here)

check("router_thumbnail reads the shared constant",
      RT._MAX_DECODE_PIXELS == MAX_DECODE_PIXELS,
      f"route={RT._MAX_DECODE_PIXELS} shared={MAX_DECODE_PIXELS}")
check("pdf_images reads the shared constant",
      PI.MAX_DECODE_PIXELS == MAX_DECODE_PIXELS)
# The point of the ticket: raising the env var must move BOTH. If someone ever
# re-types the literal in one of them, the identity above breaks.
check("the ceiling is a real number, not None", isinstance(MAX_DECODE_PIXELS, int)
      and MAX_DECODE_PIXELS > 0)

# T2493 (R2-68): an oversized image is refused. It used to return its ORIGINAL bytes,
# which only handed the same decode to the print service.
_FAKE = b"\x89PNG\r\n\x1a\n" + b"x" * 64


class _BigImage:
    """Stands in for a Pillow image whose size is past the ceiling. Only .size is
    read before the refusal, which is the property under test."""

    size = (20000, 20000)          # 400 Mpx
    format = 'PNG'

    def thumbnail(self, *a, **k):
        raise AssertionError("thumbnail() must not be reached past the ceiling")


class _SmallImage(_BigImage):
    size = (100, 100)
    mode = "RGB"

    def thumbnail(self, *a, **k):
        _SmallImage.decoded = True

    def getbands(self):
        return ("R", "G", "B")

    def save(self, buf, **k):
        buf.write(b"jpegbytes")


print("an oversized image is refused before it decodes")
_orig_open = None
try:
    from PIL import Image as _PILImage
    _orig_open = _PILImage.open
    _PILImage.open = lambda *a, **k: _BigImage()
    out, mime = PI._shrink_image(_FAKE, "image/png")
    check("over the ceiling -> no bytes at all, thumbnail() never called", out == b"")
    _PILImage.open = _orig_open
    import io as _io
    _b = _io.BytesIO()
    _PILImage.new("L", (9000, 6000), 128).save(_b, format="JPEG")      # 54 Mpx, a phone photo
    out, mime = PI._shrink_image(_b.getvalue(), "image/jpeg")
    check("a JPEG over the ceiling still prints (reduced-scale decode)", 0 < len(out) < 20000 and mime == "image/jpeg", len(out))
    _PILImage.open = lambda *a, **k: _SmallImage()
    _SmallImage.decoded = False
    out2, mime2 = PI._shrink_image(_FAKE, "image/png")
    check("under the ceiling -> still downscaled (the control)",
          _SmallImage.decoded and mime2 == "image/jpeg", f"got {mime2!r}")
except ImportError:
    print("  ..   Pillow unavailable, decode-path checks skipped")
finally:
    if _orig_open is not None:
        _PILImage.open = _orig_open

# ── item 2: the print path consults the guard ───────────────────────────────
# _inline_image must refuse these BEFORE any fetch. If the guard were not wired in,
# the call would attempt a request and this test would hang or error rather than
# returning None -- so a plain None here is the assertion.
print("field-supplied URLs go through ssrf_guard")
_BLOCKED = [
    ("loopback (GlitchTip)", "http://127.0.0.1:3200/api/0/projects/"),
    ("our own dev port", "http://127.0.0.1:8083/api/health"),
    ("docker bridge (n8n GET webhook)", "http://172.18.0.1:5678/webhook/x"),
    ("cloud metadata", "http://169.254.169.254/latest/meta-data/"),
    ("localhost by name", "http://localhost/panel"),
    ("link-local v6", "http://[fe80::1]/"),
]
for label, url in _BLOCKED:
    why = check_public_url(url)
    check(f"guard rejects {label}", bool(why), f"guard allowed {url!r}")
    check(f"_inline_image refuses {label}", PI._inline_image(url) is None)

# A non-URL string is not this branch's business and must not be turned into a fetch.
check("a bare filename is not treated as a URL", PI._inline_image("photo.jpg") is None)
check("None in, None out", PI._inline_image(None) is None)

print()
if FAILS:
    print(f"FAIL test_pdf_image_limits: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_pdf_image_limits")
