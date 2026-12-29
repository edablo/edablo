# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/location_value.py — T829 S4: Location field value helpers (backend).
#
# Twin of frontend/src/utils/locationValue.js (parseLocation / locationText).
# The rule necessarily lives in two languages, so BOTH copies point at each
# other -- same arrangement as router_export._flatten_cell and its frontend
# mirror (see INSTRUKCJA.md Key learnings on twin dictionaries).
#
# STRICT on purpose. A Location cell stores one plain string, and any text
# column can hold JSON that has nothing to do with a location, so a value only
# counts as a location when:
#   * it parses as a JSON object,
#   * every key is one of {address, lat, lng, src},
#   * and it carries an address OR a numeric lat+lng pair in range.
# Anything else returns None and the caller keeps the raw string, so exports
# never rewrite a value they merely failed to understand.

import json

_KEYS = {"address", "lat", "lng", "src"}


def _num(v, limit):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= limit


def location_text(raw):
    """Location cell -> human text (address, else "lat, lng"). None = not a location."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s.startswith("{"):
        return None
    try:
        obj = json.loads(s)
    except (ValueError, TypeError, RecursionError):   # T2718: deep nesting is just text
        return None
    if not isinstance(obj, dict) or not obj or not set(obj.keys()) <= _KEYS:
        return None
    addr = obj.get("address")
    if isinstance(addr, str) and addr.strip():
        return addr.strip()
    lat, lng = obj.get("lat"), obj.get("lng")
    if _num(lat, 90) and _num(lng, 180):
        return "{}, {}".format(lat, lng)
    return None
