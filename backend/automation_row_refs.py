# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/automation_row_refs.py -- T2489.

A row trigger (rows created / updated / deleted, watched fields change) hands over a
LIST of rows, so one of its values is read with the row's number:
get('previous_node.5.0.field_9'). Without the number Baserow looks for the key
"field_9" in a list and answers nothing -- no error, just an empty value. That is
what the panel wrote until T2489, so every automation saved before it carries the
short form. 0 is the FIRST row; the others need a loop.

Steps that hand over ONE row (Get single row, Create / Update a row) and the loop
item are read without a number and are never touched here.

The editor does the same on open: firstRowRefs in
frontend/src/components/automations/conditionTree.js. Both are run over the same
cases, backend/scripts/automation_row_refs_cases.json.

T2495, the second half of this file: a Single select value is an OBJECT
({"id": 9, "color": "green", "value": "Done"}), a Multiple select, a link and a
lookup are LISTS of such objects. Turned into text they become JSON, so
equal(concat(get('..field_9'), ''), 'Done') was never true. The text is one step
deeper: `.value`, and `.*.value` for a list (joined with commas; empty gives '').
Both measured on real runs for the trigger row, Get single row and the loop item.
with_option_text() repairs what was saved before, on open and on save; the editor
writes the full form itself (textSuffix in conditionTree.js).
"""
import re

from fastapi import HTTPException

from .observability.swallow import swallowed
from .pg import PgError

_ROW_TRIGGER = re.compile(r"rows_(created|updated|deleted)|fields_updated")
# What Baserow returns next to the formulas and never reads back.
_SKIP_KEYS = frozenset({"schema", "context_data", "context_data_schema", "sample_data", "metadata"})


def is_row_trigger(node_type) -> bool:
    return bool(_ROW_TRIGGER.search(str(node_type or "")))


def first_row_refs(formula: str, node_id) -> str:
    """The formula with row number 0 added to every short reference to `node_id`."""
    return re.sub(
        r"(\bget\(\s*['\"]previous_node\." + re.escape(str(node_id)) + r"\.)(?=(?:id|field_\d+)[.'\"])",
        r"\g<1>0.", str(formula or ""))


def upgrade_value(value, node_id):
    """The same for every formula inside a service (a new object, the input stays)."""
    if isinstance(value, str):
        return first_row_refs(value, node_id)
    if isinstance(value, list):
        return [upgrade_value(v, node_id) for v in value]
    if isinstance(value, dict):
        # plain text, not a formula: a raw value, or a filter compared with a constant
        if value.get("mode") == "raw" or value.get("value_is_formula") is False:
            return value
        return {k: (v if k in _SKIP_KEYS else upgrade_value(v, node_id)) for k, v in value.items()}
    return value


def upgrade_service(service, wf, load_nodes):
    """`service` with the short references to this workflow's row trigger repaired.
    load_nodes() is asked for the trigger's type only when there is something to repair."""
    root = ((wf or {}).get("graph") or {}).get("0")
    if root is None or not isinstance(service, dict):
        return service
    fixed = upgrade_value(service, root)
    if fixed == service:
        return service
    nodes = load_nodes()
    kind = next((n.get("type") for n in (nodes if isinstance(nodes, list) else []) if n.get("id") == root), None)
    return fixed if is_row_trigger(kind) else service


# ---- T2495: the text of a select / link value -------------------------------
_ONE, _MANY = ".value", ".*.value"
SUFFIX_BY_MODEL = {"singleselectfield": _ONE, "multipleselectfield": _MANY,
                   "linkrowfield": _MANY, "lookupfield": _MANY}
SUFFIX_BY_UIDT = {"SingleSelect": _ONE, "MultiSelect": _MANY, "Links": _MANY,
                  "LinkToAnotherRecord": _MANY, "Lookup": _MANY}
_NODE_FIELD = re.compile(r"previous_node\.[^.]+(?:\.(?:\d+|\*))?\.field_(\d{1,9})$")
_LOOP_FIELD = re.compile(r"current_iteration\.(\d{1,9})\.item\.([^.]+)$")
_TOKEN = re.compile(
    r"""\bget\(\s*(?P<q>['"])(?P<path>[^'"]+)(?P=q)\s*\)|'(?:[^']|'')*'|"[^"]*"|(?<!\w)(?P<fn>[A-Za-z_]\w*)\s*\(|\(|\)""")
# Functions that need text. to_json() and a bare value keep the whole object.
_TEXT_FN = frozenset({"concat", "equal", "not_equal", "is_empty", "lower", "upper", "capitalize"})
# A formula that already works on the JSON text was made to fit it: hands off.
_JSON_KEY = re.compile(r"""["'](?:id|value|color|order)["']""")
_CONTAINS = re.compile(r"\bcontains\(")
_JSON_ARGUMENT = re.compile(r""",\s*'[^'"]*"[^']*'\)""")
_EQUALS = re.compile(r"\s*!?=")


def _uses_json(text) -> bool:
    """A name of a JSON key in quotes, or contains(..., 'text with a "quote"') on one line."""
    if _JSON_KEY.search(text):
        return True
    pos, found = 0, None
    while True:
        call = _CONTAINS.search(text, pos)
        if not call:
            return False
        if found is None or found.start() < call.end():
            found = _JSON_ARGUMENT.search(text, call.end())
            if not found:
                return False
        pos = text.find("\n", call.end())
        if pos < 0 or found.start() < pos:
            return True


def _after_equals(text, i) -> bool:
    """Does `=` (not `<=`, `>=`) stand before position i, spaces aside?"""
    while i and text[i - 1].isspace():
        i -= 1
    return i > 1 and text[i - 1] == "=" and text[i - 2] not in "<>"


def option_text(formula, suffix_of, bare=False):
    """The formula reading the TEXT of every select / link value that is used as text.
    suffix_of(path) -> '.value' / '.*.value' / ''. `bare`: a value that is nothing but the
    reference is repaired too (a select written into a field: the object is refused there)."""
    text = str(formula or "")
    if "get(" not in text or _uses_json(text):
        return text
    stack, whole = [], text.strip()

    def fix(m):
        if m.group("path") is None:
            if m.group(0) == ")":
                if stack:
                    stack.pop()
            elif m.group(0).endswith("("):
                stack.append(m.group("fn") or "")
            return m.group(0)
        compared = _EQUALS.match(text, m.end()) or _after_equals(text, m.start())
        alone = bare and m.group(0) == whole
        if not (compared or alone or (stack and stack[-1] in _TEXT_FN)):
            return m.group(0)
        end = m.end("path") - m.start()
        return m.group(0)[:end] + suffix_of(m.group("path"), alone) + m.group(0)[end:]
    return _TOKEN.sub(fix, text)


def _paths(value):
    """Every formula text inside a service (the same places upgrade_value repairs)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [p for v in value for p in _paths(v)]
    if isinstance(value, dict) and value.get("mode") != "raw" and value.get("value_is_formula") is not False:
        return [p for k, v in value.items() if k not in _SKIP_KEYS for p in _paths(v)]
    return []


def _walk(value, suffix_of, bare=False):
    if isinstance(value, str):
        return option_text(value, suffix_of, bare)
    if isinstance(value, list):
        return [_walk(v, suffix_of, bare) for v in value]
    if isinstance(value, dict):
        if value.get("mode") == "raw" or value.get("value_is_formula") is False:
            return value
        return {k: (v if k in _SKIP_KEYS else _walk(v, suffix_of, bare or k == "field_mappings"))
                for k, v in value.items()}
    return value


def _loop_tables(nodes):
    """{loop node id: table whose rows it goes through}, when its source is a step's rows."""
    services = {n.get("id"): (n.get("service") or {}) for n in nodes}
    out = {}
    for nid, svc in services.items():
        src = svc.get("source")
        m = re.search(r"previous_node\.(\d{1,9})'", str((src.get("formula") if isinstance(src, dict) else src) or ""))
        table = (services.get(int(m.group(1))) or {}).get("table_id") if m else None
        if table:
            out[nid] = int(table)
    return out


def _field_models(field_ids, table_ids):
    """({field id: model}, {(table id, title): model}) for the fields asked about."""
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT f.id, f.table_id, f.name, ct.model FROM database_field f "
                    "JOIN django_content_type ct ON ct.id = f.content_type_id "
                    "WHERE f.trashed = false AND (f.id = ANY(%s) OR f.table_id = ANY(%s))",
                    (sorted(field_ids), sorted(table_ids)))
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()
    return {r[0]: r[3] for r in rows}, {(r[1], r[2]): r[3] for r in rows}


_QUOTE = re.compile(r"['\"]")
_LAST_FIELD = re.compile(r"field_(\d{1,9})$")


def _field_ids(text):
    """The fields read by get('previous_node. ... field_<id>'): the text up to each quote."""
    out = set()
    for piece in _QUOTE.split(text)[:-1]:
        node = piece.find("previous_node.")
        field = _LAST_FIELD.search(piece, node + len("previous_node.")) if node >= 0 else None
        if field:
            out.add(int(field.group(1)))
    return out


def with_option_text(service, load_nodes, models=_field_models):
    """`service` (or a list of services) with select / link values read as text. Asks the
    database only when a formula reads a field, and Baserow only when one reads a loop item."""
    text = "\n".join(_paths(service))
    ids = _field_ids(text)
    looped = "current_iteration." in text
    if not ids and not looped:
        return service
    nodes = load_nodes() if looped else []
    loops = _loop_tables(nodes if isinstance(nodes, list) else [])
    if not ids and not loops:
        return service
    try:
        by_id, by_title = models(ids, set(loops.values()))
    except PgError as exc:
        return swallowed("automation_row_refs.with_option_text", service, exc=exc)

    def suffix_of(path, alone=False):
        m = _NODE_FIELD.search(path)
        if m:
            model = by_id.get(int(m.group(1)))
        else:
            m = _LOOP_FIELD.search(path)
            model = by_title.get((loops.get(int(m.group(1))), m.group(2))) if m else None
        # a link written into a link field: the object carries the record's id, keep it
        if alone and model not in ("singleselectfield", "multipleselectfield"):
            return ""
        return SUFFIX_BY_MODEL.get(model, "")
    return _walk(service, suffix_of)


MAX_FORMULA_TEXT = 200_000      # characters in all formulas of one step together


def _formula_length(value):
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        raw = value.get("mode") == "raw"         # its own text is not counted; what it holds is
        value = [v for k, v in value.items() if k not in _SKIP_KEYS and not (raw and k in ("formula", "mode"))]
    return sum(map(_formula_length, value)) if isinstance(value, list) else 0


def refuse_long_formulas(service):
    """422 when a step holds more formula text than anybody writes. Runs before every other check."""
    length = _formula_length(service)
    if length > MAX_FORMULA_TEXT:
        raise HTTPException(422, {"code": "backend_generic", "params": {"message": (
            "The formulas of this step are too long: %d characters. The limit is %d." % (length, MAX_FORMULA_TEXT))}})


def repair_service(service, wf, load_nodes):
    """Both repairs, for a service that is about to be saved."""
    refuse_long_formulas(service)
    return with_option_text(upgrade_service(service, wf, load_nodes), load_nodes)
