# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/rollup_join.py
"""T709: the rollup aggregation "join" = one text out of all linked values, with a
separator and an optional order. Pure; conditional_rollup.py builds the formula with it.

Baserow has no sort in formulas, so the order travels as a condition that is always
true, and Baserow patch p4 (selfhosted/baserow-patch, 03-sorted-join.patch) reads it.
Without the patch the same formula keeps every value, only unsorted. The marker text is
a contract: sort_contract.json next to the patch is checked by test_conditional_rollup.py
and in the image build."""

SORT_PROBE_FORMULA = "edablo_sort_version()"
MAX_SORT_FIELDS = 5
MAX_SEPARATOR = 20
DEFAULT_SEPARATOR = ", "
# How a field can be read, by its REST type (a formula: by its result type).
_TEXT_KINDS = frozenset({"text", "long_text", "url", "email", "phone_number", "char"})
_PLAIN_KINDS = frozenset({"number", "rating", "autonumber", "duration", "count", "boolean",
                          "date", "created_on", "last_modified"})
_JOINABLE_KINDS = _TEXT_KINDS | _PLAIN_KINDS | {"single_select"}
_COMPUTED_FIELD_TYPES = frozenset({"formula", "lookup", "rollup"})


def field_kind(raw):
    """The type a field is read as: its own, or a formula's result type ("array"
    for a lookup, which can be neither joined nor sorted by)."""
    if raw.get("type") in _COMPUTED_FIELD_TYPES:
        return raw.get("formula_type") or "invalid"
    return raw.get("type")


def _sort_marker(kind, expr, direction):
    """or('edablo-sort:desc' = 'edablo-sort:desc', KEY = KEY): always true. A text
    key says so in its marker, because only text has an empty value that is not a
    missing one. A single select is sorted by its label."""
    text = kind in _TEXT_KINDS or kind == "single_select"
    if kind == "single_select":
        expr = "totext(" + expr + ")"
    mark = "'edablo-sort:" + direction + (":text" if text else "") + "'"
    return "or(" + mark + " = " + mark + ", " + expr + " = " + expr + ")"


def join_parts(rollup, fields, lookup):
    """(values expression, [sort marker, ...], error). `fields` = {field_id: raw REST
    field}; `lookup(field_id)` = that field read through the link of the rollup."""
    linked = (fields.get(rollup.get("linkFieldId")) or {}).get("link_row_table_id")

    def kind_of(fid):
        raw = fields.get(fid) or {}
        return field_kind(raw) if linked and raw.get("table_id") == linked else None

    target = rollup.get("targetFieldId")
    kind = kind_of(target)
    if kind is None:
        return None, [], "The field to join must belong to the linked table"
    if kind not in _JOINABLE_KINDS:
        return None, [], "This type of field cannot be joined into text"
    marks = []
    for rule in rollup.get("sort") or []:
        key_kind = kind_of(rule["fieldId"])
        if key_kind is None:
            return None, [], "Sort fields must belong to the linked table"
        if key_kind not in _JOINABLE_KINDS:
            return None, [], "This type of field cannot be sorted by"
        marks.append(_sort_marker(key_kind, lookup(rule["fieldId"]), rule["dir"]))
    values = lookup(target)
    return values if kind in _TEXT_KINDS else "totext(" + values + ")", marks, None


def normalize(entry, field_id):
    """The canonical {separator, sort?}: one rule per field, in the order they apply."""
    sep = entry.get("separator")
    out = {"separator": sep if isinstance(sep, str) else DEFAULT_SEPARATOR}
    rules, seen = [], set()
    for rule in entry["sort"] if isinstance(entry.get("sort"), list) else []:
        fid = field_id(rule.get("fieldId")) if isinstance(rule, dict) else None
        if fid and fid not in seen:
            seen.add(fid)
            rules.append({"fieldId": fid, "dir": "desc" if rule.get("dir") == "desc" else "asc"})
    if rules:
        out["sort"] = rules
    return out


def problems(entry):
    """What is wrong with the settings themselves, as sentences."""
    sep, out = str(entry.get("separator") or ""), []
    if len(sep) > MAX_SEPARATOR or sep.endswith("\\"):
        out.append("the separator can have up to %d characters and cannot end with a backslash" % MAX_SEPARATOR)
    if len(entry.get("sort") or []) > MAX_SORT_FIELDS:
        out.append("can be sorted by up to %d fields" % MAX_SORT_FIELDS)
    return out
