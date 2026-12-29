# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/image_limits.py -- how many pixels this host is willing to decode.
#
# T1340 (audit 2026-09-02, section 5): the number lived as a private constant in
# router_thumbnail.py, so the PRINT path did not have it. pdf_images._shrink_image
# relied on Pillow's own DecompressionBombError instead, which trips at twice
# MAX_IMAGE_PIXELS (~178 Mpx) -- so a 150-Mpx PNG sitting in an attachment field
# decoded to roughly 600 MB of RSS inside the FastAPI process the moment somebody
# pressed Print. Same file, same host, two different ceilings depending on which
# feature happened to open it.
#
# A leaf module rather than an import from the router, because the import direction
# in this backend is strictly leaf-ward (see the note at the top of baserow_client.py)
# and pdf_images is a leaf. One constant, two readers, no second literal: raising
# THUMB_MAX_DECODE_PIXELS now moves the print ceiling with the thumbnail one, which
# is the property that was missing.
#
# The env var keeps its original name on purpose. It is already documented and may
# already be set on a host; renaming it to look tidier here would silently restore
# the default on exactly the machine that had a reason to change it.

import os
import re
import subprocess

MAX_DECODE_PIXELS = int(os.environ.get("THUMB_MAX_DECODE_PIXELS", str(40_000_000)))

# T2695: the decoders a stored or uploaded file may reach. Without a list Pillow tries all of
# them, and some unpack the picture already while opening it, before any size is asked.
_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF", "AVIF")
_ICON_BYTES = 64 * 1024      # an icon this small cannot unpack to much


def decode_formats(data):
    """The `formats=` argument of Image.open for these bytes."""
    from PIL import Image
    Image.init()
    wanted = _FORMATS + (("ICO",) if len(data) <= _ICON_BYTES else ())
    return tuple(f for f in wanted if f in Image.OPEN)


# T2680: a PDF page is drawn at 72 dpi, so its bitmap grows with the page size the file states.
# Up to this long side (A0 is 3370 points) that stays; a larger page is scaled down to it.
_PDF_LONG_SIDE = 3400
_MEDIA_BOX = re.compile(rb"MediaBox:\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)")


def pdf_page_args(path):
    """The size arguments of pdftoppm for page 1 of this file. A size that cannot be read
    counts as large: then the picture has the fixed long side."""
    try:
        said = subprocess.run(["pdfinfo", "-box", "-f", "1", "-l", "1", path],
                              capture_output=True, timeout=30).stdout
        x0, y0, x1, y1 = (float(v) for v in _MEDIA_BOX.search(said).groups())
        if max(abs(x1 - x0), abs(y1 - y0)) <= _PDF_LONG_SIDE:
            return ["-r", "72"]
    except (OSError, subprocess.TimeoutExpired, AttributeError, ValueError):
        pass   # silent-ok: the fixed size below is safe for any page
    return ["-scale-to", str(_PDF_LONG_SIDE)]
