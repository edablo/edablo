# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: "Visible to" of a pivot column, applied to the answer.

The column keeps its place (the screen picks columns by position) and loses its numbers."""
import json

from fastapi.responses import JSONResponse

from .permissions import can_design, gate_roles, resolve_op_context


def _stored_metrics(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "metrics" and isinstance(value, list):
                yield from (m for m in value if isinstance(m, dict))
            else:
                yield from _stored_metrics(value)
    elif isinstance(node, list):
        for child in node:
            yield from _stored_metrics(child)


def _same(a, b, keys):
    return all(str(a.get(k) or "") == str(b.get(k) or "") for k in keys)


def hidden_positions(current, body):
    """Positions in body['metrics'] the named widget does not show to this role."""
    if can_design(current) or not body.get("widgetId"):
        return set()
    _kind, found = resolve_op_context(current, body.get("pageId"), body.get("widgetId"),
                                      record_table_id=body.get("recordTableId"))
    stored = list(_stored_metrics(found))
    roles = set(gate_roles(current))
    out = set()
    for i, metric in enumerate(body.get("metrics") or []):
        if not isinstance(metric, dict):
            continue
        twins = [s for s in stored if _same(s, metric, ("fieldId", "agg"))]
        twins = [s for s in twins if _same(s, metric, ("filter", "label"))] or twins
        if twins and all(s.get("visibleTo") and not roles & set(s["visibleTo"]) for s in twins):
            out.add(i)
    return out


def _blank(values, hidden):
    return [None if i in hidden else v for i, v in enumerate(values or [])]


def narrow(current, body, resp):
    """`resp` of the pivot core without the numbers of the hidden columns."""
    hidden = hidden_positions(current, body)
    if not hidden:
        return resp
    data = json.loads(bytes(resp.body).decode("utf-8"))
    for block in [data, *(data.get("groups") or [])]:
        for i, metric in enumerate(block.get("metrics") or []):
            if i in hidden:
                metric["data"] = [None] * len(metric.get("data") or [])
        for key in ("totals", "subtotals"):
            if key in block:
                block[key] = _blank(block[key], hidden)
    return JSONResponse(data)
