# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1936: the "+ new linked record" context of a record-form submit.

THE REPORT (the maintainer, 2026-10-20, northwind, phone). Form "Dodanie zamowienia
wychodzacego" -> field Kontrahent -> "+ new" -> form "Dodanie kontrahenta" ->
Add -> 403 "This request does not say which widget it comes from".

WHY. T1639 made POST /api/record-forms/{tid}/submit run the widget op gate and
refuse a request that names no widget. The "+ new" button of a link picker
inside a RECORD FORM has no widget to name: the form is not a widget, and on a
new record there is not even a parent row to point at. So the create was
refused for everyone, owner included, although the field says outright that
adding a linked record through it is allowed (field_meta.allowAddLinked).

WHAT THIS ANSWERS. A submit may instead name the LINK FIELD it was started
from: {"tableId": <host table>, "fieldId": <link field>}. That is a named
context of its own, and it is honoured only when ALL of this holds, each read
from the server's copy, never from the request:
  - the host table belongs to the caller's tenant (404 otherwise);
  - the field exists on the host table and is a link to the table written;
  - field_meta marks it allowAddLinked;
  - the caller passes its addRoles (can_add_on_field, same as the picker's "+")
    and its editRoles (they are about to set this link);
  - when the field names addLinkedFormId, the submit uses exactly that form.
Anything else returns False and the caller falls back to the widget gate, so a
request cannot shop between the two: it is judged by the field it names or by
the widget it names, and naming neither is still refused.

T2332: THE PLACEMENT OVERRIDE. The field is the default; every placement of it
(a table column, a record-layout / form field widget, a linked-records widget)
may narrow "+ new" in its own config under `addLinked`:
  absent -> inherit the field | {mode:'off'} -> nobody, owner included |
  {mode:'roles', roles:[...]} -> those roles and the owner ([] = all roles,
  ['owner'] = owner only -- the panel's one role-list convention, T2334 P3).
The picker names its placement in viaLink.placement (ids only: pageId/widgetId,
viewId (T2334), layoutId/recordWidgetId, formId, draft) -- the same ids its candidate search
sends -- and the server reads the override from ITS copy through the same walk
the picker filter uses (permissions_linkfilter._placement_configs). An override
that says no is a 403 here, NOT a False: the field context was named and it
refused, so the request must not go on to try the widget gate instead.
It can only narrow: it is checked after every field condition above holds.
KNOWN LIMIT, stated rather than hidden: a hand-made request that names the
field but NO placement is judged by the field alone (exactly as the per-widget
picker filter is). The override is therefore a per-screen rule the product
keeps, not a wall between a role and the target table -- that wall is the
field's own addRoles. Front mirror: utils/roles.js resolveAddLinked.
"""
from fastapi import HTTPException
from .tenant_context import require_table_in_tenant
from .permissions_common import _field_meta_fields, gate_roles
from .permissions_fields import blocked_cols_for_request, can_add_on_field, field_edit_blocked_cols
from .schema_lookup import field_type, link_meta
from .permissions_linkfilter import _placement_configs


def _field_id(raw):
    try:
        return int(str(raw).replace('field_', ''))
    except (TypeError, ValueError):
        return None


def override_allows(override, roles):
    """T2332: does ONE placement's `addLinked` override let these roles add?
    Mirrors utils/roles.js resolveAddLinked (the part after the field gate)."""
    if not isinstance(override, dict):
        return True
    mode = override.get('mode')
    if mode == 'off':
        return False
    if mode == 'roles':
        if 'owner' in roles:
            return True
        allow = override.get('roles')
        if not isinstance(allow, list):
            return True   # malformed reads as inherit, like the front
        # T2334 P3: the panel's one role-list convention -- [] = all roles,
        # ['owner'] = owner only (the owner returned above).
        return not allow or not set(roles).isdisjoint(allow)
    return True


def placement_allows(user, host, col, placement):
    """T2332: the named placement's verdict, read from the server's config.
    Every config in scope must allow (twins combine the narrowing way, as the
    picker filter does).
    T2334 (the maintainer 2026-12-10, P2): a table widget keeps one column map per VIEW,
    and the override is judged for the view the user is ON -- the picker sends
    placement.viewId and only that view's map is read, exactly as the screen
    decides. A placement WITHOUT viewId (an older client, a hand-made request)
    gets the most restrictive answer across the widget's views: every map must
    allow. A viewId no map carries is treated the same way, so naming an
    invented view cannot reach a more permissive one. Before T2334 the canvas
    answered "any view allows", which let an "off" on view A be bypassed from
    view B's config. A request with NO placement at all is still judged by the
    field alone (T2332 P1, unchanged)."""
    if not isinstance(placement, dict):
        return True
    form_id = placement.get('formId') or None
    rwid = placement.get('recordWidgetId') or None
    try:
        draft = 1 if int(placement.get('draft') or 0) else 0
    except (TypeError, ValueError):
        draft = 0
    view_id = placement.get('viewId') or None
    _surface, cfgs = _placement_configs(
        user, page_id=placement.get('pageId') or None,
        widget_id=placement.get('widgetId') or None, table_id=host,
        layout_id=None if form_id else (placement.get('layoutId') or None),
        record_widget_id=None if form_id else rwid, field_col=col,
        form_id=form_id, form_widget_id=rwid if form_id else None, draft=draft,
        view_id=str(view_id) if view_id is not None else None)
    if not cfgs:
        return True
    roles = gate_roles(user)
    return all(override_allows(c.get('addLinked'), roles) for c in cfgs)


def add_linked_allowed(user, table_id, tenant_id, via, form_id):
    """True when `via` names a link field that may create a row in `table_id`
    through form `form_id` for this user. Raises 404 for a cross-tenant host."""
    if not isinstance(via, dict):
        return False
    fid = _field_id(via.get('fieldId'))
    try:
        host = int(via.get('tableId'))
    except (TypeError, ValueError):
        return False
    if fid is None:
        return False
    require_table_in_tenant(host, tenant_id)
    col = f'field_{fid}'
    entry = _field_meta_fields(host, tenant_id).get(col)
    if not isinstance(entry, dict) or entry.get('allowAddLinked') is not True:
        return False
    want_form = entry.get('addLinkedFormId')
    if isinstance(want_form, str) and want_form.strip() and want_form != form_id:
        return False
    if not can_add_on_field(user, host, col):
        return False
    if col in field_edit_blocked_cols(host, gate_roles(user), tenant_id) | blocked_cols_for_request(user, host):
        return False
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        ft = field_type(cur, fid)
        lm = link_meta(cur, fid)
    finally:
        conn.close()
    if not ft or int(ft[0]) != host or not lm:
        return False
    if int(lm[0]) != int(table_id):
        return False
    if not placement_allows(user, host, col, via.get('placement')):
        raise HTTPException(status_code=403,
                            detail='Adding a new record from this picker is switched off here')
    return True
