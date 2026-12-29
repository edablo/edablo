# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawdata.py — E12 Raw Data browser + schema editor
# Prefix: /api/raw
# S0: GET /api/raw/tables, GET /api/raw/tables/{table_id}/schema  (owner-only, read-only)
# S1: field CRUD  (GET/POST/PATCH/DELETE /api/raw/tables/{table_id}/fields/{?field_id})
#     — mutations via Baserow REST + admin JWT (_br_j), Baserow 400 -> 422,
#       schema-cache invalidation, panel.schema_audit entries (fail-open)
# S2+: formula AI assist  (POST /api/ai/formula-assist)
# S3+: table CRUD  (POST/PATCH/DELETE /api/raw/tables/{table_id})
# S4:  per-tenant role grants (GET/PUT /api/raw/settings; tenant_settings.py)
#      — HISTORICAL. The endpoints went first, then T1151 moved both gates onto
#        the `designer` capability, then T1568 removed the role lists themselves.
#        Today: browse = owner or designer (rawdata_common._require_raw_browse);
#        schema edit = the same bar (_require_schema_edit), destructive deletes
#        included since T1151 -- they are no longer owner-only, and what keeps
#        them recoverable is the snapshot / trash interlock at the call site.
#      Enforcement always uses the REAL role (View-As ignored, E4 semantics).

import asyncio
import json
import logging
import os
import threading
from datetime import datetime, timezone, timedelta
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from .atomic_json import write_json_atomic   # T2443
from .deps import get_current_user
from .schema_lookup import link_meta_many, select_options_many   # T1486 / T2626
from .date_display import field_opts as _date_field_opts   # T1741: date options travel with the field
from .pg import pg_connect
from .row_access import require_row_access   # T2371
from .scoped_cache import ScopedTTLCache   # T2448 p5
from .row_scope import row_scope_ids
from .tenant_context import tenant_app_id, require_table_in_tenant, require_table_for_schema_edit, hidden_table_ids   # T723 S0
from .tenant_ids import number_or_none   # T2513
from .tenant_manager import tenant_app_ids, tenant_max_databases  # T38: multi-base table listing + limit
from .permissions import blocked_cols_for_request
from .tenant_paths import sidebar_config_dir
from .baserow_admin import _br_j
from .formula_eval import eval_formula
from .observability.swallow import swallow   # T2694

from .rawdata_common import (   # noqa: F401 -- shared guards/cache/audit (T81-S1)
    _num, _require_raw_browse, _require_schema_edit,
    _require_field_in_table, invalidate_schema_cache, _schema_audit,
)

_log = logging.getLogger(__name__)
router = APIRouter()


# ── Database identity (header label) ────────────────────────────

@router.get("/api/raw/database")
def get_raw_database(_user=Depends(get_current_user)):
    """Return the caller's tenant Baserow databases for the Raw Data left-panel
    header. Browse-gated (S4). Names live in core_application (Django multi-table
    inheritance -- database_database only holds application_ptr_id).

    T38-S3: a tenant may own several bases (primary + extras). Backward-compatible
    shape -- the top level still carries the PRIMARY base's {id, name} (the current
    header reads d.name), and a new `bases` array lists every base, primary first,
    for the multi-base grouping the front adds in S4. A single-base tenant gets a
    one-entry `bases` == the primary, so the header is unchanged (zero regression)."""
    _require_raw_browse(_user)
    app_ids = tenant_app_ids(_user["tenant_id"])
    if not app_ids:
        return JSONResponse(None)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, name FROM core_application WHERE id = ANY(%s)", (app_ids,))
        names = {r[0]: r[1] for r in cur.fetchall()}
        bases = [{"id": aid, "name": names.get(aid) or f"Database {aid}"}
                 for aid in app_ids]
        primary = bases[0]
        return JSONResponse({"id": primary["id"], "name": primary["name"],
                             "bases": bases,
                             # T38-S5: the per-tenant base allowance drives the
                             # owner "Add database" affordance (shown when > 1).
                             "max_databases": tenant_max_databases(_user["tenant_id"])})
    except Exception as exc:
        _fail("load database", exc)
    finally:
        conn.close()


# ── S0: list tenant tables ──────────────────────────────────────


def _table_order_path(tenant_id):
    """Path to the per-tenant custom table-order config (untracked, like page_configs)."""
    d = sidebar_config_dir(tenant_id)
    return os.path.join(d, "raw_table_order.json")


def _load_table_order(tenant_id):
    """Return list[int] of table IDs in saved order. Empty list if not set."""
    try:
        with open(_table_order_path(tenant_id), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list):
            return [int(x) for x in data if isinstance(x, (int, float))]
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError):
        pass
    return []


def _fail(what, exc):
    """T2408: a database or file error goes to the log, not to the browser (the
    raw text named schemas, paths and SQL). A refusal raised on purpose passes."""
    if isinstance(exc, HTTPException):
        raise exc
    _log.warning("[raw] failed to %s: %s", what, exc)
    raise HTTPException(502, "Failed to %s. Try again; if it keeps failing, tell your administrator." % what)


def _save_table_order(tenant_id, order):
    """Atomic write of table-order list to disk."""
    write_json_atomic(_table_order_path(tenant_id), order, ensure_ascii=False)


def _apply_order(tables, order):
    """Sort tables by custom order: known IDs first (in saved order), unknowns appended."""
    id_to_table = {t["id"]: t for t in tables}
    result = [id_to_table[i] for i in order if i in id_to_table]
    known = set(order)
    for t in tables:
        if t["id"] not in known:
            result.append(t)
    return result

@router.get("/api/raw/tables")
def list_raw_tables(_user=Depends(get_current_user)):
    """List all non-trashed tables across the caller's tenant Baserow bases.
    Browse-gated (owner or designer). Returns
    [{id, name, order, base_id, base_label}] -- T38-S3 tags each table with its
    base (base_label = core_application.name) so Raw Data can group by base. A
    single-base tenant (the default) gets one base_id and a flat list as before.
    Sorted primary-base-first, then by display order; saved custom order applies."""
    _require_raw_browse(_user)
    app_ids = tenant_app_ids(_user["tenant_id"])
    if not app_ids:
        return JSONResponse([])
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT t.id, t.name, t."order", t.database_id, a.name
            FROM database_table t
            JOIN core_application a ON a.id = t.database_id
            WHERE t.database_id = ANY(%s) AND t.trashed = false
            ORDER BY t.database_id, t."order" ASC
        """, (app_ids,))
        rows = cur.fetchall()
        order_idx = {aid: i for i, aid in enumerate(app_ids)}
        tables = [{"id": r[0], "name": r[1], "order": _num(r[2]),
                   "base_id": r[3], "base_label": r[4]} for r in rows]
        # stable sort -> primary base first; within-base order ("order") preserved
        tables.sort(key=lambda t: order_idx.get(t["base_id"], len(order_idx)))
        # T54-S2a: the tenant identity table (users) is a system table -- never
        # listed in Raw Data (password hashes must not surface in the browser).
        # It lives in the PRIMARY base; extra bases never carry a users table.
        # T723 S0: plus the management tenant's private control-plane tables.
        _hidden = hidden_table_ids(_user["tenant_id"])
        tables = [t for t in tables if t["id"] not in _hidden]
        # T977: panel-internal fixture tables (the smoke-test table) are ours,
        # not the client's -- never listed here either. No opt-in on this
        # endpoint: nothing machine-facing resolves tables through Raw Data.
        from .tenant_manager import is_internal_table_name
        tables = [t for t in tables if not is_internal_table_name(t["name"])]
        saved_order = _load_table_order(_user["tenant_id"])
        if saved_order:
            tables = _apply_order(tables, saved_order)
        return JSONResponse(tables)
    except Exception as exc:
        _fail("list tables", exc)
    finally:
        conn.close()


@router.get("/api/raw/table-order")
def get_table_order(_user=Depends(get_current_user)):
    """Return the saved custom table order [{id}] for this tenant.
    Browse-gated. Empty list = no custom order set."""
    _require_raw_browse(_user)
    return JSONResponse({"order": _load_table_order(_user["tenant_id"])})


@router.post("/api/raw/table-order")
def save_table_order(body: dict, _user=Depends(get_current_user)):
    """Persist a custom table order. Owner-only. Body: {order: [id, ...]}."""
    _require_schema_edit(_user)
    raw = body.get("order")
    if not isinstance(raw, list):
        raise HTTPException(422, {"code": 'order_must_be_list', "params": {"message": 'order must be a list of table IDs'}})
    order = [n for n in map(number_or_none, raw) if n is not None]   # T2513: NaN and Infinity are floats too
    try:
        _save_table_order(_user["tenant_id"], order)
    except OSError as exc:
        _fail("save order", exc)
    return JSONResponse({"order": order})


# ── S0: full field schema for one table ─────────────────────────

# T11: normalise the six type-specific default columns from the LEFT JOINs
# in get_table_schema into a single default_value object (or None when the
# field type doesn't support defaults). T722: ONLY textfield — emailfield,
# urlfield and phonenumberfield have no text_default column of their own and
# Baserow never persisted one for them, so reporting a native default here was
# a phantom: the panel showed an empty default that could not be set. Their
# default now lives panel-side in field_meta (kind "text").
_TEXT_MODELS = frozenset({
    'textfield',
})
_DATE_MODELS = frozenset({'datefield',})

def _normalize_field_default(model, text_def, num_def, bool_def,
                             date_now, ss_def, ms_def):
    if model in _TEXT_MODELS:
        return {"kind": "text",   "value": text_def or ""}
    if model == 'numberfield':
        return {"kind": "number", "value": str(num_def) if num_def is not None else None}
    if model == 'booleanfield':
        return {"kind": "boolean","value": bool(bool_def)}
    if model in _DATE_MODELS:
        return {"kind": "date_now","value": bool(date_now)}
    if model == 'singleselectfield':
        return {"kind": "single_select", "value": ss_def}  # int ID or None
    if model == 'multipleselectfield':
        return {"kind": "multi_select",  "value": list(ms_def) if ms_def else []}
    return None  # type has no default-value support


@router.get("/api/raw/tables/{table_id}/schema")
def get_table_schema(table_id: int, _user=Depends(get_current_user)):
    """Return full field schema for table_id: fields + select options.
    Browse-gated (owner or designer). Tenant-guarded (404 if table
    not in caller's app)."""
    _require_raw_browse(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    conn = pg_connect()
    try:
        cur = conn.cursor()
        # Fields. database_field has NO 'type' column -- the field type lives
        # in django_content_type.model (same JOIN as router_baserow.get_table_data).
        # T11: LEFT JOINs on the six type-specific tables that carry default values,
        # so we can populate default_value without an extra HTTP call per field.
        cur.execute("""
            SELECT
              f.id, f.name, ct.model, f."primary", f."order", f.description,
              tf.text_default,
              nf.number_default,
              bf.boolean_default,
              df.date_default_now,
              ssf.single_select_default,
              msf.multiple_select_default,
              ff.formula_type,
              ff.array_formula_type
            FROM database_field f
            JOIN django_content_type ct ON ct.id = f.content_type_id
            LEFT JOIN database_textfield          tf  ON tf.field_ptr_id  = f.id
            LEFT JOIN database_numberfield        nf  ON nf.field_ptr_id  = f.id
            LEFT JOIN database_booleanfield       bf  ON bf.field_ptr_id  = f.id
            LEFT JOIN database_datefield          df  ON df.field_ptr_id  = f.id
            LEFT JOIN database_singleselectfield  ssf ON ssf.field_ptr_id = f.id
            LEFT JOIN database_multipleselectfield msf ON msf.field_ptr_id = f.id
            LEFT JOIN database_formulafield        ff  ON ff.field_ptr_id  = f.id
            WHERE f.table_id = %s AND f.trashed = false
            ORDER BY f."order" ASC
        """, (table_id,))
        fields = []
        field_ids = []
        for row in cur.fetchall():
            fid, fname, fmodel, is_primary, forder, fdesc, \
                text_def, num_def, bool_def, date_now, ss_def, ms_def, \
                f_formula_type, f_array_formula_type = row
            fields.append({
                "id":            fid,
                "field_key":     f"field_{fid}",
                "name":          fname,
                "type":          fmodel,
                "primary":       bool(is_primary),
                "order":         _num(forder),
                "description":   fdesc or "",
                "default_value": _normalize_field_default(
                    fmodel, text_def, num_def, bool_def, date_now, ss_def, ms_def
                ),
                # T148: effective scalar result type of a computed field
                # (formula/lookup/rollup/count), so the rollup smart-picker can
                # offer numeric aggregations (sum/avg/min/max) on e.g. a number-
                # result formula instead of collapsing every computed target to
                # count-only. Baserow resolves this in database_formulafield:
                # formula_type is the result type; when it is 'array' (a lookup
                # returning many values) the element type lives in
                # array_formula_type. null for non-computed (plain) fields.
                "result_type": (
                    f_array_formula_type if f_formula_type == "array"
                    else f_formula_type
                ),
                "result_is_array": f_formula_type == "array",   # T709: a list cannot be joined or sorted by
            })
            field_ids.append(fid)

        # E18-S3: strip globally role-blocked fields for non-owner browse
        # grants. Raw Data is "truth mode" for VALUES/labels, but the field
        # security layer sits above it: name/type of a blocked field must not
        # leak here either. Owner: no-op.
        _blocked = blocked_cols_for_request(_user, table_id)
        if _blocked:
            fields = [f for f in fields if f["field_key"] not in _blocked]
            field_ids = [f["id"] for f in fields]

        # Select options (single_select + multiple_select)
        # T1486: the fourth element is why select_options_many returns one --
        # this payload carries the stored order to the client.
        options_map = {fid: [{"id": o[0], "value": o[1], "color": o[2], "order": _num(o[3])}
                             for o in rows]
                       for fid, rows in select_options_many(cur, field_ids).items()}

        # Merge options into fields
        for f in fields:
            f["select_options"] = options_map.get(f["id"], [])

        # T2626: where a link points -- the import modal reads it (rows of one file
        # that link to each other), as on the import-presets schema route.
        links = link_meta_many(cur, field_ids)
        for f in fields:
            if f["id"] in links:
                f["link_row_table_id"] = links[f["id"]][0]

        # T1741: date display options, for the same reason as the import schema
        # next door -- Raw Data hands THIS payload to the very same import modal,
        # so a gap here is the identical silent bug on the other route.
        _dopts = _date_field_opts([(f["id"], f["type"]) for f in fields])
        for f in fields:
            o = _dopts.get(f["id"])
            if o:
                f["date_format"] = o["date_format"]
                f["date_include_time"] = o["date_include_time"]

        return JSONResponse({"table_id": table_id, "fields": fields})
    except Exception as exc:
        _fail("load schema", exc)
    finally:
        conn.close()


# ════════════════════════════════════════════════════════════════
# T10 S3: single-row formula preview. Evaluate a (possibly unsaved) formula
# against ONE row's values for a live "what would this compute" preview in the
# field editor. Owner/schema-edit gated, tenant-guarded, never writes. Baserow
# stays the real engine — formula_eval is a SAFE subset approximation that flags
# anything it can't handle as "unsupported" instead of guessing.
# ════════════════════════════════════════════════════════════════

# (table_id, row_id) -> (ts, row_dict, row_label, {title: "field_<id>"}). Holds the
# FULL row; T2408: every reader strips its own blocked columns (_strip_blocked).
_PREVIEW_ROW_CACHE = ScopedTTLCache('rawdata_preview_row', 60.0, maxsize=500)   # T2448 p5: (table, row) -> (row, label, cols); bounded, locked
_PREVIEW_ROW_TTL = 60.0


def _norm_preview_value(v, t, fdef):
    """Baserow REST value (user_field_names=true) -> python native for the
    preview evaluator. Numbers become floats (so '+' adds, not concatenates);
    selects/links/collaborators/files become labels / lists of labels."""
    if v is None:
        return None
    if t in ("number", "rating", "autonumber", "count", "duration"):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    if t == "boolean":
        return bool(v)
    if t == "single_select":
        return v.get("value") if isinstance(v, dict) else None
    if t == "multiple_select":
        return [o.get("value") for o in v] if isinstance(v, list) else []
    if t == "link_row":
        return [o.get("value") for o in v] if isinstance(v, list) else []
    if t == "multiple_collaborators":
        return [(o.get("name") or o.get("email")) for o in v] if isinstance(v, list) else []
    if t == "file":
        return [(o.get("visible_name") or o.get("name")) for o in v] if isinstance(v, list) else []
    if t in ("created_by", "last_modified_by"):
        return (v.get("name") or v.get("email")) if isinstance(v, dict) else v
    if t in ("date", "created_on", "last_modified"):
        return v
    if t == "lookup":
        if isinstance(v, list):
            return [(o.get("value") if isinstance(o, dict) else o) for o in v]
        return v
    if t in ("formula", "rollup"):
        if isinstance(v, list):
            return [(o.get("value") if isinstance(o, dict) else o) for o in v]
        ft = ((fdef or {}).get("formula_type") or "").lower()
        if ft == "number" or t == "rollup":
            try:
                return float(v)
            except (TypeError, ValueError):
                return v
        if ft == "boolean":
            return bool(v)
        return v
    return v if isinstance(v, str) else str(v)


def _preview_row(table_id, row_id):
    """Fetch + normalize ONE row (title -> python value) for formula preview.
    Returns (row_dict, row_label, resolved_row_id, cols) or (None, None, None, {});
    cols maps each title to its "field_<id>" and "__primary__" to the primary's.
    Cached briefly per (table_id, row_id) so live typing doesn't refetch."""
    now = time.time()
    if row_id is not None:
        hit = _PREVIEW_ROW_CACHE.get((table_id, row_id))
        if hit is not None:
            return hit[0], hit[1], row_id, hit[2]
    try:
        fields = _br_j(f"/api/database/fields/table/{table_id}/?limit=1000")
    except (HTTPException, OSError, ValueError):   # T1300: _br_j maps HTTPError to HTTPException; URLError/timeout are OSError
        return None, None, None, {}
    type_by_title, fdef_by_title, primary_title, cols = {}, {}, None, {}
    for f in (fields or []):
        nm = f.get("name")
        if nm is None:
            continue
        type_by_title[nm] = f.get("type")
        fdef_by_title[nm] = f
        cols[nm] = "field_%s" % f.get("id")
        if f.get("primary"):
            primary_title = nm
            cols["__primary__"] = cols[nm]
    raw = None
    try:
        if row_id is not None:
            raw = _br_j(f"/api/database/rows/table/{table_id}/{row_id}/?user_field_names=true")
        else:
            page = _br_j(f"/api/database/rows/table/{table_id}/?user_field_names=true&size=1")
            results = (page or {}).get("results") or []
            if results:
                raw = results[0]
                row_id = raw.get("id")
    except Exception:
        raw = None
    if not raw:
        return None, None, None, {}
    row = {title: _norm_preview_value(raw.get(title), t, fdef_by_title.get(title))
           for title, t in type_by_title.items()}
    row_label = None
    if primary_title is not None:
        pv = row.get(primary_title)
        if isinstance(pv, list):
            row_label = ", ".join(str(x) for x in pv)
        elif pv is not None:
            row_label = str(pv)
    if row_id is not None:
        _PREVIEW_ROW_CACHE.put((table_id, row_id), (row, row_label, cols))
    return row, row_label, row_id, cols


def _strip_blocked(row, row_label, cols, blocked):
    """T2408: the row as THIS caller may read it -- a column their role may not
    see is absent (field('Hidden') then evaluates like an unknown field), and so
    is the row label when it comes from a hidden primary."""
    if not blocked:
        return row, row_label
    keep = {t: v for t, v in row.items() if cols.get(t) not in blocked}
    return keep, (None if cols.get("__primary__") in blocked else row_label)


@router.post("/api/raw/tables/{table_id}/formula-preview")
def formula_preview(table_id: int, body: dict, _user=Depends(get_current_user)):
    """Evaluate body['formula'] against one row (body['rowId'] or an example row
    when omitted) and return {value, error, unsupported, rowId, rowLabel}."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    formula = str(body.get("formula") or "").strip()
    rid = body.get("rowId")
    try:
        rid = int(rid) if rid is not None else None
    except (TypeError, ValueError):
        rid = None
    # T2371: a row rule on the caller's role holds here too, for the row they name and
    # for the example row picked when they name none. Since T2416 a designer is judged
    # as the owner by the row gates (gate_roles), so only a non-builder is narrowed.
    if rid is not None:
        require_row_access(_user, table_id, [rid])
    else:
        mine = row_scope_ids(table_id, _user)
        if mine is not None:
            rid = min(mine, default=0)      # 0 = no such row -> "No row available"
    row, row_label, resolved_id, cols = _preview_row(table_id, rid)
    if row is not None:
        row, row_label = _strip_blocked(row, row_label, cols,
                                        blocked_cols_for_request(_user, table_id))
    if row is None:
        return {"value": None, "error": "No row available to preview on",
                "unsupported": False, "rowId": None, "rowLabel": None}
    value, error, unsupported = eval_formula(formula, row)
    return {"value": value, "error": error, "unsupported": unsupported,
            "rowId": resolved_id, "rowLabel": row_label}


# GET /api/raw/tables/{table_id}/preview-rows — REMOVED (T81b). It capped the
# picker at 100 rows and, because it built the label from the SAME
# float()-normalized value formula-eval needs (_norm_preview_value), rendered
# whole numbers as "1.0"/"2.0"/etc. The frontend row picker now reuses
# components/RowPickerPopover.jsx (same one the webhook test-call button
# uses): it lists id+primary via the existing /api/baserow/tables/{id}/data proxy
# (uncapped, raw Baserow-formatted value — no float round-trip), so no
# rawdata-specific endpoint is needed for this anymore.


# ════════════════════════════════════════════════════════════════
# S3: table CRUD (create / rename / delete)
# Owner-only, tenant-guarded. Baserow stays the write engine (admin JWT) so a
# table is created/renamed/dropped with all its fields, link junctions and
# trash handling intact. Delete is DESTRUCTIVE — it is gated behind a recent
# (48 h) data snapshot and the 2-step type-the-name confirm lives in the
# frontend modal.
# ════════════════════════════════════════════════════════════════

_SNAPSHOT_WINDOW_HOURS = 48


def _recent_snapshot_exists(tenant_id, hours: int = _SNAPSHOT_WINDOW_HOURS) -> bool:
    """True if the tenant has a 'ready' snapshot created within `hours`. This is
    the data-loss gate for table delete. Reuses snapshot_manager.list_snapshots
    (single source of snapshot truth) and compares timestamps. Fail-closed: if
    the registry can't be read we have no proof of a backup, so block the
    delete (return False)."""
    try:
        from .snapshot_manager import list_snapshots
        snaps = list_snapshots(tenant_id)
    except Exception:
        return False
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    for s in snaps:
        if s.get("status") != "ready":
            continue
        ca = s.get("created_at")
        if not ca:
            continue
        try:
            dt = datetime.fromisoformat(ca)
        except Exception:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt >= cutoff:
            return True
    return False


def _table_name_taken(tenant_id, name: str, exclude_id=None):
    """T1908: the name of an existing table in ANY of the tenant's bases that
    equals `name` ignoring case and surrounding whitespace, else None. A UX
    guard, not an identity rule -- tables are addressed by Baserow id, but two
    'Clients' read the same in link pickers and the sidebar. The hidden
    identity table and panel-internal fixtures are skipped: a name the owner
    cannot see must not be reported as taken."""
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        return None
    want = name.strip().casefold()
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT t.id, t.name FROM database_table t
            WHERE t.database_id = ANY(%s) AND t.trashed = false
        """, (app_ids,))
        rows = cur.fetchall()
    finally:
        conn.close()
    from .tenant_manager import tenant_identity_table_id, is_internal_table_name
    users_tid = tenant_identity_table_id(tenant_id)
    for tid, tname in rows:
        if tid == exclude_id or tid == users_tid or is_internal_table_name(tname or ""):
            continue
        if (tname or "").strip().casefold() == want:
            return tname
    return None


def _refuse_taken_table_name(tenant_id, name: str, exclude_id=None):
    taken = _table_name_taken(tenant_id, name, exclude_id)
    if taken is not None:
        raise HTTPException(409, {"code": "table_name_taken", "params": {
            "name": taken,
            "message": f'A table named "{taken}" already exists. Choose a different name.'}})


def _born_owner_only(user, table_id):
    """T2060: write the owner-only entry for a table this route just made; on a
    failed write drop the table and refuse (503), never leave it open."""
    from .table_access import born_owner_only
    if table_id is None:
        raise HTTPException(502, "Baserow did not return the new table id")
    try:
        born_owner_only(user["tenant_id"], int(table_id), lambda: _br_j(
            f"/api/database/tables/{int(table_id)}/", method="DELETE"),
            actor=(user.get("session") or {}).get("login"))
    except Exception as e:
        raise HTTPException(503, "The table could not be restricted to the owner, so it "
                                 "was not created: %s" % type(e).__name__) from e
    invalidate_schema_cache(int(table_id))


@router.post("/api/raw/tables")
def create_raw_table(body: dict, _user=Depends(get_current_user)):
    """Create a table in the caller's tenant Baserow app via Baserow REST
    (admin JWT — static tokens lack schema perms). Schema-edit gated (S4).
    Baserow seeds the table with its default fields/rows and validates the
    name; a 400 surfaces as 422."""
    _require_schema_edit(_user)
    from .pat_inverse_guard import guard_table_create
    guard_table_create(_user, body)   # T2456: exactly the approved payload, once; T2147 (S-20): a PAT only while applying a proposal that creates a table
    name = (body or {}).get("name")
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(422, {"code": 'table_name_required', "params": {"message": 'Table name is required'}})
    name = name.strip()
    # T38-S5: optional target base — the owner may create the table in ANY base
    # they own (primary or an extra). Validate membership; default to primary.
    target = (body or {}).get("app_id")
    if target is not None:
        try:
            target = int(target)
        except (TypeError, ValueError):
            raise HTTPException(422, {"code": 'invalid_target_database', "params": {"message": 'Invalid target database'}})
        if target not in tenant_app_ids(_user["tenant_id"]):
            raise HTTPException(403, "That database does not belong to this tenant")
        app_id = target
    else:
        app_id = tenant_app_id(_user["tenant_id"])
    if app_id is None:
        raise HTTPException(400, "No application bound to this tenant")
    _refuse_taken_table_name(_user["tenant_id"], name)
    field_names = _initial_field_names((body or {}).get("fields"))
    br_body = {"name": name}
    if field_names:
        # T2440: "New table -> From file". Baserow builds the table from initial
        # data: with first_row_header the single row becomes the field names
        # (all text, the first one primary) and NO rows are added -- so the
        # table is born with exactly the file's columns instead of Baserow's
        # Name/Notes/Active and two empty rows. Types are set by the importer
        # afterwards through PATCH .../fields/{id}, on an empty table.
        br_body.update({"data": [field_names], "first_row_header": True})
    created = _br_j(f"/api/database/tables/database/{app_id}/", method="POST",
                    body=br_body, raise_400_as_422=True, timeout=120)
    _born_owner_only(_user, created.get("id"))   # T2060: new table = owner only
    from .proposal_run import note_table
    note_table(_user, created, lambda: _br_j(f"/api/database/tables/{int(created['id'])}/", method="DELETE"))   # T2676
    if field_names:
        created["fields"] = _br_j(f"/api/database/fields/table/{int(created['id'])}/")
    _schema_audit("create_table", created.get("id"), None,
                  {"name": name, "table": created}, _user)
    return JSONResponse(created)


_INITIAL_FIELDS_MAX = 200


def _initial_field_names(raw):
    """T2440: validate the optional `fields` of POST /api/raw/tables -- a list of
    distinct, non-empty names (<= 255 chars, case-insensitively unique, at most
    _INITIAL_FIELDS_MAX). None/absent = the classic empty table. A bad list is a
    422 naming the problem, never a table with a silently renamed column."""
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise HTTPException(422, {"code": "table_fields_invalid", "params": {
            "message": "fields must be a non-empty list of field names"}})
    if len(raw) > _INITIAL_FIELDS_MAX:
        raise HTTPException(422, {"code": "table_fields_too_many", "params": {
            "message": f"A table can be created with at most {_INITIAL_FIELDS_MAX} fields at once"}})
    out, seen = [], set()
    for n in raw:
        if not isinstance(n, str) or not n.strip() or len(n.strip()) > 255:
            raise HTTPException(422, {"code": "table_field_name_invalid", "params": {
                "message": "Every field name must be 1-255 characters"}})
        k = n.strip().casefold()
        if k in seen or k in ("id", "order"):
            raise HTTPException(422, {"code": "table_field_name_taken", "params": {
                "name": n.strip(), "message": f'The field name "{n.strip()}" is used twice or reserved'}})
        seen.add(k)
        out.append(n.strip())
    return out


@router.patch("/api/raw/tables/{table_id}")
def rename_raw_table(table_id: int, body: dict, _user=Depends(get_current_user)):
    """Rename a table via Baserow REST. Schema-edit gated (S4); tenant-guarded;
    audits before/after name. (Field-ID keying means configs referencing this
    table's fields are unaffected by a table rename.)"""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"])   # T723 S0
    name = (body or {}).get("name")
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(422, {"code": 'table_name_required', "params": {"message": 'Table name is required'}})
    name = name.strip()
    _refuse_taken_table_name(_user["tenant_id"], name, exclude_id=table_id)
    before = _br_j(f"/api/database/tables/{table_id}/")
    after = _br_j(f"/api/database/tables/{table_id}/", method="PATCH",
                  body={"name": name}, raise_400_as_422=True)
    invalidate_schema_cache(table_id)
    _schema_audit("rename_table", table_id, None,
                  {"before": before.get("name"), "after": name}, _user)
    return JSONResponse(after)


@router.delete("/api/raw/tables/{table_id}")
def delete_raw_table(table_id: int, force: bool = False, _user=Depends(get_current_user)):
    """Delete a table — DESTRUCTIVE, no undo. D4 (2026-06-11) made this
    strictly owner-only; T1151 (the maintainer, 2026-08-26) superseded that and put it on
    the ordinary schema-edit bar, which is what the call below actually is --
    owner or designer. Gated behind a recent (48 h) data
    snapshot (409 otherwise) unless force=true is passed (owner explicitly
    overrides the safety gate). The frontend's type-the-name confirm always
    applies regardless of force. The full table object is snapshotted into the
    schema audit before deletion."""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"])   # T723 S0
    # T2095: a designer PAT reaches this route only to run a proposal's inverse.
    # A cookie session (owner/designer in Raw Data) is untouched; a token is
    # allowed here only as the undo of an applied proposal that created this
    # table -- a bare token call (incl. force=true) is refused BEFORE the
    # snapshot gate below can be skipped.
    def gate():
        if not _recent_snapshot_exists(_user["tenant_id"]):
            raise HTTPException(
                409,
                "Create a snapshot in Settings → Snapshots before deleting a table. "
                "No snapshot from the last 48 hours was found.",
            )
    from .pat_inverse_guard import guard_table_delete
    guard_table_delete(_user, table_id, force, gate)   # T2456: the seed condition is checked here; T2468: a token never sends force
    if not force:
        gate()
    # T2481 (GlitchTip #395): the tenant guard reads database_table without
    # `trashed`, so a table already in Baserow's trash passes it and Baserow
    # answers 404 -- a second delete is "already gone", not a 502.
    before = _br_j(f"/api/database/tables/{table_id}/", not_found="Table not found")
    _br_j(f"/api/database/tables/{table_id}/", method="DELETE", raise_400_as_422=True,
          not_found="Table not found")
    invalidate_schema_cache(table_id)
    _schema_audit("delete_table", table_id, None, {"table": before}, _user)
    return JSONResponse({"ok": True, "deleted": table_id})


def close_copy_when_done(user, job_id, original_id, step_s=2.0, for_s=6 * 3600):
    """T2694: a copy that ends after the request gets its owner-only entry then."""
    def follow():
        until = time.monotonic() + for_s
        while time.monotonic() < until:
            time.sleep(step_s)
            try:
                status = _br_j(f"/api/jobs/{job_id}/")
                state = status.get("state") or status.get("status", "")
                if state in ("failed", "error", "cancelled"):
                    return
                if state != "finished":
                    continue
                dup = status.get("duplicated_table") or status.get("duplicate_table") or {}
                _born_owner_only(user, dup.get("id"))
                _schema_audit("duplicate_table", dup.get("id"), None,
                              {"original_id": original_id, "name": dup.get("name", "")}, user)
                return
            except Exception:   # noqa: BLE001 -- one bad answer must not leave the copy open
                swallow("router_rawdata.close_copy_when_done", job_id=job_id)
    thread = threading.Thread(target=follow, name=f"table-copy-{job_id}", daemon=True)
    thread.start()
    return thread


@router.post("/api/raw/tables/{table_id}/duplicate")
async def duplicate_raw_table(table_id: int, _user=Depends(get_current_user)):
    """Duplicate a table (schema + all data) via Baserow REST. Baserow runs
    this as an async job; we poll server-side (max 60 s, 1 s intervals) and
    return {id, name, order} of the new table on success. Schema-edit gated
    (S4); tenant-guarded; audited.
    T2408: async, so the minute of waiting holds no worker thread; every
    blocking call (Baserow, PG, disk) runs in the threadpool."""
    _require_schema_edit(_user)
    await run_in_threadpool(require_table_for_schema_edit, table_id, _user["tenant_id"])   # T2512: + not the customer registry
    job = await run_in_threadpool(lambda: _br_j(f"/api/database/tables/{table_id}/duplicate/async/",
                                                method="POST", body={}, raise_400_as_422=True))
    job_id = job.get("id")
    if not job_id:
        raise HTTPException(502, "Baserow did not return a job id")
    for _ in range(60):
        await asyncio.sleep(1)
        try:
            status_data = await run_in_threadpool(_br_j, f"/api/jobs/{job_id}/")
        except Exception:
            close_copy_when_done(_user, job_id, table_id)   # T2694: the job goes on
            raise
        state = status_data.get("state") or status_data.get("status", "")
        if state == "finished":
            dup   = status_data.get("duplicated_table") or status_data.get("duplicate_table") or {}
            tid   = dup.get("id")
            await run_in_threadpool(_born_owner_only, _user, tid)   # T2060: a copy is born closed too
            name  = dup.get("name", "")
            order = dup.get("order")
            await run_in_threadpool(_schema_audit, "duplicate_table", tid, None,
                                    {"original_id": table_id, "name": name}, _user)
            return JSONResponse({"id": tid, "name": name, "order": _num(order)})
        if state in ("failed", "error"):
            err = status_data.get("human_readable_error") or "Duplicate job failed"
            raise HTTPException(502, f"Duplicate failed: {err}")
    close_copy_when_done(_user, job_id, table_id)
    raise HTTPException(504, "Duplicate timed out (> 60 s). A copy that is still being made "
                             "is visible to the owner only.")


# -- T81-S1: mount the split sub-routers ------------------------------------
# Field CRUD + conditional rollups -> router_rawdata_fields; per-tenant saved
# views -> router_rawdata_views; dependency lookups -> router_rawdata_deps.
# main.py still mounts ONLY this router -- the includes below keep the public
# /api/raw surface identical to the pre-split monolith.
from .router_rawdata_fields import router as _fields_router   # noqa: E402
from .router_rawdata_views import router as _views_router     # noqa: E402
from .router_rawdata_deps import router as _deps_router       # noqa: E402
from .router_rawdata_convert import router as _convert_router  # noqa: E402  # T89: relational -> select
from .router_rawdata_usage import router as _usage_router      # noqa: E402  # T2101: field emptiness proof
router.include_router(_fields_router)
router.include_router(_views_router)
router.include_router(_deps_router)
router.include_router(_convert_router)
router.include_router(_usage_router)

# Backward-compat re-exports: scripts/test_raw_views.py (and any sibling)
# imports these names from router_rawdata; the implementations moved to
# router_rawdata_views in the T81-S1 split.
from .router_rawdata_views import (   # noqa: E402,F401
    _normalize_raw_views, _load_raw_views, _default_raw_views, _raw_views_path,
    _RAW_VIEWS_MAX_VIEWS, _RAW_VIEWS_MAX_BYTES,
)
