# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/categorical_colors.py -- T954: the categorical tone on paper.
#
# MIRROR of frontend/src/utils/categoricalColors.js (read its header for why this is
# a mapper and not a migration). check_palette_sync.py holds the two tables equal.
# Apply it to a colour a DESIGNER stored (a rule, a series, a marker), never to an
# option chip: those are Baserow tokens and are drawn untoned on both sides.

BRAND = '#f47c20'

TONED = {
    '#ef4444': '#d54545',  # red
    '#f97316': '#d26b23',  # orange
    '#f59e0b': '#c38824',  # amber
    '#eab308': '#b89320',  # yellow
    '#84cc16': '#71a128',  # lime
    '#22c55e': '#309d58',  # green
    '#10b981': '#208f6a',  # emerald
    '#14b8a6': '#238f83',  # teal
    '#06b6d4': '#1c91a4',  # cyan
    '#0ea5e9': '#258bb8',  # sky
    '#3b82f6': '#3d79db',  # blue
    '#6366f1': '#6063da',  # indigo
    '#8b5cf6': '#825adf',  # violet
    '#a855f7': '#9b54df',  # purple
    '#d946ef': '#c346d5',  # fuchsia
    '#ec4899': '#d3488c',  # pink
    '#f43f5e': '#d9405b',  # rose
    '#64748b': '#5e6878',  # slate
    '#6b7280': '#626670',  # gray
    '#78716c': '#696561',  # stone
}

# SERIES_COLORS, same order as the screen.
SERIES = [BRAND, '#3d79db', '#208f6a', '#9b54df', '#d54545', '#238f83',
          '#d3488c', '#b89320', '#258bb8', '#71a128', '#d26b23', '#825adf']


def categorical_tone(hexcol):
    """The colour to draw for a stored #rrggbb; anything else comes back unchanged."""
    return TONED.get(hexcol.lower(), hexcol) if isinstance(hexcol, str) else hexcol
