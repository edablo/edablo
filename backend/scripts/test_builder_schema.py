#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2069 (AI Builder A): the builder contract holds, and holds to the frontend.

backend/schemas/ is the ONE description of what an AI may build (widgets, page,
section, menu, record layout, record form); backend/builder_schema.py validates
an AI config against it. Four things can rot here without anything else
noticing, and this test is the place each of them turns red:

  1. MIRROR, page widgets. frontend/src/widgets/registry.js is the source of
     truth for which widget types exist. A registry type with neither a schema
     nor a line in widgets/_not_covered.json is a type the AI path would refuse
     with "unknown widget type" while the picker offers it; a schema with no
     registry type describes something that cannot be built. Each message says
     which DIRECTION drifted (the test_proposal_mirror.py pattern).
  2. MIRROR, view types. Same rule between PLANNED_VIEW_TYPES (viewTypes.js)
     and the views[].type enum of widgets/table.json + _not_covered $viewTypes.
  3. DIALECT. ai_output.validate understands type (incl. lists), properties,
     required, items, enum, additionalProperties:false, min/max, min/maxLength
     -- and nothing else. A schema using anyOf/oneOf/$ref would validate on the
     API's belt and silently not on ours (T1755 Verify). And every object that
     lists properties must close them (additionalProperties:false): an open
     object in a STRICT contract is where an invented key walks through.
  4. DICTIONARY. Every key carries an English `description` and a Polish
     `x-pl` -- the PL/EN dictionary for B (T2070) is generated from them, so an
     empty one is a hole in the user-facing docs.

Plus: one stored config per kind (backend/schemas/samples/, from sandbox and
demo tenants) passes STRICT validation, and the behaviours the ticket names --
readOnly keys refused, unknown/hidden field refused with its name, chart axis on
free text refused with the reason, uncovered widget type refused -- hold on a
fixture catalogue. The designer's lenient path is asserted untouched.

Pure stdlib, no database. Run: python3 backend/scripts/test_builder_schema.py
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_schema as b   # noqa: E402
from backend import pageconfig_schema     # noqa: E402

REGISTRY = os.path.join(ROOT, "frontend", "src", "widgets", "registry.js")
VIEW_TYPES = os.path.join(ROOT, "frontend", "src", "widgets", "viewTypes.js")
SAMPLES = os.path.join(b.SCHEMA_DIR, "samples")

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)
        if detail:
            for line in detail:
                print("      " + line)


# ---- 1. mirror: registry.js <-> widgets/*.json + _not_covered ----------------

def registry_types():
    """Keys of the WIDGET_REGISTRY literal plus `WIDGET_REGISTRY.x = ...` adds.

    Read, never executed. The literal keeps its entries at two-space indent as
    `  key: {` -- if that shape changes, the parse finds nothing and this RAISES
    instead of comparing two empty sets (a vacuous mirror passes everything)."""
    src = open(REGISTRY, encoding="utf-8").read()
    start = src.index("export const WIDGET_REGISTRY = {")
    body = src[start:src.index("\n};", start)]
    types = set(re.findall(r"^  ([a-z_]+): \{", body, re.M))
    types |= set(re.findall(r"^WIDGET_REGISTRY\.([a-z_]+)\s*=", src, re.M))
    if len(types) < 10:
        raise SystemExit("parsed only %d widget types out of %s -- the literal's shape "
                         "changed; fix the reader, a mirror that parses nothing passes "
                         "everything." % (len(types), REGISTRY))
    return types


# A schema file may cover more than one registry key: `data` is what every saved
# table widget is called, `table` the alias it is born with.
COVERS = {"table": {"table", "data"}}

reg = registry_types()
schemas = b.widget_kinds()
nc = b.not_covered()
covered = set()
for k in schemas:
    covered |= COVERS.get(k, {k})

print("-- registry: %d types | schemas: %d (cover %d) | not covered: %d --"
      % (len(reg), len(schemas), len(covered), len(nc)))

neither = sorted(reg - covered - set(nc))
check("every registry type has a schema or a _not_covered entry", not neither,
      ["MISSING: registry.js offers %r -- no widgets/%s.json and no line in "
       "widgets/_not_covered.json, so the AI path refuses it as an unknown type" % (t, t)
       for t in neither])
both = sorted(covered & set(nc))
check("no type is both described and listed as not covered", not both,
      ["BOTH: %r has a schema AND a _not_covered entry -- delete one" % t for t in both])
orphan = sorted(k for k in schemas if not (COVERS.get(k, {k}) & reg))
check("every widget schema names a registry type", not orphan,
      ["ORPHAN: widgets/%s.json describes a type registry.js does not have" % k for k in orphan])
stale = sorted(set(nc) - reg)
check("every _not_covered entry names a registry type", not stale,
      ["STALE: _not_covered.json lists %r, which registry.js no longer has" % t for t in stale])
bad_ai = sorted(t for t, v in nc.items() if v.get("ai") not in ("literal", "refused") or not v.get("reason"))
check("every _not_covered entry says ai literal|refused and why", not bad_ai, bad_ai)

# ---- 2. mirror: viewTypes.js <-> table.json views[].type + $viewTypes ---------

vsrc = open(VIEW_TYPES, encoding="utf-8").read()
vblock = vsrc[vsrc.index("export const PLANNED_VIEW_TYPES"):vsrc.index("];", vsrc.index("export const PLANNED_VIEW_TYPES"))]
planned = set(re.findall(r"type:\s*'([a-z_]+)'", vblock))
if len(planned) < 5:
    raise SystemExit("parsed only %d view types out of %s -- fix the reader" % (len(planned), VIEW_TYPES))
view_enum = set(b.load_schema("table")["properties"]["views"]["items"]["properties"]["type"]["enum"])
view_nc = set(json.load(open(b.NOT_COVERED_FILE, encoding="utf-8")).get("$viewTypes", {}))
check("every planned view type is in table.json or $viewTypes",
      not (planned - view_enum - view_nc),
      ["MISSING: viewTypes.js plans %r -- neither in widgets/table.json views[].type "
       "nor in _not_covered.json $viewTypes" % t for t in sorted(planned - view_enum - view_nc)])
check("no view type in table.json that viewTypes.js does not plan",
      not (view_enum - planned),
      ["ORPHAN: table.json allows view type %r, viewTypes.js has no such type" % t
       for t in sorted(view_enum - planned)])
check("no view type both allowed and listed as not covered", not (view_enum & view_nc),
      sorted(view_enum & view_nc))
# T2151 (audit S-27): T2125 took the beta flag off three view types without touching
# backend/schemas/, and `$viewTypes` still excused them, so a page holding one was
# `blocking` for the builder and this file stayed green. A view type a client can pick
# belongs in the contract; the exception list is for a type still behind the flag.
beta_views = set(re.findall(r"type:\s*'([a-z_]+)'[^\n]*\bbeta:\s*true", vblock))
check("every view type without the beta flag is in the views[].type enum",
      not (planned - beta_views - view_enum),
      ["RELEASED: viewTypes.js offers %r without beta, and the builder contract refuses it"
       % t for t in sorted(planned - beta_views - view_enum)])
check("$viewTypes excuses only view types still in beta", not (view_nc - beta_views),
      ["STALE EXCUSE: _not_covered.json $viewTypes lists %r, which has no beta flag" % t
       for t in sorted(view_nc - beta_views)])

# T2151 (S-26, S-27): measured the way the audit measured the gap. project() is what the
# builder runs on a stored page; `blocking` there means no proposal at all on that page.
def _view_widget(vt, tc):
    return {"id": "w", "type": "data", "x": 0, "y": 0, "w": 12, "h": 6, "_v": 2, "shared": {"tableId": "1"},
            "views": [{"viewId": "v_1", "type": vt, "typeConfig": tc}]}
_RELEASED_VIEWS = {
    # groupFieldId null: how a timeline with no lanes is stored (5 of 75 sandbox pages, T2151 sweep)
    "timeline": {"startFieldId": "field_1", "zoom": "week", "rowHeight": "M", "parentFieldId": "field_2", "groupFieldId": None},
    "tree": {"parentFieldId": "field_2", "showCounts": True, "rowHeight": 2},
    "scheduler": {"resourceFieldId": "field_1", "startFieldId": "field_2", "scale": "week"},
    "matrix": {"rowFieldId": "field_1", "colFieldId": "field_2"},
    "route": {"locationFieldId": "field_3", "routeMode": "points", "strategy": "time"},
    "record_detail": {"recordSource": "pinned", "pinnedRowId": 3},
}
for _vt, _tc in _RELEASED_VIEWS.items():
    _p = b.project("table", _view_widget(_vt, _tc))
    check("a stored %s view is neither blocking nor trimmed" % _vt, not _p["blocking"] and not _p["removed"],
          _p["blocking"] + _p["removed"])
_lab = {"enabled": True, "codeFieldId": "field_1", "kind": "qr", "cols": 3, "wMm": 50, "hMm": 30, "showText": True}
_p = b.project("table", _view_widget("table", {"pdf": {"labels": _lab}}))
check("pdf.labels passes strict validation and stays in the projection", not _p["blocking"] and not _p["removed"],
      _p["blocking"] + _p["removed"])
check("a bad pdf.labels.kind is still refused",
      bool(b.validate_strict("table", _view_widget("table", {"pdf": {"labels": {"kind": "datamatrix"}}})).get("errors")))

# T2254: columns.<field> is a closed list. The lock is `locked` (ColumnSettingsPopover
# "Allow editing"); an invented `editable` used to pass silently and lock nothing.
_cols = lambda c: _view_widget("table", {"colOrder": ["field_1"], "columns": {"field_1": c}})
_r = b.validate_strict("table", _cols({"visible": True, "locked": True, "customLabel": "X"}))
check("T2254 columns.<field>.locked passes strict validation", _r["ok"], _r["errors"])
_r = b.validate_strict("table", _cols({"visible": True, "editable": False}))
check("T2254 an unknown column key is refused and the error names it",
      (not _r["ok"]) and any("editable" in e for e in _r["errors"]), _r["errors"])
_r = b.validate_strict("table", _cols({"locked": "yes"}))
check("T2254 locked must be a boolean", not _r["ok"], _r["errors"])
_p = b.project("table", _cols({"visible": True, "miniatureConfig": {}, "editable": False}))
check("T2254 a stored config with column leftovers is not blocking; the leftovers are named as removed",
      not _p["blocking"] and any(x.endswith(".editable") for x in _p["removed"])
      and any(x.endswith(".miniatureConfig") for x in _p["removed"]), _p["blocking"] + _p["removed"])

# T2151: a button colour is an id the renderer looks up; an unknown one draws the default.
_tab = open(os.path.join(ROOT, "frontend", "src", "components", "widgetConfig", "ButtonsTab.jsx"), encoding="utf-8").read()
_btn = _tab[_tab.index("export const BTN_COLORS"):_tab.index("];", _tab.index("export const BTN_COLORS"))]
_btn_frag = json.load(open(os.path.join(b.SCHEMA_DIR, "fragments", "buttons.json"), encoding="utf-8"))
check("buttons.json color enum == BTN_COLORS",
      set(_btn_frag["items"]["properties"]["color"]["enum"]) == set(re.findall(r"id:\s*'(\w+)'", _btn)),
      sorted(set(re.findall(r"id:\s*'(\w+)'", _btn))))

# ---- 3. dialect + closed objects -----------------------------------------------

FORBIDDEN = {"anyOf", "oneOf", "allOf", "$ref", "not", "patternProperties", "format",
             "x-use", "x-props", "const"}


def dialect_problems(kind):
    out = []

    def walk(node, path, names=False):
        # names=True: `node` is a `properties` map -- its keys are CONFIG KEY NAMES,
        # not schema keywords (T2264: the stat widget's legacy `format` key)
        if isinstance(node, list):
            for i, n in enumerate(node):
                walk(n, "%s[%d]" % (path, i))
            return
        if not isinstance(node, dict):
            return
        if names:
            for key, sub in node.items():
                walk(sub, "%s.%s" % (path, key))
            return
        for key in node:
            if key in FORBIDDEN:
                out.append("%s %s: %r is outside ai_output.validate's dialect" % (kind, path, key))
        # An x-dispatch node is open ON PURPOSE: it names only what every page
        # widget shares, and the schema of the item's own type closes it.
        if ("properties" in node and node.get("additionalProperties") is not False
                and not node.get("x-dispatch")):
            out.append("%s %s: object lists properties but does not close them "
                       "(additionalProperties:false)" % (kind, path))
        for key, sub in node.items():
            if isinstance(sub, (dict, list)):
                walk(sub, "%s.%s" % (path, key), names=(key == "properties" and isinstance(sub, dict)))

    walk(b.load_schema(kind), "$")
    return out


probs = []
for k in b.kinds():
    probs.extend(dialect_problems(k))
check("every schema stays in the validator's dialect and closes its objects", not probs, probs[:15])

# ---- 4. dictionary -------------------------------------------------------------

rows = b.key_dictionary()
empty = ["%s %s: %s" % (r["kind"], r["path"], "en" if not r["en"] else "pl")
         for r in rows if not r["en"] or not r["pl"]]
check("key dictionary: %d keys, none without an EN and a PL sentence" % len(rows),
      len(rows) > 500 and not empty, empty[:15])
check("readOnly keys are explicit (at least _rev, _gridRes, _fieldLabel)",
      {"$._rev", "$._gridRes"} <= set(b.internal_keys("page"))
      and any(p.endswith("._fieldLabel") for p in b.internal_keys("stat")))

# ---- 5. one stored config per kind passes STRICT --------------------------------

stray = sorted(f[:-5] for f in os.listdir(SAMPLES) if f.endswith(".json") and f[:-5] not in b.kinds())
check("every sample names a schema", not stray,
      ["ORPHAN: samples/%s.json has no schema to be checked against" % k for k in stray])

for k in b.kinds():
    path = os.path.join(SAMPLES, k + ".json")
    if not os.path.isfile(path):
        check("sample for %s exists" % k, False, ["no backend/schemas/samples/%s.json" % k])
        continue
    doc = json.load(open(path, encoding="utf-8"))
    r = b.validate_strict(k, doc["config"])
    check("sample %-15s passes strict validation" % k, r["ok"], r["errors"][:8])

# ---- 6. behaviours on a fixture catalogue ---------------------------------------

OWNER = b.catalog_from_fields({
    "501": [{"id": "field_101", "name": "Order", "type": "textfield"},
            {"id": "field_102", "name": "Customer", "type": "linkrowfield", "link_table_id": 502},
            {"id": "field_103", "name": "Status", "type": "singleselectfield"},
            {"id": "field_104", "name": "Due", "type": "datefield"},
            {"id": "field_105", "name": "Amount", "type": "numberfield"},
            {"id": "field_106", "name": "Margin", "type": "numberfield"}],
    "502": [{"id": "field_201", "name": "Name", "type": "textfield"}],
})
# The same tenant as a technician sees it: Margin is role-hidden, so the
# catalogue simply lacks it (that is what ai_common.visible_fields produces).
TECH = json.loads(json.dumps(OWNER))
del TECH["tables"]["501"]["fields"]["field_106"]


def stat(field, agg="sum", **cfg):
    c = {"tableId": "501", "aggregation": agg, "field": field}
    c.update(cfg)
    return {"id": "w_1", "type": "stat", "x": 0, "y": 0, "w": 6, "h": 8, "config": c}


def chart(xfield):
    return {"id": "w_2", "type": "chart", "x": 0, "y": 0, "w": 12, "h": 20,
            "config": {"tableId": "501", "chartType": "bar",
                       "x": {"fieldId": xfield, "dateBucket": "month"},
                       "y": {"agg": "sum", "fieldId": "field_105"}}}


def page(*widgets, **top):
    p = {"pageId": "pg_t2069", "_v": 3,
         "views": [{"id": "v1", "label": "Main",
                    "sections": [{"id": "sec_1", "header": {"visible": False, "title": ""},
                                  "body": {"kind": "composer", "layout": list(widgets)}}]}]}
    p.update(top)
    return p


r = b.validate_strict("stat", stat("field_105"), OWNER)
check("a correct stat passes strict with the catalogue", r["ok"], r["errors"])

r = b.validate_strict("stat", stat("field_999"), OWNER)
check("unknown field -> refused, and the message names the field",
      not r["ok"] and any("field_999" in e for e in r["errors"]), r["errors"])

r_tech = b.validate_strict("stat", stat("field_106"), TECH)
r_own = b.validate_strict("stat", stat("field_106"), OWNER)
check("role-hidden field -> refused for the technician, accepted for the owner",
      not r_tech["ok"] and any("field_106" in e for e in r_tech["errors"]) and r_own["ok"],
      r_tech["errors"] + r_own["errors"])
check("hidden and unknown read the same (no existence leak, T1100)",
      any("unknown or hidden field field_106" in e for e in r_tech["errors"]), r_tech["errors"])

# T2164: page.save judged against the page it overwrites. A column DELETED from
# the table that an untouched tile still lists must not refuse the whole page;
# a NEW dead id, or a field that exists but is hidden from the caller, still is.
def _cat(base, every):
    c = json.loads(json.dumps(base))
    t = c["tables"]["501"]
    t["all_ids"] = set(every)
    t["complete"] = set(t["fields"]) == set(every)
    return c


def _st(wid, field):
    x = stat(field); x["id"] = wid
    return x


_EVERY = set(OWNER["tables"]["501"]["fields"])
_stored = page(_st("w_old", "field_999"))
_edited = page(_st("w_old", "field_999"), _st("w_new", "field_105"))
r = b.validate_strict("page", _edited, _cat(OWNER, _EVERY))
check("T2164 control: without the stored page a stale id refuses the page", not r["ok"], r["errors"])
check("T2164 owner sees every field -> the message says the column is gone",
      any("field field_999 no longer exists in table" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("page", _edited, b.tolerate_stale_fields("page", _cat(OWNER, _EVERY), _stored))
check("T2164 a deleted column already stored in an untouched tile -> page passes", r["ok"], r["errors"])
r = b.validate_strict("page", page(_st("w_old", "field_999"), _st("w_new", "field_998")),
                      b.tolerate_stale_fields("page", _cat(OWNER, _EVERY), _stored))
check("T2164 a NEW dead id the proposal adds -> still refused",
      not r["ok"] and any("field_998" in e for e in r["errors"])
      and not any("field_999" in e for e in r["errors"]), r["errors"])
_stored_h = page(_st("w_old", "field_106"))
r = b.validate_strict("page", page(_st("w_old", "field_106"), _st("w_new", "field_105")),
                      b.tolerate_stale_fields("page", _cat(TECH, _EVERY), _stored_h))
check("T2164 a field hidden from the caller (it EXISTS) is never excused, and reads as before",
      not r["ok"] and any("unknown or hidden field field_106" in e for e in r["errors"]), r["errors"])

r = b.validate_strict("chart", chart("field_101"), OWNER)
check("chart axis on a text field -> refused with the reason",
      not r["ok"] and any("chart axis needs a date/number/select/link field" in e for e in r["errors"]),
      r["errors"])
for ok_field in ("field_104", "field_105", "field_103", "field_102"):
    r = b.validate_strict("chart", chart(ok_field), OWNER)
    check("chart axis on %s (date/number/select/link) passes" % ok_field, r["ok"], r["errors"])

# T2225: a kind error the STORED config already carries is not the proposal's doing
from backend.builder_stored_errors import drop_preexisting_kind_errors as _dpk
r = b.validate_strict("chart", chart("field_101"), OWNER)
errs = _dpk("chart", r["errors"], OWNER, chart("field_101"))
check("T2225 stored text-axis chart sent back unchanged -> excused", errs == [], errs)
errs = _dpk("chart", r["errors"], OWNER, chart("field_104"))
check("T2225 a text axis the stored config does not have -> still refused",
      any("chart axis needs a date/number/select/link field" in e for e in errs), errs)
errs = _dpk("chart", r["errors"], OWNER, None)
check("T2225 no stored config -> nothing excused", errs == r["errors"], errs)

r = b.validate_strict("stat", stat("field_104", "sum"), OWNER)
check("stat sum over a date field -> refused (aggregate needs a number)",
      not r["ok"] and any("needs a number field" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("stat", stat("field_104", "earliest_date"), OWNER)
check("stat earliest_date over a date field passes", r["ok"], r["errors"])

r = b.validate_strict("stat", {"id": "w_1", "type": "stat", "config": {"tableId": "999"}}, OWNER)
check("table outside the tenant -> refused",
      not r["ok"] and any("table 999 does not exist" in e for e in r["errors"]), r["errors"])

r = b.validate_strict("page", page(stat("field_105")), OWNER)
check("a page with a correct widget passes", r["ok"], r["errors"])
r = b.validate_strict("page", page(stat("field_105"), _rev=4, _gridRes=2), OWNER)
check("_rev and _gridRes in an AI page -> refused as internal keys",
      not r["ok"] and sum("internal key" in e for e in r["errors"]) == 2, r["errors"])
r = b.validate_strict("page", page(stat("field_105", _fieldLabel="Amount")), OWNER)
check("_fieldLabel inside a widget -> refused as an internal key",
      not r["ok"] and any("_fieldLabel: internal key" in e for e in r["errors"]), r["errors"])
img = {"id": "w_3", "type": "image", "x": 0, "y": 0, "w": 6, "h": 8,
       "config": {"fileSig": "abc", "fileExp": 1}}
r = b.validate_strict("page", page(img))
check("fileSig / fileExp on an image widget -> refused",
      not r["ok"] and any("fileSig: internal key" in e for e in r["errors"])
      and any("fileExp: internal key" in e for e in r["errors"]), r["errors"])
txt = {"id": "w_4", "type": "text", "x": 0, "y": 0, "w": 6, "h": 4, "config": {"title": "Hello"}}
r = b.validate_strict("page", page(txt))
check("a text widget is accepted as a literal", r["ok"], r["errors"])
r = b.validate_strict("page", page({"id": "w_5", "type": "section_header", "config": {}}))
check("an uncovered widget type (section_header) -> refused with the reason",
      not r["ok"] and any("not covered by the builder contract" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("page", page(stat("field_105"), invented=1))
check("an invented key -> refused, not ignored",
      not r["ok"] and any("invented: not allowed" in e for e in r["errors"]), r["errors"])
bad_view = {"id": "w_6", "type": "data", "_v": 2,
            "shared": {"tableId": "501"},
            "views": [{"viewId": "v_1", "type": "kanban", "typeConfig": {"stackFieldId": "field_101"}}]}
r = b.validate_strict("table", bad_view, OWNER)
check("a view field is checked against shared.tableId (kanban stack on text refused)",
      not r["ok"] and any("needs a select field" in e for e in r["errors"]), r["errors"])
check("table_ids_in finds every x-ref:table value",
      b.table_ids_in("page", page(stat("field_105"), chart("field_104"))) == ["501"])

# T2105: the record action bar (T2057 S2/S3) is the user's -- dropdowns, their
# groups, the bar order and an n8n button's static payload, in the shape northwind
# record layout 874 stores them. Before T2105 the read path cut all of it.
bar_header = {
    "visible": True, "title": "Akcje",
    "buttons": [
        {"buttonId": "btn_a", "label": "Gotowe", "action": {"kind": "setValues", "values": {}}},
        {"buttonId": "btn_b", "label": "Jutro", "dropdown": "dd_main", "group": "Odłóż do",
         "action": {"kind": "n8n", "url": "https://n8n.example/webhook/x", "payload": {"scope": "project"}}}],
    "dropdowns": [{"id": "dd_main", "label": "Termin", "icon": "CalendarDays",
                   "groups": [{"name": "Odłóż do", "icon": "CalendarClock"}]}],
    "barOrder": ["b:btn_a", "d:dd_main"],
}
layout = lambda h: {"_v": 1, "tableId": 501, "layouts": [{"layoutId": "rl_default", "name": "Default", "default": True,
                                 "sections": [{"id": "sec_1", "header": h,
                                               "body": {"kind": "composer", "grid": [], "widgets": {}}}],
                                 "headerGrid": [], "headerWidgets": {}}]}
r = b.validate_strict("record_layout", layout(bar_header))
check("a record section header with dropdowns, groups, barOrder and payload passes", r["ok"], r["errors"])
check("...and the read projection cuts none of it",
      not [p for p in b.project("record_layout", layout(bar_header))["removed"] if ".header." in p])
r = b.validate_strict("record_layout", layout(dict(bar_header, dropdowns=[{"id": "dd_main", "lable": "x"}])))
check("a misspelt dropdown key -> refused, not ignored",
      not r["ok"] and any("lable" in e for e in r["errors"]), r["errors"])
# Seven demo seeds wrote group entries as {id, desc}; the grid reads fieldId, so
# grouping on every seeded demo page was silently dead (fixed at the seeds).
r = b.validate_strict("table", {"id": "w_7", "type": "data", "_v": 2, "shared": {"tableId": "501"},
                                "views": [{"viewId": "v_1", "type": "table", "group": [{"id": "field_103"}]}]})
check("a group entry without fieldId ({id} as the demo seeds wrote it) -> refused",
      not r["ok"] and any("fieldId" in e for e in r["errors"]), r["errors"])

# ---- 6b. map + tree (T2121) ------------------------------------------------------
# 503 = projects: a Location field (text + field setting location: true, the way
# build_catalog copies it in), a plain text address, a self-link and a link out.
GEO = b.catalog_from_fields({
    "503": [{"id": "field_301", "name": "Name", "type": "textfield"},
            {"id": "field_302", "name": "Site", "type": "textfield", "location": True},
            {"id": "field_303", "name": "Address", "type": "textfield"},
            {"id": "field_304", "name": "Parent", "type": "linkrowfield", "link_table_id": 503},
            {"id": "field_305", "name": "Customer", "type": "linkrowfield", "link_table_id": 502},
            {"id": "field_306", "name": "Type", "type": "singleselectfield"},
            {"id": "field_307", "name": "Stop no", "type": "numberfield"}],
    "502": [{"id": "field_201", "name": "Name", "type": "textfield"}],
})


def geo_map(loc, **cfg):
    c = {"tableId": "503", "locationFieldId": loc, "labelFieldId": "field_301",
         "start": '{"address": "Testowo", "lat": 52.35, "lng": 14.56}', "endMode": "same",
         "colorRules": {"backgroundField": "field_306"}}
    c.update(cfg)
    return {"id": "w_m", "type": "map", "x": 0, "y": 0, "w": 24, "h": 32, "config": c}


def geo_tree(parent, **cfg):
    c = {"tableId": "503", "parentFieldId": parent, "startOpen": "roots",
         "slot2Fields": [{"fieldId": "field_306"}]}
    c.update(cfg)
    return {"id": "w_t", "type": "tree", "x": 0, "y": 0, "w": 10, "h": 20, "config": c}


r = b.validate_strict("page", page(geo_map("field_302"), geo_tree("field_304")), GEO)
check("a page with a map on a Location field and a tree on a self-link passes", r["ok"], r["errors"])
check("field_kinds: a Location field is text AND location, a plain one only text",
      b.field_kinds(GEO["tables"]["503"]["fields"]["field_302"]) == {"text", "location"}
      and b.field_kinds(GEO["tables"]["503"]["fields"]["field_303"]) == {"text"})
r = b.validate_strict("map", geo_map("field_303"), GEO)
check("map on a plain text column -> refused, and the reason says how to fix it",
      not r["ok"] and any("needs a Location field" in e and "field_meta.save" in e for e in r["errors"]),
      r["errors"])
r = b.validate_strict("map", geo_map("field_306"), GEO)
check("map on a select -> refused (no field_meta hint: a select cannot become Location)",
      not r["ok"] and any("needs a Location field" in e and "field_meta" not in e for e in r["errors"]),
      r["errors"])
r = b.validate_strict("map", geo_map("field_302", orderFieldId="field_301"), GEO)
check("map manual order on a text field -> refused (needs a number)",
      not r["ok"] and any("manual stop order needs a number" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("map", geo_map("field_302", plan={"order": [1], "at": 1}), GEO)
check("map plan (saved by the map itself) -> refused as an internal key",
      not r["ok"] and any("plan: internal key" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("map", geo_map("field_302", start='{"address": "Testowo"}'), GEO)
check("map start without coordinates -> refused (the map would show no start)",
      not r["ok"] and any("start: a location needs coordinates" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("map", geo_map("field_302", endMode="custom", end="Testowo"), None)
check("map end as plain text -> refused, even without a catalogue",
      not r["ok"] and any("end: a location needs coordinates" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("map", geo_map(""), GEO)
check("map without a location field -> refused", not r["ok"], r["errors"])
r = b.validate_strict("tree", geo_tree("field_305"), GEO)
check("tree parent on a link to ANOTHER table -> refused",
      not r["ok"] and any("must link" in e and "to itself" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("tree", geo_tree("field_306"), GEO)
check("tree parent on a select -> refused (needs a link)",
      not r["ok"] and any("parent link needs a link" in e for e in r["errors"]), r["errors"])
# T2264 (the maintainer 2026-11-22: no setting the connector cannot read or set): a legacy key
# the renderer STILL READS is in the contract, described as legacy, so it is accepted;
# a leftover nobody reads stays refused (x-legacyBag) -- probed with an invented key.
r = b.validate_strict("tree", geo_tree("field_304", labelFieldId="field_301"), GEO)
check("tree legacy labelFieldId (still read by the tree) -> accepted, described as legacy",
      r["ok"], r["errors"])
r = b.validate_strict("tree", geo_tree("field_304", titleFieldXyz="field_301"), GEO)
check("tree leftover nobody reads -> refused on the AI path (x-legacyBag)", not r["ok"], r["errors"])
r = b.validate_strict("page", page(geo_tree("field_304", tableId="999")), GEO)
check("tree on a table outside the tenant -> refused",
      not r["ok"] and any("does not exist in this tenant" in e for e in r["errors"]), r["errors"])

# ---- 6b2. T2264: nothing the panel stores is cut, every new key is checked ----------
def md_cell(**cell):
    c = {"fieldId": "field_105", "label": "Progress"}
    c.update(cell)
    return {"id": "w_md", "type": "master_detail", "x": 0, "y": 0, "w": 24, "h": 40, "config": {
        "envelope": {"_v": 2, "type": "data", "shared": {"databaseId": "baserow", "tableId": "501"},
                     "views": [{"viewId": "default", "name": "Cards", "type": "list", "sort": [], "group": [],
                                "typeConfig": {"slot1FieldId": "field_101", "slot2Fields": [c]}}],
                     "viewAccess": {"defaultViewId": "default", "allowUserSwitch": False}}}}

# the shape that started T2264 (pg_c146c5 / w_mranpmj43ym, slot2Fields[0])
old = md_cell(numberDisplay="progress", barColor="#22c55e", progressMax=100)
pr = b.project("page", page(old))
check("pg_c146c5 cell (numberDisplay / barColor / progressMax) -> nothing removed on read",
      not [x for x in pr["removed"] if "slot2Fields" in x], pr["removed"])
r = b.validate_strict("page", page(old), OWNER)
check("pg_c146c5 cell -> accepted as it is stored", r["ok"], r["errors"])
r = b.validate_strict("page", page(md_cell(progressMode="barValue", barColor="#22c55e", progressMax=100)), OWNER)
check("a card cell with a bar, a colour and a max -> accepted", r["ok"], r["errors"])
r = b.validate_strict("page", page(md_cell(progressMode="bar", barColor="green")), OWNER)
check("barColor 'green' -> refused, a colour is #rrggbb",
      not r["ok"] and any("#rrggbb" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("page", page(md_cell(progressMode="bar", progressMax=0)), OWNER)
check("progressMax 0 -> refused (greater than 0)",
      not r["ok"] and any("greater than 0" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("page", page(md_cell(progressMode="both")), OWNER)
check("progressMode 'both' -> refused (the renderer knows value / bar / barValue)", not r["ok"], r["errors"])
r = b.validate_strict("page", page(md_cell(progressMode="bar", barGlow=True)), OWNER)
check("an invented cell key -> still refused", not r["ok"], r["errors"])
# image (ai literal): its whole config, the click link too, goes through the connector
img = {"id": "w_img", "type": "image", "x": 0, "y": 0, "w": 6, "h": 6, "config": {"href": "https://example.com", "alt": "logo"}}
r = b.validate_strict("page", page(img), OWNER)
pr = b.project("page", page(img))
check("image href -> accepted and read back whole (B9)",
      r["ok"] and pr["config"]["views"][0]["sections"][0]["body"]["layout"][0]["config"].get("href") == "https://example.com",
      r["errors"])
# AI Extract on a table view (the maintainer 2026-11-22: into the connector, T2089 reversed)
ax = {"id": "w_ax", "type": "data", "x": 0, "y": 0, "w": 24, "h": 20, "_v": 2,
      "shared": {"databaseId": "baserow", "tableId": "501"},
      "views": [{"viewId": "v1", "name": "Grid", "type": "table", "sort": [], "group": [],
                 "typeConfig": {"aiExtract": {"sourceKind": "fields", "contextFieldIds": ["field_101"],
                                              "mapping": [{"label": "the amount", "fieldId": "field_105"}],
                                              "model": "sonnet", "auto": False}}}],
      "viewAccess": {"defaultViewId": "v1", "allowUserSwitch": False}}
r = b.validate_strict("page", page(ax), OWNER)
check("aiExtract on a table view -> accepted", r["ok"], r["errors"])
ax["views"][0]["typeConfig"]["aiExtract"]["mapping"][0]["fieldId"] = "field_999"
r = b.validate_strict("page", page(ax), OWNER)
check("aiExtract mapping to a field that does not exist -> refused", not r["ok"], r["errors"])
# a page tab hidden from Live
tab = page(img)
tab["views"][0]["hidden"] = True
r = b.validate_strict("page", tab, OWNER)
check("page tab hidden -> accepted", r["ok"], r["errors"])

# T2264 second pass: keys the panel writes or reads, found by the round-trip on production
# (all tenants, draft+live), each in the shape the tenant stores it.
def rl_widget(wid, w, header=None):
    return {"_v": 1, "tableId": 501, "layouts": [{"layoutId": "rl_default", "name": "Default", "default": True,
            "sections": [{"id": "sec_1", "header": header or {"visible": True, "title": "A"},
                          "body": {"kind": "composer", "grid": [{"i": wid, "x": 0, "y": 0, "w": 12, "h": 4}],
                                   "widgets": {wid: w}}}], "headerGrid": [], "headerWidgets": {}}]}

def no_cut(kind, cfg, what):
    r = b.validate_strict(kind, cfg)
    check(what + " -> accepted", r["ok"], r["errors"])
    removed = [p for p in b.project(kind, cfg)["removed"] if not p.endswith("._rev")]
    check(what + " -> nothing removed on read", not removed, removed)

PERMS = {"ownerOnly": True, "visibleTo": []}
# northwind record_layouts/857 w_pj_kon: who may link / unlink (FieldWidgetDisplayCfg OpRoles)
no_cut("record_layout", rl_widget("w_pj_kon", {"type": "field", "config": {
    "fieldId": "field_102", "editable": True, "editablePerms": PERMS, "allowLinkPerms": PERMS,
    "allowUnlinkPerms": PERMS, "aiSuggest": True, "linkValueDisplay": "cards"}}),
    "record field widget allowLinkPerms / allowUnlinkPerms / aiSuggest")
# fabrikam record_layouts/1256 + wingtip: a record section's own filters, a date-range dropdown
no_cut("record_layout", rl_widget("w_f", {"type": "field", "config": {"fieldId": "field_101"}}, header={
    "visible": True, "title": "Orders", "filterTableId": "501", "userDropdownsEnabled": True,
    "userDropdowns": [{"id": "dd_1", "fieldId": "field_104", "fieldUidt": "Date", "label": "Day",
                       "rangeEndFieldId": "field_104", "rangeEndFieldUidt": "Date", "workdaysOnly": True}]}),
    "record section header filterTableId + a date-range dropdown")
# trial1 record_forms/1472: a button whose address comes from a field; sandbox: selected rows
no_cut("record_layout", rl_widget("w_b", {"type": "buttons", "config": {}}, header={
    "visible": True, "title": "A", "buttons": [
        {"buttonId": "b1", "label": "Open", "action": {"kind": "url", "urlSource": "field", "urlFieldId": "field_101", "urlSection": "sec_1"}},
        {"buttonId": "b2", "label": "Tpl", "action": {"kind": "url", "urlSource": "template", "urlTemplate": "https://x/{field_101}"}},
        {"buttonId": "b3", "label": "Done", "action": {"kind": "setValues", "scope": "selected", "values": {}}}]}),
    "button url from a field / template, setValues on selected rows")
# T2494: the form a model reaches for was accepted here and refused on every press
def _set_values(v):
    return b.validate_strict("record_layout", rl_widget("w_b", {"type": "buttons", "config": {}}, header={
        "visible": True, "title": "A", "buttons": [{"buttonId": "b1", "label": "Done", "action": {
            "kind": "setValues", "scope": "selected", "values": {"field_101": v}}}]}))
for good in ("Returned", 3, True, None, {"mode": "dynamic", "src": "today"}):
    r = _set_values(good)
    check("setValues value %r -> accepted" % (good,), r["ok"], r["errors"])
for bad in ({"mode": "static", "value": "Returned"}, {"mode": "dynamic", "src": "whenever"}, ["Returned"]):
    r = _set_values(bad)
    check("setValues value %r -> refused, naming the right form" % (bad,),
          not r["ok"] and any("write the plain value itself" in e for e in r["errors"]), r["errors"])
# T2494: a list button without scope is drawn nowhere; an option id in a filter matches no row
_lb = lambda **act: b.validate_strict("table", _view_widget("table", {"buttons": [
    {"buttonId": "b1", "label": "Done", "action": dict({"kind": "setValues", "values": {"field_1": "x"}}, **act)}]}))
check("a list's setValues button with scope selected -> accepted", _lb(scope="selected")["ok"], _lb(scope="selected")["errors"])
check("...without scope -> refused, naming the scope", any('"scope": "selected"' in e for e in _lb()["errors"]), _lb()["errors"])
_opt = json.loads(json.dumps(OWNER))
_opt["tables"]["501"]["fields"]["field_103"].update(model="singleselectfield", options=["Out", "Returned", "2026"])
def _status_filter(v, op="single_select_equal", cat=_opt):
    w = _view_widget("table", {})
    w["shared"] = {"tableId": "501", "developerFilter": {"logicalOperator": "and", "conditions": [
        {"id": "c", "type": "condition", "field": "field_103", "operator": op, "value": v}]}}
    return b.validate_strict("table", w, cat)
for v in ("Out", "2026", "{status}", ""):
    check("select filter value %r -> accepted" % v, _status_filter(v)["ok"], _status_filter(v)["errors"])
for v, op in (("10267", "single_select_equal"), (10267, "not_equal")):
    r = _status_filter(v, op)
    check("select filter by option id %r -> refused, naming the options" % v,
          not r["ok"] and any("Out, Returned" in e for e in r["errors"]), r["errors"])
# sandbox record_layouts/1456: the flat body without sections, still read and written
flat = {"_v": 1, "tableId": 501, "layouts": [{"layoutId": "rl_flat", "name": "Flat", "default": True,
        "grid": [{"i": "w_f", "x": 0, "y": 0, "w": 12, "h": 4}],
        "widgets": {"w_f": {"type": "field", "config": {"fieldId": "field_101", "label": "Old", "helper": "h"}}},
        "headerGrid": [], "headerWidgets": {}}]}
removed = [p for p in b.project("record_layout", flat)["removed"] if not p.endswith("._rev")]
check("record layout without sections (legacy grid / widgets, label / helper) -> nothing removed on read",
      not removed, removed)
r = b.validate_strict("record_layout", flat)
check("...while a NEW layout from the AI still needs sections (required)",
      not r["ok"] and any("sections" in e for e in r["errors"]), r["errors"])
r = b.validate_strict("record_layout", rl_widget("w_t", {"type": "field", "config": {"fieldId": "field_101", "attachDisplay": "thumbs"}}))
check("a record field widget's attachDisplay (nothing reads it) -> refused", not r["ok"], r["errors"])
# fabrikam x_mvgj6m9706w: the condition's stat editor writes goal / comparison / sparkline;
# a chart's labelLayout (CommonFields); sandbox x_t2169prog: the progress bar's jump
vw = {"source": "stat", "rule": {"operator": "higher_than", "value": 1},
      "stat": {"tableId": "501", "aggregation": "avg", "field": "field_105", "multiAgg": None,
               "goal": {"enabled": True, "target": 10},
               "comparison": {"enabled": True, "period": "quarter", "goodDirection": "down"},
               "sparkline": {"enabled": False}}}
ch2 = chart("field_103")
ch2["config"].update(labelLayout="stacked", visibleWhen=vw,
                     statJump={"enabled": True, "pageId": "pg_x"}, statJumpPerms=PERMS)
r = b.validate_strict("page", page(ch2), OWNER)
check("chart with labelLayout, statJump and a stat condition carrying goal / comparison -> accepted", r["ok"], r["errors"])
check("...and nothing of it is removed on read",
      not [p for p in b.project("page", page(ch2))["removed"] if "_fieldLabel" not in p])
# a stat's drill list with its own print switch (T1929); a page tab's flat pdf keys
s2 = stat("field_105", listTable={"allowPanelPdf": False, "allowPanelPdfPerms": PERMS})
tabp = page(s2)
tabp["views"][0].update(allowPdf=True, pdfOrientation="landscape")
r = b.validate_strict("page", tabp, OWNER)
check("drill list allowPanelPdf + page tab legacy allowPdf / pdfOrientation -> accepted", r["ok"], r["errors"])
# wingtip: legacy list add switch and calendar colour, both still read
tv = {"id": "w_tv", "type": "data", "x": 0, "y": 0, "w": 24, "h": 20, "_v": 2,
      "shared": {"databaseId": "baserow", "tableId": "501"},
      "views": [{"viewId": "v1", "name": "List", "type": "list", "sort": [], "group": [],
                 "typeConfig": {"slot1FieldId": "field_101", "addViaForm": False, "colorByFieldId": "field_103"}}],
      "viewAccess": {"defaultViewId": "v1", "allowUserSwitch": False}}
r = b.validate_strict("page", page(tv), OWNER)
check("typeConfig addViaForm / colorByFieldId (legacy, still read) -> accepted", r["ok"], r["errors"])
tv["views"][0]["typeConfig"]["columns"] = {"field_101": {"visible": True, "editable": True}}
r = b.validate_strict("page", page(tv), OWNER)
check("a column's editable (nothing reads it) -> still refused", not r["ok"], r["errors"])
r = b.validate_strict("page", page(img, name="Monitoring"), OWNER)
check("a page root name (readOnly leftover) -> refused on the AI path", not r["ok"], r["errors"])

# ---- T2278: a choice list (named filters, T2275) -- read, create, edit --------------
def choice_page(dd):
    w = {"id": "w_cd", "type": "data", "x": 0, "y": 0, "w": 24, "h": 20, "_v": 2,
         "shared": {"databaseId": "baserow", "tableId": "501"},
         "views": [{"viewId": "v1", "name": "List", "type": "table", "sort": [], "group": [],
                    "typeConfig": {"userDropdownsEnabled": True, "userDropdowns": [dd]}}],
         "viewAccess": {"defaultViewId": "v1", "allowUserSwitch": False}}
    return page(w)

def choice_dd(**over):
    dd = {"id": "drop_st", "label": "Stan", "icon": "ListChecks",
          "choices": [{"id": "ch_real", "label": "In progress", "filters": {"logicalOperator": "and", "conditions": [
                           {"id": "c1", "type": "condition", "field": "field_103", "operator": "equal", "value": "Open"}]}},
                      {"id": "ch_done", "label": "Done", "icon": "Check", "filters": {"logicalOperator": "or", "conditions": [
                           {"id": "c2", "type": "condition", "field": "field_105", "operator": "gt", "value": 0}]}},
                      {"id": "ch_all", "label": "Everything", "filters": {"logicalOperator": "and", "conditions": []}}],
          "defaultCondition": "choice", "defaultValue": "ch_real"}
    dd.update(over)
    return dd

def choice_errs(dd, cat=OWNER):
    return b.validate_strict("page", choice_page(dd), cat)

r = choice_errs(choice_dd())
check("T2278 a choice list with 3 options and a default -> accepted (with the catalogue)", r["ok"], r["errors"])
_p = b.project("page", choice_page(choice_dd()))
check("T2278 read: the options are NOT cut by project()",
      not [x for x in _p["removed"] if "choices" in x] and
      _p["config"]["views"][0]["sections"][0]["body"]["layout"][0]["views"][0]["typeConfig"]["userDropdowns"][0]["choices"]
      == choice_dd()["choices"], _p["removed"])
check("T2278 read: a stored choice list is not blocking", not _p["blocking"], _p["blocking"])
r = choice_errs(choice_dd(defaultValue="ch_gone"))
check("T2278 a default naming no option -> refused, and the message lists the options",
      not r["ok"] and any("ch_gone" in e and "ch_real" in e for e in r["errors"]), r["errors"])
_d = choice_dd(); _d["choices"][1]["id"] = "ch_real"
r = choice_errs(_d)
check("T2278 repeated option ids -> refused", not r["ok"] and any("repeats" in e for e in r["errors"]), r["errors"])
r = choice_errs(choice_dd(fieldId="field_103"))
check("T2278 fieldId on a choice list -> refused", not r["ok"] and any("bound to no field" in e for e in r["errors"]), r["errors"])
r = choice_errs(choice_dd(defaultCondition="is"))
check("T2278 another operator on a choice list -> refused", not r["ok"], r["errors"])
r = choice_errs(choice_dd(choices=[]))
check("T2278 an empty choice list -> refused", not r["ok"], r["errors"])
r = choice_errs({"id": "drop_x", "label": "X", "fieldId": "field_103", "defaultCondition": "choice"})
check("T2278 'choice' without choices -> refused", not r["ok"] and any("belongs to a choice list" in e for e in r["errors"]), r["errors"])
_d = choice_dd(); _d["choices"][0]["filters"]["conditions"][0]["field"] = "field_999"
r = choice_errs(_d)
check("T2278 an option's condition on a field that does not exist -> refused (as on a tab)",
      not r["ok"] and any("choices[0]" in e and "field_999" in e for e in r["errors"]), r["errors"])
_d = choice_dd(); _d["choices"][1]["filters"]["conditions"][0]["field"] = "field_106"
check("T2278 an option's condition on a role-hidden field: owner yes, technician no",
      choice_errs(_d)["ok"] and not choice_errs(_d, TECH)["ok"])
_d = choice_dd(); _d["choices"][0]["color"] = "red"
r = choice_errs(_d)
check("T2278 an unknown key on an option -> refused", not r["ok"] and any("color" in e for e in r["errors"]), r["errors"])
_d = choice_dd(); del _d["choices"][2]["label"]
check("T2278 an option without a label -> refused", not choice_errs(_d)["ok"])
r = choice_errs({"id": "dd_s", "label": "Status", "fieldId": "field_103", "defaultCondition": "is", "defaultValue": "Open"})
check("T2278 control: an ordinary field dropdown is untouched by the check", r["ok"], r["errors"])
check("T2278 structure-only validation (no catalogue) runs the check too",
      not b.validate_strict("page", choice_page(choice_dd(defaultValue="nope")))["ok"])

# ---- 6b2. T2168: a section link dropdown that filters other tables too ------------
# 501 orders link to 502 customers (field_102). 503 = tasks: one link to 502
# (field_301), one link to 501 (field_302), a text (field_303).
SEC = b.catalog_from_fields({
    "501": [{"id": "field_101", "name": "Order", "type": "textfield"},
            {"id": "field_102", "name": "Customer", "type": "linkrowfield", "link_table_id": 502},
            {"id": "field_103", "name": "Status", "type": "singleselectfield"}],
    "502": [{"id": "field_201", "name": "Name", "type": "textfield"}],
    "503": [{"id": "field_301", "name": "Client", "type": "linkrowfield", "link_table_id": 502},
            {"id": "field_302", "name": "Order", "type": "linkrowfield", "link_table_id": 501},
            {"id": "field_303", "name": "Note", "type": "textfield"}],
})


def also_page(also, field="field_102"):
    p = page()
    p["views"][0]["sections"][0]["header"] = {
        "visible": True, "title": "Board", "filterTableId": "501", "userDropdownsEnabled": True,
        "userDropdowns": [{"id": "dd_c", "label": "Customer", "fieldId": field,
                           "fieldUidt": "LinkToAnotherRecord" if field == "field_102" else "SingleSelect",
                           "defaultCondition": "link_row_has", "alsoTables": also}]}
    return p


def also_errs(also, field="field_102"):
    return b.validate_strict("page", also_page(also, field), SEC)


r = also_errs([{"table": "503", "fieldId": "field_301"}])
check("T2168 alsoTables: a link field to the SAME table -> accepted", r["ok"], r["errors"])
r = also_errs([{"table": "503", "fieldId": None}])
check("T2168 alsoTables: fieldId null (table switched off) -> accepted", r["ok"], r["errors"])
r = also_errs([{"table": "503", "fieldId": "field_302"}])
check("T2168 alsoTables: a link to ANOTHER table -> refused, and the reason names the table",
      not r["ok"] and any("links to another table" in e for e in r["errors"]), r["errors"])
r = also_errs([{"table": "503", "fieldId": "field_303"}])
check("T2168 alsoTables: a text field -> refused (needs a link)", not r["ok"] and any("link" in e for e in r["errors"]), r["errors"])
r = also_errs([{"table": "503", "fieldId": "field_102"}])
check("T2168 alsoTables: a field of a different table -> refused", not r["ok"], r["errors"])
r = also_errs([{"table": "599", "fieldId": "field_301"}])
check("T2168 alsoTables: a table that does not exist -> refused", not r["ok"] and any("does not exist" in e for e in r["errors"]), r["errors"])
r = also_errs([{"table": "503", "fieldId": "field_301"}, {"table": "503", "fieldId": None}])
check("T2168 alsoTables: one table twice -> refused", not r["ok"] and any("twice" in e for e in r["errors"]), r["errors"])
r = also_errs([{"table": "503", "fieldId": "field_301"}], field="field_103")
check("T2168 alsoTables on a dropdown that is not on a link field -> refused",
      not r["ok"] and any("only a dropdown on a link field" in e for e in r["errors"]), r["errors"])
r = also_errs([{"tableId": "503", "fieldId": "field_301"}])
check("T2168 alsoTables: 'tableId' instead of 'table' -> refused (it would count as page reach)", not r["ok"], r["errors"])
check("T2168 the designer's lenient path takes the same page", not pageconfig_schema.validate_page_config(also_page([{"table": "503", "fieldId": "field_301"}])))
_e = pageconfig_schema.validate_page_config(also_page([{"tableId": "503", "fieldId": "field_301"}]))
check("T2168 lenient path: 'tableId' in an entry -> refused", any("only 'table' and 'fieldId'" in e for e in _e), _e)
_e = pageconfig_schema.validate_page_config(also_page([{"table": "501", "fieldId": "field_102"}]))
check("T2168 lenient path: the section's own table -> refused", any("own filter table" in e for e in _e), _e)
_e = pageconfig_schema.validate_page_config(also_page([{"table": "503", "fieldId": "301"}]))
check("T2168 lenient path: a bare field id -> refused", any("field_<id>" in e for e in _e), _e)

# ---- 6c. the eight beta widgets (T2121 stage 2) -----------------------------------
# 601 = jobs on vans: text, a select, a link to 602 (vans, which carry a number
# capacity), two date-times, a number of hours. 603 = a table OUTSIDE the catalogue.
OPS = b.catalog_from_fields({
    "601": [{"id": "field_401", "name": "Job", "type": "textfield"},
            {"id": "field_402", "name": "Stage", "type": "singleselectfield"},
            {"id": "field_403", "name": "Van", "type": "linkrowfield", "link_table_id": 602},
            {"id": "field_404", "name": "Starts", "type": "datefield"},
            {"id": "field_405", "name": "Ends", "type": "datefield"},
            {"id": "field_406", "name": "Hours", "type": "numberfield"},
            {"id": "field_407", "name": "Priority", "type": "singleselectfield"}],
    "602": [{"id": "field_501", "name": "Plate", "type": "textfield"},
            {"id": "field_502", "name": "Capacity h", "type": "numberfield"}],
})


def w(wtype, **cfg):
    return {"id": "w_" + wtype, "type": wtype, "x": 0, "y": 0, "w": 12, "h": 20, "config": cfg}


def ok_(name, kind, value):
    r = b.validate_strict(kind, value, OPS)
    check(name, r["ok"], r["errors"])


def refused(name, kind, value, needle):
    r = b.validate_strict(kind, value, OPS)
    check(name, not r["ok"] and any(needle in e for e in r["errors"]), r["errors"])


SCHED = dict(tableId="601", resourceFieldId="field_403", startFieldId="field_404", endFieldId="field_405",
             labelFieldId="field_401", scale="week", hoursFieldId="field_406", capacityFieldId="field_502")
ok_("scheduler on a link resource, capacity from the van passes", "scheduler", w("scheduler", **SCHED))
refused("scheduler resource on text -> refused", "scheduler",
        w("scheduler", **dict(SCHED, resourceFieldId="field_401", capacityFieldId="")), "resource rows needs a select/link")
refused("scheduler capacity with a SELECT resource -> refused (read from the linked record)", "scheduler",
        w("scheduler", **dict(SCHED, resourceFieldId="field_402")), "needs resourceFieldId to be a link field")
refused("scheduler capacity naming a field of the JOBS table -> refused", "scheduler",
        w("scheduler", **dict(SCHED, capacityFieldId="field_406")), "unknown or hidden field field_406")
refused("scheduler start on a number -> refused", "scheduler",
        w("scheduler", **dict(SCHED, startFieldId="field_406")), "block start needs a date")
ok_("matrix select x select passes", "matrix",
    w("matrix", tableId="601", rowFieldId="field_407", colFieldId="field_402", sortFieldId="field_406", sortDir="desc"))
refused("matrix columns from a link -> refused", "matrix",
        w("matrix", tableId="601", rowFieldId="field_407", colFieldId="field_403"), "matrix columns needs a select")
ok_("timer with a link and a linked-table filter passes", "timer",
    w("timer", tableId="601", startFieldId="field_404", endFieldId="field_405", durationFieldId="field_406",
      linkFieldId="field_403", noteFieldId="field_401",
      linkFilter={"logicalOperator": "and", "conditions": [{"field": "field_501", "operator": "contains", "value": "PO"}]}))
refused("timer link filter on a field of the WRONG table -> refused", "timer",
        w("timer", tableId="601", startFieldId="field_404", linkFieldId="field_403",
          linkFilter={"logicalOperator": "and", "conditions": [{"field": "field_401", "operator": "contains", "value": "x"}]}),
        "unknown or hidden field field_401 in table")
refused("timer note on a number -> refused", "timer",
        w("timer", tableId="601", startFieldId="field_404", noteFieldId="field_406"), "note needs a text")
ok_("scanner on a text code passes", "scanner", w("scanner", tableId="601", codeFieldId="field_401", onHit="open"))
refused("scanner code on a date -> refused", "scanner", w("scanner", tableId="601", codeFieldId="field_404"),
        "code needs a text/number")
ok_("wizard passes", "wizard", w("wizard", tableId="601", formId=""))
ok_("activity over two tables passes", "activity", w("activity", tableIds=[601, "602"], window="30d", limit=20))
refused("activity on a table outside the tenant -> refused", "activity", w("activity", tableIds=[601, 603]),
        "tableIds[1]: table 603 does not exist")
check("table_ids_in reads a LIST of tables", b.table_ids_in("activity", w("activity", tableIds=[601, 602])) == ["601", "602"])
RULE = {"key": "r_late", "label": "Late jobs", "tableId": "601", "aggregation": "sum", "field": "Hours",
        "op": "gt", "threshold": 40, "severity": "red",
        "filters": {"logicalOperator": "and", "conditions": [{"field": "field_402", "operator": "equal", "value": "Late"}]}}
ok_("alert rule summing a number field by TITLE passes", "alerts", w("alerts", rules=[RULE]))
refused("alert rule naming the field by id -> refused (the board stores the title)", "alerts",
        w("alerts", rules=[dict(RULE, field="field_406")]), "unknown or hidden field field_406")
refused("alert rule summing a text field -> refused", "alerts",
        w("alerts", rules=[dict(RULE, field="Job")]), "measured number needs a number")
refused("alert rule on a table outside the tenant -> refused", "alerts",
        w("alerts", rules=[dict(RULE, tableId="603")]), "table 603 does not exist")
CALC_IN = [{"key": "price", "label": "Price", "kind": "number", "default": 100},
           {"key": "qty", "label": "Qty", "kind": "number", "default": 0},
           {"key": "vat", "label": "VAT", "kind": "select", "options": [{"value": 23}, {"value": 8}]}]
CALC_OUT = [{"key": "net", "label": "Net", "formula": "field('Price') * field('Qty')"},
            {"key": "gross", "label": "Gross", "formula": "field('Net') * (1 + field('VAT') / 100)"},
            {"key": "per", "label": "Per unit", "formula": "field('Net') / field('Qty')"}]
ok_("calculator: later result by label, division by zero tolerated", "calculator",
    w("calculator", inputs=CALC_IN, outputs=CALC_OUT))
refused("calculator formula with a syntax error -> refused", "calculator",
        w("calculator", inputs=CALC_IN, outputs=[{"key": "x", "label": "X", "formula": "field('Price') +"}]),
        "outputs[0].formula: Unexpected token")
refused("calculator formula naming an unknown input -> refused", "calculator",
        w("calculator", inputs=CALC_IN, outputs=[{"key": "x", "label": "X", "formula": "field('Discount') * 2"}]),
        "Unknown field: Discount")
refused("calculator formula reading a LATER result -> refused (order matters)", "calculator",
        w("calculator", inputs=CALC_IN, outputs=[CALC_OUT[1], CALC_OUT[0]]), "Unknown field: Net")
refused("calculator key repeated across inputs and outputs -> refused", "calculator",
        w("calculator", inputs=CALC_IN, outputs=[{"key": "price", "label": "P2", "formula": "1"}]), "price repeats")
r = b.validate_strict("calculator", w("calculator", inputs=CALC_IN,
                      outputs=[{"key": "x", "label": "X", "formula": "field('Nope') +"}]))
check("calculator formulas are checked without a catalogue too", not r["ok"], r["errors"])

# ---- 7. the designer's lenient path is untouched --------------------------------

src = open(os.path.join(ROOT, "backend", "pageconfig_schema.py"), encoding="utf-8").read()
check("pageconfig_schema (designer path) does not call builder_schema",
      "builder_schema" not in src)
page_sample = json.load(open(os.path.join(SAMPLES, "page.json"), encoding="utf-8"))["config"]
check("the page sample still passes the lenient validate_page_config",
      pageconfig_schema.validate_page_config(page_sample) == [])

print()
if FAILS:
    print("FAILED %d:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    print()
    print("  The builder contract (backend/schemas/) has drifted from the frontend or")
    print("  from its own rules. A MISSING/ORPHAN line names the type and the direction.")
    sys.exit(1)
print("builder contract OK (%d schemas, %d keys, registry %d types mirrored)"
      % (len(b.kinds()), len(rows), len(reg)))
