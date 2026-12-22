# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2391 -- which conditions a stat tile may be asked to count by.

A tile's filter travels in the request, so whoever knows the API can write one.
Two fields can leak through the number that comes back:

  * the field the condition is ON (T1423): `price > 1000` on the counted table;
  * the field its VALUE is taken from: `{kind:'field', fieldId}` reads the record
    the tile sits in. A role that cannot see `price` of that record could ask
    `amount > <price of this record>` against rows it CAN see and narrow the
    price down. Nothing asked about this one until now.

THE RULE (the maintainer 2026-12-15): a condition that touches a field hidden from the
role is evaluated only when the DESIGNER stored that very condition -- same
field, operator and value -- on the place the request names (pageId / widgetId,
or the record layout of the host table). Anything else is 403. Conditions on
fields the role sees stay free: section filters and the period of a comparison
are added to the tile's own filter in the browser.

The gate runs on the tree AS SENT, before {{currentUser}} and the host record's
values are filled in: that is the shape the designer's copy has.
"""
import json

from fastapi import HTTPException

from .filter_field_gate import (_tree_of, field_col, field_rows_from_cols, filter_leaf_keys, filter_leaves, leaf_key,
                                reject_blocked_filter_fields, widget_config_filter_keys,
                                _widget_config_trees)
from .permissions_common import (READ_DRAFT_KEY, _load_page_config, _widget_perms, can_access_widget,
                                 can_design, gate_roles, view_as_preview)
from .permissions_fields import blocked_cols_for_request
from .widget_context import namespaces


def _header_and_view_nodes(current, page_id, node_id):
    """A badge and a "show when" rule ask with the id of their SECTION, a page
    tab's rule with the id of the VIEW; neither is a body widget."""
    from .permissions import _section_and_view, _view_perms, is_widget_accessible
    if not page_id or not node_id or not is_widget_accessible(current, page_id, node_id):
        return
    roles = gate_roles(current)
    for ns in namespaces(current):
        cfg = _load_page_config(page_id, current.get("tenant_id"), ns)
        hit = _section_and_view(cfg, node_id)
        if hit is not None:
            yield hit[0].get("header")
        for view in (cfg or {}).get("views") or []:
            if (isinstance(view, dict) and str(view.get("id") or view.get("viewId") or "") == str(node_id)
                    and can_access_widget(roles, _view_perms(view))):
                yield {"visibleWhen": view.get("visibleWhen")}


def _record_layout_nodes(current, host_table, node_id):
    """The same widget id in the record layouts of the host table."""
    from .recordlayout_perms import is_record_widget_accessible, record_layout_widgets
    if not host_table or not node_id or not is_record_widget_accessible(current, host_table, None, node_id):
        return
    roles = gate_roles(current)
    for ns in namespaces(current):
        for w in record_layout_widgets(current.get("tenant_id"), host_table, node_id, ns, section_headers=True):
            if can_access_widget(roles, _widget_perms(w)):
                yield w


def stored_keys(current, page_id, widget_id, host_table, table_id):
    """The conditions a designer stored where this request says it comes from, in
    the interface the caller is served (T2444: the draft for a designer only). A
    place the role may not open lends nothing. `table_id` = the table counted."""
    keys = set(widget_config_filter_keys(current, page_id, widget_id, table_id))
    for node in (*_header_and_view_nodes(current, page_id, widget_id),
                 *_record_layout_nodes(current, host_table, widget_id)):
        for tree in _widget_config_trees(node, current):
            keys |= filter_leaf_keys(tree)
    return keys


def _designing(current):
    """A designer at work as themselves: the setup panel previews a condition
    before it is saved, and whoever may save it may try it. Not in View-As --
    that has to answer as the previewed role."""
    return bool(current.get(READ_DRAFT_KEY)) and can_design(current) and not view_as_preview(current)   # T2416


def require_stored_conditions(current, tree, meta, blocked, host_table, exempt):
    """403 unless every condition touching a hidden field is the designer's own.

    `blocked` = the hidden fields of the counted table, `meta` its column map,
    `exempt` = stored_keys() of the same request."""
    if not tree:
        return
    rows = field_rows_from_cols((meta or {}).get("cols"))
    reject_blocked_filter_fields(tree, rows, blocked, "filter", exempt=exempt)
    if not host_table:
        return                         # no record named: nothing is read from one
    asked = [(leaf, leaf["value"]) for leaf in filter_leaves(tree)
             if isinstance(leaf.get("value"), dict) and leaf["value"].get("kind") == "field"]
    hidden = set(blocked_cols_for_request(current, host_table) or ()) if asked else set()
    if not hidden or _designing(current):
        return
    names = {title: fid for fid, title, _m in rows}
    for leaf, value in asked:
        if field_col(value.get("fieldId")) in hidden and leaf_key(leaf, names) not in exempt:
            raise HTTPException(status_code=403, detail="No access to one or more fields used in the filter")


def source_filters(src):
    """The filter tree of one source of a multi-source tile."""
    raw = src.get("filters")
    return raw if isinstance(raw, dict) else (json.loads(raw) if raw else {})


def gate_source(current, body, src, meta, blocked, table_id):
    """One source of a multi-source tile: both engines' filters, judged before
    the workers start -- inside one a refusal came out as 502 "source failed".
    -> the designer's conditions, for the gate the SQL engine runs again."""
    host = src.get("hostTable")
    exempt = stored_keys(current, body.get("pageId"), body.get("widgetId"), host, table_id)
    for tree in (source_filters(src), _tree_of(src.get("where"))):
        require_stored_conditions(current, tree, meta, blocked, host, exempt)
    return exempt
