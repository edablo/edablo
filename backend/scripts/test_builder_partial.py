#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2224 (AI Builder): elements outside the contract no longer block a save, and one
section / one page widget can be read and saved alone.

  1. CONTRACT. A linked record widget takes the view types the editor offers it
     (viewTypes.LINKED_EXTRA_VIEW_TYPES: chart, pivot, master_detail) -- the northwind
     card 859 case: a pivot view used to make the whole card `blocking`.
  2. PRESERVED. A view type the contract does not know is frozen on read into a
     {"$preserved": hash} marker (blocking empty), the marker passes validation,
     restore() puts the stored original back, and project -> restore -> graft is
     byte-identical to the stored config (minus the root _rev, which the write layer
     stamps). An unknown hash is reported, a marker's other keys are ignored.
  3. PARTIAL. splice() replaces a section by id, inserts a new one after a named
     sibling, removes one; a page widget is replaced or added to a named section.
     Everything outside the element is untouched. proposal._partial_errors keeps only
     the errors under the changed element.
  4. ROUTE. expand_partial (proposal_expand) turns a partial op into the whole op
     it abbreviates, pins baseRev to the stored revision, and refuses an unknown
     section with a reason; the fragment read returns one section.
  5. NEGATIVE CONTROL. With freezing disabled the fixture is blocking again.

Pure stdlib + FastAPI import, no database. Run: python3 backend/scripts/test_builder_partial.py
"""
import asyncio
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_partial as bp   # noqa: E402
from backend import builder_schema as b     # noqa: E402
from backend import proposal                # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)
        if detail is not None:
            print("      " + str(detail)[:600])


def header(title, extra=None):
    h = {"visible": True, "title": title, "frameStyle": "none", "bgColor": "none",
         "buttons": [], "print": True}
    h.update(extra or {})
    return h


def linked(views):
    return {"type": "linked", "config": {
        "fieldId": "field_8628", "defaultViewType": views[0]["type"],
        "envelope": {"_v": 2, "type": "data",
                     "shared": {"databaseId": "baserow", "tableId": 868,
                                "developerFilter": {"logicalOperator": "and", "conditions": [
                                    {"id": "c1", "type": "condition", "field": "field_8873",
                                     "fieldUidt": "Date", "operator": "date_is_after",
                                     "value": "one_year_ago", "_fieldLabel": "Data"}]}},
                     "views": views}}}


PIVOT_VIEW = {"viewId": "v_piv", "name": "Pivot", "type": "pivot", "userFilter": {},
              "visibleFields": [], "sort": [], "group": [],
              "typeConfig": {"rows": {"fieldId": "field_9129", "fieldLabel": "Rok-Miesiac",
                                      "group": None, "filter": None},
                             "metrics": [{"_id": "m1", "label": "Razem", "agg": "sum",
                                          "fieldId": "field_9131", "fieldLabel": "Czas"}]}}
ODD_VIEW = {"viewId": "v_odd", "name": "Gantt", "type": "gantt_t2224", "typeConfig": {"lanes": 3}}


def card():
    secs = [
        {"id": "sec_a", "header": header("A"), "body": {"kind": "composer", "grid": [], "widgets": {}}},
        {"id": "sec_lo", "header": header("Listy obecnosci", {"visibleWhen": {
            "logicalOperator": "and", "conditions": [
                {"id": "vw1", "type": "condition", "field": "field_9001", "fieldUidt": "Checkbox",
                 "operator": "boolean", "value": True, "_fieldLabel": "Pokazuj"}]}}),
         "body": {"kind": "composer", "grid": [{"i": "w_piv", "x": 0, "y": 0, "w": 12, "h": 8},
                                               {"i": "w_odd", "x": 0, "y": 8, "w": 12, "h": 8}],
                  "widgets": {"w_piv": linked([PIVOT_VIEW]), "w_odd": linked([ODD_VIEW])}}},
        {"id": "sec_c", "header": header("C"), "body": {"kind": "composer", "grid": [], "widgets": {}}},
    ]
    return {"layouts": [{"layoutId": "rl_default", "name": "Default", "default": True,
                         "sections": secs, "headerGrid": [], "headerWidgets": {}}],
            "clickLayoutId": "rl_default", "_v": 1, "tableId": 859, "_rev": 770}


def roundtrip(kind, stored, payload):
    """What a write stores: markers restored, cut keys grafted, root _rev re-stamped."""
    restored, missing = bp.restore(payload, stored)
    out = b.graft_internal(kind, restored, stored)
    if "_rev" in stored:
        out["_rev"] = stored["_rev"]
    return out, missing


# ---- 1. contract ----------------------------------------------------------------
only_pivot = card()
del only_pivot["layouts"][0]["sections"][1]["body"]["widgets"]["w_odd"]
pj = b.project("record_layout", only_pivot)
check("1a pivot view on a linked widget is in the contract (blocking empty)", pj["blocking"] == [], pj["blocking"])
md = copy.deepcopy(only_pivot)
md["layouts"][0]["sections"][1]["body"]["widgets"]["w_piv"]["config"]["envelope"]["views"][0]["type"] = "master_detail"
check("1b master_detail view too", b.project("record_layout", md)["blocking"] == [])
_env = json.load(open(os.path.join(b.SCHEMA_DIR, "fragments", "envelope_props.json")))
check("1c a page data widget still refuses a pivot view (linked-only, like the editor)",
      "pivot" not in _env["properties"]["views"]["items"]["properties"]["type"]["enum"])

# ---- 2. preserved -----------------------------------------------------------------
stored = card()
raw = b.project("record_layout", stored)
check("2a without freezing the odd view is blocking (what T2224 found on card 859)",
      any("gantt_t2224" in e for e in raw["blocking"]), raw["blocking"])
pr = bp.project("record_layout", stored)
check("2b with freezing blocking is empty", pr["blocking"] == [], pr["blocking"])
check("2c one element preserved, at the view", len(pr["preserved"]) == 1 and pr["preserved"][0]["path"]
      == "$.layouts[0].sections[1].body.widgets.w_odd.config.envelope.views[0]", pr["preserved"])
mark = bp._get(pr["config"], bp._tokens(pr["preserved"][0]["path"]))
check("2d marker names the hash and keeps type + viewId for the reader",
      mark.get(bp.MARK) == pr["preserved"][0]["hash"] and mark.get("type") == "gantt_t2224"
      and mark.get("viewId") == "v_odd", mark)
check("2e the projected config with its marker passes strict validation",
      bp.validate_strict("record_layout", pr["config"])["ok"],
      bp.validate_strict("record_layout", pr["config"]))
back, missing = roundtrip("record_layout", stored, pr["config"])
check("2f read -> write unchanged is byte-identical", json.dumps(back) == json.dumps(stored) and not missing)
edited = copy.deepcopy(pr["config"])
bp._get(edited, bp._tokens(pr["preserved"][0]["path"]))["typeConfig"] = {"lanes": 99}
back2, _m = roundtrip("record_layout", stored, edited)
check("2g keys written into a marker are ignored (the element cannot be edited)",
      json.dumps(back2) == json.dumps(stored))
gone = copy.deepcopy(pr["config"])
bp._get(gone, bp._tokens(pr["preserved"][0]["path"]))[bp.MARK] = "deadbeefdeadbeef"
_x, missing = bp.restore(gone, stored)
check("2h an unknown hash is reported, not guessed", missing == ["deadbeefdeadbeef"], missing)
dropped = copy.deepcopy(pr["config"])
dropped["layouts"][0]["sections"][1]["body"]["widgets"]["w_odd"]["config"]["envelope"]["views"] = []
back3, _m = roundtrip("record_layout", stored, dropped)
check("2i leaving the marker out deletes the element",
      back3["layouts"][0]["sections"][1]["body"]["widgets"]["w_odd"]["config"]["envelope"]["views"] == [])

# ---- 3. partial -------------------------------------------------------------------
kind = "record_layout.section.save"
path, sec = bp.find("record_layout", pr["config"], section="sec_lo")
check("3a find a section by id", path == "$.layouts[0].sections[1]" and sec["id"] == "sec_lo")
new_sec = copy.deepcopy(sec)
new_sec["header"]["visibleWhen"]["logicalOperator"] = "or"
new_sec["header"]["visibleWhen"]["conditions"].append(
    {"id": "vw2", "type": "condition", "field": "field_9002", "operator": "boolean", "value": True})
cfg, p2, eid = bp.splice(kind, pr["config"], {"tableId": 859, "sectionId": "sec_lo"}, new_sec)
back4, missing = roundtrip("record_layout", stored, cfg)
before_rest = copy.deepcopy(stored)
after_rest = copy.deepcopy(back4)
del before_rest["layouts"][0]["sections"][1]
del after_rest["layouts"][0]["sections"][1]
check("3b replace one section: everything else byte-identical",
      json.dumps(before_rest) == json.dumps(after_rest) and not missing and p2 == path)
s_after = back4["layouts"][0]["sections"][1]
check("3c the change landed, the preserved widget inside the section is intact",
      s_after["header"]["visibleWhen"]["logicalOperator"] == "or"
      and len(s_after["header"]["visibleWhen"]["conditions"]) == 2
      and s_after["body"]["widgets"]["w_odd"] == stored["layouts"][0]["sections"][1]["body"]["widgets"]["w_odd"]
      and s_after["body"]["widgets"]["w_piv"] == stored["layouts"][0]["sections"][1]["body"]["widgets"]["w_piv"])
check("3d the stamped _fieldLabel of the untouched condition came back",
      s_after["header"]["visibleWhen"]["conditions"][0].get("_fieldLabel") == "Pokazuj")
dz = {"id": "sec_dz", "header": header("Dziennik projektu"), "body": {"kind": "composer", "grid": [], "widgets": {}}}
cfg, p3, _e = bp.splice(kind, pr["config"], {"tableId": 859, "sectionId": "sec_dz", "after": "sec_lo"}, dz)
check("3e a new section goes after the named sibling",
      [s["id"] for s in cfg["layouts"][0]["sections"]] == ["sec_a", "sec_lo", "sec_dz", "sec_c"]
      and p3 == "$.layouts[0].sections[2]")
cfg, p4, _e = bp.splice(kind, pr["config"], {"tableId": 859, "sectionId": "sec_c", "remove": True}, None)
check("3f remove a section", [s["id"] for s in cfg["layouts"][0]["sections"]] == ["sec_a", "sec_lo"] and p4 is None)
for bad_t, bad_p, why in (({"tableId": 859, "sectionId": "sec_dz", "after": "zzz"}, dz, "after"),
                          ({"tableId": 859, "sectionId": "sec_c"}, dict(dz, id="other"), "differs"),
                          ({"tableId": 859, "sectionId": "nope", "remove": True}, None, "nothing to remove")):
    try:
        bp.splice(kind, pr["config"], bad_t, bad_p)
        check("3g refused: " + why, False)
    except bp.PartialError as e:
        check("3g refused: " + why, why in str(e), e)

errs = ["$.layouts[0].sections[1].header.title: bad", "$.layouts[0].sections[0].x: old",
        "$.layouts[0].sections[10].y: other"]
got = proposal._partial_errors({"partial": {"path": "$.layouts[0].sections[1]"}}, errs)
check("3h validation keeps only the changed element's errors (sections[10] is not sections[1])",
      got == ["$.layouts[0].sections[1].header.title: bad"], got)
check("3i a removal has nothing to judge", proposal._partial_errors({"partial": {"path": None}}, errs) == [])
check("3j a whole op is judged whole", proposal._partial_errors({"tableId": 1}, errs) == errs)

page = {"pageId": "x_t2224", "_v": 3, "views": [{"id": "v1", "label": "P", "sections": [
    {"id": "s1", "header": header("S1"), "body": {"kind": "composer", "layout": [
        {"id": "w1", "type": "text", "x": 0, "y": 0, "w": 6, "h": 4, "config": {"content": "one"}}]}},
    {"id": "s2", "header": header("S2"), "body": {"kind": "composer", "layout": []}}]}]}
cfg, wp, _e = bp.splice("page.widget.save", page, {"pageId": "x_t2224", "widgetId": "w1"},
                        {"id": "w1", "type": "text", "x": 0, "y": 0, "w": 6, "h": 4, "config": {"content": "two"}})
check("3k page widget replaced in place", wp == "$.views[0].sections[0].body.layout[0]"
      and cfg["views"][0]["sections"][0]["body"]["layout"][0]["config"]["content"] == "two"
      and page["views"][0]["sections"][0]["body"]["layout"][0]["config"]["content"] == "one")
cfg, wp, _e = bp.splice("page.widget.save", page, {"pageId": "x_t2224", "widgetId": "w2", "sectionId": "s2"},
                        {"id": "w2", "type": "text", "x": 0, "y": 0, "w": 6, "h": 4, "config": {"content": "new"}})
check("3l new page widget added to the named section", wp == "$.views[0].sections[1].body.layout[0]")

# ---- 4. route ----------------------------------------------------------------------
try:
    from backend import proposal_expand as px, router_ai_builder as r
except Exception as e:   # noqa: BLE001 -- a tree without FastAPI cannot run section 4
    r = None
    check("4 router imports", False, e)
if r is not None:
    async def fake_served(kind, target, current):
        if kind == "record_layout.save" and int(target.get("tableId")) == 859:
            return copy.deepcopy(stored)
        return None
    real = px.served
    px.served = fake_served
    try:
        body = {"summary": "s", "ops": [{"kind": kind, "target": {"tableId": 859, "sectionId": "sec_lo"},
                                         "payload": new_sec}]}
        out = asyncio.run(px.expand_partial(body, {"tenant_id": "t"}))
        op = out["ops"][0]
        check("4a partial op expands to record_layout.save with its own route",
              op["kind"] == "record_layout.save" and op["method"] == "PUT"
              and op["endpoint"] == "/api/record-layouts/{table_id}", op.get("kind"))
        check("4b baseRev pinned to the stored revision, partial path recorded",
              op["target"].get("baseRev") == 770
              and op["target"]["partial"] == {"kind": kind, "id": "sec_lo",
                                              "path": "$.layouts[0].sections[1]", "remove": False},
              op["target"])
        check("4c the allowlist accepts the expanded op", proposal.validate_op(op)["kind"] == "record_layout.save")
        bad = {"ops": [{"kind": kind, "target": {"tableId": 859, "sectionId": "sec_dz", "after": "zz"},
                        "payload": dz}]}
        try:
            asyncio.run(px.expand_partial(bad, {"tenant_id": "t"}))
            check("4d an unknown sibling is refused with a reason", False)
        except r.HTTPException as e:
            check("4d an unknown sibling is refused with a reason",
                  e.status_code == 422 and "after" in json.dumps(e.detail), e.detail)
        frag = r._fragment("record_layout", pr, "sec_lo", None)
        check("4e fragment read returns the one section, its marker listed",
              frag["config"]["id"] == "sec_lo" and len(frag["preserved"]) == 1
              and len(json.dumps(frag["config"])) < len(json.dumps(pr["config"])))
    finally:
        px.served = real

# ---- 5. negative control -------------------------------------------------------------
real_tokens = bp._tokens
bp._tokens = lambda p: None
try:
    check("5 NEGATIVE CONTROL: with freezing disabled the card is blocking again",
          bp.project("record_layout", stored)["blocking"] != [])
finally:
    bp._tokens = real_tokens

print("\n%s: %d failure(s)" % ("FAIL" if FAILS else "OK", len(FAILS)))
sys.exit(1 if FAILS else 0)
