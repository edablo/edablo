# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/builder_formats.py -- T2264: the builder contract's x-format checks.
#
# Split out of builder_schema.py (900-line cap) along a real seam: each check reads
# ONE stored value and appends a message; none reads the schema, the catalogue or
# anything else in builder_schema. builder_schema._semantic calls FORMATS[name] for
# a property carrying "x-format": name.
#   location  a serialized location WITH lat/lng (a route map's start / end, T2121)
#   hex       a #rrggbb colour (a bar colour, T2264)
#   positive  a number greater than 0 (a bar max, T2264)

import json
import re

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _location_errors(raw, path, out):
    """x-format location: a serialized location the widget can PLACE.

    The route map turns `start` / `end` into a point with parseLocation()
    (utils/locationValue.js) and uses it only when lat AND lng are numbers; an
    address alone is never looked up there, so the map opens on "Set the start
    of the run" (measured on the sandbox, T2121). Structure, not tenant data:
    runs without a catalogue too. Empty stays the structural schema's business."""
    if raw in (None, ""):
        return
    try:
        loc = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        loc = None
    lat = loc.get("lat") if isinstance(loc, dict) else None
    lng = loc.get("lng") if isinstance(loc, dict) else None
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not (num(lat) and num(lng) and abs(lat) <= 90 and abs(lng) <= 180):
        out.append('%s: a location needs coordinates -- JSON text {"address": "...", "lat": <number>, '
                   '"lng": <number>}; an address alone is not looked up and the map shows no start' % path)




def _hex_errors(raw, path, out):
    """x-format hex (T2264): the colour grid hands over #rrggbb and the renderer
    (progressColor.isHexColor) ignores anything else -- a name or #rgb would be a
    setting that silently does nothing. Empty stays the structural schema's."""
    if raw in (None, ""):
        return
    if not (isinstance(raw, str) and _HEX.match(raw)):
        out.append("%s: a colour is a #rrggbb hex (e.g. #22c55e), got %r" % (path, raw))


def _positive_errors(raw, path, out):
    """x-format positive (T2264): a bar max. The renderers use a max only when it
    is a number > 0 (FieldWidget, MiniatureCard) and fall back to 100 otherwise."""
    if raw is None:
        return
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
        out.append("%s: must be a number greater than 0, got %r" % (path, raw))


FORMATS = {"location": _location_errors, "hex": _hex_errors, "positive": _positive_errors}
