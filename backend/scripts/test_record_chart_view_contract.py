#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_record_chart_view_contract.py -- T2169 S7: the AI contract
of a chart view (the Progress bar) inside a linked widget on a RECORD CARD.
    python3 backend/scripts/test_record_chart_view_contract.py

S7 (e337518af) let record_widget.json's linked envelope take views[].type 'chart'
(x-extraViews -> fragments/view_chart.json). Its proof was a one-off run of
validate_strict on a copy of the northwind draft; this file keeps it. The fixture is the
sandbox card rl_t2169 (table 1447, widgets w_t2169prog / w_t2169bar) as the
connector hands it to the AI: the internal keys (userFilter, visibleFields,
enabledTypes, _gridRes, _rev) are already cut, as edablo_pages does.

  1. the card with a progress bar (thickness, hideWhenEmpty, statJump) and a bar
     chart passes;
  2. an unknown status role, an unknown thickness and a non-boolean hideWhenEmpty
     are each refused with a message that names the key and the allowed values;
  3. a PAGE widget still cannot carry a chart view (the chart stays a standalone
     widget there -- the extra view type is the linked envelope's only).
"""
import copy, json, os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.builder_schema import validate_strict
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_record_chart_view_contract", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def linked(view_id, title, tc):
    return {"type": "linked", "config": {
        "fieldId": "field_17484", "title": title, "titleMode": "visible", "descriptionMode": "off",
        "defaultViewType": "chart", "displayMode": view_id,
        "envelope": {"_v": 2, "type": "data",
                     "shared": {"databaseId": "baserow", "tableId": 1446,
                                "developerFilter": {"logicalOperator": "and", "conditions": []}, "permissions": {}},
                     "views": [{"viewId": view_id, "name": title, "type": "chart", "sort": [], "group": [], "typeConfig": tc}],
                     "viewAccess": {"defaultViewId": view_id, "allowUserSwitch": False}}}}


PROGRESS = {"chartType": "progress", "legend": "bottom", "x": {"fieldId": "17478", "sort": "options", "order": "asc"},
            "group": None, "y": {"agg": "count"}, "hideWhenEmpty": True,
            "statJump": {"enabled": True, "pageId": "x_t2151par"},
            "progress": {"label": "count", "thickness": "thin", "roles": {"Zrealizowane": "done", "Anulowane": "skip"}}}
BAR = {"chartType": "bar", "x": {"fieldId": "17478"}, "group": None, "y": {"agg": "count"}}
CARD = {"_v": 1, "tableId": 1447, "layouts": [{
    "layoutId": "rl_t2169", "name": "T2169 card", "default": True,
    "sections": [{"id": "sec_root",
                  "header": {"visible": False, "title": "", "frameStyle": "none", "bgColor": "none", "buttons": [], "print": True},
                  "body": {"kind": "composer",
                           "grid": [{"i": "w_t2169prog", "x": 0, "y": 0, "w": 12, "h": 6},
                                    {"i": "w_t2169bar", "x": 12, "y": 0, "w": 12, "h": 10}],
                           "widgets": {"w_t2169prog": linked("v_w_t2169prog", "Purchases", PROGRESS),
                                       "w_t2169bar": linked("v_w_t2169bar", "Orders by status", BAR)}}}],
    "headerGrid": [], "headerWidgets": {}}]}


def tc_of(card):
    return card["layouts"][0]["sections"][0]["body"]["widgets"]["w_t2169prog"]["config"]["envelope"]["views"][0]["typeConfig"]


print("== 1. the card passes ==")
r = validate_strict("record_layout", CARD)
ok("progress bar + bar chart on a record card: ok", r["ok"], r["errors"])
for name in ("thin", "medium", "thick"):
    c = copy.deepcopy(CARD); tc_of(c)["progress"]["thickness"] = name
    ok("thickness %s accepted" % name, validate_strict("record_layout", c)["ok"])

print("\n== 2. what the AI must not write ==")
def refused(mutate, needle):
    c = copy.deepcopy(CARD); mutate(tc_of(c))
    errs = validate_strict("record_layout", c)["errors"]
    return any(needle in e for e in errs), errs
hit, errs = refused(lambda t: t["progress"]["roles"].__setitem__("Zrealizowane", "finished"),
                    "'finished' is not one of ['done', 'total', 'skip']")
ok("unknown role refused, allowed roles named", hit, errs)
hit, errs = refused(lambda t: t["progress"].__setitem__("thickness", "huge"),
                    "'huge' is not one of ['thin', 'medium', 'thick']")
ok("unknown thickness refused, allowed values named", hit, errs)
hit, errs = refused(lambda t: t.__setitem__("hideWhenEmpty", "yes"), "hideWhenEmpty: expected boolean")
ok("hideWhenEmpty must be a boolean", hit, errs)
hit, errs = refused(lambda t: t.__setitem__("inventedKey", 1), "inventedKey")
ok("an invented typeConfig key is refused, not ignored", hit, errs)

print("\n== 3. a page widget gains nothing ==")
page = json.load(open(os.path.join(_ROOT, "backend/schemas/samples/page.json"), encoding="utf-8"))["config"]
r0 = validate_strict("page", page)
ok("page sample passes as-is (control)", r0["ok"], r0["errors"][:3])
data_w = next(w for v in page["views"] for s_ in v["sections"] for w in s_["body"]["layout"] if w.get("type") == "data")
data_w["views"].append({"viewId": "v_t2169s7", "name": "Bar", "type": "chart", "sort": [], "group": [], "typeConfig": PROGRESS})
r = validate_strict("page", page)
ok("chart view on a page data widget is refused", not r["ok"] and any("chart" in e for e in r["errors"]), r["errors"][:3])

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
