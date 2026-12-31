# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_recordform.py  (17th router)
# Record create-form storage (F8 Slice B / F9). Per-table designed forms that
# bind to a NEW empty record being created (vs record-detail layouts, which bind
# to an existing row). Same envelope/designer/engine as layouts; a form is
# invoked from a linked-record '+ New record' picker or from an action button.
# Per-field constraints (required, range) live inside the form widget config.
#
# Mirrors router_recordlayout.py: normalize on GET, owner-only PUT, tenant-pathed
# storage + data-isolation guard (require_table_in_tenant -> 404 cross-tenant).
# Storage: record_forms/{tableId}.json (per-tenant dir via tenant_paths).
#
# Also serves the FIELD META overlay (E18 S0): field_meta/{tableId}.json --
# panel-side field properties Baserow has no column for (displayLabel /
# linkReplacementText / roleAccess / range), keyed by field_XXXX. Same
# storage + guard pattern; PUT is owner-only by REAL role (View-As ignored)
# because roleAccess is security-bearing (enforced in E18-S3).

import os
import json
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from .router_auth import require_auth
from . import public_form_free as _free   # T2744
from .baserow_rows_common import _require_widget_op, _require_widget_access, _require_write_table   # T1639: the gate the widget path runs; T2147 (S-15)
from .recordform_gates import require_parent_row, redact_fm_entry as _redact_fm_entry   # T2439 p.2
from .add_linked_gate import add_linked_allowed       # T1936: the link-field context
from .form_submitter import fill_submitter   # T1931
from .public_form_guard import refuse_oversized   # T2691
from .button_press import form_right   # T2700
from .link_targets import LinkCheck   # T2673
from .form_visibility import hidden_field_ids as _hidden_field_ids
from .recordlayout_schema import (
    normalize_record_forms, validate_record_forms,
    normalize_field_meta, validate_field_meta, merge_record_forms,   # T1025
    stamp_record_forms_rev, is_stale_write, collection_rev,          # T1025 S1
    scale_grid_vertical_records, GRID_RES,   # T94 half vertical grid step
)
from .recordlayout_ids import new_duplicate_inner_id_errors   # T2263
from .tenant_paths import record_forms_dir, field_meta_dir, NS_DRAFT, NS_LIVE
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int   # T2513
from .table_reach import require_table_reachable   # T2426
from .permissions import effective_role, interface_namespace, can_design
from .access_audit import config_write_lock, write_field_meta   # T2256
from .page_role_strip import trim_buttons   # T2693
from .recordlayout_perms import strip_record_forms_for_role, matched_row_reply, unshown_form_fields   # T2692
from .atomic_json import (write_json_atomic, read_json_or_empty,
                          guard_collection_not_emptied, CollectionEmptied)
from .permissions_common import gate_namespace, refuse_unreadable, read_config_or_refuse   # T1422, T2455
router = APIRouter()


def _table_id(raw) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='Invalid table id')


def _path(table_id: int, tenant_id=None, namespace=NS_LIVE) -> str:
    return os.path.join(record_forms_dir(tenant_id, namespace), f'{table_id}.json')


@router.get('/api/record-forms/{table_id}')
# T299b: every handler in this file flipped from `async def` to sync `def`
# (threadpool). None awaited anything, so config-file I/O, the tenant guard
# and -- worst -- submit_record_form's create_row_core (full Baserow round-
# trips) all ran ON the event loop (the T299 bug class).
def get_record_forms(table_id: str, draft: int = 0, user=Depends(require_auth)):
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    require_table_reachable(user, tid)   # T2426
    ns = interface_namespace(user, draft)   # T58: owner edit/preview-draft -> draft, everyone else -> live
    path = _path(tid, tenant_id, ns)
    if not os.path.exists(path):
        return JSONResponse(scale_grid_vertical_records(normalize_record_forms({}, tid)))
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    cfg = normalize_record_forms(cfg, tid)
    cfg = scale_grid_vertical_records(cfg)   # T94: grid res 2 (idempotent via _gridRes)
    cfg = _free.told(cfg) if can_design(user) else trim_buttons(strip_record_forms_for_role(cfg, user, tid), user)   # T2692, T2693
    return JSONResponse(cfg)


@router.put('/api/record-forms/{table_id}')
def put_record_forms(table_id: str, body: dict, allowEmpty: int = 0,
                     baseRev: int | None = None, user=Depends(require_auth)):
    if not can_design(user):
        raise HTTPException(status_code=403, detail='Interface design requires the designer capability')
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    require_table_reachable(user, tid)   # T2512: a table the owner hid from this designer is not theirs to change
    from .pat_inverse_guard import guard_record_form_put
    guard_record_form_put(user, tid, body)   # T2438: + the approved body, once; T2147 (S-20): a PAT only through a proposal that names this table
    # T58: writes always target draft (live is published-only).
    path = _path(tid, tenant_id, NS_DRAFT)
    stored = read_json_or_empty(path)
    # T1025 S1: a payload built on a revision storage has moved past would undo
    # whoever saved in between -- and the item merge cannot catch it, because a
    # form MISSING from a stale list looks exactly like a form the user just
    # deleted. Refuse instead of guessing which one it is.
    if is_stale_write(stored, baseRev):
        raise HTTPException(status_code=409, detail={
            'error': 'stale_collection',
            'message': 'Someone saved these forms after you loaded them.',
            'storedRev': collection_rev(stored),
            'baseRev': baseRev,
            'hint': 'Reload the forms and apply the change again.',
        })
    # T1025: layer the payload onto the STORED forms by formId first. No client
    # models every per-form key (the manager carries formId / name / sections /
    # headerGrid / headerWidgets), and overwriting the file with a payload treats
    # every key it never loaded as deleted -- on every OTHER form. Order is
    # load-bearing: normalize runs AFTER, so it still retires visibleTo/ownerOnly
    # (T922) and default (T930); reversing the two would restore those from
    # storage instead.
    cfg = normalize_record_forms(merge_record_forms(body, stored), tid)
    cfg['_gridRes'] = GRID_RES               # T94: stamp on write (no re-scale; client emits res-2)
    errs = validate_record_forms(cfg)
    errs += new_duplicate_inner_id_errors(cfg, 'forms', 'formId', stored)   # T2263: see router_recordlayout
    if errs:
        raise HTTPException(status_code=422, detail={'errors': errs})
    # T897: an emptying envelope write needs explicit consent. Without it a client
    # that computed [] from a failed read looks exactly like a designer deleting
    # the last form -- and the write is unrecoverable from the panel.
    try:
        guard_collection_not_emptied(path, 'forms', cfg, allow_empty=bool(allowEmpty))
    except CollectionEmptied as exc:
        raise HTTPException(status_code=409, detail={
            'error': 'would_empty_collection',
            'message': str(exc),
            'storedCount': exc.stored_count,
            'hint': 'Resend with ?allowEmpty=1 if deleting them all is intended.',
        })
    # T1025 S1: stamp LAST -- the item stamps compare what is actually going to
    # disk, and an item whose content did not change keeps its old stamp.
    cfg = stamp_record_forms_rev(_free.settle(cfg, stored or read_json_or_empty(_path(tid, tenant_id, NS_LIVE))), stored)
    write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
    return JSONResponse({'ok': True, 'rev': cfg.get('_rev'), 'forms': _free.told(cfg)['forms']})


# ---- T51 S4: form-aware submit (server-side enforcement) ----

def _form_field_widgets(form: dict) -> dict:
    """Flat union of every field widget in a form, whether sections-mode
    (form.sections[].body.widgets) or legacy flat (form.widgets)."""
    out = {}
    if isinstance(form.get('sections'), list):
        for sec in form['sections']:
            out.update((sec.get('body') or {}).get('widgets') or {})
    else:
        out.update(form.get('widgets') or {})
    return out


# T152 / T947: conditional visibility (visibleWhen) is judged by backend/form_visibility.py
# (_hidden_field_ids); its client mirror is frontend/src/utils/formVisibility.js.


def _is_blank(v):
    """Empty for the purposes of this module: nothing was supplied. `False` and
    `0` are NOT blank -- they are values -- which is why the required check
    above keeps its own boolean rule instead of folding it in here."""
    return v is None or v == '' or (isinstance(v, list) and len(v) == 0)


def _enforce_form(tid, tenant_id, form, data, parent_ctx, user, parent_link_titles=None,
                  dropped_titles=None, person_link_titles=None, press=None):
    """T51 S4: re-apply LOCKED field values and re-check form-level REQUIRED on
    the server -- the client draft cannot be trusted to honour either. Mutates
    `data` in place (keyed by live field title). Returns a {title: message} map
    (-> 422) or {} when valid.

    Locked fields are overwritten with the form's configured value regardless of
    what the client sent: static defaultValue; dynamic today/now (server clock);
    or parentRecord (the row the form was opened from, taken from parent_ctx, not
    from the client draft). Editable fields keep the client value. currentUser
    (collaborator fields) is filled server-side with the submitting user's own
    Baserow id in a dedicated pass below -- always, locked or not, since it is
    security-bearing and must not be steerable from the client draft.

    `parent_link_titles`: pass a set to learn WHICH titles this call wrote from
    the parentRecord lock. It matters only on the upsert update branch (T1167):
    the value written here is a whole link list, which on a PATCH REPLACES what
    the matched row already holds -- so the call site merges instead.

    `dropped_titles`: pass a set to learn WHICH titles pass 1c threw away while
    the client had actually SENT a value for them (T1590). The decision is not
    changed by this -- a field the role may not edit stays dropped -- it just
    stops being silent: the direct create route answers 403 and names the
    problem, while this route answered 200 and left one value out without
    saying so. It is filled from the pass that does the dropping on purpose: a
    second copy of the editRoles rule (in the caller, or in the modal) would
    drift the first time roles change, and the symptom would be a message
    naming fields that were saved.

    `person_link_titles`: pass a set to learn WHICH link titles pass 1b filled
    with the submitter's own person row (T1931). The upsert update branch drops
    them: "who created it" is set once, on create."""
    from .router_baserow import _br_read
    try:
        fields_res = _br_read(f"/api/database/fields/table/{tid}/") or []
    except Exception:
        # T1422: an empty field list is not a neutral default here -- `by_id`
        # below is what every locked / required / currentUser rule is matched
        # against, so [] silently no-ops the whole server-side half of the form
        # and lets the client draft be the only thing written.
        refuse_unreadable('router_recordform._enforce_form.fields', tid=tid)
    # Key by the "field_<id>" string the form config uses (D3 keying). Raw Baserow
    # returns an INT id, so keying by that int would never match cfg['fieldId']
    # (a "field_<id>" string) and every locked / required / currentUser rule below
    # would silently no-op -- the client draft would be the only thing written.
    by_id = {f"field_{f.get('id')}": f for f in fields_res}

    now = datetime.now()
    today_s = now.strftime('%Y-%m-%d')
    now_s = now.strftime('%Y-%m-%dT%H:%M')
    pctx = parent_ctx if isinstance(parent_ctx, dict) else {}

    widgets = _form_field_widgets(form)

    # 1) locked enforcement -- server owns the value of a locked field
    for w in widgets.values():
        if not isinstance(w, dict) or w.get('type') != 'field':
            continue
        cfg = w.get('config') or {}
        if not cfg.get('locked'):
            continue
        fld = by_id.get(cfg.get('fieldId'))
        title = fld.get('name') if isinstance(fld, dict) else None
        if not title:
            continue
        mode = cfg.get('defaultMode')
        src = cfg.get('dynamicSource')
        if mode == 'dynamic' and src == 'parentRecord':
            # T1846: an INT, always. A record page hands its row id over as the URL
            # string ("1"), and Baserow reads a STRING in a link list as the primary
            # VALUE of the target row -- "1 doesn't match any row" -- not as its id.
            try:
                rid = int(pctx.get('rowId')) if pctx.get('rowId') is not None else None
            except (TypeError, ValueError):
                rid = None
            ptid = pctx.get('tableId')
            link_tt = fld.get('link_row_table_id')
            # Link the parent only when we cannot disprove the target matches
            # (Baserow itself enforces link-target integrity on write anyway).
            if rid is not None and (link_tt in (None, '') or ptid is None or int(link_tt) == int(ptid)):
                data[title] = [{'id': rid}]
                if parent_link_titles is not None:
                    parent_link_titles.add(title)
            elif rid is not None:   # T2602: what the parent record links to in that table
                from .form_parent_link import links_of_parent
                data[title] = links_of_parent(ptid, rid, link_tt, user)
            else:
                data[title] = []
        elif mode == 'dynamic' and src in ('today', 'tomorrow'):   # T2747
            data[title] = today_s if src == 'today' else (now + timedelta(days=1)).strftime('%Y-%m-%d')
        elif mode == 'dynamic' and src == 'now':
            data[title] = now_s
        elif mode == 'dynamic' and src == 'currentUser':
            pass  # filled by the dedicated currentUser pass below (locked or not)
        else:
            data[title] = cfg.get('defaultValue')

    # 1b) currentUser -- a collaborator field, or a link to the People table
    # (T1931), set to Auto = the submitter. Always from the session, locked or not.
    # What it could not resolve is refused in pass 2, once visibility is known.
    widgets, _person_errs = fill_submitter(widgets, by_id, data, tenant_id, user, person_link_titles)

    # 1c) T112 S3: strip FREE-INPUT values the submitting role may not EDIT
    # (field_meta.editRoles). Server-owned fields set in passes 1/1b -- locked
    # defaults and currentUser -- are EXEMPT: editRoles gates only the user's own
    # input, never the form's authoritative values. A blocked free-input field is
    # dropped from the draft (read-only parity with the grid/record-detail), and
    # the create core is told to skip its blanket edit-gate for this path so the
    # surviving server-owned values are not re-rejected.
    _edit_blocked = set()
    try:
        from .permissions import edit_blocked_cols_for_request
        _edit_blocked = (edit_blocked_cols_for_request(user, tid) or set()) - (press.columns if press else set())   # T2700
    except Exception:
        # T1422: this path then calls create_row_core(skip_edit_roles=True), so
        # an empty set here is the SECOND and last place editRoles could have
        # been applied -- losing it does not degrade the gate, it removes it.
        refuse_unreadable('router_recordform._enforce_form.edit_roles', tid=tid)
    _blocked_titles = set()
    if _edit_blocked:
        for w in widgets.values():
            if not isinstance(w, dict) or w.get('type') != 'field':
                continue
            cfg = w.get('config') or {}
            fkey = cfg.get('fieldId')
            if fkey not in _edit_blocked:
                continue
            # server-owned (locked default OR currentUser) -> authoritative, keep
            if cfg.get('locked') or (cfg.get('defaultMode') == 'dynamic'
                                     and cfg.get('dynamicSource') == 'currentUser'):
                continue
            fld = by_id.get(fkey)
            title = fld.get('name') if isinstance(fld, dict) else None
            if not title:
                continue
            _sent = data.pop(title, None)     # drop the role's illegitimate free input
            _blocked_titles.add(title)
            # T1590: only a value the user could SEE disappear is worth naming.
            # An absent key and an empty one both drop nothing on screen, so
            # reporting them would be noise on every submit of every form that
            # merely SHOWS a field this role may not edit.
            if dropped_titles is not None and not _is_blank(_sent):
                dropped_titles.add(title)
        # T2414 p.1: the loop above only knew fields PLACED on the form, but the
        # create core is told to skip editRoles for this path -- so a key the
        # client added for ANY other read-only field (Approved, Discount) was
        # saved. Drop every blocked field, placed or not, except the
        # server-owned ones (locked default / currentUser).
        _owned = set()
        for w in widgets.values():
            if not isinstance(w, dict) or w.get('type') != 'field':
                continue
            cfg = w.get('config') or {}
            if cfg.get('locked') or (cfg.get('defaultMode') == 'dynamic'
                                     and cfg.get('dynamicSource') == 'currentUser'):
                _owned.add(cfg.get('fieldId'))
        for fkey in _edit_blocked:
            if fkey in _owned:
                continue
            fld = by_id.get(fkey)
            title = fld.get('name') if isinstance(fld, dict) else None
            if title and title in data:
                _sent = data.pop(title)
                if dropped_titles is not None and not _is_blank(_sent):
                    dropped_titles.add(title)

    # 1d) T152: conditional visibility -- evaluated on the SERVER's copy of the
    # rules against the enforced data (locked overrides already applied, so the
    # controller values match what the client rendered). A hidden field's value is
    # stripped (a stale draft must not write it); pass 2 skips its `required`.
    refuse_oversized(data, None, 10_000, None)   # T2691: before the rules read the values
    _hidden = _hidden_field_ids(widgets, data, by_id)
    for _hf in _hidden:
        _hfld = by_id.get(_hf)
        _ht = _hfld.get('name') if isinstance(_hfld, dict) else None
        if _ht:
            data.pop(_ht, None)

    # 2) form-level required, re-checked AFTER locked overrides
    _skip = set(_hidden) | unshown_form_fields(form, user, tid)   # T2697: required only of what the role is shown
    errs = {t: m for fid, (t, m) in _person_errs.items() if fid not in _skip}   # T1931
    for w in widgets.values():
        if not isinstance(w, dict) or w.get('type') != 'field':
            continue
        cfg = w.get('config') or {}
        if not cfg.get('required') or cfg.get('fieldId') in _person_errs:
            continue
        if cfg.get('fieldId') in _skip:
            continue  # T152: a conditionally hidden field never blocks submit
        fld = by_id.get(cfg.get('fieldId'))
        title = fld.get('name') if isinstance(fld, dict) else None
        if not title:
            continue
        if title in _blocked_titles:
            # required AND not editable by this role -> a form-design conflict
            # (no default, role can't fill it). Fail loudly rather than create a
            # row missing a required value.
            errs[title] = "You don't have permission to set this required field."
            continue
        v = data.get(title)
        # T51 S1 (option B): a required checkbox must be explicitly CHECKED
        # (consent pattern). A boolean is never "empty" -- false is a value --
        # so it needs a dedicated rule mirroring the client check.
        if fld.get('type') == 'boolean':
            if not (v is True or v == 'true' or v == 1):
                errs[title] = 'This must be checked'
        elif _is_blank(v):
            errs[title] = 'This field is required'
    return errs


@router.post('/api/record-forms/{table_id}/submit')
def submit_record_form(table_id: str, body: dict, user=Depends(require_auth),
                       pageId: str = Query(None), widgetId: str = Query(None),
                       recordTableId: str = Query(None)):
    """T51 S4: form-aware create. Loads the SERVER's copy of the (published) form
    config, re-applies locked values + form-level required, then delegates to the
    shared create core. A tampered client draft cannot bypass a locked or a
    required field. If the table has no form, this is a plain create."""
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    # T1639 (the maintainer, 2026-09-12): PARITY with the widget path. This endpoint asked
    # only "are you logged in", while creating the same row through a widget has
    # asked "may your role add here" since T1269 -- so a per-widget permission was
    # a promise the server did not keep. Measured on the running build: one role1
    # account, one table, 403 on POST /api/baserow/tables/1227/rows and 200 here.
    #
    # It was also inverted by configuration: a table WITH a designed form refuses
    # a submit naming no form (T930), while a table nobody configured stayed a
    # plain create. So protection GREW with configuration instead of being
    # independent of it -- table 1228, with no page, no widget and no form at all,
    # accepted a row from an account no configuration grants anything there.
    #
    # Same ops as create_table_row, and fail-closed the same way: a request that
    # names no widget is refused rather than waved through, because a gate a
    # caller can skip by omitting a parameter is not a gate. Every caller was
    # fixed BEFORE this line went in (T1102's order, for T1102's reason).
    # T1846: recordTableId, like every other write route (T1243) -- a widget in a
    # RECORD layout (a calendar in an employee panel) is unreachable from pageId
    # alone, so without it this refused a create the same widget's drag allowed.
    # T1936: a "+ new" from a link picker inside a RECORD FORM has no widget to
    # name; it names the link field instead, judged by that field's own
    # allowAddLinked/addRoles (add_linked_gate). Failing that, the widget gate.
    via_link = add_linked_allowed(user, tid, tenant_id, body.get('viaLink'), body.get('formId'))
    if not via_link:
        # T2147 (audit 2026-11-04, S-15): the VISIBILITY gate every other write
        # route runs first (sidebar, page view, section, widget). This endpoint
        # went straight to the op gate, so a widget the role cannot see -- or a
        # section header on a page shut to them -- still answered for the op.
        _require_widget_access(user, pageId, widgetId)
        _require_widget_op(user, pageId, widgetId, recordTableId=recordTableId, table_id=tid,
                           ops=[('allowAddRow', 'allowAdd'), ('allowCreateRecord', 'allowAdd')])
    # T2147: and the table itself -- hidden for the role (T2139) is refused
    # outright; otherwise it must be reachable or be the table the named
    # widget / header button is about. See _require_write_table.
    _require_write_table(user, tid, pageId, widgetId, recordTableId, bound=bool(via_link))
    form_id = body.get('formId')
    data = dict(body.get('data') or {})
    parent_ctx = body.get('parentCtx') or {}
    # parentCtx is client-supplied; if it names a table it must belong to this
    # tenant (a locked parentRecord link must not be steerable cross-tenant).
    pctx_tid = parent_ctx.get('tableId') if isinstance(parent_ctx, dict) else None
    if pctx_tid is not None:
        pctx_tid = request_int(pctx_tid, "parentCtx.tableId")   # T2513
        require_table_in_tenant(pctx_tid, tenant_id)
        require_parent_row(user, pctx_tid, parent_ctx.get('rowId'))   # T2439 p.2
    elif isinstance(parent_ctx, dict):   # T2692: a parent row is a row of a named table, or it is no parent
        parent_ctx = {k: v for k, v in parent_ctx.items() if k != 'rowId'}

    # Authoritative server-side form config (never the client's).
    # T2455 (R2-04): a form file that will not read is a 503. `cfg = {}` read "this
    # table has no form" -- the one case that is still a plain create -- so every
    # rule of the form (locked, required, currentUser, upsert key) was switched off.
    # T2602: a designer who works in the draft is shown the draft form, so the submit applies that one.
    # It used to read the published form, and a form not published yet was a plain create: no rule applied.
    ns = gate_namespace(user) if os.path.exists(_path(tid, tenant_id, NS_DRAFT)) else NS_LIVE
    cfg = read_config_or_refuse(_path(tid, tenant_id, ns),
                                'router_recordform.submit_record_form.config', tid=tid)
    cfg = normalize_record_forms(cfg, tid)
    forms = cfg.get('forms') or []
    # T930: server mirror of T927 -- no default/first fallback. A formId that no
    # longer resolves (or a submit naming none while the table HAS forms) must not
    # be enforced against another form's locked/required rules, and must not create
    # the record either. Only a table with NO designed form is still a plain create
    # (the T286 synthetic form submits formId=None).
    form = next((f for f in forms if f.get('formId') == form_id), None)
    if form is None and forms:
        raise HTTPException(status_code=422,
                            detail='This form no longer exists. Pick a form and try again.')

    press = form_right(body.get('button'), user, tid, form, len(forms), ns == NS_LIVE)   # T2700
    parent_link_titles = set()
    person_titles = set()    # T1931: links filled with the submitter's person row
    skipped = set()          # T1590: fields the role may not edit, reported below
    if form is not None:
        errs = _enforce_form(tid, tenant_id, form, data, parent_ctx, user, parent_link_titles,
                             dropped_titles=skipped, person_link_titles=person_titles, press=press)
        if errs:
            raise HTTPException(status_code=422, detail=errs)

    links = LinkCheck.for_form(user, tid, form_id if form else None, _form_field_widgets(form or {}), ns == NS_DRAFT,
                               own=parent_link_titles | person_titles)   # T2673: the form's own values are not asked about

    from . import also_set   # T2602: checked here, before the record exists; written after it
    also = also_set.resolve(form['alsoSet'], tid, data, user, right=bool(press)) if also_set.has(form) else []
    from .router_baserow import create_row_core
    # T1071 S2/S3: UPSERT -- match on the form's key field instead of always
    # inserting. Scope decided by the maintainer 2026-08-26: the PANEL form only; the
    # public link, the link picker, the automation API and bulk create stay pure
    # INSERT, so nothing here may leak into those paths.
    key_fid = (form or {}).get('upsertKeyFieldId') or ''
    key_fld = _upsert_key_field(tid, tenant_id, key_fid, data, user) if key_fid else None
    if key_fld is _UPSERT_REFUSE:
        raise HTTPException(status_code=422,
                            detail='Could not check the key field. Nothing was saved; try again.')
    if key_fld is not None:
        # T1169: hold the lock across the LOOKUP AND THE WRITE, including the
        # create. Wrapping only the lookup would leave the race exactly as it
        # was -- two submits carrying the same key would both find nothing,
        # both leave the lock, and both insert. Best effort by construction (see
        # upsert.key_lock): if the lock cannot be taken the submit still goes
        # through, because a rare duplicate that the next submit reports loudly
        # beats a form that stops working when Postgres hiccups.
        from . import upsert as _ups
        with _ups.key_lock(tid, key_fld):
            return also_set.after_submit(_upsert_submit(tid, tenant_id, key_fid, key_fld, data, user,
                                         parent_ctx, parent_link_titles, skipped, person_titles, links, form, press), also, user, press and press.label)
    # T2439 p.2: skip_edit_roles is earned by _enforce_form having stripped the
    # role's blocked input. With NO designed form nothing stripped it, so the
    # table's editRoles must apply in full, like the grid's add-row.
    return also_set.after_submit(_tag_created(create_row_core(tid, data, user, None, None, skip_edit_roles=form is not None, links=links, press=press), skipped), also, user, press and press.label)


def _upsert_submit(tid, tenant_id, key_fid, key_fld, data, user,
                   parent_ctx, parent_link_titles, skipped=None, person_titles=None, links=None, form=None, press=None):
    """The match-or-insert branch, run while HOLDING the key lock (T1169).

    Lookup and write are one critical section on purpose. Locking only the
    lookup would leave the race untouched: two submits with the same key would
    both find nothing, both release, and both insert -- which is precisely the
    shape this closes. That is also why the create at the bottom lives in here
    rather than at the call site.
    """
    from .router_baserow import create_row_core
    matched = _upsert_match(tid, tenant_id, key_fid, data, user, fld=key_fld)
    if matched is _UPSERT_REFUSE:
        # Could not determine the answer (key lookup failed). Inserting here
        # would duplicate the very row the caller meant to update, so refuse
        # instead of guessing -- and say nothing about what does or does not
        # exist (T1071 p. 4: the message itself must not be a probe).
        raise HTTPException(status_code=422,
                            detail='Could not check the key field. Nothing was saved; try again.')
    if matched is _UPSERT_OUT_OF_SCOPE:
        # T1764: the key matched a row this caller may not see. Creating would
        # duplicate a record invisible to them; updating would write somebody
        # else's row. The message states the COLLISION and nothing about the
        # row -- same discipline as the refusal above: it must not be a probe
        # for content, only for the key the caller already typed.
        raise HTTPException(status_code=422,
                            detail='A record with this key already exists outside the rows '
                                   'you can see. Nothing was saved.')
    if isinstance(matched, list) and len(matched) > 1:
        # Never "take the first": `unique` is panel-side and fail-open, so
        # real duplicates can already sit in the data. Loud beats arbitrary.
        raise HTTPException(status_code=422,
                            detail=f'{len(matched)} records already match this key. '
                                   'Fix the duplicates, or clear the key field on this form.')
    if matched:
        from .router_baserow_write import update_row_core
        from .form_match import on_match   # T2697: the form's own fields, blanks judged as on create
        if form: data = on_match(_form_field_widgets(form), tid, data, tenant_id)
        # T1167: opened from a link picker, the match must be a row that
        # picker would have OFFERED. Its link filter exists to say which
        # records belong in this field, and quietly linking one it excludes
        # would put a record on screen that the configuration says the user
        # should not see -- while also writing into it. Refuse instead, and
        # say why, so the person goes to whoever owns that record.
        if not _match_within_link_scope(parent_ctx, tid, matched[0], user):
            raise HTTPException(status_code=422,
                detail='A record with this value already exists, but this field '
                       'does not accept it (it is outside what this list allows). '
                       'Nothing was saved - ask whoever manages that record.')
        # T1167: a link written from the parentRecord lock is a WHOLE list,
        # and a PATCH replaces the list it is given. On a fresh row that is
        # the same thing; on a matched row it would silently unlink every
        # other parent the record already had. Merge, because the user's
        # intent in clicking "+ New record" here was to ADD this link.
        data = _merge_parent_links(tid, matched[0], data, parent_link_titles, user)
        # T1931: the person link names who CREATED the record. The match already
        # has an author, so an update leaves that field alone.
        data = {k: v for k, v in data.items() if k not in (person_titles or ())}
        # skip_edit_roles is NOT forwarded (T1071 p. 4): it is for a FRESH row, not for
        # somebody's record. Only the button that opened the form gives a right (T2700).
        row = update_row_core(tid, matched[0], data, user, None, None, links=links, press=press)
        row = matched_row_reply(row, tid, user)   # T2692
        # T1590: the match branch drops the same values pass 1c dropped -- it
        # simply never sees them -- so it owes the same answer as the insert.
        return JSONResponse(_note_skipped({**row, 'created': False, 'rowId': matched[0]}, skipped))
    res = create_row_core(tid, data, user, None, None, skip_edit_roles=True, links=links, press=press)
    return _tag_created(res, skipped)


def _match_within_link_scope(parent_ctx, tid, row_id, user):
    """T1167: would the link picker this form was opened from have OFFERED this
    row? True when the question does not apply (no picker context) or when the
    row is inside the picker's candidate scope.

    Only the picker route carries `linkFieldId`, so every other caller of this
    endpoint -- the page's own "+ New record", a record button, the T286
    synthetic form -- passes straight through and behaves exactly as it did.

    Fail-CLOSED: a scope we cannot evaluate returns False. The alternative reads
    "I could not check, so I linked it anyway", and the thing being linked is a
    record the configuration may deliberately hide.
    """
    pctx = parent_ctx if isinstance(parent_ctx, dict) else {}
    link_fid = pctx.get('linkFieldId')
    host_tid = pctx.get('tableId')
    if link_fid in (None, '') or host_tid in (None, ''):
        return True                      # not the picker route -- nothing to check
    try:
        fid = int(str(link_fid).replace('field_', ''))
    except (TypeError, ValueError):
        return False
    try:
        from .router_links import link_candidate_scope
        from . import sql_ident as _sid
        from .pg import pg_connect
        conn = pg_connect()
        try:
            cur = conn.cursor()
            # Hand over the SAME context the picker's options search sends, so
            # this reproduces its candidate list rather than an approximation
            # of it. Given only rowId/ctx the resolver still applies the link
            # field's limit view but never sees a per-widget link filter -- and
            # a match that filter excludes would then be linked silently, which
            # is the case this check exists for.
            related_tid, _label_fid, scope_sql, scope_params = link_candidate_scope(
                cur, user, int(host_tid), fid,
                pageId=pctx.get('pageId'), widgetId=pctx.get('widgetId'),
                layoutId=pctx.get('layoutId'), recordWidgetId=pctx.get('recordWidgetId'),
                formId=pctx.get('formId'), draft=pctx.get('draft') or 0,
                rowId=pctx.get('rowId'), ctx=pctx.get('ctx'))
            if int(related_tid) != int(tid):
                # The form writes a different table than this link points at.
                # Nothing sane to check against -- and nothing to gate either.
                return True
            sql = (f'SELECT 1 FROM {_sid.tbl(int(related_tid))} '
                   f'WHERE trashed = false AND id = %s' + (scope_sql or '') + ' LIMIT 1')
            cur.execute(sql, [int(row_id), *(scope_params or [])])
            return cur.fetchone() is not None
        finally:
            conn.close()
    except HTTPException:
        # link_candidate_scope raises 403 when the role cannot see the link or
        # label field. Such a caller has no business learning that a row matched.
        return False
    except Exception as e:
        print(f"[UPSERT] link scope check failed (table={tid} row={row_id}): {e}")
        return False


def _merge_parent_links(tid, row_id, data, parent_link_titles, user):
    """Union the parentRecord link values in `data` with what `row_id` already
    holds, so an upsert ADDS the link instead of replacing the list (T1167).

    Only titles the parentRecord lock wrote are touched: a link field the person
    edited by hand on the form still means exactly what they typed. If the
    existing links cannot be read, the parent-link keys are DROPPED from the
    write rather than sent as-is -- failing to add a link is recoverable in one
    click, silently unlinking a record's other parents is not.
    """
    if not parent_link_titles:
        return data
    out = dict(data)
    try:
        from .router_baserow import get_table_data
        r = get_table_data(table_id=str(tid), limit=1, row_id=row_id, current=user)
        b = r.body
        if isinstance(b, (bytes, bytearray)):
            b = b.decode('utf-8')
        lst = json.loads(b).get('list', [])
        existing = lst[0] if lst else None
    except Exception as e:
        print(f"[UPSERT] could not read existing links (table={tid} row={row_id}): {e}")
        existing = None
    for title in parent_link_titles:
        if existing is None:
            out.pop(title, None)
            continue
        have = existing.get(title)
        have_ids = [x.get('id') for x in have if isinstance(x, dict) and x.get('id') is not None] \
            if isinstance(have, list) else []
        add_ids = [x.get('id') for x in (out.get(title) or []) if isinstance(x, dict)]
        merged = have_ids + [i for i in add_ids if i not in have_ids]
        out[title] = [{'id': i} for i in merged]
    return out

# Sentinel: "the key lookup did not answer", which must never be read as "no
# match" -- see validate.unique_match_ids. Aliased to upsert.REFUSE rather than
# a second object(): every channel must compare against ONE sentinel, or an
# `is` check across a module boundary silently answers False and the caller
# falls through to the create branch -- the exact bug it exists to prevent.
from .upsert import REFUSE as _UPSERT_REFUSE, OUT_OF_SCOPE as _UPSERT_OUT_OF_SCOPE   # T1764


def _note_skipped(payload, skipped):
    """T1590: name the fields the server dropped from the draft, so a submit
    that half-succeeded stops looking exactly like one that fully succeeded.
    Absent when nothing was dropped -- a client must be able to tell "nothing
    skipped" from "this server does not report skipping" by presence, not by an
    empty list that also appears when the wrong branch answers."""
    if skipped:
        payload['skippedFields'] = sorted(skipped)
    return payload


def _tag_created(res, skipped=None):
    """Stamp a create response with the T1071 shape (created / rowId) without
    changing anything else on the wire. create_row_core returns a Response on
    some paths and a dict on others, so touch only the dict case; a Response is
    already serialised and a caller reading `created` off it would be a bug
    worth seeing, not one worth papering over. The same applies to `skipped`
    (T1590), and it costs nothing there: a non-dict answer from the create core
    is a refusal, so no row exists to have skipped a field on."""
    if isinstance(res, dict):
        rid = res.get('id') or res.get('Id')
        return JSONResponse(_note_skipped({**res, 'created': True, 'rowId': rid}, skipped))
    return res


def _upsert_key_field(tid, tenant_id, key_fid, data, user):
    """The form's key field IF this caller may match on it -- else None (plain
    INSERT, the pre-T1071 behaviour) or _UPSERT_REFUSE (could not tell).

    Split out of _upsert_match for T1169: the advisory lock has to be taken
    BEFORE the lookup and released after the write, so the call site needs the
    field before it asks the question.

    Two guards live here rather than at the call site, because both are about
    WHO is asking:
    - the key field must exist and be of a matchable type (upsert.resolve_key_field
      applies the same _UNIQUE_MODELS restriction the unique check uses -- select /
      link / date / boolean / file / collaborator are excluded on purpose);
    - the key field must not be hidden or read-only for this caller's REAL role.
      A role that cannot see the field must not be able to discover, by watching
      whether a submit creates or updates, that a row with a given value exists.
      Such a caller falls back to a plain INSERT, which leaks nothing.
    """
    from . import upsert as _ups
    fld = _ups.resolve_key_field(tid, key_fid)
    if fld is _ups.REFUSE:
        return _UPSERT_REFUSE
    if fld is None:
        return None            # not a usable key -> plain create, as before
    if fld.get('title') not in data:
        return None            # form did not submit the key -> plain create
    try:
        from .permissions import blocked_cols_for_request, edit_blocked_cols_for_request
        blocked = set(edit_blocked_cols_for_request(user, tid) or set())   # editRoles
        blocked |= set(blocked_cols_for_request(user, tid) or set())       # roleAccess
    except Exception:
        # T1422: was a print + empty set, i.e. the upsert key gate fell through
        # to "the role may see and write this key" on any read failure. The
        # print was the only trace and nothing acted on it.
        refuse_unreadable('router_recordform.upsert_key_gate', tid=tid)
    if _ups.field_col(fld) in blocked:
        return None            # cannot see / write the key -> plain create, no probe
    return fld


def _upsert_match(tid, tenant_id, key_fid, data, user, fld=None):
    """Row ids matching the form's key value: [] (create), [id] (update),
    a longer list (ambiguous -> caller refuses) or _UPSERT_REFUSE (unknown).

    `fld` is the already-resolved key field when the caller holds the T1169 lock
    (it needed the field to build the lock key); without it this resolves the
    field itself, which is the shape the guard suite exercises.
    """
    from . import upsert as _ups
    if fld is None:
        fld = _upsert_key_field(tid, tenant_id, key_fid, data, user)
        if fld is _UPSERT_REFUSE:
            return _UPSERT_REFUSE
        if fld is None:
            return []
    # T1764: an authenticated form's "Match on" is the same key channel as the
    # importer -- a key hitting a row outside the caller's boundary must refuse,
    # not silently update it.
    return _ups.match_ids(tid, fld, data.get(fld.get('title')), current=user)


# ---- field meta overlay (E18 S0) ----

def _fm_path(table_id: int, tenant_id=None) -> str:
    return os.path.join(field_meta_dir(tenant_id), f'{table_id}.json')


@router.get('/api/field-meta/{table_id}')
def get_field_meta(table_id: str, user=Depends(require_auth)):
    """Panel-side field property overlay, keyed by field_XXXX (D3). Any
    authenticated role may read (widgets need displayLabel / link text to
    render in E18-S2); per-role VALUE stripping is server-enforced separately
    (E18-S3 in permissions.py). Missing file -> empty normalized envelope;
    a corrupt file is treated as empty (read path must never 500 a render)."""
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    # T2512: a table outside the role's menu answers the EMPTY overlay, as a hidden
    # one always did (its fields are all blocked) -- not a 403, see below.
    try:
        require_table_reachable(user, tid)
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        return JSONResponse(normalize_field_meta({}, tid))
    path = _fm_path(tid, tenant_id)
    if not os.path.exists(path):
        return JSONResponse(normalize_field_meta({}, tid))
    try:
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    cfg = normalize_field_meta(cfg, tid)
    # E18-S3: a non-owner must not receive overlay entries for fields their
    # REAL role is blocked from -- displayLabel would otherwise leak the
    # identity of a hidden field. (effective_role ignores View-As, so an
    # owner previewing still gets the full overlay for the client mirror.)
    role = effective_role(user)
    if role != 'owner':
        # T2371: judged by the SAME set every field read uses
        # (blocked_cols_for_request): the union of the person's roles, the
        # fields derived from a hidden one, and -- the part this route never
        # asked -- whether the role has a way to the table at all. A table
        # with no way to it answers the EMPTY overlay (as /fields answers an
        # empty list), not a 403: widgets ask for the overlay of every table
        # they touch and must not break on one they merely link to.
        from .permissions import blocked_cols_for_request
        try:
            blocked = blocked_cols_for_request(user, tid)
        except HTTPException:
            raise
        except Exception:
            refuse_unreadable('router_recordform.get_field_meta', table=tid)
        flds = cfg.get('fields') or {}
        cfg['fields'] = {k: e for k, e in flds.items() if k not in blocked}
        if not can_design(user):
            cfg['fields'] = {k: _redact_fm_entry(e, user) for k, e in cfg['fields'].items()}
    return JSONResponse(cfg)



# T2416 (the maintainer 2026-12-16, replaces T1756's "transitions only"): a designer builds
# every field setting except the three that decide which ROLE reads, writes or adds
# on a column -- those are rights of people and stay with the owner.
_DESIGNER_WRITABLE_FM_KEYS = {'transitions'}   # T1756's old set, still read by a test
_OWNER_ONLY_FM_KEYS = {'roleAccess', 'editRoles', 'addRoles'}


def _designer_fm_diff(new_fields, old_fields):
    """Which field_meta KEYS this request changes, ignoring untouched ones.

    Returns the set of key names that differ anywhere in the envelope. The
    comparison is by VALUE, not by presence: a client that echoes the whole
    envelope back (which ours does -- it PUTs what it GET'd) must not be read as
    rewriting every key it merely carried.
    """
    changed = set()
    for fkey in set(new_fields) | set(old_fields):
        n = new_fields.get(fkey) or {}
        o = old_fields.get(fkey) or {}
        if not isinstance(n, dict) or not isinstance(o, dict):
            changed.add('*')
            continue
        for k in set(n) | set(o):
            if n.get(k) != o.get(k):
                changed.add(k)
    return changed


@router.put('/api/field-meta/{table_id}')
def put_field_meta(table_id: str, body: dict, user=Depends(require_auth)):
    """Owner writes anything; a DESIGNER writes everything except the role keys
    (roleAccess / editRoles / addRoles, T2416; before that only `transitions`).

    Owner-only by REAL role (permissions.effective_role; View-As never grants
    writes -- roleAccess is a security property, E18-S3).

    T1756: the designer path is narrowed by DIFF, not by trust. The client PUTs
    the whole envelope, so "the body only mentions transitions" is not a check a
    client can be relied on to satisfy; what is checked is which keys the request
    CHANGES against what is on disk. A designer sending transitions AND editRoles
    is REFUSED outright rather than having the extra key stripped -- a silent
    strip would report success for a save that did not happen, which is the
    failure mode this whole ticket exists to remove.
    """
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    require_table_reachable(user, tid)   # T2512: as put_record_forms
    cfg = normalize_field_meta(body, tid)
    errs = validate_field_meta(cfg)
    if errs:
        raise HTTPException(status_code=422, detail={'errors': errs})
    path = _fm_path(tid, tenant_id)
    with config_write_lock(path):   # read, check and write as one
        if (user.get('session') or {}).get('pat'):
            # T2116: a designer token reaches this route for field_meta.save only --
            # the guard holds it to the settings its proposal names.
            from .pat_inverse_guard import guard_field_meta_put, refuse_human_only_keys
            _cur = normalize_field_meta(read_json_or_empty(path), tid)
            refuse_human_only_keys(cfg.get('fields') or {}, _cur.get('fields') or {})   # T2473 (R2-41)
            guard_field_meta_put(user, tid, cfg.get('fields') or {}, _cur.get('fields') or {})
        if effective_role(user) != 'owner':
            if not can_design(user):
                raise HTTPException(status_code=403, detail='Only owner can save field meta')
            try:
                with open(path, encoding='utf-8') as _f:
                    # NORMALISED on both sides: `cfg` has been through the normaliser,
                    # and comparing it against a raw file would report a diff on every
                    # key the normaliser touches -- a designer would be refused for
                    # changing nothing.
                    _old = normalize_field_meta(json.load(_f), tid)
            except FileNotFoundError:
                _old = normalize_field_meta({}, tid)   # nothing on disk yet: every key is new
            except Exception:
                # Cannot see what is there -> cannot prove the diff is narrow.
                refuse_unreadable('router_recordform.put_field_meta.diff', table=tid)
            touched = _designer_fm_diff(cfg.get('fields') or {}, (_old.get('fields') or {}))
            extra = sorted(touched & (_OWNER_ONLY_FM_KEYS | {'*'}))
            if extra:
                raise HTTPException(status_code=403,
                    detail='Only the owner sets who may see, edit or add here: ' + ', '.join(extra))
        write_field_meta(path, cfg, tenant_id, tid, (user.get('session') or {}).get('login'))  # T2256
    return JSONResponse({'ok': True, 'fields': cfg.get('fields', {})})
