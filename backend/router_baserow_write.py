# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_baserow_write.py
# T214: row WRITE endpoints of the legacy /api/baserow proxy (single-row PATCH /
# create / duplicate / delete + the bulk batch family), extracted VERBATIM from
# router_baserow.py. Routes, semantics, audit and role-strip behaviour are
# byte-identical. create_row_core stays importable from router_baserow (re-
# export) for the form path (router_recordform). get_table_data (the PG-shaped
# audit/notify snapshot in patch) is imported LAZILY at call time -- the read
# core lives in router_baserow, which itself imports this module, so a
# module-level import here would be a cycle. Wired into the app in main.py.

import json
import threading

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from .file_cell_guard import copy_cell_files

from .public_errors import bulk_error_text, public_text   # T2513
from .deps import get_current_user
from .permissions import (resolve_op_context as _perm_resolve_op_context,      # T853
                          widget_op_allowed as _perm_widget_op_allowed, gate_roles as _perm_gate_roles,
                          record_op_allowed as _perm_record_op_allowed)   # T1756
# T1367: is_widget_accessible is no longer imported here -- the nine copies of the
# gate became _require_widget_access in baserow_rows_common, which imports it.
from .baserow_client import BASEROW_TOKEN, _br_internal_url, _br_read, _br_as_user, _pg, br_host_headers   # T1486
from .baserow_rows_common import (_reject_hidden_write, _strip_blocked_row, _field_title_to_col, _require_widget_op, _require_offered, _write_roles,   # T2700; T2706; T1102: op gates on writes
                                  READONLY_UIDT, _require_widget_access, _schema_maps, _require_rows_in_scope, _link_ids,   # T1367 + T1757; T1846
                                  _require_write_table, _require_table_reach,   # T2371: the TABLE boundary on the write side
                                  _bulk_failure_status)   # T1292; moved there in T2315 (file-size cap)
from .tenant_context import require_table_in_tenant, require_table_for_row_delete
from .tenant_ids import request_int   # T2513
from .audit import log_change, rekey_changes, log_changes_bulk, write_source, _actor as _audit_actor, audit_new_value as _audit_new_value   # T1429: a file logs what was STORED
from . import add_form_only as _form_only, timer_person as _timer, write_jobs   # T2628
from . import import_match as _imp, row_exact as _exact   # T2433: modes + the key checks the preview shares
from . import bulk_outcome as _bulk   # T2605
from .channel_ctx import get_data_root_override, set_data_root_override, reset_data_root_override   # T1162
from .validate import validate_write
from .button_press import require_delete_shown as _require_delete_shown   # T2700
from .link_targets import LinkCheck, SERVER as _SERVER   # T2673: which records a write may link
from .write_fairshare import heavy_write_slot
from .observability.swallow import swallow, swallowed   # T1125; swallowed: T1511
from .manual_order_gate import grants as _orders_rows, require_move as _require_move   # T2517
from .import_links import grants as _imports_links   # T2626
from .bulk_guard import bulk_guard as _bulk_guard, bulk_create_open as _bulk_create_open, is_token as _is_token, SESSION_DUP_MAX as _SESSION_DUP_MAX   # T2402
from .row_copy import copy_rules as _copy_rules, refusal_text as _copy_refusal   # T2512, T2516
from .row_body_keys import ROW_META_KEYS as _ROW_META_KEYS, refuse_unknown_keys as _refuse_unknown_keys, before_row_id as _before_row_id   # T2439 p.1
from .row_order import make_room as _make_room   # T2584
from .ai_cell_provenance import clear as _ai_prov_clear, fids_of as _ai_prov_fids   # T24 S2 override-wins bookkeeping

from .turn_gates import BULK_JOBS, BULK_WRITE, company_turn
router = APIRouter()

# ── PATCH /api/baserow/tables/{table_id}/data/{row_id} ──────────────
@router.patch("/api/baserow/tables/{table_id}/data/{row_id}")
# T299b: sync `def` (threadpool), NOT `async def` -- same bug class as T299
# (router_links). This handler mixed run_in_executor for the heavy Baserow
# calls with ON-LOOP sync work (tenant guard, permission reads, validate_write,
# _field_title_to_col, _strip_blocked_row -- PG/config I/O all of it), so a
# burst of edits still starved the loop and /api/health. A sync handler runs
# WHOLE in the anyio threadpool: the loop stays free, N writes merely queue.
# Fire-and-forget side jobs move from loop.run_in_executor to daemon threads
# (the create_row_core pattern below -- no event loop in a worker thread).
def patch_table_record(
    table_id: str, row_id: int, body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    tid  = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    _require_rows_in_scope(current, tid, [row_id])   # T1757: the ROW boundary -- 404 for a row this caller may not see
    # T1367: deliberately NO per-placement `editablePerms` gate here. A row PATCH
    # carries the HOST widget id, while that key is authored on the FIELD widget
    # (its id reaches only the link routes, T948) -- a gate would miss it every
    # time and answer "allowed" (the T861 failure). Boundary = global editRoles.
    links = LinkCheck(current, tid, pageId, widgetId, record_table_id=recordTableId)   # T2717: the card's picker too
    return JSONResponse(update_row_core(tid, row_id, body, current, pageId, widgetId, links=links))


def update_row_core(tid: int, row_id: int, body: dict, current: dict, pageId=None, widgetId=None, skip_edit_roles=False, links=None, press=None):
    """Shared row-update core (T1071 S1) -- the twin of create_row_core, carved
    out of patch_table_record with NO behaviour change. Everything a write to an
    EXISTING row owes the rest of the system lives here in one place: the
    blocked-field gate, validate_write, the PG snapshot the audit and the
    assignee notifier diff against, the Baserow PATCH itself, AI-provenance
    clearing, the recompute hook, the audit entry and the blocked-field strip.

    The CALLER owns auth, the tenant guard and any widget-access gate -- same
    contract as create_row_core. `body` is keyed by live field title
    (user_field_names).

    `skip_edit_roles` forwards to _reject_hidden_write. NOTE for the upsert path
    (T1071 p. 4): the form path passes True on CREATE because _enforce_form has
    already stripped the role's blocked free input into a fresh row -- that
    reasoning does NOT carry over to an update, where the matched row is
    somebody else's existing data. Leave it False unless you can name why.

    `press` (T2700): the right of ONE button press (button_press.py); None = the hand of the person.
    Returns the ROW DICT, not a Response (create_row_core's T832 lesson: a
    shared core whose callers read fields out of the result must not hand them
    a Response). The route wraps it; FastAPI serialises a dict to the same
    bytes either way."""
    import functools, threading as _th, time as _time
    body = body or {}
    _refuse_unknown_keys(tid, body.keys())   # T2439 p.1: a non-title key slips past every title-keyed gate below
    (press.require(tid, row_id, body) if press else
     _reject_hidden_write(current, pageId, widgetId, tid, list(body.keys()), skip_edit_roles=skip_edit_roles))
    _verr = validate_write(tid, body, current["tenant_id"], row_id, roles=_write_roles(current, press), current=current) or (links or LinkCheck(current, tid, pageId, widgetId)).errors(body, row_id)   # T1756: the REAL role decides the stage MOVES (View-As previews a restriction, never grants one)
    if _verr:
        raise HTTPException(status_code=422, detail=_verr)
    t0 = _time.time()
    print(f"[TIMING] PATCH START table={tid} row={row_id} t={t0:.3f}")
    # Perf (2026-07-09): the audit/notify "old" snapshot is read from Postgres, not
    # over Baserow REST (a full row recompute, ~3s, on every cell edit), by the
    # builder of the record endpoint: title-keyed, links as [{id,value}], the shape
    # notify_assignment_changes diffs against. Fail-open like before: an empty
    # old makes notify skip (its own guard -- never notify-everyone) and the
    # audit log old values as None.
    def _pg_old_shaped():
        try:
            from .router_baserow import get_table_data  # T214 lazy: the read core lives in the hub, which imports this module -- importing at call time avoids the cycle
            r = get_table_data(table_id=str(tid), limit=1, row_id=row_id,
                               pageId=pageId, widgetId=widgetId, current={**current, "for_storage": True})   # T2624: the history stores people whole
            b = r.body
            if isinstance(b, (bytes, bytearray)):
                b = b.decode("utf-8")
            lst = json.loads(b).get("list", [])
            return lst[0] if lst else {}
        except Exception:   # T1511: `{}` makes the audit diff describe a change that never happened
            return swallowed('router_baserow_write._pg_old_shaped', {}, table_id=tid, row_id=row_id)
    _old = _pg_old_shaped()
    result = _br_as_user(current,
        f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true",
        "PATCH", body)
    print(f"[TIMING] PATCH DONE table={tid} dt={(_time.time()-t0)*1000:.0f}ms")
    # T24 S2 override-wins: clear AI provenance for every written field (fire-
    # and-forget in the executor -- never delays the edit response).
    try:
        _pfids = _ai_prov_fids(_field_title_to_col(tid), body.keys())
        if _pfids:
            _th.Thread(target=functools.partial(
                _ai_prov_clear, current["tenant_id"], tid, [(row_id, _pfids)]),
                daemon=True).start()
    except Exception:
        pass
    # T24 S3: if a written field is an ai_fill SOURCE with recompute-on-change,
    # kick the auto-recompute (fire-and-forget; all guards -- no-clobber,
    # debounce, role gate -- live in the hook itself). Local import: router_ai
    # includes router_ai_fill, so a top-level import here would be circular.
    try:
        from .router_ai_fill import spawn_recompute as _spawn_recompute
        # T713: spawn_recompute carries this request's data-root override into
        # the thread -- a bare Thread starts with an empty contextvar context.
        _spawn_recompute(current, tid, row_id, list(body.keys()))
    except Exception:
        pass
    try:
        # Audit: bulk-patch convention -- log every WRITTEN field, old from the
        # PG snapshot, new = the value the caller sent, keyed field_<id> (T85).
        # (diff_fields against the REST echo is gone with the REST old read; a
        # re-save of an identical value now logs like bulk-patch already does.)
        _t2c = _field_title_to_col(tid)
        _chg = {k2: {"old": _old.get(k), "new": _audit_new_value(k, v, result)}
                for k, v in body.items()
                for k2 in (_t2c.get(k, k),)}
        if _chg:
            log_change("update", tid, row_id, {**_chg, **(press.via if press else {})}, current)
            try:                                  # T49 S2: notify newly-added assignees
                from .notify_assignee import notify_assignment_changes
                notify_assignment_changes(tid, row_id, _old, result, current)
            except Exception as _ne:
                print(f"[NOTIFY] producer hook skipped: {_ne}")
    except Exception as _ae:
        print(f"[AUDIT] patch log skipped: {_ae}")
    # E18-S3: Baserow PATCH echoes the FULL row -- strip blocked fields after
    # the audit diff (audit keeps the complete picture; the caller does not).
    return _strip_blocked_row(current, tid, result, pageId, widgetId)

# ── Row CRUD endpoints ───────────────────────────────────────────


def _br_default_for_create(kind, value):
    """T52: convert a stored field_meta defaultValue {kind,value} into the value
    Baserow's user_field_names create endpoint expects for that field type."""
    if kind == "date":
        # Baserow 2.2.2 does not expose a working REST date_default_now, so the
        # panel keeps the dynamic "today" default as the sentinel value "today"
        # and resolves it to the current date at row-create time. A literal ISO
        # date string passes through unchanged.
        if isinstance(value, str) and value.strip().lower() == "today":
            import datetime as _dt
            return _dt.date.today().isoformat()
        return value
    if kind in ("long_text", "rich_text"):
        return value                       # plain string
    if kind == "text":
        # T722: email / url / phone_number. They look like text fields but
        # Baserow's FieldTypes for them do not accept text_default (it is not in
        # their allowed_fields), so the panel stores the default itself and
        # applies it here, like every other non-native kind.
        s = str(value).strip() if value is not None else ""
        return s or None
    if kind == "rating":
        return int(value)
    if kind == "duration":
        return value                       # seconds (number)
    if kind == "link_row":
        return list(value) if isinstance(value, list) else []
    return None


def _apply_create_defaults(tid, tenant_id, payload, id_to_name):
    """T52: inject panel-side field_meta defaults for fields the caller did not
    provide. Mutates `payload` (keyed by field NAME, user_field_names=true).
    Only the non-native-default types (rating/date-static/duration/long_text/
    rich_text/link_row) carry a field_meta defaultValue; the 7 native types are
    filled by Baserow itself on create. A caller-provided value always wins."""
    try:
        from .permissions import _field_meta_fields
        fm = _field_meta_fields(tid, tenant_id) or {}
    except Exception:   # T1511: the row is then created WITHOUT its configured defaults
        return swallowed('router_baserow_write._apply_create_defaults', None, table_id=tid)
    for fkey, entry in fm.items():
        dv = entry.get("defaultValue") if isinstance(entry, dict) else None
        if not isinstance(dv, dict):
            continue
        try:
            fid = int(str(fkey).split("_")[1])
        except (IndexError, ValueError):
            continue
        name = id_to_name.get(fid)
        if not name or name in payload:
            continue
        val = _br_default_for_create(dv.get("kind"), dv.get("value"))
        if val is not None and val != []:
            payload[name] = val


@router.post("/api/baserow/tables/{table_id}/rows")
# T299b: sync `def` -- create_row_core (a Baserow field-schema read + the row
# POST, full round-trips) used to run directly ON the event loop here, so one
# row create on a heavy table froze the whole server. Body(None): the add-row
# path may POST with no body at all (the old code swallowed that as {}).
def create_table_row(
    table_id: str, body: dict = Body(None), pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_write_table(current, tid, pageId, widgetId, recordTableId)   # T2371: a create lands only in a table the role has a way to, or the one the named widget is about
    _require_widget_access(current, pageId, widgetId)
    # T1102: a role both add gates of the widget exclude is refused here, not only hidden there.
    _require_widget_op(current, pageId, widgetId, recordTableId=recordTableId, table_id=tid, ops=[('allowAddRow', 'allowAdd'), ('allowCreateRecord', 'allowAdd')])
    _form_only.refuse_blank_row(current, tid, pageId, widgetId, recordTableId)   # T2681: a form-only list adds through its form
    return create_row_core(tid, current=current, pageId=pageId, widgetId=widgetId, **_timer.entry(current, tid, pageId, widgetId, body or {}))   # T2628: a timer writes who made the entry


def create_row_core(tid: int, body: dict, current: dict, pageId=None, widgetId=None, skip_edit_roles=False, write_gate=None, links=None, press=None):
    """Shared row-create core (T51 S4). The POST /rows endpoint and the
    form-aware submit endpoint (router_recordform) both go through here, so
    link/collaborator normalization, T52 panel defaults, validate_write, audit
    and blocked-field stripping live in ONE place. The CALLER is responsible for
    auth, the tenant guard and any widget-access gate; `body` is keyed by live
    field title (user_field_names).

    T112 S3: `skip_edit_roles` forwards to _reject_hidden_write -- the form path
    passes True because _enforce_form has already stripped the role's blocked
    FREE input and kept only server-authoritative locked/currentUser values,
    which must not be re-gated as if the user had typed them."""
    body = body or {}   # T2393, next line: a public link has no caller to ask; its AUTHOR answers (public_link_author)
    _refuse_unknown_keys(tid, body.keys())   # T2439 p.1: before ANY gate -- they all look fields up by title
    before_id = _before_row_id(body.get("__before_id"))   # T2439 p.1: int or 422, never raw text into the URL
    if before_id is not None:
        _require_rows_in_scope(current, tid, [before_id])   # T2439 p.1: positioning against a hidden row reads the hidden order (move_table_row's rule)
    (write_gate or (press and (lambda t, keys: press.require(t, None, keys))) or (lambda t, keys: _reject_hidden_write(current, pageId, widgetId, t, keys, skip_edit_roles=skip_edit_roles)))(tid, list(body.keys()))
    if body:
        schema, _id_to_name = _schema_maps(tid)
        payload = {}
        for fname, val in body.items():
            if fname in _ROW_META_KEYS:
                continue
            uidt = schema.get(fname, "")
            if uidt in READONLY_UIDT or uidt == "Attachment":
                continue
            if uidt in ("Links", "LinkToAnotherRecord"):
                val = _link_ids(val)   # T1846
            elif uidt == "MultipleCollaborators":
                val = [{"id": item["id"]} for item in val if isinstance(item, dict) and "id" in item] if isinstance(val, list) else []
            if val is None:
                continue
            payload[fname] = val
    else:
        payload = {}
        try:
            fields_res = _br_read(f"/api/database/fields/table/{tid}/") or []
        except Exception:
            fields_res = []
        _id_to_name = {f["id"]: f["name"] for f in fields_res}   # T52
    # T52: inject panel-side field_meta defaults for fields the caller omitted
    # (covers forms, inline add-row, API). Native-default types are filled by
    # Baserow itself on create; only the extra types carry a field_meta default.
    _apply_create_defaults(tid, current["tenant_id"], payload, _id_to_name)
    url = f"/api/database/rows/table/{tid}/?user_field_names=true"
    if before_id is not None:
        url += f"&before={int(before_id)}"
    links = links or (_SERVER if write_gate else LinkCheck(current, tid, pageId, widgetId))   # T2673: a public link's author answers for its values
    _verr = validate_write(tid, payload, current["tenant_id"], roles=_write_roles(current, press), current=current) or links.errors(payload, only=body)   # T1756: no row id -> a record ENTERING the workflow (__create__)
    if _verr:
        raise HTTPException(status_code=422, detail=_verr)
    _make_room(tid, before_id)   # T2584: after every refusal
    result = _br_as_user(current, url, "POST", payload)
    result["Id"] = result.get("id")
    try:
        log_change("create", tid, result.get("id"),
                   {"row": rekey_changes(result, _field_title_to_col(tid)), **(press.via if press else {})}, current)  # T85-S0
    except Exception as _ae:
        print(f"[AUDIT] create log skipped: {_ae}")
    # T24 S3: a row created WITH its ai_fill source already set (e.g. a form
    # upload attaching the PDF at create time) triggers the auto-recompute too.
    # Daemon thread (this core is sync -- no event loop here); best-effort.
    try:
        from .router_ai_fill import spawn_recompute as _spawn_recompute
        _spawn_recompute(current, tid, result.get("id"), list(body.keys()))
    except Exception:
        pass
    # E18-S3: create echoes the full row (defaults/formulas incl.) -- strip
    # blocked fields after the audit snapshot.
    # Returns the ROW DICT, not a Response: this is a shared core, and two of its
    # four callers read the new row's id out of it. Wrapping it in JSONResponse
    # made `result.get("id")` raise AttributeError on the public-form paths -
    # AFTER the row had already been written, so an anonymous visitor got a 500
    # for a submission that had in fact succeeded (T832, found 2026-08-25). The
    # route callers return this straight to FastAPI, which serialises a dict to
    # exactly the same bytes, so the wire format is unchanged.
    return _strip_blocked_row(current, tid, result, pageId, widgetId)


_READONLY_DUP_TYPES = {
    "autonumber","formula","lookup","count","rollup",
    "created_on","last_modified","updated_on","created_by","last_modified_by",
    "uuid","password","button","ai",
}


def _copy_baserow_file(f):
    """Physically re-upload one Baserow user file so the duplicate row owns an
    INDEPENDENT copy (a brand-new storage name), NOT a shared reference. Baserow
    dedups files by name, so copying the reference would make editing one row's
    attachment mutate the source row's file too -- the user wants a per-row
    editable copy. Fetch the source bytes from media, re-upload as a new user
    file (same path as router_files.upload_user_file), return its new
    {name, visible_name}. Best-effort: None on any failure so the file is simply
    omitted from the duplicate rather than failing the whole duplication."""
    import requests as _requests
    name = f.get("name")
    if not name:
        return None
    internal = _br_internal_url()
    try:
        # 1. Fetch source bytes from Baserow media (same route as proxy_file).
        # T2402 p4: streamed to a spooled temp file (1 MiB in memory, the rest on
        # disk) -- src.content held a whole 600 MB STEP file in RAM, twice.
        if "/" in name or ".." in name:
            print(f"[DUP] file copy skipped ({name}): bad name")
            return None
        import tempfile
        from .router_files import stored_name   # T2693
        with tempfile.SpooledTemporaryFile(max_size=1024 * 1024) as tmp:
            with _requests.get(
                f"{internal}/media/user_files/{name}",
                headers=br_host_headers(),   # T1486
                timeout=60, stream=True,
            ) as src:
                if not src.ok:
                    print(f"[DUP] file copy skipped ({name}): media {src.status_code}")
                    return None
                for chunk in src.iter_content(chunk_size=1024 * 1024):
                    tmp.write(chunk)
            tmp.seek(0)
            visible = f.get("visible_name") or name
            mime = f.get("mime_type") or "application/octet-stream"
            # 2. Re-upload -> NEW storage name (an independent physical copy).
            up = _requests.post(
                f"{internal}/api/user-files/upload-file/",
                headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}"),   # T1486
                files={"file": (stored_name(visible), tmp, mime)},
                timeout=(10, 600),
            )
        if not up.ok:
            print(f"[DUP] file copy skipped ({name}): upload {up.status_code}")
            return None
        nf = up.json()
        new_name = nf.get("name")
        if not new_name:
            return None
        from .file_cell_guard import trust_server_copy   # T2604: the copy is the server's own upload
        return trust_server_copy({"name": new_name, "visible_name": visible})
    except Exception as _e:
        print(f"[DUP] file copy skipped ({name}): {_e}")
        return None


def _dup_payload(row_data, schema, current=None):
    """Build a create payload from a source row (REST user_field_names shape):
    copy every writable field, converting relation/select values to their create
    representation; skip read-only fields. File fields are PHYSICALLY copied
    (new storage name per attachment) so the duplicate owns independent, editable
    files -- see _copy_baserow_file. Shared by duplicate_table_row and
    bulk_duplicate_table_rows so both stay byte-identical in what they copy."""
    payload = {}
    for fname, val in row_data.items():
        if fname in ("id", "Id", "order"):
            continue
        uidt = schema.get(fname, "")
        if uidt in _READONLY_DUP_TYPES:
            continue
        if uidt == "file":
            # Physically copy each attachment so the duplicate owns independent
            # files (new storage names) -- a shared reference would let editing
            # one row's file mutate the source. Best-effort per file; files that
            # fail to copy are omitted rather than aborting the duplication.
            if isinstance(val, list) and (copied := copy_cell_files(val, current, _copy_baserow_file)):   # T2704
                payload[fname] = copied
            continue
        if uidt == "link_row":
            val = _link_ids(val)   # T1846
        elif uidt == "single_select":
            val = val["id"] if isinstance(val, dict) and "id" in val else None
        elif uidt == "multiple_select":
            val = [item["id"] for item in val if isinstance(item, dict) and "id" in item] if isinstance(val, list) else []
        elif uidt == "multiple_collaborators":
            val = [{"id": item["id"]} for item in val if isinstance(item, dict) and "id" in item] if isinstance(val, list) else []
        if val is None:
            continue
        payload[fname] = val
    return payload


@router.post("/api/baserow/tables/{table_id}/rows/{row_id}/duplicate")
def duplicate_table_row(
    table_id: str, row_id: int, pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    _require_widget_op(current, pageId, widgetId, recordTableId=recordTableId, table_id=tid, ops=[('allowCopy', None)])   # T1102
    _require_rows_in_scope(current, tid, [row_id])   # T1757: you cannot copy a row you cannot see
    rules = _copy_rules(current, tid, pageId, widgetId)   # T2512: fields this role may not see or edit stay empty
    fields_res = _br_read(f"/api/database/fields/table/{tid}/")
    schema = {f["name"]: f["type"] for f in (fields_res or [])}
    row_data = rules.strip(_br_read(f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true"), fields_res)
    payload = LinkCheck(current, tid).keep_visible(_dup_payload(row_data, schema, current))   # T2673
    _verr = validate_write(tid, payload, current["tenant_id"], roles=_perm_gate_roles(current), current=current)   # T1756: a duplicate CREATES, so it meets the entry rule -- the copy does not inherit the source row's right to that stage
    if _verr:
        raise HTTPException(status_code=422, detail=_verr)
    result = _br_as_user(current, f"/api/database/rows/table/{tid}/?user_field_names=true", "POST", payload)
    result["Id"] = result.get("id")
    try:
        log_change("create", tid, result.get("id"),
                   {"row": rekey_changes(result, _field_title_to_col(tid)),
                    "duplicated_from": row_id}, current)  # T85-S0
    except Exception as _ae:
        print(f"[AUDIT] duplicate log skipped: {_ae}")
    return JSONResponse(_strip_blocked_row(current, tid, result, pageId, widgetId))


# ── Bulk row writes (batch) ──────────────────────────────────────
_BR_BATCH_MAX = 200   # Baserow's hard cap for /batch/ and /batch-delete/ items
# The job row records the ids for diagnostics, not for execution -- the worker
# already holds the full list in memory. Capped so a 50k-row delete cannot turn
# the payload column into a megabyte of jsonb per job.
_JOB_PAYLOAD_IDS = 500
# Undo reads deleted_ids out of the job result, so this cap is the point past
# which an undo of a very large delete stops being exact. Larger than the payload
# cap for that reason; beyond it the result says so rather than silently lying.
_JOB_RESULT_IDS = 5000
# T1000 (measured 2026-08-11 on BOM, table 860 -- 235 fields incl. 69 formula +
# 68 lookup, 4351 rows): a link_row batch write costs ~4.6 s FIXED per call plus
# ~0.12 s per row. The fixed part dominates, so SPLITTING a set into smaller
# chunks makes it dramatically SLOWER, not smoother:
#     200 rows as 1x200 -> 27 s | as 8x25 -> 59 s | as 20x10 -> 114 s
# Do not "optimise" this downwards to shorten individual requests -- the win is
# in FEWER calls, and the cap above is Baserow's limit, not a tuning knob. The
# per-call cost is Baserow re-reading the full table width and cascading formula
# UPDATEs into linked tables; that is attacked in the data model, not here.
_BR_WRITE_TIMEOUT = 150   # s -- batch writes only; see _br_user_write docstring


def _pg_rows_raw(tid: int, ids):
    """One-query raw snapshot {row_id: {col: val}} for audit, straight from PG
    (row_to_json, non-trashed rows only). Keys are the physical columns -- already
    'field_<id>'-shaped (T85), same posture as the purge audit. m2m values
    (link_row / multiple_select) have no physical column so they are simply absent
    from the snapshot (best-effort). Returns None on ANY error so callers can tell
    'query failed' apart from 'no live rows' (fail-open, never blocks the write)."""
    try:
        ids = [int(i) for i in (ids or [])]
        if not ids:
            return {}
        conn = _pg()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT id, row_to_json(t) FROM "database_table_{tid}" t '
                    "WHERE id = ANY(%s) AND trashed = false",
                    (ids,),
                )
                return {r[0]: (r[1] or {}) for r in cur.fetchall()}
        finally:
            conn.close()
    except Exception as e:
        print(f"[AUDIT] pg row snapshot skipped (table {tid}): {e}")
        return None


@router.delete("/api/baserow/tables/{table_id}/rows/{row_id}")
def delete_table_row(
    table_id: str, row_id: int, pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    tid = request_int(table_id, "table id")
    require_table_for_row_delete(tid, current["tenant_id"])   # T723 S0
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    _require_widget_op(current, pageId, widgetId, recordTableId=recordTableId, table_id=tid, ops=[('allowDelete', None)], own_new=[row_id])   # T1102; T2147: a section header grants only what its own button does, on this table
    _require_rows_in_scope(current, tid, [row_id])   # T1757: DELETE has no payload, so validate_write never saw it
    _require_delete_shown(current, tid, row_id, widgetId, recordTableId)   # T2700: the condition of the button
    # Perf (2026-07-09): the pre-delete audit snapshot is one PG query, as in
    # bulk-delete (field_<id>-keyed via row_to_json, m2m absent, fail-open).
    _snap = _pg_rows_raw(tid, [row_id])
    _old = (_snap or {}).get(row_id, {})
    _br_as_user(current, f"/api/database/rows/table/{tid}/{row_id}/", "DELETE")
    try:
        log_change("delete", tid, row_id, {"row": _old}, current, source=write_source(current))  # T85: field_<id>-keyed like bulk-delete
    except Exception as _ae:
        print(f"[AUDIT] delete log skipped: {_ae}")
    return JSONResponse({"deleted": True, "id": row_id})


def _spawn_write_job(kind, tid, current, total, payload, runner, pageId=None, widgetId=None):
    """Accept a batch write and finish it on a worker. Returns the 202.

    One spawner for every batch operation, on purpose: the delete worker and a
    per-operation copy of it would drift, and the parts most likely to drift are
    the ones that took the longest to get right -- waiting for this table's turn,
    honouring cancellation, keeping the human as the audit actor, and landing on
    a terminal state no matter what escapes.

    runner(on_progress, should_stop) -> (result_dict, stopped_bool)
    result_dict must carry "ok_count" (how many items actually succeeded), which
    is what decides error vs done: something got through, or nothing did.
    """
    done = BULK_JOBS.take(current)   # T2696: each job is a thread of its own, so they are counted
    job_id = write_jobs.create_job(
        current["tenant_id"], kind, tid, total,
        {**(payload or {}), "pageId": pageId, "widgetId": widgetId},
        _audit_actor(current))

    # T1162: a bare thread starts with EMPTY contextvars, so the beta data-root
    # override (T84-S5) does not travel with it -- and the worker DOES read
    # per-tenant config (_apply_create_defaults -> tenant_paths). Measured on the sandbox before the fix: the same table, the
    # same second, a long-text field with a T52 default, created synchronously ->
    # the default lands; created through the async path -> the column comes back
    # empty, silently, because field_meta was read from the serving tree instead
    # of the tenant's data root.
    # The OVERRIDE is captured, not the whole context (that would bring the
    # snapshot override: a background write never runs on a read-only schema).
    _data_root = get_data_root_override()

    @done
    def _worker():
        tenant_id = current["tenant_id"]
        _ctx_token = set_data_root_override(_data_root) if _data_root else None
        # S8: this table's writes run in submission order. Waiting happens here,
        # on the worker, so the 202 the caller already received stays instant.
        if not write_jobs.wait_for_turn(job_id, tenant_id, tid):
            write_jobs.finish(job_id, "error", {},
                              error="timed out waiting for earlier writes on this table")
            return
        if not write_jobs.claim(job_id):
            return  # another process resumed it first
        try:
            with write_jobs.Heartbeat(job_id):
                result, stopped = runner(
                    lambda done: write_jobs.progress(job_id, done),
                    lambda: write_jobs.is_cancel_requested(job_id))
            if stopped:
                # Terminal, but still carrying what got through: a cancelled write
                # is not an undone write.
                write_jobs.finish(job_id, "cancelled", result)
            elif result.get("errors") and not result.get("ok_count"):
                write_jobs.finish(job_id, "error", result, error=str(result["errors"][0].get("error"))[:500])
            else:
                write_jobs.finish(job_id, "done", result)
        except Exception as e:
            # Nothing may escape: an unfinished job row means a pill that never
            # ends and a failure that is never reported.
            write_jobs.finish(job_id, "error", {}, error=bulk_error_text(e, "router_baserow_write.job")[:500])
        finally:
            if _ctx_token is not None:
                reset_data_root_override(_ctx_token)

    threading.Thread(target=_worker, daemon=True, name=f"{kind}-{job_id}").start()
    return JSONResponse({"job_id": job_id, "accepted": total, "status": "queued"}, status_code=202)


def _run_bulk_delete(tid, ids, current, on_progress=None, should_stop=None):
    """The actual delete. Shared verbatim by the synchronous path and the
    background worker so the two can never drift -- the bug class where an async
    path quietly grows different semantics from the sync one it replaced.

    `current` is the REQUESTING USER, passed through even when this runs on a
    worker thread. T1102's scoped /api/trash/restore decides "your own deletion"
    from the audit actor, so a worker that identified as itself would leave every
    non-owner unable to undo their own bulk delete.

    on_progress(done) fires after each settled chunk, failures included.
    should_stop() is consulted BETWEEN chunks (T1116 S5). Not mid-chunk: a batch
    already handed to Baserow will complete regardless, so pretending otherwise
    would make the reported deleted_ids a lie.
    """
    # The one-query snapshot doubles as the audit payload AND an existence
    # filter: already-trashed / unknown ids are skipped instead of 404-failing
    # the whole Baserow batch (races: another session deleted them a moment
    # earlier). If the snapshot query itself failed (None) fall back to the
    # requested ids as-is -- the delete must not be blocked by audit plumbing.
    snap = _pg_rows_raw(tid, ids)
    live_ids = [i for i in ids if i in snap] if snap is not None else ids
    olds = snap or {}
    errors = []
    deleted_ids = []
    stopped = False
    with heavy_write_slot(current["tenant_id"], "bulk-delete"):
        for i in range(0, len(live_ids), _BR_BATCH_MAX):
            if should_stop and should_stop():
                stopped = True
                break
            chunk = live_ids[i:i + _BR_BATCH_MAX]
            try:
                _br_as_user(current,
                    f"/api/database/rows/table/{tid}/batch-delete/",
                    "POST", {"items": chunk}, timeout=_BR_WRITE_TIMEOUT)
                deleted_ids.extend(chunk)
                # T1116 S2: one transaction per chunk, not one per row.
                log_changes_bulk("delete", tid, chunk,
                                 {rid: {"row": olds.get(rid, {})} for rid in chunk},
                                 current, source=write_source(current))  # T85: field_<id>-keyed
            except Exception as e:
                errors.append({"ids": chunk, "error": bulk_error_text(e, "router_baserow_write.bulk")})
            if on_progress:
                try:
                    on_progress(min(i + _BR_BATCH_MAX, len(live_ids)))
                except Exception as _pe:
                    print(f"[JOB] progress update skipped: {_pe}")
    return len(deleted_ids), errors, deleted_ids, stopped


@router.post("/api/baserow/tables/{table_id}/rows/bulk-delete", dependencies=[company_turn(BULK_WRITE)])
# T299b: sync `def` -- the PG audit snapshot, per-row log_change and the perm
# reads all ran ON the loop (only the Baserow batch call was in the executor).
def bulk_delete_table_rows(
    table_id: str, body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    """Bulk row delete = ONE Baserow batch-delete per <=200-id chunk (was: a
    per-row GET+DELETE loop that blocked the event loop and took long enough to
    trip the client's 15s timeout -> 'Failed to delete row(s)' toast + the
    Reconnecting overlay while the server kept deleting in the background).
    Audit snapshots now come from a single PG query (row_to_json, field_<id>-
    keyed like the purge audit) instead of N REST reads.

    T1116 S2: with `"mode": "async"` the call returns 202 + a job id immediately
    and the delete continues on a worker. Permission and validation still happen
    HERE, synchronously -- a 202 means "accepted", and accepting something the
    caller was never allowed to do would be a hole, not a speed-up. The flag is
    opt-in on purpose: until the client can read job progress (S3) the existing
    synchronous contract must keep working untouched."""
    tid  = request_int(table_id, "table id")
    require_table_for_row_delete(tid, current["tenant_id"])   # T723 S0
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    try:
        ids = [int(i) for i in (body.get("ids") or [])]
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="ids must be integers")
    _require_widget_op(current, pageId, widgetId, recordTableId=recordTableId, table_id=tid, ops=[('allowDelete', None)], own_new=ids)   # T1102; T2147: a section header grants only what its own button does, on this table
    _bulk_guard(current, body, len(ids))   # T2315, T2402
    if not ids:
        return JSONResponse({"deleted": 0, "errors": []})
    _require_rows_in_scope(current, tid, ids)   # T1757: one id out of scope refuses the whole batch

    if body.get("mode") == "async":
        def _runner(on_progress, should_stop):
            deleted, errors, deleted_ids, stopped = _run_bulk_delete(
                tid, ids, current, on_progress=on_progress, should_stop=should_stop)
            return ({
                "deleted": deleted, "errors": errors, "ok_count": deleted,
                "deleted_ids": deleted_ids[:_JOB_RESULT_IDS],
                "deleted_ids_truncated": len(deleted_ids) > _JOB_RESULT_IDS,
            }, stopped)
        return _spawn_write_job("bulk-delete", tid, current, len(ids),
                                {"ids": ids[:_JOB_PAYLOAD_IDS]}, _runner, pageId, widgetId)

    deleted, errors, _deleted_ids, _stopped = _run_bulk_delete(tid, ids, current)
    if errors and deleted == 0:
        # nothing went through -> surface as an error so the client rolls back
        raise HTTPException(status_code=502, detail=f"Bulk delete failed: {errors[0]['error']}")
    return JSONResponse({"deleted": deleted, "errors": errors})


def _run_bulk_create(tid, rows, current, on_progress=None, should_stop=None, key_fid=None, created_index=None,
                     import_mode="upsert", skipped=None, fold=False, page_id=None, widget_id=None):
    """The prepare-and-insert loop behind bulk-create, shared verbatim by the
    synchronous path and the T1116 worker so the two cannot drift.

    T1166: with `key_fid` set, a row whose key value already exists UPDATES that
    row instead of adding a second one -- the whole point being that re-importing
    the same file must not double the table. The lookup is ONE query for the
    whole run (upsert.match_ids_bulk), not one per row: a 5000-row import doing a
    query per row simply never finishes, and that was the first thing the ticket
    called out. Matched rows go through update_row_core, which is what carries
    the field gate, validation, the audit snapshot, notify and the recompute hook
    -- an update written any other way would quietly owe all of it.

    Cost worth naming: the UPDATE half is still one PATCH per row. Only the
    lookup was the quadratic part; a re-import that matches thousands of rows is
    correspondingly slow but correct, and batching it would mean re-implementing
    everything update_row_core already owes.

    Preparation happens PER CHUNK, where the original prepared every row in the
    request before the first one reached Baserow. As a job that shape would sit
    at 0/N for the whole defaults+validation pass with nothing to report and
    nothing to cancel, and a cancellation would throw away work already paid
    for. Documented delta: a row rejected by validation in a LATER chunk no
    longer precedes the earlier chunks' inserts. Per-row failures were always
    best-effort here (unlike bulk-patch, which is atomic), so nothing that used
    to be all-or-nothing became partial.

    Returns (created_ids, failures, stopped, updated_ids). failures[].index stays
    the position in the CALLER'S rows list -- the Excel importer maps its own
    sheet rows by it, and a chunk-relative index would quietly point at the wrong
    row. T2315: `created_index` (a list) receives that caller index per created id.
    T2433: `skipped` (a list) receives the index of a row `import_mode` leaves out,
    and `fold` matches keys without regard to letter case.

    T2605: a batch goes row by row only when it was clearly refused. When the outcome
    is unknown nothing is sent again and the run ends: those rows are listed first in
    `failures` with `unknown`, the rows never sent with `not_sent`.
    """
    schema, _id_to_name = _schema_maps(tid)
    _t2c        = _field_title_to_col(tid)
    created, failures, updated = [], [], []
    stopped, links = False, LinkCheck(current, tid, page_id, widget_id)   # T2673; T2717: the importing widget's picker

    # T1166: resolve the key ONCE and look every value up in a single query.
    # `key_map` stays None when this import has no key column, and every branch
    # below then behaves exactly as it did before -- an import without a chosen
    # key still just appends, which is the control case in the ticket.
    # T1487: one deferred import for the whole function -- the same line stood
    # in four branches. Deferred it stays: `upsert` reaches back to this module
    # (66 modules in the closure), which is why it is not at file scope.
    from . import upsert as _ups
    key_map, key_fld, key_title = None, None, None
    if key_fid:
        key_fld = _ups.resolve_key_field(tid, key_fid)
        if key_fld is _ups.REFUSE or key_fld is None:
            # The caller explicitly asked to match on this column. Falling back to
            # a plain append here is the failure this ticket exists to remove: the
            # import would claim to de-duplicate and silently double the table.
            failures.append({"index": 0, "msg":
                "Could not use the chosen key column - nothing was imported."})
            return created, failures, stopped, updated
        key_title = key_fld.get("title")

    def _log_create(row):
        try:
            log_change("create", tid, row.get("id"),
                       {"row": rekey_changes(row, _t2c)}, current)  # T85: field_<id>-keyed
        except Exception as _ae:
            print(f"[AUDIT] bulk-create log skipped: {_ae}")

    def _on_created(idx, row):
        created.append(row.get("id"))
        if created_index is not None:
            created_index.append(idx)   # T2315
        _log_create(row)

    # T1169: the lock is taken for the WHOLE run, not per row -- an import is one
    # logical operation, and a concurrent submit slipping between the lookup and
    # the writes is exactly the race it closes. Order is fixed everywhere
    # (heavy_write_slot, then the advisory lock), so the two cannot deadlock.
    # `nullcontext` keeps the no-key import on literally the old code path.
    from contextlib import nullcontext
    _key_lock = nullcontext()
    if key_fld is not None:
        _key_lock = _ups.key_lock(tid, key_fld)

    with heavy_write_slot(current["tenant_id"], "bulk-create"), _key_lock:
        if key_fld is not None:
            key_map = _ups.match_ids_bulk(
                tid, key_fld,
                [r.get(key_title) for r in rows if isinstance(r, dict)],
                current=current, fold=fold)   # T1764: a key must not reach an unseen row
            if key_map is _ups.REFUSE:
                # A lookup that did not answer must not become "nothing matched":
                # that reading is what turns an update into a duplicate, for every
                # row in the file at once.
                failures.append({"index": 0, "msg":
                    "Could not read the key column - nothing was imported."})
                return created, failures, stopped, updated
            # T1764: the caller already got a 422 for this in the request. This
            # is the SECOND look, and only it can catch a boundary that moved
            # while an async job sat in the queue -- so it refuses the run
            # rather than writing a row the caller can no longer see.
            if any(v is _ups.OUT_OF_SCOPE for v in key_map.values()):
                failures.append({"index": 0, "msg":
                    "A record with this key now exists outside the rows you can "
                    "see. Nothing was imported."})
                return created, failures, stopped, updated
            _amb = None if import_mode == "create" else _imp.ambiguity(key_map, key_title)   # T2433: create never writes into a match
            if _amb:
                failures.append({"index": 0, "msg": _amb})
                return created, failures, stopped, updated

        for start in range(0, len(rows), _BR_BATCH_MAX):
            # T1116 S5 semantics: between chunks only. A batch already handed to
            # Baserow completes regardless, so a mid-chunk check would make the
            # reported created ids a lie.
            if should_stop and should_stop():
                stopped = True
                break
            prepared = []   # (caller_index, payload)
            for idx in range(start, min(start + _BR_BATCH_MAX, len(rows))):
                raw = rows[idx] if isinstance(rows[idx], dict) else {}
                payload = {}
                for fname, val in raw.items():
                    if fname in ("id", "Id", "order", "__before_id"):
                        continue
                    uidt = schema.get(fname, "")
                    if uidt in READONLY_UIDT or uidt == "Attachment": continue
                    if uidt in ("Links", "LinkToAnotherRecord"):
                        val = _link_ids(val)   # T1846
                    elif uidt == "MultipleCollaborators":
                        val = [{"id": item["id"]} for item in val if isinstance(item, dict) and "id" in item] if isinstance(val, list) else []
                    if val is not None:
                        payload[fname] = val
                # T1166: a row whose key already exists is an UPDATE, and it takes
                # the branch BEFORE create-defaults are applied. That ordering is
                # the point, not an accident: _apply_create_defaults exists to
                # fill a blank on a NEW row, and running it here would let a
                # re-import overwrite a value the record already carries with a
                # default the file never mentioned.
                if key_map is not None:
                    hit = key_map.get(_ups.norm_value(key_fld.get("model"), raw.get(key_title), fold) or "")
                    if _imp.skips(import_mode, hit):
                        if skipped is not None:
                            skipped.append(idx)
                        continue
                    if hit:
                        if fold and len(payload) > 1:
                            payload.pop(key_title, None)   # T2433: the record keeps its own spelling of the key
                        try:
                            update_row_core(tid, hit[0], payload, current, links=links)
                            updated.append(hit[0])
                        except HTTPException as he:
                            failures.append({"index": idx, "msg": he.detail if isinstance(he.detail, str) else str(he.detail)})
                        except Exception as e:
                            failures.append({"index": idx, "msg": bulk_error_text(e, "router_baserow_write.bulk")})
                        continue
                _apply_create_defaults(tid, current["tenant_id"], payload, _id_to_name)
                _verr = validate_write(tid, payload, current["tenant_id"], roles=_perm_gate_roles(current), current=current) or links.errors(payload, only=raw)   # T1756
                if _verr:
                    msg = "; ".join(f"{k}: {v}" for k, v in _verr.items()) if isinstance(_verr, dict) else str(_verr)
                    failures.append({"index": idx, "msg": msg})
                    continue
                prepared.append((idx, payload))
            if prepared:
                refused, unknown = _bulk.send_new_rows(current, tid, prepared, _BR_WRITE_TIMEOUT, _on_created)
                failures.extend(refused)
                if unknown:   # T2605: nothing is sent again and the run ends here
                    _bulk.stop_report(failures, unknown, prepared, range(start + _BR_BATCH_MAX, len(rows)))
                    break
            if on_progress:
                try:
                    on_progress(min(start + _BR_BATCH_MAX, len(rows)))
                except Exception as _pe:
                    print(f"[JOB] progress update skipped: {_pe}")
    return created, failures, stopped, updated


@router.post("/api/baserow/tables/{table_id}/rows/bulk-create", dependencies=[company_turn(BULK_WRITE)])
# T299b: sync `def` -- the field-schema _br_read, per-row default apply /
# validate_write and per-row audit all ran ON the loop between executor hops.
def bulk_create_table_rows(
    table_id: str, body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    """Batch row INSERT (Excel importer / any mass-add path): ONE Baserow batch
    create per <=200-row chunk instead of a POST-per-row loop (308 rows used to
    mean 308 REST calls, 308 field-schema reads and 308 rows_created SSE events
    -> minutes of import + a grid refetch per event in every open tab).
    rows = [{<fieldTitle>: value, ...}] (user_field_names -- the exact shapes
    create_row_core accepts). Semantics mirror create_row_core: hidden-write
    gate (once, on the union of keys), readonly/attachment strip, link and
    collaborator normalization, T52 field_meta defaults, validate_write and T85
    id-keyed audit per row. Documented deltas vs the single-row path: a row
    failing validation is SKIPPED and reported (the importer's per-row failure
    semantics) instead of 422-ing the whole request; __before_id is ignored
    (bulk appends in sheet order); row bodies are not echoed back -- only
    created ids (nothing rendered from them, so no role-strip surface). A chunk
    rejected by Baserow (its batch is atomic) is retried row-by-row so one bad
    row surfaces as ITS failure instead of sinking its <=199 neighbours; a chunk
    whose outcome is unknown is never sent again (T2605).

    T1116 S4: with {"mode": "async"} the call returns 202 + a job id and the rows
    are inserted on a worker. The job result carries created_ids (undo of an
    import is deleting them) and the same per-row failures the synchronous
    response returns, so the importer can report them either way."""
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_write_table(current, tid, pageId, widgetId, recordTableId)   # T2371: a create lands only in a table the role has a way to, or the one the named widget is about
    _require_widget_access(current, pageId, widgetId)

    # T853: the Import button carries a role chip, and a chip with nothing behind
    # it is what T838 calls an affordance masquerading as a permission. Import has
    # no endpoint of its own -- it lands here, the same route ordinary row
    # creation uses -- so the gate is deliberately NARROW: it fires only when the
    # caller identifies a real widget. Context-less callers (row duplication, Raw
    # Data, any other mass-add path) behave exactly as before, which is why this
    # cannot regress them; the write permissions (editRoles / _reject_hidden_write)
    # remain their boundary, as they always were.
    _kind, _w = _perm_resolve_op_context(current, pageId, widgetId, record_table_id=recordTableId)
    if (_kind == 'widget' and not _perm_widget_op_allowed(current, _w, 'allowImport')) \
            or (_kind == 'record' and not _perm_record_op_allowed(current, _w, 'allowImport')):   # T1243: 'record' = one widget per layout, ANY denial denies; T2455: a section header never grants Import
        raise HTTPException(status_code=403, detail="Your role is not allowed to import into this view")
    _require_offered(current, pageId, widgetId, _w, tid, [('allowImport', None)], recordTableId)   # T2706; no widget named = asked below
    if (_kind is None or _is_token(current)) and not _bulk_create_open(current, tid, upsert=bool(body.get("keyFieldId"))):
        # T2402 p3: no widget named means no allowImport switch to read. Fail
        # closed: only a caller no widget switch binds (owner, designer), or a
        # token whose role is offered it on this table (T2473), may do it.
        raise HTTPException(status_code=403, detail="Importing rows needs the widget it is done from")
    rows = body.get("rows")
    if not isinstance(rows, list):
        raise HTTPException(status_code=422, detail="rows must be a list of objects")
    _bulk_guard(current, body, len(rows))   # T2315, T2402
    if not rows:
        return JSONResponse({"created": [], "failures": []})
    union_keys = sorted({k for r in rows if isinstance(r, dict) for k in r.keys()})
    _refuse_unknown_keys(tid, union_keys)   # T2439 p.1
    _reject_hidden_write(current, pageId, widgetId, tid, union_keys)

    # T1166: optional key column -- with one set, a row whose key already exists
    # updates that row instead of adding a second. Two refusals belong HERE and
    # not in the worker, because they are verdicts on the whole file rather than
    # per-row failures: an import that cannot be run at all must 422 in front of
    # the person who started it, not 202 and then report itself dead.
    key_fid = (str(body.get("keyFieldId") or "").strip() or None)
    import_mode = _imp.norm_mode(body.get("importMode"), bool(key_fid))   # T2433
    fold = body.get("ignoreCase") is True
    if key_fid:
        _imp.preflight(tid, key_fid, current, rows=rows, fold=fold)

    if body.get("mode") == "async":
        # T1116 S4: the import is ACCEPTED here and finished on a worker. The
        # permission gates above stay in the request -- a 202 means "accepted",
        # and accepting an import the caller was never allowed to run would be a
        # hole rather than a speed-up. Row-level validation moves to the worker
        # on purpose: its verdict is a per-row FAILURE report, not a boundary,
        # and running it in the request would put the whole defaults+validate
        # pass in front of the 202 that exists to be instant.
        def _runner(on_progress, should_stop):
            created_index, skipped = [], []
            created, failures, stopped, updated = _run_bulk_create(
                tid, rows, current, created_index=created_index, on_progress=on_progress, should_stop=should_stop,
                key_fid=key_fid, import_mode=import_mode, skipped=skipped, fold=fold, page_id=pageId, widget_id=widgetId)
            return ({
                "created": len(created),
                # T1166: the run has to say how many rows it UPDATED, not only how
                # many it added. Without this the person who re-imported a file
                # cannot tell whether it overwrote anything.
                "updated": len(updated),
                "skipped": len(skipped),   # T2433
                "updated_ids": updated[:_JOB_RESULT_IDS], "updated_ids_truncated": len(updated) > _JOB_RESULT_IDS,
                "created_ids": created[:_JOB_RESULT_IDS],
                "created_index": created_index[:_JOB_RESULT_IDS],   # T2626: position in `rows`, for links between them
                "created_ids_truncated": len(created) > _JOB_RESULT_IDS,
                # Undo of an import is "delete what it created", so the ids are
                # not telemetry -- they are the only record of what to remove.
                "failures": failures[:_JOB_RESULT_IDS],
                # _spawn_write_job reads errors + ok_count to choose done vs
                # error: an import where every single row was rejected must not
                # report success just because nothing threw.
                "errors": [{"index": f["index"], "error": f["msg"]} for f in failures[:20]],
                "ok_count": len(created) + len(updated),
                **_bulk.outcome_counts(failures),   # T2605
            }, stopped)
        return _spawn_write_job("bulk-create", tid, current, len(rows),
                                {}, _runner, pageId, widgetId)

    created_index, skipped = [], []   # T2315: created_index[k] = position in `rows` of created[k]
    created, failures, _stopped, updated = _run_bulk_create(tid, rows, current, key_fid=key_fid, created_index=created_index,
                                                            import_mode=import_mode, skipped=skipped, fold=fold, page_id=pageId, widget_id=widgetId)
    return JSONResponse({"created": created, "created_index": created_index, "failures": failures, "updated": updated, "skipped": skipped,
                         **_bulk.outcome_counts(failures)})   # T2605


def _run_bulk_patch(tid, norm, olds, _t2c, current, on_progress=None, should_stop=None, via=None):   # via: T2700, the button in the history
    """The Baserow half of a batch cell write, shared by the synchronous path and
    the worker. Validation and the hidden-write gate stay in the REQUEST: a 202
    means accepted, and accepting a write the caller was not allowed to make
    would be a hole rather than a speed-up.

    Unlike the synchronous original this collects per-chunk failures instead of
    letting the first one propagate. A multi-chunk run that dies half way used to
    surface as one exception with earlier chunks already applied and no record of
    which; the job result now says exactly how many items went through.
    """
    results, errors, ok_count = [], [], 0
    stopped = False
    with heavy_write_slot(current["tenant_id"], "bulk-patch"):
        for i in range(0, len(norm), _BR_BATCH_MAX):
            if should_stop and should_stop():
                stopped = True
                break
            chunk = norm[i:i + _BR_BATCH_MAX]
            payload = {"items": [{"id": rid, **fields} for rid, fields in chunk]}
            try:
                res = _br_as_user(current,
                    f"/api/database/rows/table/{tid}/batch/?user_field_names=true",
                    "PATCH", payload, timeout=_BR_WRITE_TIMEOUT)
                results.extend(res.get("items", []) if isinstance(res, dict) else [])
                ok_count += len(chunk)
                for rid, fields in chunk:
                    try:
                        old = olds.get(rid, {})
                        chg = {}
                        for k, v in fields.items():
                            col = _t2c.get(k, k)
                            chg[col] = {"old": old.get(col), "new": v}
                        if chg:
                            log_change("update", tid, rid, {**chg, **(via or {})}, current)  # T85: field_<id>-keyed
                    except Exception as _ae:
                        print(f"[AUDIT] bulk-patch log skipped: {_ae}")
            except Exception as e:
                # T1292: keep the upstream STATUS, not just its text. A refusal and
                # a gateway failure are different facts and the client acts on the
                # difference (see _bulk_failure_status).
                errors.append({"ids": [rid for rid, _ in chunk], "error": bulk_error_text(e, "router_baserow_write.bulk"),
                               "status": getattr(e, "status_code", None)})
            if on_progress:
                try:
                    on_progress(min(i + _BR_BATCH_MAX, len(norm)))
                except Exception as _pe:
                    print(f"[JOB] progress update skipped: {_pe}")
    return results, errors, ok_count, stopped


def _bulk_patch_after_hooks(tid, norm, _t2c, current):
    """Side effects that must follow a batch cell write on EITHER path.

    Extracted for T1116 S4 because the async path returns from the endpoint
    before this point: leaving them inline would have meant a pasted range
    silently keeping stale AI provenance and never re-running ai_fill, with
    nothing in the response to hint at it.
    """
    import functools, threading as _th
    # T24 S2 override-wins: bulk cell writes (fill-handle / paste / undo-redo)
    # are human edits too -- clear AI provenance per written (row, field) pair.
    try:
        _prov_pairs = [(rid, _ai_prov_fids(_t2c, fields.keys())) for rid, fields in norm]
        if any(f for _r, f in _prov_pairs):
            _th.Thread(target=functools.partial(
                _ai_prov_clear, current["tenant_id"], tid, _prov_pairs),
                daemon=True).start()
    except Exception:
        # T1125: this hook exists BECAUSE stale provenance is invisible in the
        # response (see the docstring). Swallowing its failure without a word
        # rebuilds the very hole T1116 S4 was extracted to close: the range
        # shows as written, and the AI badge keeps claiming rows a human just
        # overwrote.
        swallow("router_baserow_write._bulk_patch_after_hooks.ai_prov",
                table_id=tid, rows=len(norm))
    # T24 S3: bulk writes can change an ai_fill source too (e.g. pasting into
    # the attachment column). One executor task walks the rows; the per-(row,
    # source) debounce inside the hook keeps burst cost bounded.
    try:
        from .router_ai_fill import spawn_recompute_many as _spawn_recompute_many
        _spawn_recompute_many(current, tid,
                              [(_rid, list(_fields.keys())) for _rid, _fields in norm])
    except Exception:
        # T1125: same reason as the hook above -- a paste into an ai_fill SOURCE
        # that never triggers the recompute leaves the derived column showing a
        # confidently stale value, with a successful write behind it.
        swallow("router_baserow_write._bulk_patch_after_hooks.ai_fill",
                table_id=tid, rows=len(norm))


@router.post("/api/baserow/tables/{table_id}/rows/bulk-patch", dependencies=[company_turn(BULK_WRITE)])
# T299b: sync `def` -- per-item hidden-write gate + validate_write, the PG
# audit snapshot and per-row log_change all ran ON the loop between the
# executor hops. Fire-and-forget side jobs move to daemon threads.
def bulk_patch_table_rows(
    table_id: str, body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    """Batch cell writes (fill-handle / paste / undo-redo): ONE Baserow batch
    update per <=200-row chunk instead of a PATCH-per-row loop.
    items = [{id, <fieldTitle>: value, ...}] (user_field_names -- the exact value
    shapes the single-row PATCH accepts). Semantics mirror patch_table_record:
    per-item hidden-write gate + validate_write run BEFORE any write (a
    validation error rejects the whole batch, nothing is half applied), writes
    carry the acting user's identity (_br_as_user), audit is logged per row,
    and blocked fields are stripped from the echoed rows. Documented deltas vs
    the single-row path: the audit 'old' side comes from ONE raw PG snapshot
    (field_<id>-keyed; links, multi-selects and people as ids, T2579) and every written field is logged
    without an old-vs-new diff; the T49 assignee-notify hook is intentionally
    skipped (a mass edit must not fan out notifications). A Baserow-side failure
    mid-way through a >200-row multi-chunk run can leave earlier chunks applied;
    the client rolls back optimistically and the SSE refetch reconciles."""
    tid  = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    items = body.get("items") or []
    if not isinstance(items, list) or not items:
        return JSONResponse({"items": []})
    _bulk_guard(current, body, len(items))   # T2315, T2402
    (_orders_rows(current, pageId, widgetId, tid, items, recordTableId) or _imports_links(current, pageId, widgetId, tid, items, body.get("importJob"), recordTableId)   # T2517, T2626: neither needs Bulk edit
     or _require_widget_op(current, pageId, widgetId, [('allowBulkEdit', None)], recordTableId=recordTableId, table_id=tid))   # T1267: once per REQUEST, not per row
    _require_rows_in_scope(current, tid, [it.get("id") for it in items if isinstance(it, dict)])   # T1757
    _t2c = _field_title_to_col(tid)
    norm = []   # [(row_id, {title: value})]
    _rejected = []   # T2315: every row validate_write refused, not just the first
    _seen_ids, _dup_ids, _links = set(), [], LinkCheck(current, tid, pageId, widgetId)   # T2673
    for it in items:
        if not isinstance(it, dict):
            raise HTTPException(status_code=422, detail="Every item must be an object with an integer id")
        try:
            rid = int(it.get("id"))
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Every item must be an object with an integer id")
        # T2453 (GlitchTip #383): Baserow refuses a batch naming one row twice
        # (ERROR_ROW_IDS_NOT_UNIQUE) and that surfaced as a 502 error event. It is
        # the caller's mistake, so say so as a 422 before anything is sent.
        if rid in _seen_ids and rid not in _dup_ids:
            _dup_ids.append(rid)
        _seen_ids.add(rid)
        fields = {k: v for k, v in it.items() if k not in ("id", "Id", "order")}
        if not fields:
            continue
        _refuse_unknown_keys(tid, fields.keys(), _t2c)   # T2439 p.1
        _reject_hidden_write(current, pageId, widgetId, tid, list(fields.keys()))
        _verr = validate_write(tid, fields, current["tenant_id"], rid, roles=_perm_gate_roles(current), current=current) or _links.errors(fields, rid)   # T1756: a bulk edit is many moves, judged one row at a time
        if _verr:
            _rejected.append({"row": rid, "errors": _verr})
            continue
        norm.append((rid, fields))
    if _dup_ids:
        raise HTTPException(status_code=422, detail=f"Each row may appear only once per bulk edit; repeated row ids: {_dup_ids[:20]}")
    if _rejected:   # T2315: still atomic, but name EVERY refused row; row/errors = the first
        raise HTTPException(status_code=422, detail={**_rejected[0], "rows": _rejected})
    if not norm:
        return JSONResponse({"items": []})
    olds = _exact.with_junctions(tid, norm, _pg_rows_raw(tid, [rid for rid, _ in norm]) or {}, _t2c, current)   # T2579

    # T1116 S4: same accept-don't-await treatment as bulk-delete. Both callers of
    # bulkPatchBrRows ignore the echoed rows -- useTableData refetches the touched
    # rows and undoStore only awaits the promise -- so nothing downstream depends
    # on getting them back in the response.
    if body.get("mode") == "async":
        def _runner(on_progress, should_stop):
            _res, errors, ok_count, stopped = _run_bulk_patch(
                tid, norm, olds, _t2c, current,
                on_progress=on_progress, should_stop=should_stop)
            if ok_count:
                _bulk_patch_after_hooks(tid, norm, _t2c, current)
            return ({"patched": ok_count, "errors": errors, "ok_count": ok_count}, stopped)
        return _spawn_write_job("bulk-patch", tid, current, len(norm),
                                {"row_ids": [rid for rid, _ in norm][:_JOB_PAYLOAD_IDS]},
                                _runner, pageId, widgetId)

    results, errors, _ok, _stopped = _run_bulk_patch(tid, norm, olds, _t2c, current)
    if errors and not _ok:
        raise HTTPException(status_code=_bulk_failure_status(errors),
                            detail=f"Bulk patch failed: {errors[0]['error']}")
    _bulk_patch_after_hooks(tid, norm, _t2c, current)
    out = []
    for r in results:
        r["Id"] = r.get("id")
        out.append(_strip_blocked_row(current, tid, r, pageId, widgetId))
    return JSONResponse({"items": out, "errors": errors})   # T2315: a failed chunk's ids (>200-row session calls)


def _run_bulk_duplicate(tid, ids, current, pageId=None, widgetId=None,
                        on_progress=None, should_stop=None, echo=True, *, rules):
    """Read each source row, build its copy, batch-create it. Shared by the
    synchronous path and the T1116 worker.

    Build and insert are INTERLEAVED per chunk; the original built every payload
    first. Duplicating 4000 rows is 4000 REST reads before the first write under
    that shape, which as a job means a pill at 0/4000 for minutes, a cancel that
    discards every read it paid for, and a peak memory hit for payloads nothing
    has asked for yet.

    Per-row read/validate failures stay best-effort and never fail the batch, as
    before. Two documented deltas: a build failure in a later chunk no longer
    precedes the earlier chunks' inserts, and a Baserow-side batch failure is now
    collected instead of propagating -- a worker has nowhere to raise to, and a
    job that dies without a terminal record is the one failure mode this design
    cannot have. The synchronous path keeps its all-or-nothing signal via the
    502 the caller raises when nothing at all was created.

    echo=False skips the role-strip of the created rows: the worker has no
    response to put them in, and _strip_blocked_row is pure presentation.

    Returns (out_rows, errors, created_ids, stopped).
    """
    fields_res = _br_read(f"/api/database/fields/table/{tid}/")
    schema = {f["name"]: f["type"] for f in (fields_res or [])}
    _t2c = _field_title_to_col(tid)
    out, errors, created_ids = [], [], []
    stopped, links = False, LinkCheck(current, tid)   # T2673
    with heavy_write_slot(current["tenant_id"], "bulk-duplicate"):
        for start in range(0, len(ids), _BR_BATCH_MAX):
            if should_stop and should_stop():
                stopped = True
                break
            built = []
            for rid in ids[start:start + _BR_BATCH_MAX]:
                try:
                    row = _br_read(f"/api/database/rows/table/{tid}/{rid}/?user_field_names=true")
                    payload = links.keep_visible(_dup_payload(rules.strip(row, fields_res), schema, current))   # T2512
                    verr = validate_write(tid, payload, current["tenant_id"], roles=_perm_gate_roles(current), current=current)   # T1756
                    if verr:
                        errors.append({"id": rid, "error": _copy_refusal(verr), "status": 422}); continue   # T2516
                    built.append((rid, payload))
                except Exception as e:   # T2512: a refusal gives its sentence, not "422: ..."
                    errors.append({"id": rid, "error": public_text(e, "The server could not copy this", "router_baserow_write.duplicate"), "status": getattr(e, "status_code", None)})
            if built:
                created = []
                try:
                    res = _br_as_user(current,
                        f"/api/database/rows/table/{tid}/batch/?user_field_names=true",
                        "POST", {"items": [p for _, p in built]}, timeout=_BR_WRITE_TIMEOUT)
                    created = res.get("items", []) if isinstance(res, dict) else []
                except Exception as e:
                    errors.append({"ids": [r for r, _ in built], "error": bulk_error_text(e, "router_baserow_write.bulk")})
                for (src_id, _), r in zip(built, created):
                    r["Id"] = r.get("id")
                    created_ids.append(r.get("id"))
                    try:
                        log_change("create", tid, r.get("id"), {"row": rekey_changes(r, _t2c), "duplicated_from": src_id}, current)  # T85
                    except Exception as _ae:
                        print(f"[AUDIT] bulk-duplicate log skipped: {_ae}")
                    if echo:
                        out.append(_strip_blocked_row(current, tid, r, pageId, widgetId))
            if on_progress:
                try:
                    on_progress(min(start + _BR_BATCH_MAX, len(ids)))
                except Exception as _pe:
                    print(f"[JOB] progress update skipped: {_pe}")
    return out, errors, created_ids, stopped


@router.post("/api/baserow/tables/{table_id}/rows/bulk-duplicate", dependencies=[company_turn(BULK_WRITE)])
# T299b: sync `def` -- the batch create, per-row log_change and role strip ran
# ON the loop (only _build_all was in the executor). _build_all stays a plain
# inner function, now simply called in this same threadpool thread.
def bulk_duplicate_table_rows(
    table_id: str, body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None), current=Depends(get_current_user)
):
    """Bulk row duplicate = read each source row, build its create payload
    (shared _dup_payload -- writable fields only, relation/select values
    converted), then ONE Baserow batch-create per <=200-row chunk. Was: the
    client fired N parallel /duplicate calls, but the browser's ~6-conn/host cap
    queued the tail while apiFetch's 15s timer runs from CALL time, so rows 7+
    aborted before ever being sent -> 'Duplicate failed'. New rows are appended
    (same position semantics as the single-row duplicate) and audited with
    duplicated_from. Per-row read/validate failures are collected best-effort and
    never fail the whole batch (unlike bulk-patch, which is atomic).

    T1116 S4: with {"mode": "async"} the call returns 202 + a job id and the work
    continues on a worker; the job result carries created_ids, which is what undo
    deletes. Opt-in, like the rest of the family: the synchronous contract keeps
    working untouched until a client asks for the other one."""
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    _require_widget_op(current, pageId, widgetId, recordTableId=recordTableId, table_id=tid, ops=[('allowCopy', None)])   # T1102
    try:
        ids = [int(i) for i in (body.get("ids") or [])]
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="ids must be integers")
    _bulk_guard(current, body, len(ids), _SESSION_DUP_MAX)   # T2402: the one bulk route that had no guard
    if not ids:
        return JSONResponse({"items": [], "errors": []})
    _require_rows_in_scope(current, tid, ids)   # T1757: one id out of scope refuses the whole batch
    rules = _copy_rules(current, tid, pageId, widgetId)   # T2512

    if body.get("mode") == "async":
        # T1116 S4: accepted, not awaited. Duplicating is the slowest of the
        # batch family per row -- one REST read per source row before anything
        # is written -- so it is also the one where a synchronous client spends
        # the longest staring at an unchanged grid.
        def _runner(on_progress, should_stop):
            _out, errors, created_ids, stopped = _run_bulk_duplicate(
                tid, ids, current, pageId, widgetId,
                on_progress=on_progress, should_stop=should_stop, echo=False, rules=rules)
            return ({
                "duplicated": len(created_ids),
                # Undo of a duplicate is "delete the copies": without these ids
                # there is nothing to undo, exactly as deleted_ids is what makes
                # an undone delete possible (S3b).
                "created_ids": created_ids[:_JOB_RESULT_IDS],
                "created_ids_truncated": len(created_ids) > _JOB_RESULT_IDS,
                "errors": errors[:20],
                "ok_count": len(created_ids),
            }, stopped)
        return _spawn_write_job("bulk-duplicate", tid, current, len(ids),
                                {"ids": ids[:_JOB_PAYLOAD_IDS]}, _runner, pageId, widgetId)

    out, errors, _created_ids, _stopped = _run_bulk_duplicate(
        tid, ids, current, pageId, widgetId, rules=rules)
    if errors and not out and all(e.get("status") == 422 for e in errors):   # T2512: refused, not failed
        raise HTTPException(status_code=422, detail=errors[0]["error"])
    if errors and not out:
        raise HTTPException(status_code=502, detail=f"Bulk duplicate failed: {errors[0]['error']}")
    return JSONResponse({"items": out, "errors": errors})


# ── PATCH /api/baserow/tables/{table_id}/rows/{row_id}/move ─────
@router.patch("/api/baserow/tables/{table_id}/rows/{row_id}/move")
# T299b: sync `def` (threadpool) -- see patch_table_record above. Body(None):
# "move to the end" may PATCH with no body (the old code swallowed that as {}).
def move_table_row(
    table_id: str, row_id: int, body: dict = Body(None),
    pageId: str = Query(None), widgetId: str = Query(None), recordTableId: str = Query(None),
    current=Depends(get_current_user),
):
    """T195 kind=native: reorder a row inside Baserow OWN global row order.

    Every Baserow table already carries a numeric `order` column, and every
    read is sorted by it -- ours (row_sort: ORDER BY t."order", t.id) and
    n8n/REST alike (generated row model Meta.ordering = ["order","id"]). So it
    needs NO carrier field: we move the row and Baserow recomputes the value.

    Body: {"beforeId": <id of the row this one should land in FRONT of>};
    null/missing = move to the end. Under an active filter the caller sends the
    next VISIBLE row, so rows hidden by the filter keep their positions.

    Goes through _br_as_user like every other row write: Baserow's own row
    permissions decide, and the move is attributed to the real person.
    """
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    _require_table_reach(current, tid)   # T2371: no way to this table for the role -> 403, before the row is addressed
    _require_widget_access(current, pageId, widgetId)
    _require_move(current, pageId, widgetId, tid, recordTableId)   # T1761, T2517: the widget's own switch and role list
    _require_rows_in_scope(current, tid, [row_id, (body or {}).get("beforeId")])   # T1757: BOTH ids -- positioning against a row you cannot see is a read of the hidden order
    before = (body or {}).get("beforeId")
    qs = ""
    if before not in (None, "", 0, "0"):
        try:
            qs = f"?before_id={int(before)}"
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="beforeId must be a row id or null")
    _make_room(tid, before, row_id)   # T2584: records sharing one position
    res = _br_as_user(current, f"/api/database/rows/table/{tid}/{row_id}/move/{qs}", "PATCH", None)
    return JSONResponse({"ok": True, "id": row_id, "order": (res or {}).get("order")})
