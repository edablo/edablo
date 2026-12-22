#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_attachment_cells.py -- regression suite for T799.

A file cell on paper must read like the file cell on screen: pictures for what HAS a
picture (image, PDF/office page 1, DXF drawing), the flattened file names only for what
has none. This locks the cell renderer against the REAL value shapes get_table_data
returns -- a native attachment list and the Lookup/Formula envelope around one -- which
is exactly where T755 was lost (the reader guessed the key instead of copying it).

Pure-python: the resolver is stubbed, so no Baserow, no thumbnail cache, no network.
Self-skips when the import chain is unavailable (CI without backend deps), never red.

    python3 backend/scripts/test_pdf_attachment_cells.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_render as P
    # T1179 S2: patch the module that OWNS `_cell_files_html`, not the hub that
    # re-exports it. pdf_render was split; the attachment renderers moved to
    # pdf_images and resolve `_inline_image` from THAT module's globals, so
    # rebinding it on pdf_render would leave the real resolver in place and this
    # test would try to fetch real files. Same trap as KL-528, third file.
    from backend import pdf_images as PI
except Exception as e:                                  # noqa: BLE001
    skip_import("test_pdf_attachment_cells", e)

# get_table_data shapes, verbatim: a file cell is a LIST of attachment dicts; a lookup
# or formula over one arrives wrapped in {'value': ...}, sometimes listed.
PDF1 = {"name": "aaaa_1111.pdf", "mime_type": "application/pdf", "visible_name": "Oferta 1.pdf"}
PDF2 = {"name": "bbbb_2222.pdf", "mime_type": "application/pdf", "visible_name": "Oferta 2.pdf"}
PNG = {"name": "cccc_3333.png", "mime_type": "image/png", "visible_name": "foto.png"}
# Airtable-synced files reach us with a blank mime -- is_image is then the only signal.
IMG_FLAG = {"name": "dddd_4444.", "mime_type": "", "is_image": True, "visible_name": "foto2.jpg"}
ZIP = {"name": "eeee_5555.zip", "mime_type": "application/zip", "visible_name": "paczka.zip"}

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append(f"{label}: got {got!r}, want {want!r}")
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
    else:
        print(f"  ok   {label}")


def stub_resolver(f):
    """Stands in for _inline_image: everything resolves except the archive."""
    return None if str(f.get("name", "")).endswith(".zip") else "data:image/jpeg;base64,AAA"


_real_inline = PI._inline_image
PI._inline_image = stub_resolver
try:
    print("cell renderer")
    # A document prints CONTAIN in its own box (.cell-doc); an avatar keeps the T731
    # 22x22 cover box (.cell-im). Cover on an A4 page prints the middle of the sheet.
    check("pdf -> doc box", 'class="cell-doc"' in P._cell_files_html([PDF1]), True)
    check("pdf not avatar box", 'class="cell-im"' in P._cell_files_html([PDF1]), False)
    check("image -> avatar box", 'class="cell-im"' in P._cell_files_html([PNG]), True)
    check("is_image flag, blank mime", 'class="cell-im"' in P._cell_files_html([IMG_FLAG]), True)

    # Every file in the cell, not just the first (_unwrap_file stops at [0]).
    many = P._cell_files_html([PDF1, PDF2, PDF1, PDF2, PDF1])
    check("4 thumbs max", many.count("<img"), 4)
    check("overflow badge", '<span class="cell-more">+1</span>' in many, True)

    # Nothing resolvable -> '' so _render_table falls back to the flattened names.
    check("archive -> no picture", P._cell_files_html([ZIP]), "")
    check("empty cell", (P._cell_files_html(None), P._cell_files_html([])), ("", ""))
    # A partially resolvable cell still counts the unresolved file in the badge.
    mixed = P._cell_files_html([PDF1, PDF2, PNG, ZIP, PDF1])
    check("unresolved counted", '<span class="cell-more">+1</span>' in mixed, True)
    # A pictureless file must not BURN a slot (on screen it shows an icon tile, on
    # paper nothing) -- the slots go to files that have a picture, and drawn + badge
    # always adds up to what the cell holds.
    lead_zip = P._cell_files_html([ZIP, PDF1, PDF2, PDF1, PDF2, PDF1])
    check("pictureless first: 4 thumbs", lead_zip.count("<img"), 4)
    check("pictureless first: badge +2", '<span class="cell-more">+2</span>' in lead_zip, True)

    print("value shapes")
    check("native list", len(P._attachment_list([PDF1, PDF2])), 2)
    check("lookup envelope", len(P._attachment_list({"value": [PDF1, PDF2]})), 2)
    check("single dict", len(P._attachment_list(PDF1)), 1)
    check("nested envelope", len(P._attachment_list([{"value": [PDF1]}, {"value": [PDF2]}])), 2)
    check("no files", P._attachment_list({"value": None}), [])

    print("image test mirrors the cell")
    check("mime image/*", P._is_image_file(PNG), True)
    check("is_image flag", P._is_image_file(IMG_FLAG), True)
    check("pdf is not an image", P._is_image_file(PDF1), False)
    check("not a dict", P._is_image_file("x"), False)
finally:
    PI._inline_image = _real_inline

print("per-document state")
# Both halves are per DOCUMENT: a leftover cache would inline another print's pictures,
# a leftover counter would refuse to render for the rest of the process.
P._IMG_CACHE.set({"thumb:x": "data:..."})
P._THUMB_RENDERS.set(P._THUMB_RENDER_LIMIT)
P._reset_doc_images()
check("cache cleared", P._IMG_CACHE.get(), {})
check("render budget cleared", P._THUMB_RENDERS.get(), 0)
check("budget is finite and useful", 0 < P._THUMB_RENDER_LIMIT <= P._PHOTO_LIMIT, True)

print("stylesheet")
# The classes the renderer emits must exist, or the pictures print unstyled (full size).
check("doc class styled", ".cell-doc{" in P._CSS, True)
check("badge class styled", ".cell-more{" in P._CSS, True)
check("doc keeps its ratio", "object-fit:contain" in P._CSS.split(".cell-doc{")[1].split("}")[0], True)

if FAILS:
    print(f"\n{len(FAILS)} FAILURE(S)")
    sys.exit(1)
print("\nall checks passed")
