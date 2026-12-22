#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_layout_silent_widget_loss.py -- T1666

A record-layout write carrying a widget type the server does not know used to
answer {"ok": true, "rev": N}, echo the layout back, and DELETE that widget from
draft and live. No error, no 422, nothing in the log. Measured 2026-09-12: the
same widget lost twice, a success both times, and the cause found only by reading
the saved JSON off disk rather than the API's answer.

Mechanism: normalize_record_layouts() runs BEFORE validate_record_layouts(), so
the validator's own "unknown type" error is unreachable on that path.

⚠ WHAT THIS FILE ALSO GUARDS, and the reason it is not just one assertion: the
OBVIOUS repair is unsafe and was measured to be so. Running the whole validator
before normalisation -- the order router_pageconfig already uses -- rejects a
layout created WITHOUT a layoutId, because normalisation is what assigns one.
That would trade a silent drop for a false rejection of a legitimate write. So
the check is narrow by design, and the last test here is what keeps it narrow.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.recordlayout_schema import (  # noqa: E402
    RECORD_WIDGET_TYPES, dropped_widgets, normalize_record_layouts, malformed_widget_buckets,
    validate_record_layouts,
)

P, F = 0, 0


def ok(label, cond, detail=None):
    global P, F
    if cond:
        P += 1
        print("ok    " + label)
    else:
        F += 1
        print("FAIL  " + label + ("  -- " + json.dumps(detail, default=str)[:220] if detail is not None else ""))


def layout(widgets, layout_id="rl_x"):
    return {"layouts": [{"layoutId": layout_id, "name": "L", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "composer", "grid": [], "widgets": widgets}}]}]}


KNOWN = sorted(RECORD_WIDGET_TYPES - {"section_header"})[0]

# ── the defect itself: SHAPE, not type ──────────────────────────────────────
# ⚠ The first version of this file asserted the wrong thing, and the correction is
# the point. Measured against the live server:
#     widgets = {"w1": {"type": "zzz"}}   -> HTTP 422, named.   LOUD.
#     widgets = [ {"type": "field"} ]     -> {"ok": true}.      SILENT.
# An unknown TYPE survives normalisation, so the validator still sees it. A
# malformed SHAPE is replaced with {} and then validates perfectly clean.
found = malformed_widget_buckets(layout([{"type": KNOWN}]))
ok("a `widgets` sent as a LIST is seen in the raw body", len(found) == 1 and found[0][1] == "list", found)
ok("...and it is named with WHERE and WHAT it got, not counted",
   found and "rl_x" in found[0][0] and "sections[0]" in found[0][0], found)

listed = layout([{"type": KNOWN}])
norm = normalize_record_layouts(json.loads(json.dumps(listed)), 1)
ok("normalisation replaces it with {} -- which is WHY validate-after-normalise is silent",
   validate_record_layouts(norm) == [], validate_record_layouts(norm))
ok("...while the validator DOES object when it sees the raw shape, so the check is"
   " about ORDER, not about a missing rule",
   len(validate_record_layouts(listed)) > 0, validate_record_layouts(listed))

# The case that is NOT this defect, asserted so nobody "fixes" it twice.
unknown = layout({"w1": {"type": "zzz_not_a_type"}})
ok("an unknown TYPE survives normalisation and is caught by the validator -- loud, not silent",
   len(validate_record_layouts(normalize_record_layouts(json.loads(json.dumps(unknown)), 1))) > 0)
ok("...so it is NOT reported by this check", malformed_widget_buckets(unknown) == [])

# ── the positive control: nothing changes for a correct layout ───────────────
good = layout({"w1": {"type": KNOWN}})
ok("a well-formed layout is not flagged", malformed_widget_buckets(good) == [], malformed_widget_buckets(good))
ok("...and normalisation drops nothing from it",
   dropped_widgets(good, normalize_record_layouts(json.loads(json.dumps(good)), 1)) == [])

# ── what (c) reports ────────────────────────────────────────────────────────
d = dropped_widgets(layout({"w1": {"type": "gone"}}), layout({}))
ok("a dropped widget is reported with its id AND its type",
   len(d) == 1 and d[0]["widgetId"] == "w1" and d[0]["type"] == "gone", d)

# ── the narrowness, which is the part that must not rot ─────────────────────
ok("a layout with NO layoutId is not flagged -- normalisation assigns one, and "
   "rejecting it would be a false refusal of a legitimate write",
   malformed_widget_buckets({"layouts": [{"name": "New", "sections": []}]}) == [])
ok("...while the full validator DOES reject it, which is why this check is narrow",
   len(validate_record_layouts({"layouts": [{"name": "New", "sections": []}]})) > 0)
ok("a non-dict body does not throw", malformed_widget_buckets("nonsense") == [])
ok("a body with no `widgets` key at all is not flagged",
   malformed_widget_buckets({"layouts": [{"layoutId": "rl_x", "sections": [{"id": "s", "body": {}}]}]}) == [])

print("\n%d passed, %d failed" % (P, F))
sys.exit(1 if F else 0)
