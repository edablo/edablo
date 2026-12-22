# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_pageconfig_v3.py
# Headless regression guard for the T44 sections (page-config envelope v3)
# schema: default builders, normalize, validate (invariants), iter_widgets.
# Pure stdlib, no framework -- run by edablo-build-ok (test_*.py glob) and
# standalone: `python3 backend/scripts/test_pageconfig_v3.py`.
#
# It imports the REAL pageconfig_schema module (no relative imports there),
# so it exercises the exact validation/normalization the POST/GET paths use.

import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import backend.pageconfig_schema as S  # noqa: E402

_passed = 0
_failed = 0


def ok(cond, msg):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print("FAIL:", msg)


def valid(cfg):
    return S.validate_page_config(cfg)


# --- default builders -------------------------------------------------------
page = S.default_v3_page("pg_test")
ok(S.is_v3(page), "default_v3_page is v3")
ok(page.get("_v") == 3, "default page _v == 3")
ok(page.get("pageId") == "pg_test", "default page keeps pageId")
ok(len(page.get("views", [])) == 1, "default page has one view")
sec0 = page["views"][0]["sections"][0]
ok(sec0["id"].startswith("sec_"), "default section id prefixed sec_")
ok(sec0["header"]["visible"] is False, "root section header chrome off")
ok(sec0["header"]["print"] is True, "default header print True")
ok(sec0["body"]["kind"] == "composer", "default body composer")
ok(sec0["body"]["layout"] == [], "default composer layout empty")
ok(valid(page) == [], "default_v3_page validates clean: " + str(valid(page)))

fb_sec = S.default_section("full_bleed")
ok(fb_sec["body"]["kind"] == "full_bleed", "default_section(full_bleed) kind")
ok(fb_sec["body"]["widget"] is None, "default full_bleed widget None")


# --- valid configs ----------------------------------------------------------
multi = {
    "pageId": "pg_m", "_v": 3,
    "views": [{
        "id": "v_1", "label": "Dash",
        "sections": [
            {"id": "sec_a", "header": S.default_section_header(),
             "body": {"kind": "composer", "layout": [
                 {"id": "w1", "type": "stat", "x": 0, "y": 0, "w": 6, "h": 4},
                 {"id": "w2", "type": "table", "x": 0, "y": 4, "w": 24, "h": 10},
             ]}},
            {"id": "sec_b", "header": S.default_section_header(),
             "body": {"kind": "composer", "layout": [
                 {"id": "w3", "type": "text", "x": 0, "y": 0, "w": 12, "h": 3},
             ]}},
        ],
    }],
}
ok(valid(multi) == [], "multi-section composer valid: " + str(valid(multi)))

full_bleed_page = {
    "pageId": "pg_fb", "_v": 3,
    "views": [{
        "id": "v_1", "label": "Records",
        "sections": [
            {"id": "sec_only", "header": S.default_section_header(),
             "body": {"kind": "full_bleed", "widget": {"id": "wmd", "type": "master_detail"}}},
        ],
    }],
}
ok(any("legacy" in e for e in valid(full_bleed_page)), "full_bleed rejected as legacy on write: " + str(valid(full_bleed_page)))

# T1136 S5: the server-side normalizer turns the legacy shape into
# composer + fillPage (fresh dict - full_bleed_page is reused legacy below).
_leg = {
    "pageId": "pg_norm", "_v": 3,
    "views": [{"id": "v_1", "label": "N", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "full_bleed", "widget": {"id": "wn", "type": "data", "h": 10}}},
    ]}],
}
_nb = S.normalize_legacy_full_bleed(_leg)["views"][0]["sections"][0]["body"]
ok(_nb["kind"] == "composer" and _nb["layout"][0]["config"].get("fillPage") is True
   and _nb["layout"][0]["w"] == 24 and _nb["layout"][0]["h"] == 10,
   "normalize_legacy_full_bleed -> composer + fillPage, w24, h kept")
ok(valid(S.normalize_legacy_full_bleed(_leg)) == [], "normalized legacy page passes write validation")

# ── T1142 S6: legacy header.sectionFilters -> userDropdowns + filterTableId ──
def _secf_page(entries, header_extra=None):
    hdr = {"visible": True, "title": "S", "sectionFilters": entries}
    hdr.update(header_extra or {})
    return {"pageId": "pg_secf", "_v": 3,
            "views": [{"id": "v_1", "label": "N", "sections": [
                {"id": "s1", "header": hdr, "body": {"kind": "composer", "layout": []}},
            ]}]}

_sf = S.normalize_legacy_section_filters(_secf_page([
    {"id": "sf_a", "tableId": 938, "fieldId": "field_13772", "label": "Link"},
    {"id": "sf_b", "tableId": 938, "fieldId": "field_1", "label": "Kat"},
]))["views"][0]["sections"][0]["header"]
ok("sectionFilters" not in _sf, "normalize_legacy_section_filters drops the legacy key")
ok(str(_sf.get("filterTableId")) == "938", "the section's ONE source table is lifted onto the header")
ok(len(_sf.get("userDropdowns") or []) == 2
   and all("tableId" not in d for d in _sf["userDropdowns"]),
   "entries move to userDropdowns and shed their now-redundant tableId")

# Idempotent: a second pass changes nothing (the serve path runs on every GET).
_once  = S.normalize_legacy_section_filters(_secf_page([{"id": "sf_a", "tableId": 938, "fieldId": "field_1"}]))
_twice = S.normalize_legacy_section_filters(copy.deepcopy(_once))
ok(_once == _twice, "normalize_legacy_section_filters is idempotent")

# A DISAGREEING per-entry table survives, so the permissions guard can still
# reject it instead of silently inheriting the header's source.
_mixed = S.normalize_legacy_section_filters(_secf_page([
    {"id": "sf_a", "tableId": 938, "fieldId": "field_1"},
    {"id": "sf_b", "tableId": 999, "fieldId": "field_2"},
]))["views"][0]["sections"][0]["header"]
ok(str(_mixed["userDropdowns"][1].get("tableId")) == "999",
   "an entry pinned to another table keeps its tableId (stays fail-closed)")

# An EMPTY legacy list is not configuration: it disappears without inventing a
# source table, and such a page still passes write validation.
_empty = S.normalize_legacy_section_filters(_secf_page([]))["views"][0]["sections"][0]["header"]
ok("sectionFilters" not in _empty and "filterTableId" not in _empty,
   "an empty legacy list is dropped without inventing a source")
ok(valid(_secf_page([])) == [], "an empty sectionFilters list still passes write validation")
ok(any("T1142" in e for e in valid(_secf_page([{"id": "sf_a", "tableId": 938}]))),
   "a NON-empty sectionFilters list is rejected on write: " + str(valid(_secf_page([{"id": "sf_a"}]))))
ok(valid(S.normalize_legacy_section_filters(_secf_page([{"id": "sf_a", "tableId": 938}]))) == [],
   "the normalized page passes write validation")
ok("sectionFilters" not in S.default_section_header(),
   "a fresh section header no longer carries the legacy key")

# ── T1147: a config must be served under its OWN id ──────────────────────────
# A file that declares another page is unsaveable: the 409 identity guard refuses
# every write, so the designer's work vanishes on reload and the error says
# "conflict" rather than "corrupt file". Serving it under its own id makes it
# saveable, and the next save repairs the file on disk.
_foreign = S.normalize_page_id({"pageId": "x_other", "views": []}, "x_mine")
ok(_foreign["pageId"] == "x_mine", "a foreign pageId is replaced by the file's own")
ok(_foreign["views"] == [], "nothing but the pageId field is touched")
ok(S.normalize_page_id({"views": []}, "x_mine")["pageId"] == "x_mine",
   "an absent pageId is stamped (legacy-legal, the save guard fails open on it too)")
_same = S.normalize_page_id({"pageId": "x_mine", "extra": 1}, "x_mine")
ok(_same == {"pageId": "x_mine", "extra": 1}, "a correct pageId is left exactly as it was")
ok(S.normalize_page_id(S.normalize_page_id({"pageId": "x_o"}, "x_m"), "x_m")["pageId"] == "x_m",
   "normalize_page_id is idempotent")
ok(S.normalize_page_id("not-a-dict", "x_m") == "not-a-dict",
   "a non-dict body passes through instead of raising")
ok(S.normalize_page_id({"pageId": "x_o"}, "")["pageId"] == "x_o",
   "an empty page_id is not allowed to overwrite anything")

# enveloped table ("data") is page-class -> allowed full_bleed
fb_data = {
    "pageId": "pg_fbd", "_v": 3,
    "views": [{"id": "v_1", "label": "T", "sections": [
        {"id": "sec_x", "header": {}, "body": {"kind": "full_bleed", "widget": {"id": "wd", "type": "data"}}},
    ]}],
}
ok(any("legacy" in e for e in valid(fb_data)), "full_bleed data widget rejected as legacy: " + str(valid(fb_data)))


# --- invariant violations (must be rejected) --------------------------------
no_sections = {"pageId": "p", "_v": 3, "views": [{"id": "v", "label": "x", "sections": []}]}
ok(valid(no_sections) != [], "empty sections rejected (root always exists)")

missing_sections = {"pageId": "p", "_v": 3, "views": [{"id": "v", "label": "x"}]}
ok(valid(missing_sections) != [], "missing sections list rejected")

no_views = {"pageId": "p", "_v": 3, "views": []}
ok(valid(no_views) != [], "empty views rejected")

fb_not_sole = {
    "pageId": "p", "_v": 3,
    "views": [{"id": "v", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "full_bleed", "widget": {"id": "w", "type": "table"}}},
        {"id": "s2", "header": {}, "body": {"kind": "composer", "layout": []}},
    ]}],
}
errs = valid(fb_not_sole)
ok(errs != [], "full_bleed + second section rejected")
ok(any("legacy" in e for e in errs), "legacy full_bleed error message present")

fb_bad_type = {
    "pageId": "p", "_v": 3,
    "views": [{"id": "v", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "full_bleed", "widget": {"id": "w", "type": "stat"}}},
    ]}],
}
ok(valid(fb_bad_type) != [], "full_bleed (stat) rejected - legacy shape rejected wholesale")

section_header_in_body = {
    "pageId": "p", "_v": 3,
    "views": [{"id": "v", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "composer", "layout": [
            {"id": "w", "type": "section_header", "x": 0, "y": 0, "w": 24, "h": 1},
        ]}},
    ]}],
}
ok(valid(section_header_in_body) != [], "section_header widget in v3 body rejected")

bad_kind = {
    "pageId": "p", "_v": 3,
    "views": [{"id": "v", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "grid", "layout": []}},
    ]}],
}
ok(valid(bad_kind) != [], "unknown body.kind rejected")

missing_widget_id = {
    "pageId": "p", "_v": 3,
    "views": [{"id": "v", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "composer", "layout": [
            {"type": "stat", "x": 0, "y": 0, "w": 6, "h": 4},
        ]}},
    ]}],
}
ok(valid(missing_widget_id) != [], "composer widget missing id rejected")

composer_no_layout = {
    "pageId": "p", "_v": 3,
    "views": [{"id": "v", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "composer"}},
    ]}],
}
ok(valid(composer_no_layout) != [], "composer without layout list rejected")


# --- normalize_page_config (widgets inside sections get v2 envelope) --------
norm = {
    "pageId": "pg_n", "_v": 3,
    "views": [{"id": "v_1", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "composer", "layout": [
            {"id": "wt", "type": "table", "x": 0, "y": 0, "w": 24, "h": 8,
             "config": {"tableId": 873, "colOrder": ["field_1"], "columns": {"field_1": {"visible": True}}}},
            {"id": "ws", "type": "stat", "x": 0, "y": 8, "w": 6, "h": 4, "config": {}},
        ]}},
    ]}],
}
S.normalize_page_config(norm)
wt = norm["views"][0]["sections"][0]["body"]["layout"][0]
ok(wt["type"] == "data", "v3 composer table flips to data: " + str(wt.get("type")))
ok(wt.get("_v") == 2, "v3 composer table gets _v:2 envelope")
ok(isinstance(wt.get("shared"), dict) and wt["shared"].get("tableId") == 873, "envelope shared.tableId hoisted")
ok(isinstance(wt.get("views"), list) and len(wt["views"]) == 1, "envelope has one seeded view")
ws = norm["views"][0]["sections"][0]["body"]["layout"][1]
ok(ws.get("_v") is None and ws["type"] == "stat", "non-data widget untouched by normalize")
# idempotent
import copy
again = copy.deepcopy(norm)
S.normalize_page_config(again)
ok(again["views"][0]["sections"][0]["body"]["layout"][0]["type"] == "data", "normalize idempotent (still data)")

# full_bleed widget normalized too
normfb = {
    "pageId": "pg_nfb", "_v": 3,
    "views": [{"id": "v_1", "label": "x", "sections": [
        {"id": "s1", "header": {}, "body": {"kind": "full_bleed",
         "widget": {"id": "wt", "type": "table", "config": {"tableId": 865}}}},
    ]}],
}
S.normalize_page_config(normfb)
wfb = normfb["views"][0]["sections"][0]["body"]["widget"]
ok(wfb["type"] == "data" and wfb.get("_v") == 2, "full_bleed table widget normalized to data envelope")


# --- iter_widgets -----------------------------------------------------------
ids = sorted(w.get("id") for w in S.iter_widgets(multi))
ok(ids == ["w1", "w2", "w3"], "iter_widgets v3 composer yields all: " + str(ids))
fbids = [w.get("id") for w in S.iter_widgets(full_bleed_page)]
ok(fbids == ["wmd"], "iter_widgets v3 full_bleed yields the widget: " + str(fbids))


# --- legacy (no _v) path unchanged ------------------------------------------
legacy = {
    "pageId": "pg_l",
    "views": [{"id": "v_1", "label": "x", "layout": [
        {"id": "lw1", "type": "table", "x": 0, "y": 0, "w": 24, "h": 8, "config": {"tableId": 873}},
        {"id": "lw2", "type": "section_header", "x": 0, "y": 8, "w": 24, "h": 1, "config": {}},
    ]}],
}
ok(valid(legacy) == [], "legacy config validates leniently (section_header allowed): " + str(valid(legacy)))
lids = sorted(w.get("id") for w in S.iter_widgets(legacy))
ok(lids == ["lw1", "lw2"], "iter_widgets legacy flat layout: " + str(lids))
S.normalize_page_config(legacy)
ok(legacy["views"][0]["layout"][0]["type"] == "data", "legacy table still normalized to data")

empty_legacy = {"pageId": "pg_e", "views": []}
ok(valid(empty_legacy) == [], "empty legacy page valid")
ok(not S.is_v3(empty_legacy), "empty legacy page not v3")


# --- result -----------------------------------------------------------------
print(f"RESULT: {_passed}/{_passed + _failed} passed")
print(f"{_passed} passed")
sys.exit(1 if _failed else 0)
