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
