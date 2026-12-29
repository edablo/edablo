# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_rows_common.py
# T214: row-level permission + link-display helpers shared by the read core
# (router_baserow), the write endpoints (router_baserow_write) and external
# consumers (e.g. router_links, which imports via the router_baserow re-export
# hub). Extracted VERBATIM from router_baserow.py.

from fastapi import HTTPException

from .permissions import hidden_cols_for_request as _perm_hidden_cols, blocked_cols_for_request as _perm_field_blocked, edit_blocked_cols_for_request as _perm_edit_blocked
from .permissions import resolve_op_context as _perm_resolve_op_context, widget_op_allowed as _perm_widget_op_allowed   # T1102
from .permissions import is_widget_accessible as _perm_is_widget_accessible   # T1367
from .permissions import page_section_header as _perm_page_section_header   # T1960
from .permissions import header_op_granted as _perm_header_op_granted   # T2147
from .permissions_common import can_access_widget as _can_access_widget, gate_roles as _gate_roles   # T2147
from .permissions_common import refuse_unreadable   # T1422
from .observability.swallow import swallowed        # T1422
from .baserow_client import _pg, _br_read
from .schema_lookup import field_name_map, field_type, label_field   # T1347 / T1486 / T2201
from .row_scope import row_scope_ids as _row_scope_ids   # T1757: the ROW boundary, on the write side


# T1102 (the maintainer: "make it tight"): the server mirror of the per-operation ROLE
# gates (ViewRouter.applyOpRoleGates) for the row WRITES -- add, duplicate,
# delete. Until now the server held a row write to the field gates only; the
# operation gates lived in the UI, and a request that named the widget could
# still do what the widget hid. Same shape as the import gate (T853): the gate
# runs when the request names a REAL widget (resolve_op_context -> 'widget'),
# because the gate is a property of that widget; a request with no widget
# context (a record form, the raw-data page, an automation) keeps today's
# behaviour. `ops` = [(op_key, fallback_key), ...] and the write is allowed if
# ANY passes -- a row can be added through "Add row" or "Create record" and the
# server cannot tell which path the client took. Owner always passes; an
# absent <op>Perms is not a restriction (widget_op_allowed).
# T1292: a write REFUSED by Baserow used to come back as 502, the same as a dead
# gateway -- and the client reads that difference. 502/503/504 mean "we do not
# know whether it landed", so the grid keeps the optimistic value and says the
# server is still saving; a 4xx means "it did not land", which rolls the cells
# back and says so. Measured 2026-08-31: clearing a `rating` cell with null (panel
# validation lets it through, Baserow rejects it) told the user "Still saving on
# the server" about a write that was refused outright and never would land --
# exactly the silence the maintainer asked us to remove. A 5xx from Baserow, and anything
# with no status at all, still reads as 502: unknown stays unknown.
# (Moved VERBATIM from router_baserow_write in T2315 -- that file is at its cap.)
def _bulk_failure_status(errors):
    st = (errors[0] or {}).get("status") if errors else None
    return st if isinstance(st, int) and 400 <= st < 500 else 502


def _is_api_request(current, pageId, widgetId):
    """T1864: a personal-API-token principal (session carries the token id under
    'pat', set ONLY by personal_tokens._principal) that names no widget at all.
    A cookie session never carries 'pat', so this cannot be reached by omitting
    the widget parameters from a browser request."""
    if pageId or widgetId:
        return False
    sess = (current or {}).get("session") or {}
    return bool(sess.get("pat"))


def _draft_header_grants(current, pageId, widgetId, ops, recordTableId, table_id):
    """A DESIGNER's second look, at the draft: a button they just added to a
    section that is already published exists only there, and the live header's
    button list -- which is what resolved first -- does not have it. Same gate
    as every draft read (can_design); for anyone else this is False and the
    live answer stands."""
    from .permissions import can_design, interface_namespace
    if not can_design(current):
        return False
    if recordTableId is not None:
        from .recordlayout_perms import record_layout_widgets
        ws = record_layout_widgets((current or {}).get('tenant_id'), recordTableId, widgetId,
                                   interface_namespace(current, True), section_headers=True)
        heads = [rw.get('config') or {} for rw in ws if isinstance(rw, dict) and rw.get('_section_header')]
        return bool(heads) and all(
            _can_access_widget(_gate_roles(current), h)
            and _perm_header_op_granted(current, h, ops, table_id=table_id, record_table_id=recordTableId)
            for h in heads)
    hdr = _perm_page_section_header(current, pageId, widgetId, draft=True)
    return hdr is not None and _perm_header_op_granted(current, hdr.get('config') or {}, ops,
                                                       table_id=table_id)


def _require_token_op(current, table_id, ops, w=None, host=None):
    """T2473 (R2-42): a token of a REGULAR role adds, deletes, bulk-edits or imports
    on a table only where the panel offers it to that role (op_reach): in the widget
    it names, or -- naming none -- anywhere they can open."""
    from . import op_reach
    if not op_reach.token_bound(current, ops):
        return
    if not (op_reach.may_write_rows(current, table_id, ops) if w is None
            else op_reach.widget_offers(current, w, table_id, ops, host)):
        raise HTTPException(status_code=403, detail="Your role may not do this on this table")


def _op_allowed(current, w, ops, table_id=None, recordTableId=None):
    """May the caller do one of `ops` on `table_id` through widget `w`?

    The widget's own switches (`<op>Perms`) are about the widget's own table. T2699: a button
    of the widget that works on ANOTHER table ("Add a photo" on a list of sites) is judged by
    the button and its roles, or a list closed for adding would refuse the button it offers."""
    if any(_perm_widget_op_allowed(current, w, op, fb) for op, fb in ops):
        return True
    from .permissions import _widget_table_id
    from .widget_context import widget_buttons
    if table_id is None or str(_widget_table_id(w)) == str(table_id):
        return False
    return _perm_header_op_granted(current, {'buttons': widget_buttons(w)}, ops,
                                   table_id=table_id, record_table_id=recordTableId)


def _require_offered(current, pageId, widgetId, widgets, table_id, ops, recordTableId=None, own_new=None):
    """T2706: 403 when the action is not switched on in the widget (op_reach.offered).
    `own_new` = the records to delete; those the person has just added may be taken back.
    A designer who previews a role is judged by the draft, too: that is what they see."""
    from . import op_reach
    if widgets is None:      # no widget named: the caller has its own rule for that
        return
    if op_reach.offered(current, widgets if isinstance(widgets, list) else [widgets], table_id, ops, recordTableId):
        return
    from .permissions import can_design
    if can_design(current):
        _kind, ws = _perm_resolve_op_context(current, pageId, widgetId, draft=True, record_table_id=recordTableId)
        if op_reach.offered(current, ws if isinstance(ws, list) else [ws], table_id, ops, recordTableId):
            return
    if own_new is True or (own_new and op_reach.own_new_rows(current, table_id, own_new)):
        return
    raise HTTPException(status_code=403, detail="This action is not switched on here")


def _require_widget_op(current, pageId, widgetId, ops, recordTableId=None, table_id=None, own_new=None):
    """`table_id` = the table this request WRITES, and every caller passes it.
    T2444: the widget named must be ABOUT that table (widget_context.bound) --
    "may delete in the Tasks list" is not "may delete an invoice". An owner, or a
    designer as themselves, is not bound (they decide what the widget shows); a
    call without table_id is refused for everyone else."""
    kind, w = _perm_resolve_op_context(current, pageId, widgetId,
                                       record_table_id=recordTableId)
    # T1243: the record-layout surface answers with a LIST -- every layout that
    # carries this widget id. ANY denial denies: the client does not get to name
    # which layout speaks (record_layout_widgets says why), so the narrow reading
    # is the only one that cannot be shopped for. Same op vocabulary, same
    # "absent <op>Perms is not a restriction" rule as a page widget.
    if kind == 'record':
        for rw in (w or []):
            if isinstance(rw, dict) and rw.get('_section_header'):
                # T2147 (S-15): the record-layout twin of the page fallback
                # below (T1958). A header is judged by its own allowlist and by
                # what its buttons do, bound to the table being written.
                hdr = rw.get('config') or {}
                if not (_can_access_widget(_gate_roles(current), hdr)
                        and _perm_header_op_granted(current, hdr, ops, table_id=table_id,
                                                    record_table_id=recordTableId)) \
                        and not _draft_header_grants(current, pageId, widgetId, ops,
                                                     recordTableId, table_id):
                    raise HTTPException(status_code=403,
                                        detail="Your role may not do this on this widget")
                continue
            if not _op_allowed(current, rw, ops, table_id, recordTableId):
                raise HTTPException(status_code=403,
                                    detail="Your role may not do this on this widget")
            _require_bound(current, rw, table_id, ops, recordTableId, widgetId)
            _require_token_op(current, table_id, ops, rw, recordTableId)
        if not any(isinstance(rw, dict) and rw.get('_section_header') for rw in (w or [])):   # a header was judged by its buttons
            _require_offered(current, pageId, widgetId, w or [], table_id, ops, recordTableId, own_new)
        return
    # T1269 (decyzja opiekuna projektu 2026-08-30): an anonymous request used to be waved
    # through here, which made every per-widget operation gate optional -- the
    # same role, row and widget got 403 with the context parameters and 200
    # without them. Since the permission is PER WIDGET (a role may delete in one
    # widget and not in another), a request that does not say which widget it
    # speaks for cannot be judged honestly, so it is refused rather than trusted.
    #
    # ONLY the anonymous case is refused. 'scoped' and 'raw' are NAMED contexts,
    # deliberately ungated: 'raw' re-checks owner on the server, so sending the
    # sentinel by hand buys a non-owner nothing.
    #
    # This is safe to enforce only because every legitimate caller now
    # identifies itself -- five were fixed in this ticket, and the record forms,
    # public forms and AI fill never come through here at all (they call
    # create_row_core directly, in Python).
    #
    # T1864: the ONE caller that cannot identify a widget is a personal API token
    # (T1840) -- an assistant connector has no page and no widget, so every
    # add/delete/link it made was refused with this 403, for the owner too
    # (measured on beta 2026-10-13: POST /rows and DELETE /rows/{id} -> 403 via a
    # PAT, GET 200). A PAT request that names NO widget is a named context of its
    # own, 'api': no single widget judges it, so for a regular role the question is
    # whether ANY widget or button they can open offers the operation on this table
    # (T2473, R2-42 -- it used to be waved through, and a DELETE carries no field for
    # editRoles to refuse: a read-only role emptied a table through its token). The
    # gates that do not depend on a widget run on every write as before -- field
    # visibility/editRoles (_reject_hidden_write), the row boundary
    # (_require_rows_in_scope), audit and per-person attribution. A PAT that DOES name
    # a widget is judged by that widget, and a session with no widget is still
    # refused -- the cookie path has not changed.
    if kind is None and _is_api_request(current, pageId, widgetId):
        _require_token_op(current, table_id, ops)
        return
    # T1960: a button on a PAGE section header writes with the section id
    # ("Dodaj fakturę" -> record-form submit, 403 on beta 2026-10-21). Resolved
    # HERE and not in resolve_op_context, which also answers export/pivot --
    # see permissions.page_section_header for why that would widen a read.
    #
    # T2147 (S-15): the header is NOT judged as a widget. It has no `<op>Perms`,
    # so widget_op_allowed would answer True for every operation and a section
    # id became a way to buy any per-widget op. page_section_header now applies
    # the visibility gates (None = same refusal as an unknown id) and
    # header_op_granted asks whether one of the header's own buttons performs
    # this operation on this table.
    if kind is None:
        hdr = _perm_page_section_header(current, pageId, widgetId)
        if hdr is not None:
            if _perm_header_op_granted(current, hdr.get('config') or {}, ops, table_id=table_id) \
                    or _draft_header_grants(current, pageId, widgetId, ops, None, table_id):
                return
            raise HTTPException(status_code=403,
                                detail="Your role may not do this on this widget")
    if kind is None:
        # T2519: example records of a proposal for a whole small app, in a table that
        # same proposal just created -- judged from the stored proposal, not by a widget.
        from .proposal_package import own_new_table
        if not widgetId and own_new_table(current, table_id, ops):
            return
        raise HTTPException(status_code=403,
                            detail="No access to this widget")
    if kind != 'widget':
        return
    if not _op_allowed(current, w, ops, table_id, recordTableId):
        raise HTTPException(status_code=403, detail="Your role may not do this on this widget")
    _require_bound(current, w, table_id, ops, recordTableId)
    _require_token_op(current, table_id, ops, w, recordTableId)
    _require_offered(current, pageId, widgetId, [w], table_id, ops, recordTableId, own_new)


def _require_bound(current, w, table_id, ops, recordTableId=None, recordWidgetId=None):
    """T2444 p1: 403 when widget `w` has nothing to do with the table written.
    `recordWidgetId` = w sits on a record card: that card must be open to the role,
    because the card's table is only the client's word."""
    from .table_reach import unrestricted
    from .widget_context import bound, record_widget_open
    if unrestricted(current):
        return
    if recordWidgetId and not record_widget_open(current, recordTableId, recordWidgetId, w):
        raise HTTPException(status_code=403, detail="No access to this widget")
    if not bound(current, w, table_id, ops, recordTableId, on_record_card=bool(recordWidgetId)):
        raise HTTPException(status_code=403, detail="This widget does not work on that table")


def _require_table_reach(current, tid):
    """T2371: a write that ADDRESSES AN EXISTING ROW needs the same way to the
    table a read of that row needs (table_reach.require_table_reachable).

    The row boundary (_require_rows_in_scope) answers "may this caller see THIS
    row" and is silent when no rule restricts the table; the field gate refuses
    a payload naming a field of such a table -- and DELETE, duplicate and move
    carry no field at all. Measured on the sandbox 2026-12-14: a role with a
    widget on one table deleted, duplicated and reordered rows of a table no
    page of theirs shows, by naming that widget.

    A reach that cannot be computed REFUSES (T1422): 503, never "reachable"."""
    from . import table_reach as _tr
    try:
        _tr.require_table_reachable(current, tid)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('baserow_rows_common._require_table_reach', tid=tid)


def _require_write_table(current, tid, pageId, widgetId, recordTableId=None, bound=False):
    """T2147 (S-15): the table a CREATE lands in must be one this caller has a
    way to -- not merely one that exists in the tenant.

    The op gate answers "may this role add through THIS widget"; it never asked
    whether the widget has anything to do with the table in the URL. A role
    with Add on one widget could name that widget and create a row in any
    table of the tenant, including one no page of theirs shows.

    Refused (403) when the table-level setting hides the table from the role
    (T2139 -- always, `bound` or not). Otherwise allowed when:
      * the caller is unrestricted (owner, designer as themselves);
      * `bound` -- the caller already tied the request to this table (the
        add-linked path: the link field itself names the target);
      * the request names no widget (Databases, a token, a script): the table is
        in the role's reachable set (T1953);
      * the widget or section header it names is ABOUT this table: shows it, or
        carries a pressable form button that creates in it. That last case is the
        write-only form -- "add an invoice" for a role that never sees the list.
    T2444: "reachable" alone used to be enough with ANY widget named, or with one
    that resolves to nothing -- which also skipped the Import switch.
    """
    from . import table_reach as _tr
    from .widget_context import bound as _is_bound, names_no_widget, record_widget_open
    tid = int(tid)
    try:
        if tid in _tr.hidden_for(current):
            raise HTTPException(status_code=403, detail="This table is not available for your role")
        if bound or _tr.unrestricted(current):
            return
        kind, w = _perm_resolve_op_context(current, pageId, widgetId, record_table_id=recordTableId)
        if kind == 'raw' or (kind is None and names_no_widget(pageId, widgetId)):
            reach = _tr.reachable_tables(current)
            if reach is None or tid in reach:
                return
            raise HTTPException(status_code=403, detail="This table is not available for your role")
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('baserow_rows_common._require_write_table', tid=tid,
                          page=pageId, widget=widgetId)
    targets = [w] if kind == 'widget' else [x for x in (w or []) if isinstance(x, dict)] if kind == 'record' else []
    if kind == 'record' and not all(record_widget_open(current, recordTableId, widgetId, x) for x in targets):
        raise HTTPException(status_code=403, detail="No access to this widget")
    if kind is None:
        hdr = _perm_page_section_header(current, pageId, widgetId)
        targets = [hdr] if hdr is not None else []
    if not targets:
        raise HTTPException(status_code=403, detail="No access to this widget")
    if not all(_is_bound(current, t, tid, _CREATE_OPS, recordTableId) for t in targets):
        raise HTTPException(status_code=403, detail="This table is not available for your role")


_CREATE_OPS = (('allowAddRow', 'allowAdd'), ('allowCreateRecord', 'allowAdd'))


def _reject_hidden_write(current, pageId, widgetId, tid, body_keys, skip_edit_roles=False):
    """E4 + E18-S3 + T112: raise 403 if a write body touches a column the caller
    REAL role may not see (per-widget visibleTo OR table-global field_meta
    roleAccess) OR may not WRITE (table-global field_meta editRoles -- the field
    stays visible but is read-only for the role). body_keys are field TITLEs
    (Baserow user_field_names). No-op for owner; the field-meta layers apply
    even without widget context.

    T112 S3: `skip_edit_roles` drops the editRoles layer for callers that have
    already resolved the write allowlist themselves against server-authoritative
    values (the form path -- `_enforce_form` strips a role's blocked FREE input
    but legitimately keeps server-owned locked/currentUser values, which must not
    be re-gated here). Visibility gates (visibleTo / roleAccess) still apply."""
    try:
        hidden = _perm_hidden_cols(current, pageId, widgetId) | _perm_field_blocked(current, tid)
        if not skip_edit_roles:
            hidden = hidden | _perm_edit_blocked(current, tid)   # T112: write allowlist
    except Exception:
        # T1422: this is the ONLY roleAccess/editRoles gate on every PATCH,
        # create and bulk write. `hidden = set()` here said "this table
        # restricts nothing" whenever the rules failed to load, so a corrupt
        # field_meta overlay -- or a PG blip inside the loader -- let a role
        # write to fields it may not even see, silently and with a 200.
        refuse_unreadable('baserow_rows_common._reject_hidden_write',
                          tid=tid, page=pageId, widget=widgetId)
    if not hidden:
        return
    conn = _pg()
    try:
        cur = conn.cursor()
        title_to_col = field_name_map(cur, tid)   # T1347
    finally:
        conn.close()
    bad = [k for k in body_keys if title_to_col.get(k) in hidden]
    if bad:
        raise HTTPException(status_code=403, detail="No access to one or more fields")


def _write_roles(current, press=None):
    """The roles that judge the MOVES of a write; a button press (T2700) answers "who" itself."""
    roles = _gate_roles(current)
    return press.roles(roles) if press else roles


def _require_rows_in_scope(current, tid, row_ids):
    """T1757: refuse a write that ADDRESSES a row the caller may not see.

    T1744 put a boundary on every READ of a table. A boundary the write side does
    not know is not a boundary: a row id is not a secret -- it falls out of
    pagination, a link, an export taken before the rule existed, or an error
    message -- so a PATCH or a DELETE naming one reached straight past the rule
    that hides it. The three gates already on these endpoints answer different
    questions: `_require_widget_access` asks about the WIDGET,
    `_reject_hidden_write` about the FIELD, `_require_widget_op` about the
    OPERATION. None of them asks whether this caller may see THIS ROW.

    404, not 403, by the maintainer's decision of 2026-09-19: the same answer the read
    side gives. A 403 would confirm the row exists, which turns the write
    endpoint into a probe for the rows the boundary is hiding -- and the point
    of a row boundary is that the row is not there for this person.

    ⚠ `row_scope_ids` returns None for "nothing restricts this caller", and None
    is NOT an empty set. `if not ids` collapses the two and inverts the gate
    (everything allowed becomes nothing allowed, or the reverse, depending on
    which side of the condition it lands). The explicit `is not None` below is
    the whole reason this reads the way it does -- flagged by the author of
    row_scope.py before a line of this was written.

    ⚠ WHERE THIS IS NOT: `validate_write`. That chokepoint sees every write that
    VALIDATES A PAYLOAD, which is what it was measured to cover -- and DELETE has
    no payload, so it has never passed through there. Measured 2026-09-19 on this
    router: DELETE /rows/{id}, POST /rows/bulk-duplicate and PATCH
    /rows/{id}/move all reach a row without touching validate_write. A gate put
    there would have shipped covering PATCH and missing half the ticket.
    """
    if not row_ids:
        return
    try:
        scope = _row_scope_ids(tid, current)
    except HTTPException:
        raise
    except Exception:
        # A boundary that cannot read its own rule REFUSES (T1422). The permissive
        # substitute here would be "no scope, so everything is in scope", which is
        # the exact shape that turned a loader's raised answer back into access.
        refuse_unreadable('baserow_rows_common._require_rows_in_scope', tid=tid)
    if scope is None:
        return                                   # no rule on this table for this caller
    for rid in row_ids:
        try:
            _rid = int(rid)
        except (TypeError, ValueError):
            continue                             # a non-numeric id is somebody else's error
        if _rid not in scope:
            raise HTTPException(status_code=404, detail="Row not found")


def _strip_blocked_row(current, tid, data, pageId=None, widgetId=None):
    """E4 + E18-S3: pop field VALUES (row dicts are keyed by field TITLE) the
    caller's REAL role may not see from a single-row response. Baserow echoes
    the FULL row on GET/PATCH/create/duplicate, so every echo path must pass
    through here or blocked values leak back. Fail-open (the list path in
    get_table_data has its own strip); mutates and returns ``data``.
    T137: every echo is also stamped with per-tenant signed file tokens
    (sig/exp on attachment objects) so a row updated in place keeps working
    thumbnails/downloads without waiting for the next full refetch."""
    try:
        _w_hidden = _perm_hidden_cols(current, pageId, widgetId)
        from .permissions_fields import masked_link_cols_for_request, mask_link_values   # T2139
        masked = masked_link_cols_for_request(current, tid) - _w_hidden
        hidden = _w_hidden | (_perm_field_blocked(current, tid) - masked)
        if (hidden or masked) and isinstance(data, dict):
            conn = _pg()
            try:
                cur = conn.cursor()
                _tmap = {col: title for title, col in field_name_map(cur, tid).items()}   # T1347
            finally:
                conn.close()
            for _c in hidden:
                _t = _tmap.get(_c)
                if _t:
                    data.pop(_t, None)
            # T2139: a link into a hidden table echoes "No access", never a name.
            mask_link_values(data, {_tmap[c] for c in masked if c in _tmap})
        from .row_link_mask import mask_hidden_echo   # T2697
        mask_hidden_echo(data, tid, current)
    except Exception:
        # T1422: refusing is not available here -- this runs AFTER a successful
        # write, so a 503 would report failure for something that happened.
        # The safe substitution is the opposite of the old one: if we cannot
        # work out which values to remove, keep only the row id rather than
        # echoing a row that may carry blocked values. The client refetches;
        # a leak does not un-happen.
        swallowed('baserow_rows_common._strip_blocked_row', 'id-only', tid=tid)
        if isinstance(data, dict):
            _kept = data.get('id')
            data.clear()
            if _kept is not None:
                data['id'] = _kept
    try:
        from .file_tokens import enrich_files as _ft_enrich
        _ft_enrich(data, current.get("tenant_id"))
    except Exception:
        pass
    return data


def _field_title_to_col(tid):
    """T85-S0: {field TITLE -> 'field_<id>'} for one table from the LIVE schema
    (same canonical read _reject_hidden_write / _strip_blocked_row use). Audit
    `changes` are keyed by this stable id instead of by title, so role-based value
    redaction stays correct after a field RENAME. Fail-open: any error returns {}
    and the caller then stores legacy title keys."""
    try:
        conn = _pg()
        try:
            cur = conn.cursor()
            return field_name_map(cur, tid)   # T1347
        finally:
            conn.close()
    except Exception:
        return {}   # deny-ok: names audit keys only, decides no access (see above)

# T22 -- link "display field": which TARGET-table field is shown as the chip /
# picker-option label for a link_row field (instead of the related table's
# primary). Stored on the link field's field_meta as displayFieldId
# ("field_XXXX"). Only "scalar" field types whose physical column holds a
# directly str()-able / ILIKE-able value are eligible -- single/multi-select
# (option ids), other links, collaborators, files, booleans are excluded so the
# chip text and the picker ILIKE search stay correct. An unset / deleted /
# non-scalar target falls back to the related table's primary, so it is always
# safe to resolve.
_SCALAR_DISPLAY_MODELS = {
    "textfield", "longtextfield", "numberfield", "ratingfield",
    "datefield", "durationfield", "emailfield", "phonenumberfield",
    "urlfield", "autonumberfield", "uuidfield", "formulafield",
    "countfield", "rollupfield", "createdonfield", "lastmodifiedfield",
}


def _display_label(v):
    # Normalize a link display-column value into a plain label string.
    # Baserow stores some formula/lookup results as a JSONB envelope
    # [{"id": .., "value": ..}] (a formula referencing a link/lookup field,
    # incl. a text-typed primary used as a chip label). psycopg returns it as
    # a Python list, so a naive str(v) leaks a repr like
    # [{'id': 1, 'value': '..'}] into chips and picker options (T164). Unwrap
    # to the inner value(s); coerce other non-string scalars for JSON safety.
    if v is None or isinstance(v, str):
        return v
    if isinstance(v, list):
        parts = []
        for it in v:
            if isinstance(it, dict):
                iv = it.get("value")
                if iv not in (None, ""):
                    parts.append(str(iv))
            elif it not in (None, ""):
                parts.append(str(it))
        return ", ".join(parts)
    if isinstance(v, dict):
        iv = v.get("value")
        return str(iv) if iv is not None else ""
    return str(v)


def _link_display_col(cur, related_tid, link_fid, fm_fields):
    """Resolve the TARGET-table column used as a link field's display label.

    Returns ``(col, overrode)`` where ``col`` is a ``field_XXXX`` name (or None
    when the related table has no primary) and ``overrode`` is True when a valid
    field_meta displayFieldId was applied, False when it fell back to the related
    table's primary field. ``fm_fields`` is the normalized field_meta ``fields``
    dict of the SOURCE table.
    """
    dfid = (fm_fields.get(f"field_{link_fid}") or {}).get("displayFieldId")
    if dfid:
        try:
            ddid = int(str(dfid).split("_", 1)[1])
        except (IndexError, ValueError):
            ddid = None
        if ddid:
            # T1486: the table scope was a WHERE clause; the canon hands the
            # table back, so it is a comparison here instead of a third query.
            r = field_type(cur, ddid)
            if r and int(r[0]) == int(related_tid) and r[1] in _SCALAR_DISPLAY_MODELS:
                return f"field_{ddid}", True
    # Fallback: related table primary field (Baserow's default link label) --
    # T2201: only when the primary is a column; a link/select/file primary has
    # none, so the first scalar field labels the chip instead.
    pf_id, _is_primary = label_field(cur, related_tid, _SCALAR_DISPLAY_MODELS)
    return (f"field_{pf_id}", False) if pf_id else (None, False)


def chip_label_col(cur, related_tid, col, current):
    """T2692: the column that names a link chip for this caller: `col` when the
    role may see it, else the primary/first scalar field, else None (the chip
    then carries no value of the record)."""
    blocked = _perm_field_blocked(current, related_tid) if col else ()
    if not col or col not in blocked:
        return col
    pf_id, _is_primary = label_field(cur, related_tid, _SCALAR_DISPLAY_MODELS)
    return f"field_{pf_id}" if pf_id and f"field_{pf_id}" not in blocked else None


# T1367: moved here from router_baserow_write, where these were duplicated copies (the row PATCH path and the
# import/upsert path). Server-side twin of the front's read-only list.
READONLY_UIDT = {
    "AutoNumber","ID","Formula","Rollup","Lookup","Count",
    "FormulaNumber","FormulaBoolean","FormulaDate",
    "CreatedTime","LastModifiedTime","UUID","Password",
    "CreatedBy","LastModifiedBy","Button",
}


def _require_widget_access(current, pageId, widgetId):
    """T1367: was nine byte-identical copies across the write routes."""
    if not _perm_is_widget_accessible(current, pageId, widgetId):
        raise HTTPException(status_code=403, detail="No access to this widget")


def _schema_maps(tid):
    """(name->type, id->name) for a table. Fail-open on a read error, as both
    call sites did on their own -- T1367 merged the two copies, not the rule."""
    try:
        fields_res = _br_read(f"/api/database/fields/table/{tid}/") or []
    except Exception:
        fields_res = []   # deny-ok: types shape the payload only; the access gates ran before this
    return ({f["name"]: f["type"] for f in fields_res},
            {f["id"]: f["name"] for f in fields_res})


def _link_ids(val):
    """T1846: [{'id': ..}] -> the id list Baserow takes, numeric strings as INTs.
    A record page hands its row id over as the URL string ("1"), and Baserow reads
    a STRING in a link list as the primary VALUE of the target row, not as its id:
    the write fails with "'1' doesn't match any row in the linked table"."""
    if not isinstance(val, list):
        return []
    ids = [item["id"] for item in val if isinstance(item, dict) and "id" in item]
    return [int(i) if isinstance(i, str) and i.strip().isdigit() else i for i in ids]
