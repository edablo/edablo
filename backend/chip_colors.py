# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1485: the Python side of frontend/src/utils/chipColors.js -- ONE home.

Why this file exists. The two ratios and the white-mix had been ported by hand
into two backend modules, and one of the copies fell behind: the front raised
chip saturation from 0.6 to 0.72 on 2026-07-30 (a914980e), and for five weeks
every XLSX and every PDF drew chips paler than the screen -- under a comment in
router_export.py that said `== chipColors.js`. Nothing failed; the export just
quietly disagreed with the app, and the reassurance in the comment is what made
it invisible.

So the mirror is now a module rather than a habit, and `check_palette_sync.py`
compares it against the JS by TEXT (no imports, no app config) and refuses a
second definition anywhere in backend/.

Stdlib only, and deliberately importing nothing from this package: both
consumers (router_export for XLSX/PDF chips, pdf_paint for pastel row tints)
must be able to take it without dragging a router, and pdf_paint already
imports router_export, so anything shared had to sit BELOW both.
"""

# Chips: 72% colour + 28% white. Mirrors CHIP_DIM_RATIO in chipColors.js.
CHIP_DIM_RATIO = 0.72

# Row backgrounds from colour rules: far lighter, because a whole row of it sits
# UNDER text. Mirrors ROW_BG_DIM_RATIO in chipColors.js.
ROW_BG_DIM_RATIO = 0.22


def mix_white(hex_str, ratio=CHIP_DIM_RATIO):
    """Port of chipColors.mixWithWhite. Anything that is not #rrggbb comes back
    unchanged -- callers pass Baserow colour names and None as a matter of
    course, and a tint is not worth an exception."""
    c = hex_str or ""
    if not c.startswith("#") or len(c) < 7:
        return c
    try:
        return "#" + "".join(
            "%02x" % int(round(int(c[o:o + 2], 16) * ratio + 255 * (1 - ratio)))
            for o in (1, 3, 5)
        )
    except ValueError:
        # A malformed hex is a colour we cannot mix, not an error worth raising
        # through a render: hand back what we were given and let it paint flat.
        return c
