# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_import_presets.py — T72-S2 (Excel-import mapping presets)
# Prefix: /api/import-presets
#
# Named, reusable mapping presets for the "Import from Excel" flow (T72). A
# preset binds an Excel header row + a column->field mapping (kept by field_XXXX,
# rename-safe) + a decimal mode + reserved per-field defaults. The modal lets the
# user pick a saved preset so the mapping fills itself and only the row range is
# supplied per import.
#
# Storage: import_presets/{tableId}.json per tenant (tenant_paths.import_presets_dir)
# — one file per table holding {presets:[...]}. Same class as raw_views /
# page_configs: owner/designer UI config, NOT audited (no schema/data mutation),
# fail-safe on read (missing/corrupt -> empty list). Atomic write (tmp + replace).
#
# Auth (S2): reads + writes both require the `designer` capability — the modal
# only lives on the Raw Data surface for now (owner/designer). S3 surfaces the
# modal on interface table widgets for technicians; at that point the GET gate
# below is the single place to relax so a non-designer importer can READ presets
# (writes stay designer-only). The actual import always goes through the create-
# row path, which the server gates on the real role independently.

import json
import os
import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .config_lock import config_write_lock   # T2512
from .public_errors import upstream_error   # T2513
from .atomic_json import write_json_atomic   # T2443
from .deps import get_current_user
from .schema_lookup import field_catalog_with_primary, link_meta_many, select_options_many   # T1347 / T1486 / T2626
from .date_display import field_opts as _date_field_opts   # T1741
from .tenant_context import require_table_in_tenant
from .table_reach import require_table_reachable   # T2426
from .permissions import (can_design, blocked_cols_for_request, edit_blocked_cols_for_request,
                          hidden_cols_for_request, record_op_allowed, refuse_unreadable,
                          resolve_op_context, widget_op_allowed)
from .bulk_guard import bulk_guard as _bulk_guard, bulk_create_open as _bulk_create_open   # T2455
from .baserow_rows_common import _reject_hidden_write, _require_offered, _require_widget_access, _require_write_table   # T2433
from . import import_match as _imp
from .tenant_paths import import_presets_dir
from .pg import pg_connect

router = APIRouter()

_MAX_PRESETS    = 50          # sanity cap per table — UI never gets near this
_MAX_COLUMNS    = 500         # per-preset column cap
_MAX_BYTES      = 1_000_000   # ~1 MB serialized cap per table file
_MAX_NAME_LEN   = 100
_MAX_DEFAULTS   = 100         # per-preset bulk-default fields cap (T72-S5)
_DECIMAL_MODES  = ("auto", "dot", "comma")
# T1741: how to read an ambiguous day/month string ("01.02.2026"). "auto"
# defers to the TARGET FIELD's own date_format, so this is the override for a
# sheet that disagrees with the column, not a second place to state the same
# fact. Unknown value -> "auto", exactly like the decimal mode beside it: a
# preset written by an older client must keep working, not 422.
_DATE_MODES     = ("auto", "dmy", "mdy", "ymd")
_FIELD_KEY_RE   = re.compile(r"^field_\d+$")
# T2433: "add" = every row is new; the rest are import_match.MODES. Unknown or
# absent -> "add", so a preset saved before this keeps doing what it did.
_MATCH_MODES    = ("add",) + _imp.MODES


def _require_design(current):
    """403 unless the caller has the designer capability (owner / developer /
    designer). View-As ignored (capabilities read the real identity)."""
    if not can_design(current):
        raise HTTPException(403, "Designer access required")


def _presets_path(tenant_id, table_id):
    return os.path.join(import_presets_dir(tenant_id), f"{int(table_id)}.json")


def _norm_columns(raw):
    """Validate/normalize a preset's column list. Raises ValueError (-> 422).
    Each entry: {header:str, field_key:'field_<n>', index:int>=0}. field_key
    existence in the live schema is NOT checked here (same as raw_views: the
    server normalizes structure, not field-level content); the client re-
    intersects with the live schema when applying a preset, so a deleted field
    is simply skipped at apply time."""
    if not isinstance(raw, list):
        raise ValueError("'columns' must be a list")
    if len(raw) > _MAX_COLUMNS:
        raise ValueError(f"Too many columns (max {_MAX_COLUMNS})")
    out = []
    for i, c in enumerate(raw):
        if not isinstance(c, dict):
            raise ValueError(f"columns[{i}] must be an object")
        fk = c.get("field_key")
        if not isinstance(fk, str) or not _FIELD_KEY_RE.match(fk):
            raise ValueError(f"columns[{i}].field_key must look like 'field_<id>'")
        header = c.get("header")
        header = header if isinstance(header, str) else ""
        try:
            idx = int(c.get("index"))
        except (TypeError, ValueError):
            raise ValueError(f"columns[{i}].index must be an integer")
        if idx < 0:
            raise ValueError(f"columns[{i}].index must be >= 0")
        out.append({"header": header[:200], "field_key": fk, "index": idx})
    return out


def _norm_defaults(raw):
    """Validate per-field bulk default values (T72-S5). Keeps only entries whose
    key looks like 'field_<id>'; values stored verbatim (JSON-safe editor state:
    string / number / bool / {'__dyn':...} / a JSON links array). Non-dict -> {}.
    Field existence is NOT checked here (same policy as columns): the client re-
    intersects on apply and buildRows skips unknown/unmappable fields."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        if not (isinstance(k, str) and _FIELD_KEY_RE.match(k)):
            continue
        out[k] = v
        if len(out) >= _MAX_DEFAULTS:
            break
    return out


def _norm_preset_input(body):
    """Validate/normalize a POST body into a stored preset (sans id/created_at).
    Raises ValueError (-> 422)."""
    if not isinstance(body, dict):
        raise ValueError("Body must be an object")
    name = body.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("'name' is required")
    name = name.strip()[:_MAX_NAME_LEN]

    try:
        header_row = int(body.get("header_row", 1))
    except (TypeError, ValueError):
        raise ValueError("'header_row' must be an integer")
    if header_row < 1:
        header_row = 1

    decimal_mode = body.get("decimal_mode", "auto")
    if decimal_mode not in _DECIMAL_MODES:
        decimal_mode = "auto"

    date_mode = body.get("date_mode", "auto")
    if date_mode not in _DATE_MODES:
        date_mode = "auto"

    columns = _norm_columns(body.get("columns", []))
    if not columns:
        raise ValueError("A preset needs at least one mapped column")

    # Per-field bulk default values (T72-S5): keys must look like field_<id>;
    # values kept verbatim (JSON-safe editor state). The whole-file byte cap
    # (_MAX_BYTES) bounds size; content is re-validated by the client on apply.
    defaults = _norm_defaults(body.get("defaults"))

    match_mode = body.get("match_mode", "add")
    if match_mode not in _MATCH_MODES:
        match_mode = "add"
    key_field = body.get("key_field")
    if match_mode == "add" or not (isinstance(key_field, str) and _FIELD_KEY_RE.match(key_field)):
        key_field = ""

    return {
        "name":         name,
        "header_row":   header_row,
        "decimal_mode": decimal_mode,
        "date_mode":    date_mode,
        "columns":      columns,
        "defaults":     defaults,
        "match_mode":   match_mode,
        "key_field":    key_field,
        "match_case":   body.get("match_case") is True,
    }


def _norm_stored_preset(p):
    """Defensive normalization of a preset already on disk (skip malformed ones
    rather than 500 the whole list)."""
    if not isinstance(p, dict):
        return None
    pid = p.get("id")
    if not isinstance(pid, str) or not pid:
        return None
    try:
        cleaned = _norm_preset_input(p)
    except ValueError:
        return None
    cleaned["id"] = pid
    ca = p.get("created_at")
    cleaned["created_at"] = ca if isinstance(ca, str) else None
    return cleaned


def _load_presets(tenant_id, table_id):
    """Read import_presets/{tableId}.json -> list of presets. Missing/corrupt
    file -> [] (fail-safe: the importer just shows no presets)."""
    try:
        with open(_presets_path(tenant_id, table_id), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []
    raw = data.get("presets") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    out = []
    for p in raw:
        np = _norm_stored_preset(p)
        if np is not None:
            out.append(np)
    return out


def _write_presets(tenant_id, table_id, presets):
    """Atomic write of the full preset list for one table. 422 if over the byte
    cap, 502 on filesystem failure."""
    payload = json.dumps({"presets": presets}, indent=2, ensure_ascii=False)
    if len(payload) > _MAX_BYTES:
        raise HTTPException(422, "Presets config too large")
    path = _presets_path(tenant_id, table_id)
    try:
        write_json_atomic(path, {"presets": presets}, indent=2, ensure_ascii=False)
    except OSError as exc:
        raise upstream_error(exc, "Failed to save presets", "router_import_presets.write")


@router.get("/api/import-presets/tables/{table_id}")
def list_presets(table_id: int, _user=Depends(get_current_user)):
    """Mapping presets for one table. READ is open to any tenant user (T72-S3:
    the importer is surfaced on interface table widgets for technicians, who must
    be able to APPLY a saved preset). Creating/deleting presets stays designer-
    gated (see create/delete below). Table-in-tenant guarded. Read-only, not
    audited."""
    require_table_in_tenant(table_id, _user["tenant_id"])
    require_table_reachable(_user, table_id)   # T2426: a role cut off from the table has no presets of it
    presets = _load_presets(_user["tenant_id"], table_id)
    # T2426: a preset stores field keys and default values; for a field the role may
    # not see (roleAccess) neither the key nor the default goes out. Owner: no-op.
    blocked = blocked_cols_for_request(_user, table_id)
    if blocked:
        for p in presets:
            p["columns"] = [c for c in p.get("columns", []) if c.get("field_key") not in blocked]
            if isinstance(p.get("defaults"), dict):
                p["defaults"] = {k: v for k, v in p["defaults"].items() if k not in blocked}
            if p.get("key_field") in blocked:
                p["key_field"] = ""      # T2455 (R2-40): the key column added in T2433 named a hidden field
    return JSONResponse({"presets": presets})


@router.get("/api/import-presets/tables/{table_id}/schema")
def import_field_schema(table_id: int, _user=Depends(get_current_user)):
    """Writable-field schema for the Excel importer, in the exact shape the
    modal's coercion engine expects ({id, field_key, name, type, select_options:
    [{id,value}]}). T72-S3: NOT designer-gated and NOT raw-browse-gated — any
    tenant user who can reach the table (the import icon only appears once the
    owner/designer turns the widget toggle on). Role-blocked fields are stripped
    (blocked_cols_for_request, mirrors /api/raw schema) so a hidden field's name
    or type never leaks; the create-row path independently gates the real writes
    on the actual role. Tenant-guarded. Read-only, not audited.

    Distinct from /api/raw/.../schema (owner / raw-browse only) and from
    /api/baserow/.../fields (different uidt vocabulary + options carry no ids),
    neither of which fits the importer here — hence this focused read."""
    require_table_in_tenant(table_id, _user["tenant_id"])
    require_table_reachable(_user, table_id)   # T2426: the full column schema is for roles with a way to the table
    conn = pg_connect()
    try:
        cur = conn.cursor()
        # Field type lives in django_content_type.model (database_field has no
        # 'type' column) — same JOIN as router_baserow.list_fields /
        # router_rawdata.get_table_schema. ORDER BY "order" for a stable mapping UI.
        fields = [
            {"id": fid, "field_key": f"field_{fid}", "name": fname, "type": fmodel, "primary": prim}
            for fid, fname, fmodel, prim in field_catalog_with_primary(cur, table_id)   # T1347
        ]
        # Strip globally role-blocked fields (parity with /api/raw schema). Owner: no-op.
        _blocked = blocked_cols_for_request(_user, table_id)
        if _blocked:
            fields = [f for f in fields if f["field_key"] not in _blocked]
        # Select options ({id,value}) so coerce.coerceSelect can match by name → id.
        ids = [f["id"] for f in fields]
        opts = {fid: [{"id": o[0], "value": o[1]} for o in rows]          # T1486
                for fid, rows in select_options_many(cur, ids).items()}
        for f in fields:
            f["select_options"] = opts.get(f["id"], [])
        # T2626: where a link points. A link to this same table may name a row the
        # file itself brings in (a part and its assembly), told by the primary field.
        links = link_meta_many(cur, ids)
        for f in fields:
            if f["id"] in links:
                f["link_row_table_id"] = links[f["id"]][0]
        # T1741: the two DATE display options travel with the field. Without
        # them the importer cannot tell a date-only column from one carrying a
        # time (so it would drop the time), and cannot read "01.02.2026" the way
        # the person already declared when they made the column -- it would be
        # left guessing at exactly the value the audit found it guessing at.
        # field_opts is the canonical reader (one query per storage table) and
        # returns nothing for a non-date field, so `fid in` doubles as the test.
        _dopts = _date_field_opts([(f["id"], f["type"]) for f in fields])
        for f in fields:
            o = _dopts.get(f["id"])
            if o:
                f["date_format"] = o["date_format"]
                f["date_include_time"] = o["date_include_time"]
        return JSONResponse({"table_id": table_id, "fields": fields})
    except HTTPException:
        raise
    except Exception as exc:
        print(f"[T2426] import schema failed: {exc!r}")   # the SQL error stays in the log
        raise HTTPException(502, "Failed to load import schema")
    finally:
        conn.close()


_MAX_SNAPSHOT_FIELDS = 500


def _key_col(key_fid):
    """'field_7' for a key column named as 7, '7' or 'field_7'; '' when none."""
    text = str(key_fid or "").removesuffix("\n")
    start = len(text)
    while start and text[start - 1].isdecimal():
        start -= 1
    return "field_%s" % text[start:] if start < len(text) else ""


def blocked_key_cols(current, pageId, widgetId, tid):
    """Columns this caller may not name as an import key: hidden in the widget
    (visibleTo), hidden for the role (roleAccess) or read-only for it (editRoles).
    Rules that will not read REFUSE (503), as in _reject_hidden_write (T1422)."""
    try:
        return (hidden_cols_for_request(current, pageId, widgetId)
                | blocked_cols_for_request(current, tid)
                | edit_blocked_cols_for_request(current, tid))
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('router_import_presets.blocked_key_cols', tid=tid, page=pageId, widget=widgetId)


@router.post("/api/import-presets/tables/{table_id}/match")
def match_rows(table_id: int, body: dict, pageId: str = None, widgetId: str = None,
               recordTableId: str = None,
               _user=Depends(get_current_user)):
    """T2433: which rows of a file already exist, asked BEFORE anything is
    written. body: {keyFieldId, mode, ignoreCase, keys: [...], rowNumbers?: [...],
    snapshotFields?: [titles]} -> {rows: [row id | null, ...], before?: {id:
    {title: value}}}. Read-only. A route of its own and not a dry-run flag on
    bulk-create: a server that does not know the flag would INSERT the rows.

    Gates are bulk-create's own, in its order, so nobody can ask about a table,
    a field or a row they could not import into."""
    tid = int(table_id)
    require_table_in_tenant(tid, _user["tenant_id"])
    _require_write_table(_user, tid, pageId, widgetId, recordTableId)
    _require_widget_access(_user, pageId, widgetId)
    kind, w = resolve_op_context(_user, pageId, widgetId, record_table_id=recordTableId)
    if (kind == "widget" and not widget_op_allowed(_user, w, "allowImport")) \
            or (kind == "record" and not record_op_allowed(_user, w, "allowImport")):   # T2455: a section header never grants Import
        raise HTTPException(403, "Your role is not allowed to import into this view")
    _require_offered(_user, pageId, widgetId, w, tid, [("allowImport", None)], recordTableId)   # T2706; no widget named = asked below
    if kind is None and not _bulk_create_open(_user, tid, upsert=True):
        # T2455 (R2-35): bulk-create's own rule (T2402 p3) was missing here -- with no
        # widget named there is no Import switch to read, and this route answered
        # with row ids and their current values.
        raise HTTPException(403, "Importing rows needs the widget it is done from")
    body = body or {}
    keys, numbers = body.get("keys"), body.get("rowNumbers")
    titles = body.get("snapshotFields") or []
    if not isinstance(keys, list) or not isinstance(titles, list):
        raise HTTPException(422, "keys and snapshotFields must be lists")
    _bulk_guard(_user, body, len(keys))          # T2455: the row cap of the import this asks about
    if len(titles) > _MAX_SNAPSHOT_FIELDS:
        raise HTTPException(422, f"At most {_MAX_SNAPSHOT_FIELDS} snapshot fields")
    key_fid = str(body.get("keyFieldId") or "").strip()
    mode = _imp.norm_mode(body.get("mode"), bool(key_fid))
    fold = body.get("ignoreCase") is True
    # T2455 (R2-35): the field gate runs BEFORE the lookup. preflight answers 422
    # with the key column's title, and with a value held by a row outside the
    # caller's boundary -- for a column the role may not see that was an oracle.
    _reject_hidden_write(_user, pageId, widgetId, tid, [str(t) for t in titles])
    if _key_col(key_fid) in blocked_key_cols(_user, pageId, widgetId, tid):
        raise HTTPException(403, "No access to one or more fields")
    fld, found, values = _imp.preflight(tid, key_fid, _user, values=keys, fold=fold,
                                        numbers=numbers if isinstance(numbers, list) else None)
    _reject_hidden_write(_user, pageId, widgetId, tid, [fld.get("title")])
    if mode != "create":
        amb = _imp.ambiguity(found, fld.get("title"))
        if amb:
            raise HTTPException(422, amb)
    ids = _imp.matched_ids(fld, found, values, fold)
    out = {"rows": ids}
    if titles and mode != "create":
        out["before"] = _imp.snapshot(tid, ids, [str(t) for t in titles], _user)
    return JSONResponse(out)


@router.post("/api/import-presets/tables/{table_id}")
def create_preset(table_id: int, body: dict, _user=Depends(get_current_user)):
    """Save a new mapping preset for one table (designer-gated). Structural
    validation -> 422. Server assigns id + created_at; appends to the table's
    list (insert-only — 'edit' is delete + re-save in S2). Returns the created
    preset. Config class — NOT audited."""
    _require_design(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    try:
        cleaned = _norm_preset_input(body or {})
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    with config_write_lock(_presets_path(_user["tenant_id"], table_id)):   # T2513: two saves, two presets
        presets = _load_presets(_user["tenant_id"], table_id)
        if len(presets) >= _MAX_PRESETS:
            raise HTTPException(422, f"Too many presets for this table (max {_MAX_PRESETS})")

        cleaned["id"] = uuid.uuid4().hex[:12]
        cleaned["created_at"] = datetime.now(timezone.utc).isoformat()
        presets.append(cleaned)
        _write_presets(_user["tenant_id"], table_id, presets)
    return JSONResponse(cleaned, status_code=201)


@router.delete("/api/import-presets/tables/{table_id}/{preset_id}")
def delete_preset(table_id: int, preset_id: str, _user=Depends(get_current_user)):
    """Delete one preset by id (designer-gated). Idempotent-ish: a missing id is
    404. Returns {ok, presets} (the remaining list) so the client can refresh
    without a second round-trip. Config class — NOT audited."""
    _require_design(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    with config_write_lock(_presets_path(_user["tenant_id"], table_id)):   # T2513
        presets = _load_presets(_user["tenant_id"], table_id)
        remaining = [p for p in presets if p.get("id") != preset_id]
        if len(remaining) == len(presets):
            raise HTTPException(404, "Preset not found")
        _write_presets(_user["tenant_id"], table_id, remaining)
    return JSONResponse({"ok": True, "presets": remaining})
