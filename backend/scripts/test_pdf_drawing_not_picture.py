#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2536: a DXF with the type image/vnd.dxf is not printed as a picture."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.pdf_images import _is_image_file

dxf = {"name": "x", "visible_name": "plate.dxf", "mime_type": "image/vnd.dxf"}
png = {"name": "y", "visible_name": "photo.png", "mime_type": "image/png"}
bad = [t for t, v in (("a DXF", _is_image_file(dxf)), ("a PNG", not _is_image_file(png))) if v]
print("FAIL " + ", ".join(bad) if bad else "PASS a drawing is no picture in the PDF")
sys.exit(1 if bad else 0)
