#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Human-readable PLACE names for a field reference (T1586, module T1281/T946).

`backend/config_locations.py` answers one question -- "where, in words, does this
reference live?" -- and every way it can be wrong is INVISIBLE. It never raises:
each collector is wrapped in a try/except that returns empty, because a location
is additive information and must not fail an index build. So a walk that stops
seeing a third of the panel, or names a place from one widget beside a kind from
another, produces a shorter or subtly wrong list and nothing anywhere says so.
That is what these assertions are for; none of them is about crashing.

The three that carry a real, documented failure behind them:

  * a page section keeps its widgets under TWO keys -- `layout` (a list) and
    `widget` (one dict, full-bleed). The module's own empirics say 68 composer
    against 40 full-bleed sections on northwind, so a layout-only walk silently loses
    better than a third of the panel while still returning plenty.
  * a section's title lives in `header.title`, a SIBLING of the `body` holding
    the widgets. A generic ancestor-label walk cannot reach it and picks up view
    captions instead -- it does not fail, it names the wrong place.
  * T1281: the (location, kind) pairing must come from the SAME widget. The code
    this replaced kept two flat sets per field, so a reader could truthfully say
    "Filter" and truthfully say "Dane > Grid" and be wrong about both together.

Pure stdlib, no database, no network: every function here walks dicts, and the
one thing it borrows (`dependencies._collect_all`) is a pure traversal too. The
suite therefore gives the same verdict with and without `.env` (T1203).

  python3 backend/scripts/test_config_locations.py
"""
import os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


from backend.config_locations import (
    _first_view, _widget_table_name, _widget_label, _layout_locations, _page_locations,
)

TN = {7: "Kontrahenci", 9: "Projekty"}

# ── _first_view: the two widget shapes keep captions at different depths ──
check("_first_view returns the first view dict",
      _first_view({"views": [{"name": "Grid"}, {"name": "B"}]}) == {"name": "Grid"})
for bad in ({}, {"views": []}, {"views": "x"}, {"views": [None]}, None, "str"):
    check(f"_first_view survives {bad!r} with an empty dict", _first_view(bad) == {})

# ── _widget_table_name: THREE shapes, measured on real data (24/44/31) ──
check("table id under shared.tableId", _widget_table_name({"shared": {"tableId": "7"}}, TN) == "Kontrahenci")
check("table id under config.tableId", _widget_table_name({"config": {"tableId": 7}}, TN) == "Kontrahenci")
check("table id under config.envelope.shared.tableId",
      _widget_table_name({"config": {"envelope": {"shared": {"tableId": "7"}}}}, TN) == "Kontrahenci")
check("ids are stored as STRINGS and must still resolve",
      _widget_table_name({"shared": {"tableId": "9"}}, TN) == "Projekty")
check("shared wins over config when both name a table",
      _widget_table_name({"shared": {"tableId": 7}, "config": {"tableId": 9}}, TN) == "Kontrahenci")
check("a table id nobody knows -> empty, never the raw id",
      _widget_table_name({"shared": {"tableId": 4242}}, TN) == "")
check("no names supplied -> empty (the caller may not have a schema)",
      _widget_table_name({"shared": {"tableId": 7}}, None) == "")
check("junk in place of the containers -> empty",
      _widget_table_name({"shared": "x", "config": ["y"]}, TN) == "")

# ── _widget_label: precedence, and WHICH labels get qualified ──
W_TYPED = {"type": "data", "config": {"title": "Budzet 2026"}, "shared": {"tableId": "7"}}
check("a title someone TYPED wins over every caption", _widget_label(W_TYPED) == "Budzet 2026")
check("...and is NEVER qualified with a table name -- it already says more",
      _widget_label(W_TYPED, TN) == "Budzet 2026")
check("a GENERIC caption is qualified, because a panel is full of 'Grid'",
      _widget_label({"type": "data", "views": [{"name": "Grid"}], "shared": {"tableId": "7"}}, TN)
      == "Grid (Kontrahenci)")
check("...and is left alone when there is no table to qualify with",
      _widget_label({"type": "data", "views": [{"name": "Grid"}]}, TN) == "Grid")
check("the envelope's view caption beats the widget's own",
      _widget_label({"type": "data",
                     "config": {"envelope": {"views": [{"typeConfig": {"title": "Z koperty"}}]}},
                     "views": [{"typeConfig": {"title": "Wlasny"}}]}) == "Z koperty")
check("a view typeConfig.title beats a bare view name",
      _widget_label({"type": "data", "views": [{"name": "Grid", "typeConfig": {"title": "Nazwany"}}]})
      == "Nazwany")
check("nothing at all -> '<type> widget'", _widget_label({"type": "chart"}) == "chart widget")
check("not even a type -> 'widget'", _widget_label({}) == "widget")
check("a label identical to its table name is not doubled",
      _widget_label({"type": "data", "views": [{"name": "Kontrahenci"}], "shared": {"tableId": "7"}}, TN)
      == "Kontrahenci")

# ── _layout_locations: the section title is a SIBLING of the body ──
LAY = {
    "sections": [
        {"id": "s1", "header": {"title": "Dane podstawowe"},
         "body": {"widgets": {"w1": {"type": "field", "config": {"fieldId": "field_11"}}}}},
        {"id": "s2",
         "body": {"widgets": {"w2": {"type": "field", "config": {"fieldId": "field_22"}}}}},
    ],
    "headerWidgets": {"h1": {"type": "field", "config": {"fieldId": "field_33"}}},
}
locs, kinds = _layout_locations(LAY, TN)
check("the walk found ANYTHING at all (an empty answer is what failure looks like)",
      len(locs) == 3, locs)
check("a section's title comes from header.title, a SIBLING of the body",
      locs.get("field_11") == {"Dane podstawowe › field widget"}, locs.get("field_11"))
check("an untitled section falls back to its 1-based position",
      locs.get("field_22") == {"Section 2 › field widget"}, locs.get("field_22"))
check("headerWidgets get the pseudo-section 'Header'",
      locs.get("field_33") == {"Header › field widget"}, locs.get("field_33"))
check("the SECTION id rides along, or the deep link lands on a collapsed section (T1284)",
      {p[2] for p in kinds.get("field_11", set())} == {"s1"}, kinds.get("field_11"))
check("a layout has no view id to carry",
      all(p[3] is None for ps in kinds.values() for p in ps), kinds)

dup, _ = _layout_locations(
    {"sections": [{"id": "s1", "header": {"title": "Grid"},
                   "body": {"widgets": {"w": {"type": "data", "views": [{"name": "Grid"}],
                                              "config": {"fieldId": "field_1"}}}}}]})
check("a widget titled exactly like its section reads once, not twice",
      dup.get("field_1") == {"Grid"}, dup.get("field_1"))

# ── T1281: the (place, kind) pair must come from ONE widget ──
# field_1 appears twice: as a plain field in one section, as a FILTER in another.
# The shape this replaced kept two flat sets, so "Filter" could be reported
# against the other section's place -- both halves true, the pair false.
CROSS = {"sections": [
    {"id": "sa", "header": {"title": "Alfa"},
     "body": {"widgets": {"w": {"type": "field", "config": {"fieldId": "field_1"}}}}},
    {"id": "sb", "header": {"title": "Beta"},
     "body": {"widgets": {"w": {"type": "data", "config": {"title": "Lista",
                                "filters": {"conditions": [{"field": "field_1"}]}}}}}},
]}
_, ck = _layout_locations(CROSS)
pairs = {(p[0], p[1]) for p in ck.get("field_1", set())}
# .get, not [] on purpose: a walk that lost this field must be reported as a
# named FAIL, not as a KeyError that stops the suite before the rest runs.
check("both places are reported", {p[0] for p in pairs} == {"Alfa › field widget", "Beta › Lista"}, pairs)
check("both kinds are reported", {p[1] for p in pairs} == {"Field", "Filter"}, pairs)
check("...and each kind stays with ITS OWN place -- no cross pairing (T1281)",
      pairs == {("Alfa › field widget", "Field"), ("Beta › Lista", "Filter")}, pairs)
check("the section id follows the same pairing",
      {(p[0], p[2]) for p in ck.get("field_1", set())}
      == {("Alfa › field widget", "sa"), ("Beta › Lista", "sb")}, ck.get("field_1", set()))

# ── _page_locations: BOTH body keys, or a third of the panel disappears ──
FULL_BLEED = {"views": [{"id": "v1", "sections": [
    {"id": "s1", "body": {"kind": "full_bleed",
                          "widget": {"type": "data", "config": {"title": "Lista", "fieldId": "field_99"}}}}]}]}
pl, pk = _page_locations(FULL_BLEED, TN)
check("a full-bleed section keeps its ONE widget under 'widget', not 'layout' -- "
      "a layout-only walk loses better than a third of the panel and looks fine",
      pl.get("field_99") == {"Lista"}, pl)
check("the full-bleed widget carries both ids for the deep link",
      pk.get("field_99") == {("Lista", "Field", "s1", "v1")}, pk.get("field_99"))

MIXED = {"views": [{"id": "v1", "sections": [
    {"id": "s1", "header": {"title": "Sek"},
     "body": {"layout": [{"type": "data", "config": {"title": "W1", "fieldId": "field_1"}}],
              "widget": {"type": "data", "config": {"title": "W2", "fieldId": "field_2"}}}}]}]}
ml, _ = _page_locations(MIXED)
check("a section carrying both keys is walked through both",
      set(ml) == {"field_1", "field_2"}, ml)

ONE_VIEW = {"views": [{"id": "v1", "label": "Alfa", "sections": [
    {"id": "s1", "body": {"layout": [{"type": "data", "config": {"title": "W1", "fieldId": "field_1"}}]}}]}]}
ol, _ = _page_locations(ONE_VIEW)
check("on a single-view page the view part is dropped -- it says nothing",
      ol.get("field_1") == {"W1"}, ol)

TWO_VIEWS = {"views": [
    {"id": "v1", "label": "Alfa", "sections": [
        {"id": "s1", "header": {"title": "Sek"},
         "body": {"layout": [{"type": "data", "config": {"title": "W1", "fieldId": "field_1"}}]}}]},
    {"id": "v2", "sections": []}]}
tl, tk = _page_locations(TWO_VIEWS)
check("with more than one view the view label leads the path",
      tl.get("field_1") == {"Alfa › Sek › W1"}, tl)
check("the view id is carried for the deep link",
      {p[3] for p in tk.get("field_1", set())} == {"v1"}, tk.get("field_1"))

TWO_SECS = {"views": [{"id": "v1", "sections": [
    {"id": "s1", "body": {"layout": [{"type": "data", "config": {"title": "W1", "fieldId": "field_1"}}]}},
    {"id": "s2", "body": {"layout": [{"type": "data", "config": {"title": "W2", "fieldId": "field_2"}}]}}]}]}
sl, _ = _page_locations(TWO_SECS)
check("a LONE untitled section drops its part, a second one falls back to its number",
      sl.get("field_1") == {"Section 1 › W1"} and sl.get("field_2") == {"Section 2 › W2"}, sl)

# ── fail-safe: a location is additive info, never worth failing the build ──
class _Boom(dict):
    def get(self, *a, **k):
        raise RuntimeError("structural surprise")


check("a layout that explodes mid-walk answers empty, not an exception",
      _layout_locations(_Boom()) == ({}, {}))
check("a page that explodes mid-walk answers empty, not an exception",
      _page_locations(_Boom()) == ({}, {}))
for bad in (None, [], "cfg", 7):
    check(f"a page config of the wrong type ({bad!r}) answers empty",
          _page_locations(bad) == ({}, {}))

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
