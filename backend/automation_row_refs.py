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
"""
import re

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
