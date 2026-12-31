#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2176 -- a create-mode public form starts each input on the default the OWNER
set, so the visitor sees it and the submit carries it into the row.

The bug: every editable input was handed over with value None, and the submit
sent the empty inputs back as explicit nulls -- so neither the form widget's
default nor the field's own default (Baserow native / panel field_meta) reached
the row. Precedence mirrors utils/formDefaults.js: widget default first, field
default under it, the designer's explicit "None" suppresses both.
"""
import os
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.public_form_defaults import (_create_default, _field_default, _native_default)   # noqa: E402
from backend.router_public_form import _create_projection_payload, _merge_locks   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + (f'  [{extra}]' if extra is not None else ''))


TXT = {"id": 1, "name": "Title", "type": "text", "text_default": "Hello"}
NUM = {"id": 2, "name": "Qty", "type": "number", "number_default": "5"}
BOOL = {"id": 3, "name": "Ok", "type": "boolean", "boolean_default": True}
SS = {"id": 4, "name": "Status", "type": "single_select", "single_select_default": 11,
      "select_options": [{"id": 10, "value": "New"}, {"id": 11, "value": "Open"}]}
MS = {"id": 5, "name": "Tags", "type": "multiple_select", "multiple_select_default": [10, 99],
      "select_options": [{"id": 10, "value": "A"}, {"id": 11, "value": "B"}]}
RATE = {"id": 6, "name": "Stars", "type": "rating"}
PLAIN = {"id": 7, "name": "Note", "type": "long_text"}
FM = {"field_6": {"defaultValue": {"kind": "rating", "value": 3}}}

# ── field-level defaults ─────────────────────────────────────────────────────
check('native text default', _native_default(TXT) == "Hello")
check('native number default', _native_default(NUM) == "5")
check('number default read at the field decimal places, not full precision',
      _native_default({**NUM, "number_default": "7.00000000000000000000", "number_decimal_places": 0}) == "7")
check('...and keeps declared decimals',
      _native_default({**NUM, "number_default": "2.50000000", "number_decimal_places": 2}) == "2.50")
check('native boolean default True', _native_default(BOOL) is True)
check('native boolean False is no default', _native_default({**BOOL, "boolean_default": False}) is None)
check('single select id -> option VALUE', _native_default(SS) == "Open")
check('multi select ids -> values, unknown id dropped', _native_default(MS) == ["A"])
check('field_meta default (rating)', _field_default(RATE, FM) == 3)
check('no default anywhere -> None', _field_default(PLAIN, FM) is None)

# ── form widget default wins over the field default ──────────────────────────
check('static widget default wins', _create_default(TXT, {"defaultValue": "From form"}, {}) == "From form")
check('empty widget default falls back to field default', _create_default(TXT, {"defaultValue": ""}, {}) == "Hello")
check('no widget cfg -> field default', _create_default(TXT, None, {}) == "Hello")
check('explicit None suppresses the field default too', _create_default(TXT, {"defaultMode": "none"}, {}) is None)
d = _create_default({"id": 8, "name": "D", "type": "date"}, {"defaultMode": "dynamic", "dynamicSource": "today"}, {})
check('dynamic today -> ISO date', isinstance(d, str) and len(d) == 10 and d[4] == "-", d)
n = _create_default({"id": 8, "name": "D", "type": "date"}, {"defaultMode": "dynamic", "dynamicSource": "tomorrow"}, {})
check('dynamic tomorrow -> the day after today', date.fromisoformat(n) - date.fromisoformat(d) == timedelta(days=1), (d, n))
check('currentUser resolves to nothing on the anonymous channel -> field default',
      _create_default(TXT, {"defaultMode": "dynamic", "dynamicSource": "currentUser"}, {}) == "Hello")

# ── the projection hands the default to the input ────────────────────────────
proj = {"locked": [], "editable": ["Title", "Note"], "required": set(),
        "editable_cfg": {"Title": {"defaultValue": "Seeded"}, "Note": {}}}
ctx, edit = _create_projection_payload({"Title": TXT, "Note": PLAIN}, proj, {})
vals = {f["name"]: f.get("value") for f in edit}
check('projection seeds the editable input with its default', vals.get("Title") == "Seeded", vals)
check('a field without any default stays empty', vals.get("Note") is None, vals)
ctx, edit = _create_projection_payload({"Title": TXT}, {**proj, "editable": ["Title"], "editable_cfg": {}}, None)
check('projection without editable_cfg / fm still works (field default)', edit[0].get("value") == "Hello", edit)

# ── T2479: a locked field with a value stays off the public page ────────────
lock_by = {"Source": PLAIN | {"name": "Source"}, "Project": PLAIN | {"name": "Project"},
           "Title": TXT}
lock_proj = {"locked": [("Source", {"locked": True, "defaultValue": "Web form"}),
                        ("Project", {"locked": True, "defaultValue": "P-1", "showLocked": True})],
             "editable": ["Title"], "required": set(), "editable_cfg": {}}
ctx, edit = _create_projection_payload(lock_by, lock_proj, {})
check('locked field with a default is not shown', "Source" not in [c["name"] for c in ctx], ctx)
check('...unless the designer asks to show it', [c["name"] for c in ctx] == ["Project"], ctx)
check('...and its value is still written on submit',
      _merge_locks(lock_proj, {"Title": "x"}).get("Source") == "Web form")

print(f"{PASS} passed / {len(FAIL)} failed")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
