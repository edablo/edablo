#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1933 -- a form field's explicit "leave empty" (defaultMode 'none') must
survive the server's form normalization.

T915 added 'none' on the client (utils/formDefaults.js): it is the one config
that keeps the INFERRED parent-record seed and the filter prefill off a field.
recordlayout_schema._norm_form_field_cfg knew only 'dynamic' and folded every
other mode into "absent" -- on every GET of the forms as well as every save.
The form then reached the client without it, and a second link to the parent
table (northwind fm_zw875, "Kto utworzyl zamowienie") opened pre-filled with the
record the form was opened from.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.recordlayout_schema import (   # noqa: E402
    normalize_record_forms, validate_record_forms,
)

fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (("  -- " + str(detail)) if detail and not cond else ""))
    if not cond:
        fails.append(name)


def form(cfgs):
    widgets = {f"w{i}": {"type": "field", "config": dict(c)} for i, c in enumerate(cfgs)}
    return {"_v": 1, "tableId": 875, "forms": [{
        "formId": "fm_t1933", "name": "T1933",
        "sections": [{"id": "sec1", "body": {"kind": "composer",
                                             "grid": [{"i": k, "x": 0, "y": 0, "w": 12, "h": 4} for k in widgets],
                                             "widgets": widgets}}],
    }]}


def cfg_of(doc, i):
    return doc["forms"][0]["sections"][0]["body"]["widgets"][f"w{i}"]["config"]


src = form([
    {"fieldId": "field_9018", "defaultMode": "none", "required": True},
    {"fieldId": "field_9019", "defaultMode": "none", "dynamicSource": "parentRecord"},
    {"fieldId": "field_9000"},
    {"fieldId": "field_9001", "defaultMode": "dynamic", "dynamicSource": "parentRecord"},
    {"fieldId": "field_9002", "defaultMode": "dynamic", "dynamicSource": "bogus"},
    {"fieldId": "field_9003", "defaultMode": "weird", "defaultValue": "x"},
])
out = normalize_record_forms(copy.deepcopy(src), 875)

T = form([{"fieldId": "field_1", "defaultMode": "dynamic", "dynamicSource": "tomorrow", "locked": True}])
T = normalize_record_forms(T, 875)
check("T2747: tomorrow is kept, also locked", cfg_of(T, 0).get("dynamicSource") == "tomorrow" and cfg_of(T, 0).get("locked") is True and validate_record_forms(T) == [], cfg_of(T, 0))
T = form([{"fieldId": "field_1", "defaultMode": "dynamic", "dynamicSource": "parentField", "parentFieldId": "field_7"}])
c = cfg_of(normalize_record_forms(copy.deepcopy(T), 875), 0)
check("T2742: a value of the parent record is kept", c.get("dynamicSource") == "parentField" and c.get("parentFieldId") == "field_7", c)
check("...and is valid", validate_record_forms(normalize_record_forms(copy.deepcopy(T), 875)) == [])
cfg_of(T, 0)["locked"] = True
check("...but cannot be locked", any("locked" in e for e in validate_record_forms(normalize_record_forms(T, 875))))

c = cfg_of(out, 0)
check("explicit 'none' survives normalization", c.get("defaultMode") == "none", c)
check("...and keeps the rest of the config (required)", c.get("required") is True, c)
c = cfg_of(out, 1)
check("'none' drops a stray dynamicSource", c.get("defaultMode") == "none" and "dynamicSource" not in c, c)
c = cfg_of(out, 2)
check("unconfigured field stays unconfigured", "defaultMode" not in c and "dynamicSource" not in c, c)
c = cfg_of(out, 3)
check("valid dynamic source unchanged", c.get("defaultMode") == "dynamic" and c.get("dynamicSource") == "parentRecord", c)
c = cfg_of(out, 4)
check("unknown dynamic source still collapses to static", "defaultMode" not in c and "dynamicSource" not in c, c)
c = cfg_of(out, 5)
check("unknown mode still collapses to static (value kept)", "defaultMode" not in c and c.get("defaultValue") == "x", c)

again = normalize_record_forms(copy.deepcopy(out), 875)
check("normalization is idempotent for 'none'", cfg_of(again, 0) == cfg_of(out, 0), cfg_of(again, 0))
check("a normalized form with 'none' validates", validate_record_forms(out) == [], validate_record_forms(out))

locked_none = normalize_record_forms(form([{"fieldId": "field_9018", "defaultMode": "none", "locked": True}]), 875)
check("locked + 'none' is refused (a lock needs a source)", any("locked requires" in e for e in validate_record_forms(locked_none)),
      validate_record_forms(locked_none))

print(f"test_form_default_none: {13 - len(fails)} passed, {len(fails)} failed")
sys.exit(1 if fails else 0)
