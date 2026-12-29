# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/builder_schema.py -- T2069 (AI Builder A): the contract of what can be
# built in EDABLO, and the STRICT validation an AI-generated config must pass
# before anything stores it.
#
# WHERE THE CONTRACT LIVES. backend/schemas/widgets/<type>.json (one file per
# page-widget type, file name == the key in frontend/src/widgets/registry.js) and
# backend/schemas/structures/<name>.json (page section, menu, record layout,
# record form). Plain .json, not Python dicts, so the frontend-side mirror test
# and the docs generator read the SAME copy instead of a second one that drifts
# (decision recorded in T2069). backend/schemas/fragments/*.json are shared
# pieces (the filter tree, the visibility keys) spliced in by "x-use" at load
# time -- the schema handed to a validator is always fully expanded.
#
# THE DIALECT IS ai_output.validate's, on purpose. call_structured() checks a
# model answer with that validator, and it understands type (incl. a type LIST),
# properties, required, items, enum, additionalProperties, min/max, min/maxLength
# -- and NOT anyOf/oneOf/$ref (T1755 Verify). A schema written outside that
# subset would validate on one belt and not the other. Our own annotations are
# all "x-"-prefixed, which the validator ignores:
#   description  EN sentence: what the user sees when the key has a value
#   x-pl         the same sentence in Polish (the B dictionary, key_dictionary())
#   x-ref        "table" | "field": the value names a tenant table / a field
#   x-fieldKinds for x-ref field: which field kinds the key accepts
#   x-fieldKindsBy  the kinds depend on a sibling value ({key, map}): a stat
#                field is a number for `sum`, a date for `earliest_date`
#   x-selfLink   with x-ref field: the link must point back at the SAME table
#                (a tree's parent field, HierarchyCfg.selfLinkFields)
#   x-ref        also "fieldTitle": the value is a field TITLE, not field_N
#                (the alert board's rules)
#   x-fieldOf    with x-ref field: the field lives on the table the named
#                SIBLING link field points at (scheduler capacity on the resource)
#   x-check      a named whole-object check in builder_checks.CHECKS (calculator
#                formulas, choice-list dropdowns)
#   x-sameLinkAs a list of {table, fieldId}: each fieldId must link to the same
#                table as the named SIBLING link field (section alsoTables, T2168)
#   x-format     "location": a string holding a serialized location WITH lat/lng
#                (a route map's start / end); "hex": a #rrggbb colour (a bar
#                colour, T2264); "positive": a number greater than 0 (a bar max).
#                The checks live in builder_formats.py
#   x-table      "linked": a filter tree on the table the SIBLING fieldId links to
#   x-tableFrom  "shared.tableId": the object's table is named by a child (the
#                data envelope), and governs the siblings (views[]) too
#   x-dispatch   a page-layout item: held to the schema of ITS OWN type (no
#                oneOf in the dialect, so the per-type choice is made here)
#   x-values     an object of arbitrary keys whose every VALUE has this schema
#                (record widgets keyed by id)
#   x-props      load-time mixin: merge these fragments' properties in
#   x-extraViews {types, props}  with x-props envelope_props: view types this host
#                adds to the shared views[].type enum, and the fragments whose keys
#                its typeConfig gains (linked record widget: chart / view_chart).
#                Carried down to the typeConfig node as x-moreProps.
#   x-legacyBag  the node is known to carry leftovers of an older shape; they
#                are refused on the AI path and only stripped by strip_internal
#                when a STORED config is held to the contract
#   readOnly     server/bookkeeping key: an AI config carrying it is refused
#
# TWO MODES, and the lenient one is not here. The designer's own writes keep
# going through pageconfig_schema.validate_page_config / recordlayout_schema,
# UNCHANGED -- a hand-saved config must never start failing with 422 because the
# AI path got a stricter contract. Only validate_strict() below is new, and
# nothing in the designer path calls it.
#
# NOTHING IS DROPPED SILENTLY. Operator (T1755) repairs a view by dropping what
# does not survive; a BUILDER answer is not repaired, it is refused, and every
# reason is returned so the model (or the human in the preview) can fix it.
# Strict validation of a config with two bad fields names both.

import json
import os
import re

from . import ai_output
# x-format checks (location, hex, positive): leaf functions of one value each,
# split out at the 900-line cap (T2264)
from .builder_checks import CHECKS as _CHECKS, option_name_errors
from .builder_formats import FORMATS as _FORMATS

__all__ = [
    "SCHEMA_DIR", "kinds", "widget_kinds", "structure_kinds", "load_schema",
    "not_covered", "internal_keys", "validate_strict", "key_dictionary",
    "field_kind", "field_kinds", "build_catalog", "catalog_from_fields", "table_ids_in",
    "strip_internal", "project", "graft_internal",
]

SCHEMA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schemas")
_WIDGETS = os.path.join(SCHEMA_DIR, "widgets")
_STRUCTURES = os.path.join(SCHEMA_DIR, "structures")
_FRAGMENTS = os.path.join(SCHEMA_DIR, "fragments")
NOT_COVERED_FILE = os.path.join(_WIDGETS, "_not_covered.json")

_cache = {}


def _stems(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(f[:-5] for f in os.listdir(folder)
                  if f.endswith(".json") and not f.startswith("_"))


def widget_kinds():
    return _stems(_WIDGETS)


def structure_kinds():
    return _stems(_STRUCTURES)


def kinds():
    return widget_kinds() + structure_kinds()


def not_covered():
    """{registry type: reason} for the page widgets this contract deliberately
    does not describe yet. The mirror test accepts a registry type that is
    EITHER here or has a schema -- never neither, never both."""
    with open(NOT_COVERED_FILE, encoding="utf-8") as fh:
        raw = json.load(fh)
    return {k: v for k, v in raw.items() if not k.startswith("$")}


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _expand(node, depth=0):
    """Splice every {"x-use": "<fragment>", ...overrides} in place.

    Keys written next to x-use win over the fragment's, so a site can keep the
    shared shape and still say what the key means THERE (its own description).
    Depth-capped: a fragment that uses itself is a bug in the schema, and an
    error says so instead of recursing until Python gives up."""
    if depth > 12:
        raise ValueError("builder schema: x-use nested deeper than 12 -- a fragment uses itself?")
    if isinstance(node, list):
        return [_expand(n, depth) for n in node]
    if not isinstance(node, dict):
        return node
    if "x-use" in node:
        frag = _read(os.path.join(_FRAGMENTS, node["x-use"] + ".json"))
        merged = dict(frag)
        merged.update({k: v for k, v in node.items() if k != "x-use"})
        return _expand(merged, depth + 1)
    if "x-props" in node:
        # A shared SET of keys (the title/description block, the frame, the role
        # gate) merged into this object's own properties; the object's own
        # definition of a key wins, so a site can narrow or redescribe it.
        props = {}
        for name in list(node["x-props"]) + list(node.get("x-moreProps") or []):
            props.update(_read(os.path.join(_FRAGMENTS, name + ".json")).get("properties") or {})
        props.update(node.get("properties") or {})
        # T2169 S7: view types only THIS host takes (the chart is a view of the linked
        # record widget, never of a page widget -- viewTypes.LINKED_EXTRA_VIEW_TYPES).
        extra = node.get("x-extraViews")
        if isinstance(extra, dict) and isinstance(props.get("views"), dict):
            props["views"] = json.loads(json.dumps(props["views"]))   # the fragment is shared: copy before widening
            ip = props["views"]["items"]["properties"]
            ip["type"]["enum"] = list(ip["type"]["enum"]) + [t for t in (extra.get("types") or []) if t not in ip["type"]["enum"]]
            if extra.get("props") and isinstance(ip.get("typeConfig"), dict):
                ip["typeConfig"]["x-moreProps"] = list(extra["props"])   # read by the x-props branch below it
        merged = {k: v for k, v in node.items() if k not in ("x-props", "x-extraViews", "x-moreProps")}
        merged["properties"] = props
        return _expand(merged, depth + 1)
    return {k: _expand(v, depth) for k, v in node.items()}


def load_schema(kind):
    """The fully expanded schema for a widget type or a structure name."""
    if kind not in _cache:
        for folder in (_WIDGETS, _STRUCTURES):
            path = os.path.join(folder, kind + ".json")
            if os.path.isfile(path):
                _cache[kind] = _expand(_read(path))
                break
        else:
            raise KeyError("no builder schema for %r (known: %s)" % (kind, ", ".join(kinds())))
    return _cache[kind]


# ---- walking a schema alongside a value -------------------------------------

def _children(value, schema, path):
    """(child value, child schema, child path) for every child the schema
    describes -- the same traversal ai_output._walk does, kept to it."""
    if isinstance(value, dict):
        for key, sub in (schema.get("properties") or {}).items():
            if key in value:
                yield key, value[key], sub, "%s.%s" % (path, key)
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, el in enumerate(value):
            yield None, el, schema["items"], "%s[%d]" % (path, i)


def _readonly_errors(value, schema, path, out):
    for _key, child, sub, cpath in _children(value, schema, path):
        if not isinstance(sub, dict):
            continue
        if sub.get("readOnly"):
            out.append("%s: internal key -- set by the server, an AI config must not carry it" % cpath)
            continue
        _readonly_errors(child, sub, cpath, out)


def internal_keys(kind):
    """Every readOnly path in a schema, e.g. '$._rev' -- the explicit list of
    what the AI never generates (T2069 decision 2)."""
    out = []

    def walk(schema, path):
        if not isinstance(schema, dict):
            return
        for key, sub in (schema.get("properties") or {}).items():
            p = "%s.%s" % (path, key)
            if isinstance(sub, dict) and sub.get("readOnly"):
                out.append(p)
            else:
                walk(sub, p)
        if isinstance(schema.get("items"), dict):
            walk(schema["items"], path + "[]")

    walk(load_schema(kind), "$")
    return out


# ---- field kinds --------------------------------------------------------------
# By uidt, not by Baserow model: Currency/Percent/Duration are separate uidts on
# the frontend and one model (numberfield) on the server, and the pickers the
# designer uses filter by uidt (StatTile/Config.jsx NUM/DATE lists).
_NUMBER = {"Decimal", "Number", "Currency", "Percent", "Rating", "Count", "Rollup",
           "AutoNumber", "Duration", "Year", "FormulaNumber"}
_DATE = {"Date", "DateTime", "CreatedTime", "LastModifiedTime", "FormulaDate"}
_SELECT = {"SingleSelect", "MultiSelect"}
_LINK = {"LinkToAnotherRecord"}
_BOOL = {"Checkbox", "FormulaBoolean"}

_KIND_WORDS = {"number": "number", "date": "date", "select": "select",
               "link": "link", "boolean": "checkbox", "text": "text",
               "location": "Location", "user": "user"}


# A field described by its Baserow MODEL only (a fixture, an export) -- the
# same classification, keyed the other way. Formulas have no fixed kind without
# their formula_type, so a bare formulafield reads as text; _fetch_schema always
# supplies the resolved uidt, so this only matters off the live path.
_MODEL_KIND = {"numberfield": "number", "ratingfield": "number", "countfield": "number",
               "rollupfield": "number", "autonumberfield": "number", "durationfield": "number",
               "datefield": "date", "createdonfield": "date", "lastmodifiedfield": "date",
               "singleselectfield": "select", "multipleselectfield": "select",
               "linkrowfield": "link", "booleanfield": "boolean"}


def field_kind(field):
    field = field or {}
    if not field.get("uidt") and field.get("model"):
        return _MODEL_KIND.get(str(field["model"]), "text")
    u = str(field.get("uidt") or "")
    if u in _NUMBER:
        return "number"
    if u in _DATE:
        return "date"
    if u in _SELECT:
        return "select"
    if u in _LINK:
        return "link"
    if u in _BOOL:
        return "boolean"
    return "text"


def field_kinds(field):
    """Every kind a field answers to: its type's kind, plus `location` when its
    EDABLO field settings say so (location: true on a text column, T829/T2116;
    build_catalog copies the flag in). A Location field stays `text` for every
    key that accepts text -- the flag adds a kind, it never takes one away."""
    out = {field_kind(field)}
    if (field or {}).get("location") is True:
        out.add("location")
    if "Collaborator" in str((field or {}).get("uidt") or "") or (field or {}).get("model") == "multiplecollaboratorsfield":
        out.add("user")        # T2628: a timer's person
    return out


_FID =re.compile(r"^(?:field_)?(\d+)$")


def _norm_fid(v):
    m = _FID.match(str(v if v is not None else "").strip())
    return ("field_" + m.group(1)) if m else None


def _table_entry(catalog, tid):
    return (catalog.get("tables") or {}).get(str(tid).strip())


def _wanted_kinds(sub, siblings):
    """x-fieldKinds, or x-fieldKindsBy: the kinds depend on a SIBLING value --
    a stat's field must be a number for `sum` and a date for `earliest_date`."""
    by = sub.get("x-fieldKindsBy")
    if isinstance(by, dict) and isinstance(siblings, dict):
        picked = (by.get("map") or {}).get(str(siblings.get(by.get("key"), "")))
        if picked is not None:
            return picked
    return sub.get("x-fieldKinds")


def _field_errors(fid_raw, sub, table, path, out, siblings=None):
    """One x-ref:field value against the table in context. Returns the field."""
    if fid_raw in (None, ""):
        return None   # emptiness is the structural schema's business (required / minLength)
    if table is None:
        out.append("%s: field %s names a column, but no table is known here" % (path, fid_raw))
        return None
    if sub.get("x-ref") == "fieldTitle":
        # T2121: the alert board stores a rule's field by its TITLE (RuleEditor)
        fid = None
        field = next((f for f in (table.get("fields") or {}).values()
                      if str(f.get("title")) == str(fid_raw)), None)
    else:
        fid = _norm_fid(fid_raw)
        field = (table.get("fields") or {}).get(fid) if fid else None
    if field is None:
        seen = table.get("_unknown_seen")
        if isinstance(seen, set) and fid:
            seen.add(fid)
        if fid and fid in (table.get("dead_ok") or ()):
            # T2164: a column deleted from the table that the STORED config
            # already names (a stale colOrder entry the panel tolerates). Not
            # this proposal's doing -- refusing it refused the whole page.
            return None
        if table.get("complete"):
            # T2164: the caller sees EVERY field of this table (nothing is
            # role-stripped), so "unknown" can only mean "gone" -- say that.
            out.append("%s: field %s no longer exists in table %s"
                       % (path, fid_raw, table.get("name") or table.get("id")))
            return None
        # Unknown and hidden-for-this-role read the SAME, deliberately (T1100):
        # the catalogue is already role-stripped, and a message that told the two
        # apart would leak the existence of a column the caller may not see.
        out.append("%s: unknown or hidden field %s in table %s"
                   % (path, fid_raw, table.get("name") or table.get("id")))
        return None
    want = _wanted_kinds(sub, siblings)
    if want and not (field_kinds(field) & set(want)):
        hint = ""
        if "location" in want and field_kind(field) == "text":
            # The one kind a proposal can fix by itself: Location is a field
            # SETTING on a text column (T2116), not a Baserow type.
            hint = " -- turn Location on in its field settings first (field_meta.save {\"location\": true})"
        out.append("%s: %s needs a %s field, %r is %s%s"
                   % (path, sub.get("x-role") or "this key",
                      "/".join(_KIND_WORDS.get(k, k) for k in want),
                      field.get("title"), _KIND_WORDS.get(field_kind(field)), hint))
    elif sub.get("x-selfLink") and str(field.get("link_table_id") or "") != str(table.get("id") or ""):
        out.append("%s: %s must link %s to itself, %r links elsewhere"
                   % (path, sub.get("x-role") or "this key",
                      table.get("name") or table.get("id"), field.get("title")))
    return field


# Widget type in a page layout -> its schema. `data` is what every saved table
# widget is called; `table` is the alias it is born with (registry.js).
_WIDGET_ALIASES = {"data": "table"}


def _field_of_errors(value, key, sub, here, catalog, path, out):
    """x-fieldOf: the field lives on the table a SIBLING link points at -- the
    scheduler's capacity is a number on the RESOURCE record, so it can only be
    checked once resourceFieldId is known to be a link (Scheduler/Config.jsx
    greys the picker otherwise)."""
    if value.get(key) in (None, "") or here is None:
        return
    sib = sub["x-fieldOf"]
    sf = (here.get("fields") or {}).get(_norm_fid(value.get(sib)) or "")
    target = _table_entry(catalog, sf["link_table_id"]) if sf and sf.get("link_table_id") else None
    if target is None:
        out.append("%s: %s needs %s to be a link field -- it is read from the linked record"
                   % (path, sub.get("x-role") or "this key", sib))
        return
    _field_errors(value[key], sub, target, path, out, value)


def _same_link_errors(entries, linked, catalog, path, out):
    """x-sameLinkAs (T2168): a section link dropdown's `alsoTables`. Each entry
    names another table and the link field it is filtered by; that field must
    point at the SAME table as the dropdown's own field (`linked`), or the
    reader's pick -- rows of that table -- would be compared with rows of a
    different one and quietly match nothing or the wrong records. That the
    field exists and is a link is the x-ref pass's business."""
    if not isinstance(entries, list) or not entries:
        return
    if linked is None:
        out.append("%s: only a dropdown on a link field can filter other tables" % path)
        return
    seen = set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            continue
        tid = str(e.get("table") if e.get("table") is not None else "").strip()
        if tid in seen:
            out.append("%s[%d].table: table %s is listed twice" % (path, i, tid))
        seen.add(tid)
        t = _table_entry(catalog, tid)
        f = (t.get("fields") or {}).get(_norm_fid(e.get("fieldId")) or "") if t else None
        if f and f.get("link_table_id") and str(f["link_table_id"]) != str(linked.get("id")):
            out.append("%s[%d].fieldId: %r links to another table than the dropdown's field (%s) -- "
                       "pick a link field of %s that points at %s"
                       % (path, i, f.get("title"), linked.get("name") or linked.get("id"),
                          t.get("name") or tid, linked.get("name") or linked.get("id")))


def _dispatch(value, schema, path, catalog, table, out):
    """x-dispatch: a page-layout item is held to the schema of ITS type.

    The dialect has no oneOf, so the page schema describes a layout item only
    by what every widget shares, and the per-type contract is applied here.
    A type with no schema is either a literal the AI may place (text, image)
    or refused with the reason from _not_covered.json -- never waved through."""
    if not isinstance(value, dict):
        return
    wtype = str(value.get("type") or "")
    kind = _WIDGET_ALIASES.get(wtype, wtype)
    if kind in widget_kinds():
        _check(load_schema(kind), value, path, catalog, table, out)
        return
    nc = not_covered().get(wtype)
    if nc is None:
        out.append("%s: unknown widget type %r" % (path, wtype))
    elif nc.get("ai") != "literal":
        out.append("%s: widget type %r is not covered by the builder contract -- %s"
                   % (path, wtype, nc.get("reason")))
    else:
        for dotted in nc.get("readOnly") or []:
            v = value
            for part in dotted.split("."):
                v = v.get(part) if isinstance(v, dict) else None
            if v is not None:
                out.append("%s.%s: internal key -- set by the server, an AI config must not carry it"
                           % (path, dotted))


def _semantic(value, schema, path, catalog, table, out):
    """Walk value+schema with the TABLE IN CONTEXT.

    A key marked x-ref:table switches the context for its own object; a key
    marked x-table:linked switches it to the table its sibling x-ref:field
    links to (a chart axis filter is a filter on the LINKED table). With
    catalog=None only the x-dispatch / x-values extensions run -- they are
    structure, and must hold without a tenant too."""
    if not isinstance(schema, dict):
        return
    if schema.get("x-dispatch"):
        _dispatch(value, schema, path, catalog, table, out)
        return
    if isinstance(value, dict) and isinstance(schema.get("x-values"), dict):
        for key, el in value.items():
            _check(schema["x-values"], el, "%s.%s" % (path, key), catalog, table, out)
        return
    if isinstance(value, dict):
        if schema.get("x-check") in _CHECKS:
            _CHECKS[schema["x-check"]](value, path, out)
        props = schema.get("properties") or {}
        here = table
        src = schema.get("x-tableFrom")
        if src and catalog is not None:
            # The table is named by a CHILD (the data envelope keeps it in
            # shared.tableId) but governs the siblings too -- views[] fields
            # belong to that table, so the whole object takes it as context.
            v = value
            for part in src.split("."):
                v = v.get(part) if isinstance(v, dict) else None
            if v not in (None, ""):
                here = _table_entry(catalog, v)
        for key, sub in props.items():
            if isinstance(sub, dict) and sub.get("x-ref") == "table" and value.get(key) not in (None, ""):
                if catalog is None:
                    continue
                t = _table_entry(catalog, value[key])
                if t is None:
                    out.append("%s.%s: table %s does not exist in this tenant" % (path, key, value[key]))
                here = t
        linked = None
        for key, sub in props.items():
            if key not in value or not isinstance(sub, dict):
                continue
            if sub.get("x-ref") in ("field", "fieldTitle") and catalog is not None:
                if sub.get("x-fieldOf"):
                    _field_of_errors(value, key, sub, here, catalog, "%s.%s" % (path, key), out)
                    continue
                f = _field_errors(value[key], sub, here, "%s.%s" % (path, key), out, value)
                if f and sub.get("x-role") == "a filter condition":
                    option_name_errors(f, value, path, out)
                if f and f.get("link_table_id") and sub.get("x-ref") == "field":
                    linked = _table_entry(catalog, f["link_table_id"])
        for key, sub in props.items():
            if key not in value or not isinstance(sub, dict) or sub.get("x-ref"):
                continue
            if sub.get("x-format") in _FORMATS:
                _FORMATS[sub["x-format"]](value[key], "%s.%s" % (path, key), out)
                continue
            if sub.get("x-sameLinkAs") and catalog is not None:
                _same_link_errors(value[key], linked, catalog, "%s.%s" % (path, key), out)
            ctx = here
            if sub.get("x-table") == "linked":
                if catalog is not None and linked is None and value[key]:
                    # A linked-table filter on a non-link field: nothing to check
                    # its fields against, and the server ignores it -- say so.
                    out.append("%s.%s: a linked-table filter needs a link field next to it" % (path, key))
                    continue
                ctx = linked
            _semantic(value[key], sub, "%s.%s" % (path, key), catalog, ctx, out)
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        item = schema["items"]
        for i, el in enumerate(value):
            if item.get("x-ref") == "field":
                if catalog is not None:
                    _field_errors(el, item, table, "%s[%d]" % (path, i), out)
            elif item.get("x-ref") == "table":
                # T2121: a LIST of tables (the activity widget watches several)
                if catalog is not None and el not in (None, "") and _table_entry(catalog, el) is None:
                    out.append("%s[%d]: table %s does not exist in this tenant" % (path, i, el))
            else:
                _semantic(el, item, "%s[%d]" % (path, i), catalog, table, out)


def _check(schema, value, path, catalog, table, out):
    """All three passes for one value under one schema, reported under `path`."""
    _readonly_errors(value, schema, path, out)
    for e in ai_output.validate(value, schema):
        out.append(path + e[1:] if e.startswith("$") else e)
    _semantic(value, schema, path, catalog, table, out)


def validate_strict(kind, value, catalog=None):
    """The AI-path check. Returns {"ok": bool, "errors": [str, ...]}.

    Three passes, every failure reported (none stops the others):
      1. readOnly keys present -> refused (bookkeeping is the server's);
      2. structure: ai_output.validate under the schema (additionalProperties
         false throughout, so an invented key is refused, not ignored), plus
         the per-type contract of every page-layout item (x-dispatch) and of
         every record widget (x-values);
      3. tenant semantics when `catalog` is given (build_catalog): tables exist
         in the tenant, fields exist AND are visible to the caller, field kinds
         fit their use (a chart axis on free text, a sum over a date).
    """
    errors = []
    _check(load_schema(kind), value, "$", catalog, None, errors)
    seen, uniq = set(), []
    for e in errors:
        if e not in seen:
            seen.add(e)
            uniq.append(e)
    if any(_MENU_SHAPE.search(e) for e in uniq):
        uniq.append(_MENU_HINT)   # T2265: the menu already exists, under another shape
    return {"ok": not uniq, "errors": uniq}


# T2265: a model asking for a "menu button" reaches for {kind: "menu", menu: [...]};
# that menu exists since T2057 S3 as the owner's dropdowns[] + button.dropdown.
_MENU_SHAPE = re.compile(r"buttons\[\d+\]\.(kind|menu): not allowed")
_MENU_HINT = ("hint: a button has no kind/menu. A menu of actions is a dropdown: put "
              "{id, label, icon} in the header's `dropdowns` and give every action button "
              "`dropdown: <that id>` (see edablo://docs/buttons)")


# ---- the key dictionary (for B, T2070) ----------------------------------------

def key_dictionary(kinds_=None):
    """[{kind, path, en, pl, readOnly}] for every key of every schema -- the
    PL/EN dictionary generated FROM the schema (T2069 item 5), never written
    separately. test_builder_schema.py asserts no entry is empty."""
    rows = []

    def walk(kind, schema, path):
        if not isinstance(schema, dict):
            return
        for key, sub in (schema.get("properties") or {}).items():
            p = "%s.%s" % (path, key) if path else key
            sub = sub if isinstance(sub, dict) else {}
            rows.append({"kind": kind, "path": p,
                         "en": str(sub.get("description") or "").strip(),
                         "pl": str(sub.get("x-pl") or "").strip(),
                         "readOnly": bool(sub.get("readOnly"))})
            walk(kind, sub, p)
        if isinstance(schema.get("items"), dict):
            walk(kind, schema["items"], path + "[]")

    for k in (kinds_ or kinds()):
        walk(k, load_schema(k), "")
    return rows


# ---- the tenant catalogue -------------------------------------------------------

_MAX_CATALOG_TABLES = 40


def build_catalog(current, table_ids):
    """{tables: {tid: {id, name, fields: {field_N: field}}}} for the tables a
    config names, FOR THIS CALLER. A table is admitted only through
    require_table_in_tenant -- not the batched filter_table_ids_in_tenant, which
    checks app membership but NOT the identity ('users') table or the platform's
    private tables; a verdict saying "field X exists" about either would be the
    leak T723 S0 closed. Fields the caller's role may not see are absent
    (ai_common.visible_fields, T1100). Tables linked from the named ones are
    added once (an axis filter on a link is checked against the table it points
    at). Imports are local so the schema-only tests need neither FastAPI nor a
    database."""
    from fastapi import HTTPException
    from .tenant_context import require_table_in_tenant
    from .ai_common import _fetch_schema, visible_fields

    tenant = current["tenant_id"]
    out, refused = {}, set()
    wanted = [str(t).strip() for t in table_ids if str(t).strip().isdigit()]
    for _round in range(2):
        linked = []
        for tid in wanted:
            if tid in out or tid in refused or len(out) >= _MAX_CATALOG_TABLES:
                continue
            try:
                require_table_in_tenant(int(tid), tenant)
            except HTTPException:
                refused.add(tid)    # absent from the catalogue == "does not exist in this tenant"
                continue
            name, every = _fetch_schema(int(tid))
            fields = visible_fields(every, current, int(tid))
            complete = len(fields) == len(every)
            fields = _with_location(fields, int(tid), tenant)
            out[tid] = {"id": tid, "name": name, "fields": {f["id"]: f for f in fields},
                        "complete": complete, "all_ids": {f["id"] for f in every}}
            linked.extend(str(f["link_table_id"]) for f in fields if f.get("link_table_id"))
        wanted = [t for t in dict.fromkeys(linked) if t not in out]
        if not wanted:
            break
    return {"tables": out}


def _with_location(fields, tid, tenant):
    """T2121: copy the EDABLO `location` field setting into the catalogue, so a
    map's x-fieldKinds ["location"] can be checked. Copies, never mutates --
    _fetch_schema's entries are a shared cache. Read the way the panel reads it
    (normalize_field_meta), so a flag the normaliser drops is not a Location
    here either."""
    from .router_recordform import _fm_path
    from .atomic_json import read_json_or_empty
    from .field_meta_schema import normalize_field_meta
    meta = (normalize_field_meta(read_json_or_empty(_fm_path(tid, tenant)), tid).get("fields") or {})
    out = []
    for f in fields:
        if (meta.get(f.get("id")) or {}).get("location") is True:
            f = dict(f, location=True)
        out.append(f)
    return out


def tolerate_stale_fields(kind, catalog, stored):
    """T2164: per table, the field ids the STORED config already names that no
    longer exist at all (not merely hidden from this caller) -> `dead_ok`, so a
    one-tile proposal is not refused for a deleted column an untouched tile
    lists. A hidden-but-existing field is never excused; a NEW dead id still is
    refused. Mutates and returns `catalog`."""
    if not isinstance(stored, dict) or not catalog:
        return catalog
    tables = catalog.get("tables") or {}
    for t in tables.values():
        t["_unknown_seen"] = set()
    try:
        validate_strict(kind, stored, catalog)
    finally:
        for t in tables.values():
            seen = t.pop("_unknown_seen", set())
            gone = {fid for fid in seen if fid not in (t.get("all_ids") or ())}
            if gone:
                t["dead_ok"] = gone
    return catalog


def catalog_from_fields(tables):
    """{tableId: [field, ...]} -> the catalogue validate_strict reads.

    For fixtures and offline checks (T2070's evals): a field needs `id`
    (field_N or N), a title (`title` or `name`) and either `uidt` or the
    Baserow `model` (also accepted as `type`); `link_table_id` makes linked-table
    filters checkable. On the live path use build_catalog(), which applies the
    tenant boundary and the caller's role -- this one trusts what it is given."""
    out = {}
    for tid, fields in (tables or {}).items():
        entry = {"id": str(tid), "name": str(tid), "fields": {}}
        for f in fields or []:
            fid = _norm_fid(f.get("id"))
            if not fid:
                continue
            g = dict(f)
            g["id"] = fid
            g.setdefault("title", f.get("name") or fid)
            if not g.get("uidt") and not g.get("model") and f.get("type"):
                g["model"] = f["type"]
            entry["fields"][fid] = g
        out[str(tid)] = entry
    return {"tables": out}


def table_ids_in(kind, value):
    """Every value under an x-ref:table key -- what build_catalog needs."""
    found = []

    def walk(v, schema):
        if not isinstance(schema, dict):
            return
        if schema.get("x-dispatch") and isinstance(v, dict):
            k = _WIDGET_ALIASES.get(str(v.get("type") or ""), str(v.get("type") or ""))
            if k in widget_kinds():
                walk(v, load_schema(k))
            return
        if isinstance(v, dict) and isinstance(schema.get("x-values"), dict):
            for el in v.values():
                walk(el, schema["x-values"])
            return
        if isinstance(v, dict):
            for key, sub in (schema.get("properties") or {}).items():
                if key in v and isinstance(sub, dict):
                    if sub.get("x-ref") == "table" and v[key] not in (None, ""):
                        found.append(str(v[key]))
                    walk(v[key], sub)
        elif isinstance(v, list) and isinstance(schema.get("items"), dict):
            for el in v:
                if schema["items"].get("x-ref") == "table" and el not in (None, ""):
                    found.append(str(el))
                walk(el, schema["items"])

    walk(value, load_schema(kind))
    return list(dict.fromkeys(found))


def _strip(kind, value, closed, drops, path="$"):
    """The one walk behind strip_internal() and project().

    readOnly keys go, and so do keys a node does not describe when either the
    node is an x-legacyBag (both modes) or -- with `closed` -- the node is a
    closed object (additionalProperties false; project() only). Values of the
    keys that stay are never touched. Every key dropped is recorded in `drops`
    as (stored node, path, key), which is what graft_internal() puts back."""
    def walk(v, schema, p):
        if not isinstance(schema, dict):
            return v
        if schema.get("x-dispatch") and isinstance(v, dict):
            k = _WIDGET_ALIASES.get(str(v.get("type") or ""), str(v.get("type") or ""))
            # A type outside the contract passes WHOLE: it cannot be expressed in
            # the contract, and cutting it would read as "this widget is gone".
            return walk(v, load_schema(k), p) if k in widget_kinds() else v
        if isinstance(v, dict) and isinstance(schema.get("x-values"), dict):
            return {key: walk(el, schema["x-values"], "%s.%s" % (p, key)) for key, el in v.items()}
        if isinstance(v, dict):
            props = schema.get("properties") or {}
            out = {}
            for key, child in v.items():
                sub = props.get(key)
                if isinstance(sub, dict) and sub.get("readOnly"):
                    drops.append((v, "%s.%s" % (p, key), key))
                    continue
                if sub is None and (schema.get("x-legacyBag")
                                    or (closed and schema.get("additionalProperties") is False)):
                    # A node known to carry leftovers of an older shape: what is
                    # not in the contract is a leftover, not something to hold
                    # the stored config to. On the AI path it is refused.
                    drops.append((v, "%s.%s" % (p, key), key))
                    continue
                out[key] = walk(child, sub, "%s.%s" % (p, key)) if isinstance(sub, dict) else child
            return out
        if isinstance(v, list) and isinstance(schema.get("items"), dict):
            return [walk(el, schema["items"], "%s[%d]" % (p, i)) for i, el in enumerate(v)]
        return v
    return walk(value, load_schema(kind), path)


def strip_internal(kind, value):
    """A deep copy of `value` without its readOnly keys -- what an AI would have
    had to generate to arrive at this stored config. Used to hold real configs
    to the strict contract (test_builder_schema.py); never on the AI path, where
    a readOnly key is refused, not removed."""
    return _strip(kind, value, False, [])


def project(kind, value):
    """T2093: a STORED config in the shape the contract accepts -- what the AI
    read path returns, so read -> change one thing -> propose round-trips.

    {"config": projected, "removed": [path, ...], "blocking": [error, ...]}.
    `removed` names every key cut (readOnly, legacy leftovers, keys no schema
    describes); graft_internal() puts them back on the way in, so a page sent
    back unchanged is stored unchanged. `blocking` is validate_strict over the
    projection WITHOUT a tenant: what still stops this config from going back
    as-is -- a widget or view type outside the contract, a stored value the
    contract does not accept. Those are never "fixed" here: a value of a
    contract key is the user's, and changing it on read would be a silent edit."""
    drops = []
    out = _strip(kind, value, True, drops)
    return {"config": out, "removed": [d[1] for d in drops],
            "blocking": validate_strict(kind, out).get("errors") or []}


# The root revision is the write layer's: the executor stamps the one the
# proposal was pinned to (T2072), so graft never restores it. A NESTED revision
# (record layouts[]._rev) is the stored value and goes back like any other.
_NEVER_GRAFT_ROOT = {"_rev"}
_ID_KEYS = ("id", "i")


def _ident(node):
    if isinstance(node, dict):
        for k in _ID_KEYS:
            if isinstance(node.get(k), (str, int)) and node.get(k) != "":
                return (k, node[k])
    return None


def graft_internal(kind, payload, stored):
    """T2093: put back what project() cut, so a write of a projected config
    does not delete the user's settings the contract does not express.

    `stored` is the config the payload replaces, as the read path served it.
    Nodes are paired by position, and list items carrying an `id` / `i` by that
    id anywhere under the same schema path (a widget moved to another section
    keeps its keys). A key is put back only where the payload does not carry it
    and only when project() would have cut it -- a contract key the AI removed
    stays removed. A node whose `type` changed takes nothing from its old self.
    Returns a new payload; neither argument is modified."""
    if not isinstance(payload, dict) or not isinstance(stored, dict):
        return payload
    drops = []
    _strip(kind, stored, True, drops)
    cut = {}
    for node, _p, key in drops:
        if not (node is stored and key in _NEVER_GRAFT_ROOT):
            cut.setdefault(id(node), {})[key] = node[key]
    if not cut:
        return payload
    # Ids are unique per schema path only by convention: filter conditions
    # number themselves per filter, so two widgets each hold a "c1". An id seen
    # twice under one path is ambiguous and is matched only locally.
    by_id, dup = {}, set()

    def index(v, pat):
        if isinstance(v, dict):
            for k, c in v.items():
                index(c, pat + "." + k)
        elif isinstance(v, list):
            for el in v:
                ident = _ident(el)
                if ident is not None:
                    key = (pat + "[]", ident)
                    if key in by_id:
                        dup.add(key)
                    by_id.setdefault(key, el)
                index(el, pat + "[]")
    index(stored, "$")
    for key in dup:
        by_id.pop(key, None)

    idents = {}   # id(a stored list) -> {ident: [elements]}, built once per list
    def named(s, ident):
        if id(s) not in idents:
            table = idents[id(s)] = {}
            for x in s:
                key = _ident(x)
                if key is not None:
                    table.setdefault(key, []).append(x)
        return idents[id(s)].get(ident, [])

    def graft(p, s, pat):
        if isinstance(p, dict):
            if isinstance(s, dict) and "type" in p and "type" in s and p["type"] != s["type"]:
                s = None
            out = {k: graft(c, s.get(k) if isinstance(s, dict) else None, pat + "." + k)
                   for k, c in p.items()}
            if isinstance(s, dict):   # T2224: cut keys back, in the stored key order
                out.update({k: v for k, v in (cut.get(id(s)) or {}).items() if k not in out})
                pos = {k: n for n, k in enumerate(s)}
                out = dict(sorted(out.items(), key=lambda kv: pos.get(kv[0], len(pos))))
            return out
        if isinstance(p, list):
            res = []
            for i, el in enumerate(p):
                ident = _ident(el)
                if ident is not None:
                    local = named(s, ident) if isinstance(s, list) else []
                    twin = local[0] if len(local) == 1 else by_id.get((pat + "[]", ident))
                elif isinstance(s, list) and i < len(s) and (
                        _ident(s[i]) is None or _ident(s[i])[0] in (cut.get(id(s[i])) or {})):
                    # Paired by position -- also when the stored item's id is
                    # itself a cut key (a legacy group entry {id: field_N}).
                    twin = s[i]
                else:
                    twin = None
                res.append(graft(el, twin, pat + "[]"))
            return res
        return p
    return graft(payload, stored, "$")
