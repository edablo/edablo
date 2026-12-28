# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawdata_convert.py -- T89: convert link_row / lookup ->
# single/multiple select PRESERVING the displayed names.
#
# Why a separate, server-authoritative endpoint (NOT the update_raw_field
# passthrough): Baserow's own type converter CLEARS relational fields on any
# conversion (verified live on 2.2.2 during T79 -- link_row -> select 0/3 even
# with correct options, link/lookup -> text yields NULL/''). The displayed name
# lives ONLY in the junction JOIN to the target table (link_row) or in the
# materialized JSONB array (lookup); the converter never renders it. So we do
# the migration ourselves, around the converter:
#   1. capture the per-row displayed values (junction JOIN / JSONB array),
#   2. PATCH the field to the select type WITH the derived options
#      (Baserow wipes the cells -- expected),
#   3. programmatically write the options back into every cell.
#
# Single vs multiple: a cell holding >1 value cannot fit a single_select ->
# single is refused with 422 suggesting multiple_select (per-cell values are
# deduped first, so two links displaying the same name still count as one).
#
# Safety (S4): the relation is DESTROYED by the conversion (a select cannot be
# turned back into links), so three nets stack up, all anchored BEFORE any
# mutation:
#   - an automatic tenant snapshot (reuse Snapshots/Recovery; fail-closed --
#     no snapshot, no conversion), browsable from Settings -> Snapshots;
#   - the full {row_id: [labels]} capture in the schema audit
#     ('convert_relational_to_select'), enough to hand-rebuild the cells;
#   - Baserow's own action log: the caller's X-Edablo-Session tags the field
#     PATCH *and* every repopulation batch with ONE ClientSessionId +
#     ClientUndoRedoActionGroupId, so the whole conversion is a single native
#     undo step. One undo restores the link_row/lookup field including its
#     data (Baserow backs the relation/column up on update_field); the
#     frontend registers the step on the global stack (registerSchemaUndo),
#     and a mid-repopulation crash triggers the same native undo server-side,
#     so the field is never left half-converted. Cap-check (200 distinct)
#     also happens before any mutation.
#
# Guards mirror the rest of /api/raw: schema-edit gate (the passthrough type
# change can already destroy a relation, so this is the same power level),
# tenant guard, field-in-table 404, role-blocked-field 404 (no existence leak).

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse

from . import public_errors as _pe, snapshot_manager as sm
from .row_access import require_row_access, visible_ids   # T1953 reach + T2371 row rule
from .deps import get_current_user
from .pg import pg_connect
from . import sql_ident as _sid
from .tenant_context import require_table_in_tenant, require_table_for_schema_edit
from .tenant_ids import body_id, limit_view_id   # T2512
from .permissions import blocked_cols_for_request, is_record_widget_accessible
from .baserow_admin import _br_j, set_undo_session, br_schema_undo_redo, sanitize_session_id
from .rawdata_common import (
    _require_schema_edit, _require_field_in_table, invalidate_schema_cache,
    _schema_audit,
)
from .router_rawdata_fields import (
    _link_relation_meta, _SELECT_OPTION_COLORS, _DISTINCT_VALUES_CAP,
)
# T89 follow-up: the cross-table dependant closure moved to dependencies.py so
# the "Show dependencies" modal surfaces the SAME set this module blocks on.
# Original private alias kept -- all guard call sites unchanged.
from .dependencies import cross_table_dependants as _cross_table_dependants

router = APIRouter()


def _actor(current):
    """Snapshot label attribution (same shape as router_snapshot/_recovery)."""
    try:
        u = (current or {}).get("user") or {}
        return (u.get("username") or u.get("email") or u.get("name")
                or ((current or {}).get("session") or {}).get("login") or "")
    except Exception:
        return ""


# Lookup element types whose JSONB `value` renders as a stable scalar label.
# Anything else (single_file, nested arrays, ...) has no sensible option text
# -> the field is reported as non-convertible instead of guessing.
_LOOKUP_CONVERTIBLE_ELEMENTS = {
    'text', 'char', 'long_text', 'url', 'email', 'phone_number',
    'number', 'boolean', 'date', 'duration', 'rating', 'single_select',
}


def _relational_kind(fdef: dict):
    """('link_row' | 'lookup', None) when this converter applies, else
    (None, human-readable reason). Plain scalars go through the T79 path in
    update_raw_field; array-result *formula* fields stay out of scope."""
    t = fdef.get("type")
    if t == "link_row":
        return "link_row", None
    if t == "lookup":
        aft = fdef.get("array_formula_type")
        if aft in _LOOKUP_CONVERTIBLE_ELEMENTS:
            return "lookup", None
        return None, f"A lookup of '{aft}' values cannot be turned into select options"
    return None, "Only linked-record and lookup fields use this conversion"


def _element_label(v):
    """Displayable label of one lookup array element (the JSONB `value`).
    Strings are trimmed; numbers drop a trailing .0 (JSON int stays int);
    booleans mirror PG ::text ('true'/'false' -- same as the T79 scalar match
    text); a dict recurses once into its own `value` (single_select lookups
    store {id, value, color}). None / empty -> None (skipped)."""
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        return s or None
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        s = str(v)
        return s[:-2] if s.endswith('.0') else s
    if isinstance(v, dict):
        return _element_label(v.get('value'))
    return None


def _link_values_per_row(cur, table_id: int, field_id: int, fdef: dict, current):
    """{source_row_id: [display labels]} for every non-trashed source row with
    >=1 link. Labels mirror the grid's chip text exactly: the T22 display
    column (field_meta displayFieldId or the target's primary) rendered as
    str(value), falsy/whitespace-only -> "Unnamed row" -- what you see in the
    cell is what the option will say. Per-cell order = junction id ASC (the
    chip order); per-cell duplicates (two rows displaying the same name)
    collapse to one label."""
    # Late imports mirror get_table_data's own function-scope import style and
    # keep this module out of router_baserow's import graph.
    from .router_baserow import _link_display_col
    from .permissions import _field_meta_fields

    meta = _link_relation_meta(cur, table_id, field_id)
    if not meta:
        return {}
    rel_tbl, src_col, dst_col = meta
    rtid = fdef.get("link_row_table_id")
    if not rtid:
        return {}
    fm = _field_meta_fields(table_id, current.get("tenant_id")) or {}
    dcol, _ = _link_display_col(cur, int(rtid), field_id, fm)
    if dcol is None:
        raise HTTPException(422, {"code": 'link_no_display_field', "params": {"message": 'The linked table has no display field to take names from'}})
    cur.execute(
        f'SELECT r."{src_col}", t."{dcol}" '
        f'FROM "{rel_tbl}" r '
        f'JOIN "{_sid.tbl(table_id)}" s ON s.id = r."{src_col}" AND s.trashed = false '
        f'JOIN "{_sid.tbl(rtid)}" t ON t.id = r."{dst_col}" '
        f'ORDER BY r."{src_col}", r.id'
    )
    per_row, seen = {}, {}
    for src_id, raw in cur.fetchall():
        label = (str(raw).strip() if raw else "") or "Unnamed row"
        s = seen.setdefault(src_id, set())
        if label in s:
            continue
        s.add(label)
        per_row.setdefault(src_id, []).append(label)
    return per_row


def _lookup_values_per_row(cur, table_id: int, field_id: int):
    """{row_id: [labels]} from a lookup field's materialized JSONB column
    ([{"id": linked_row_id, "value": <looked-up>}, ...]). Non-trashed rows
    only; empty/None elements skipped; per-cell duplicates collapse."""
    col = _sid.col(field_id)
    per_row = {}
    cur.execute(
        f'SELECT id, "{col}" FROM "{_sid.tbl(table_id)}" '
        f'WHERE trashed = false AND "{col}" IS NOT NULL'
    )
    for rid, arr in cur.fetchall():
        if isinstance(arr, str):
            try:
                arr = json.loads(arr)
            except Exception:
                continue
        if not isinstance(arr, list):
            continue
        labels, seen = [], set()
        for el in arr:
            v = el.get("value") if isinstance(el, dict) else el
            lab = _element_label(v)
            if lab is not None and lab not in seen:
                seen.add(lab)
                labels.append(lab)
        if labels:
            per_row[rid] = labels
    return per_row


def _gather_values(table_id: int, field_id: int, fdef: dict, current):
    """(kind, {row_id: [labels]}) for a convertible relational field; 422 with
    the reason when the field is not convertible."""
    kind, reason = _relational_kind(fdef)
    if kind is None:
        raise HTTPException(422, reason)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        if kind == "link_row":
            per_row = _link_values_per_row(cur, table_id, field_id, fdef, current)
        else:
            per_row = _lookup_values_per_row(cur, table_id, field_id)
        return kind, per_row
    finally:
        conn.close()


def _distinct_labels(per_row: dict):
    """Sorted distinct labels across all cells (option order parity with the
    T79 distinct-values ORDER BY v ASC)."""
    return sorted({lab for labs in per_row.values() for lab in labs})


def _norm_supplied_options(raw):
    """Validate/normalize a client-edited option list [{value, color}]. Values
    are trimmed and deduped (a duplicate would break the value->option-id map);
    a missing color falls back to the palette cycle. Removing a value from the
    preview is allowed on purpose -- cells holding it end up EMPTY, the same
    contract as the T79 'direct' scalar path."""
    if not isinstance(raw, list):
        raise HTTPException(422, {"code": 'select_options_must_be_list', "params": {"message": 'select_options must be a list of {value, color}'}})
    out, seen = [], set()
    for o in raw:
        if not isinstance(o, dict):
            raise HTTPException(422, {"code": 'option_must_have_value', "params": {"message": 'Every option must be an object with a value'}})
        v = str(o.get("value") or "").strip()
        if not v:
            raise HTTPException(422, {"code": 'option_value_empty', "params": {"message": 'Every option needs a non-empty value'}})
        if v in seen:
            continue
        seen.add(v)
        out.append({"value": v,
                    "color": o.get("color") or _SELECT_OPTION_COLORS[len(out) % len(_SELECT_OPTION_COLORS)]})
    if len(out) > _DISTINCT_VALUES_CAP:
        raise HTTPException(422, f"More than {_DISTINCT_VALUES_CAP} options -- too many for a select field.")
    return out


# _cross_table_dependants moved to dependencies.py (T89 follow-up: shared with
# the "Show dependencies" modal) -- imported above under its original alias.


@router.get("/api/raw/tables/{table_id}/fields/{field_id}/relational-values")
def relational_distinct_values(table_id: int, field_id: int, _user=Depends(get_current_user)):
    """Preview the distinct DISPLAYED values of a link_row / lookup field, so
    FieldEditorModal can pre-fill an accurate, editable option list for the
    relational->select conversion (S0). Also reports multiCells (cells holding
    >1 value) so the UI can steer the single-vs-multiple decision, and rows
    (cells with any value at all). kind=None + reason when the field is not
    convertible. Schema-edit gated, tenant-guarded, role-blocked 404."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    fdef = _br_j(f"/api/database/fields/{field_id}/")
    kind, reason = _relational_kind(fdef)
    if kind is None:
        return JSONResponse({"values": [], "truncated": False, "cap": _DISTINCT_VALUES_CAP,
                             "kind": None, "reason": reason, "multiCells": 0, "rows": 0})
    _, per_row = _gather_values(table_id, field_id, fdef, _user)
    distinct = _distinct_labels(per_row)
    multi = sum(1 for labs in per_row.values() if len(labs) > 1)
    # S5: cross-table dependants make the conversion crash Baserow server-side
    # (see _cross_table_dependants) -- surface them in the preview so the modal
    # can explain and block BEFORE the user hits Save.
    blockers = _cross_table_dependants(field_id, table_id,
                                       (fdef.get("link_row_related_field_id"),))
    return JSONResponse({
        "values": distinct[:_DISTINCT_VALUES_CAP],
        "truncated": len(distinct) > _DISTINCT_VALUES_CAP,
        "cap": _DISTINCT_VALUES_CAP,
        "kind": kind,
        "multiCells": multi,
        "rows": len(per_row),
        "blockers": blockers,
    })


def _do_convert(table_id: int, field_id: int, body: dict, current, undo_session: str = None):
    """Core of the conversion (guards live in the endpoint so smoke scripts can
    drive this directly). Order is deliberately crash-safe:
    capture -> cap/single checks -> SNAPSHOT -> AUDIT ANCHOR -> field PATCH ->
    repopulate (a mid-repopulation failure rolls the whole step back through
    Baserow's native undo when the caller supplied a session)."""
    target = (body or {}).get("target_type")
    if target not in ("single_select", "multiple_select", "text", "long_text"):
        raise HTTPException(422, {"code": 'invalid_target_type', "params": {"message": "target_type must be 'single_select', 'multiple_select', 'text' or 'long_text'"}})
    _to_select = target in ("single_select", "multiple_select")

    before = _br_j(f"/api/database/fields/{field_id}/")
    kind, per_row = _gather_values(table_id, field_id, before, current)
    distinct = _distinct_labels(per_row)
    # S7: the distinct cap protects the OPTION LIST only -- a text target keeps
    # every value verbatim, so it converts regardless of cardinality.
    if _to_select and len(distinct) > _DISTINCT_VALUES_CAP:
        raise HTTPException(
            422, f"This field has more than {_DISTINCT_VALUES_CAP} distinct values -- "
                 f"too many to turn into select options.")

    multi_cells = sum(1 for labs in per_row.values() if len(labs) > 1)
    if target == "single_select" and multi_cells:
        raise HTTPException(422, {
            "error": "multi_value_cells",
            "message": f"{multi_cells} row(s) hold more than one value -- a single select "
                       f"cannot keep them. Convert to multiple select instead.",
            "multiCells": multi_cells,
            "suggest": "multiple_select",
        })

    # S5 gate: refuse while ANY live field in another table transitively reads
    # this relation -- Baserow's dependency rebuild crashes on such chains (see
    # _cross_table_dependants for the postmortem). Runs BEFORE the snapshot so
    # a refused conversion leaves no orphaned snapshot / audit anchor.
    blockers = _cross_table_dependants(field_id, table_id,
                                       (before.get("link_row_related_field_id"),))
    if blockers:
        _lst = "; ".join(f'"{b["name"]}" (table "{b["table"]}")' for b in blockers[:8])
        _more = "" if len(blockers) <= 8 else f" and {len(blockers) - 8} more"
        raise HTTPException(422, {
            "message": f"Cannot convert \"{before.get('name') or f'field {field_id}'}\": "
                       f"{len(blockers)} field(s) in other tables read this relation and "
                       f"Baserow cannot rebuild them during the conversion: {_lst}{_more}. "
                       f"Delete or repoint those fields first, then try again.",
            "error": "dependant_fields",
            "fields": blockers,
        })

    supplied = (body or {}).get("select_options")
    if not _to_select:
        # S7: link_row/lookup -> plain text keeps the displayed names verbatim
        # (multi-value cells join with ", "); no option list is involved.
        options = []
    elif supplied:
        options = _norm_supplied_options(supplied)
    else:
        options = [{"value": v, "color": _SELECT_OPTION_COLORS[i % len(_SELECT_OPTION_COLORS)]}
                   for i, v in enumerate(distinct)]

    # S4: rename/description ride the SAME field PATCH, so "rename + convert"
    # stays one request == one native undo group (a follow-up passthrough PATCH
    # would be a second undo step and could clobber the fresh select_options).
    patch_body = {"type": target, "select_options": options} if _to_select else {"type": target}
    _nm = (body or {}).get("name")
    if isinstance(_nm, str) and _nm.strip():
        patch_body["name"] = _nm.strip()
    _ds = (body or {}).get("description")
    if isinstance(_ds, str):
        patch_body["description"] = _ds.strip()

    # S4 safety anchor #1 -- automatic tenant snapshot BEFORE any mutation
    # (reuse Snapshots/Recovery: same registry, browsable read-only from
    # Settings -> Snapshots, junction tables included). Fail-closed: converting
    # without the net defeats its purpose, so a snapshot failure aborts with
    # nothing changed.
    try:
        snap = sm.create_snapshot(
            current.get("tenant_id"),
            'Auto: before converting "{}" to {}'.format(
                before.get("name") or f"field {field_id}",
                "select" if _to_select else "text"),
            _actor(current))
    except Exception as e:
        raise HTTPException(502, "Safety snapshot failed -- conversion aborted, nothing was changed: " + _pe.public_text(e, "the server could not make the snapshot", "router_rawdata_convert.snapshot"))
    snap_info = {"id": snap.get("id"), "schema": snap.get("schema_name"), "label": snap.get("label")}

    # S4 safety anchor #2: the full per-row capture goes into the schema audit,
    # so even a crash between the field PATCH and the repopulation leaves
    # everything needed to rebuild the cells (or the relation) by hand.
    _schema_audit("convert_relational_to_select", table_id, field_id, {
        "before": before,
        "target_type": target,
        "kind": kind,
        "options": options,
        "snapshot": snap_info,
        "values": {str(rid): labs for rid, labs in per_row.items()},
    }, current)

    try:
        after = _br_j(f"/api/database/fields/{field_id}/", method="PATCH",
                      body=patch_body,
                      raise_400_as_422=True)
    except HTTPException as exc:
        if exc.status_code >= 500:
            # S5 belt-and-braces: an unforeseen Baserow 500 must not leak its raw
            # Django HTML into the modal. The PATCH runs inside Baserow's own
            # transaction, so nothing was converted -- say so, keep the anchors.
            raise HTTPException(502,
                f"Baserow rejected the conversion with a server error -- nothing was "
                f"converted and the relation is intact (the safety snapshot "
                f"'{snap_info['label']}' was kept). This usually means another field "
                f"depends on this relation in a way Baserow cannot rebuild.")
        raise
    invalidate_schema_cache(table_id, field_id)
    # A link_row that stops being a link takes its reverse field on the target
    # table with it -- drop that table's schema caches too.
    if kind == "link_row" and before.get("link_row_table_id"):
        _rtid = int(before["link_row_table_id"])
        _rfid = before.get("link_row_related_field_id")
        invalidate_schema_cache(_rtid, int(_rfid) if _rfid else None)

    opt_id = {o.get("value"): o.get("id") for o in (after.get("select_options") or [])}
    items, filled, emptied = [], 0, 0
    for rid, labs in per_row.items():
        if not _to_select:
            # S7: text target -- the displayed names land verbatim, multi-value
            # cells joined with ", " (same order the relation displayed them).
            items.append({"id": rid, f"field_{field_id}": ", ".join(labs)})
            filled += 1
        elif target == "single_select":
            oid = opt_id.get(labs[0])
            if oid is None:
                emptied += 1            # option removed from the preview -> empty on purpose
                continue
            items.append({"id": rid, f"field_{field_id}": oid})
            filled += 1
        else:
            ids = [opt_id[lab] for lab in labs if lab in opt_id]
            if not ids:
                emptied += 1
                continue
            items.append({"id": rid, f"field_{field_id}": ids})
            filled += 1

    done = 0
    try:
        for i in range(0, len(items), 200):     # Baserow's per-request row cap
            _br_j(f"/api/database/rows/table/{table_id}/batch/", method="PATCH",
                  body={"items": items[i:i + 200]})
            done += len(items[i:i + 200])
    except HTTPException as exc:
        # S4: the field PATCH and every batch above share one native undo group
        # (session-tagged _br_j) -- one undo puts the relation back, so a
        # mid-repopulation failure never strands a half-converted field.
        rolled = False
        if undo_session:
            try:
                br_schema_undo_redo("undo", undo_session, table_id)
                invalidate_schema_cache(table_id, field_id)
                if kind == "link_row" and before.get("link_row_table_id"):
                    _rt = int(before["link_row_table_id"])
                    _rf = before.get("link_row_related_field_id")
                    invalidate_schema_cache(_rt, int(_rf) if _rf else None)
                rolled = True
            except Exception:
                rolled = False
        if rolled:
            raise HTTPException(502, f"Repopulation failed after {done}/{len(items)} rows: {exc.detail} "
                                     f"-- the conversion was rolled back and the relation restored "
                                     f"(safety snapshot kept).")
        raise HTTPException(502, f"Field converted but repopulation stopped after {done}/{len(items)} "
                                 f"rows: {exc.detail} -- the captured per-row values are in the schema "
                                 f"audit ('convert_relational_to_select') and the pre-conversion data "
                                 f"in snapshot '{snap_info['label']}'.")

    return {"field": after, "kind": kind, "rows": len(per_row),
            "filled": filled, "emptied": emptied, "options": len(opt_id),
            "snapshot": snap_info}


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/convert-relational-to-select")
def convert_relational_to_select(table_id: int, field_id: int, body: dict,
                                 _user=Depends(get_current_user),
                                 x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    """Server-authoritative link_row/lookup -> single/multiple select conversion
    (S1/S2): capture displayed values -> auto-snapshot (S4) -> create the select
    with derived (or client-edited) options -> repopulate every cell.
    DESTRUCTIVE on the relation (the link cannot be rebuilt from a select) --
    the UI must warn; the per-row capture lands in the schema audit before any
    mutation and the whole request forms ONE native Baserow undo step (S4), so
    an undo right after converting restores the relation. Body: {target_type:
    'single_select'|'multiple_select'|'text'|'long_text' (S7: text targets keep the displayed
    names verbatim, multi-value cells joined with ", "), select_options?: [{value,color}], name?,
    description?} (name/description ride the same PATCH / undo group). Schema-edit gated, tenant-guarded, role-blocked 404."""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"], field_id)   # T2688
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    from .pat_inverse_guard import guard_field_convert   # T2227: a PAT only under its locked high-risk op
    guard_field_convert(_user, table_id, field_id, body)   # T2438: exactly the approved target
    # T136 S5 machinery: everything this request writes through _br_j (the
    # field PATCH *and* the repopulation batches) registers under the caller's
    # per-tab session + ONE group id -> a single native undo step.
    set_undo_session(x_edablo_session)
    return JSONResponse(_do_convert(table_id, field_id, body, _user,
                                    undo_session=sanitize_session_id(x_edablo_session) or None))


# ── T89-S6: single/multiple select → link_row, re-linked by displayed name ────
# The mirror of convert-relational-to-select. Baserow 2.2.2 empirics
# (2026-07-12, scratch matrix): converting ANY column into link_row simply
# WIPES the cells -- text, single_select and multiple_select all land empty,
# nothing is matched by name and no target rows are created. So the panel does
# the matching itself: capture the option value(s) per row, flip the type
# (cells wipe -- expected), then batch-link every row whose value equals a
# target-table primary (trimmed, exact). Unmatched values are reported, never
# invented -- the endpoint does not create rows in the target table.
# S7 widens the SOURCE beyond selects to plain string scalars (text, long_text,
# url, email, phone_number): one cell = one value, matched the same way (no
# comma-splitting -- a cell either equals a target primary or stays empty).

_TEXTY_LINK_SOURCES = {"text", "long_text", "url", "email", "phone_number"}
# S8: scalar-stringifiable sources for the by-name re-link. number/rating land
# as REST strings/ints ("30.00", 4); a formula joins when its per-cell value is
# a plain scalar (array cells are skipped by the extractor). The match preview
# tells the truth either way -- format mismatches simply show as unmatched.
_SCALAR_LINK_SOURCES = _TEXTY_LINK_SOURCES | {"number", "rating", "formula"}


def _select_kind(fdef: dict):
    t = fdef.get("type")
    if t == "single_select":
        return "single"
    if t == "multiple_select":
        return "multiple"
    if t in _SCALAR_LINK_SOURCES:
        return "scalar"
    return None


def _rest_rows(table_id: int):
    """Yield every live row dict of a table through the REST pager (values come
    display-resolved: select cells are {id,value,color} objects)."""
    page = 1
    while True:
        d = _br_j(f"/api/database/rows/table/{int(table_id)}/?size=200&page={page}")
        for r in d.get("results", []):
            yield r
        if not d.get("next"):
            return
        page += 1


def _select_values_per_row(table_id: int, field_id: int, kind: str):
    """{row_id: [value, ...]} for non-empty cells only. 'single'/'multiple' read
    select option objects; 'scalar' reads the plain string cell as one value."""
    key = f"field_{field_id}"
    out = {}
    for r in _rest_rows(table_id):
        v = r.get(key)
        if kind == "single":
            vals = [v.get("value")] if isinstance(v, dict) and v.get("value") not in (None, "") else []
        elif kind == "multiple":
            vals = [x.get("value") for x in (v or []) if isinstance(x, dict) and x.get("value") not in (None, "")]
        else:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                v = str(v)
            vals = [v] if isinstance(v, str) and v.strip() else []
        if vals:
            out[r["id"]] = vals
    return out


def _target_primary_map(target_table_id: int):
    """({trimmed primary value: first matching row id}, ambiguous_count).
    Values that stringify to the same trimmed text keep the FIRST row (lowest
    row order) and count the rest as ambiguous."""
    fields = _br_j(f"/api/database/fields/table/{int(target_table_id)}/")
    prim = next((f for f in fields if f.get("primary")), None)
    if not prim:
        raise HTTPException(422, {"message": "The target table has no primary field", "error": "no_primary"})
    key = f"field_{prim['id']}"
    pmap, ambiguous = {}, 0
    for r in _rest_rows(target_table_id):
        v = r.get(key)
        if isinstance(v, dict):
            v = v.get("value")
        if not isinstance(v, (str, int, float)):
            continue
        norm = str(v).strip()
        if not norm:
            continue
        if norm in pmap:
            ambiguous += 1
            continue
        pmap[norm] = r["id"]
    return pmap, ambiguous


@router.get("/api/raw/tables/{table_id}/fields/{field_id}/select-to-link-preview")
def select_to_link_preview(table_id: int, field_id: int, target_table_id: int,
                           _user=Depends(get_current_user)):
    """Dry-run of convert-select-to-link for the modal: how many rows would
    re-link by name into target_table_id, which values have no match, and
    whether multi-value cells force a multiple-relationship link. Read-only.
    Schema-edit gated, BOTH tables tenant-guarded, role-blocked 404."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    require_table_in_tenant(int(target_table_id), _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    fdef = _br_j(f"/api/database/fields/{field_id}/")
    kind = _select_kind(fdef)
    if kind is None:
        raise HTTPException(422, {"message": "Only select and plain-text fields can be re-linked by name", "error": "not_a_select"})
    per_row = _select_values_per_row(table_id, field_id, kind)
    pmap, ambiguous = _target_primary_map(int(target_table_id))
    matched_rows, unmatched_rows, unmatched_values = 0, 0, set()
    for vals in per_row.values():
        hit = [v for v in vals if str(v).strip() in pmap]
        miss = [v for v in vals if str(v).strip() not in pmap]
        if hit:
            matched_rows += 1
        elif miss:
            unmatched_rows += 1
        unmatched_values.update(str(v).strip() for v in miss)
    blockers = _cross_table_dependants(field_id, table_id, ())
    return JSONResponse({
        "rows": len(per_row),
        "matchedRows": matched_rows,
        "unmatchedRows": unmatched_rows,
        "unmatchedValues": sorted(unmatched_values)[:30],
        "unmatchedCount": len(unmatched_values),
        "multiCells": sum(1 for v in per_row.values() if len(v) > 1),
        "ambiguous": ambiguous,
        "targetRows": len(pmap),
        "blockers": blockers,
    })


def _do_select_to_link(table_id: int, field_id: int, body: dict, current, undo_session: str = None):
    """Core of the by-name re-link (guards live in the endpoint so smoke
    scripts can drive this directly). Same crash-safe order as _do_convert:
    capture -> guards -> SNAPSHOT -> AUDIT ANCHOR -> field PATCH -> re-link."""
    rtid = (body or {}).get("link_row_table_id")
    if not rtid:
        raise HTTPException(422, {"message": "link_row_table_id is required", "error": "no_target_table"})
    rtid = body_id(rtid, "link_row_table_id")
    require_table_in_tenant(rtid, current["tenant_id"])
    _lv = limit_view_id(body, current["tenant_id"])   # T2512: checked before the snapshot and the audit row

    before = _br_j(f"/api/database/fields/{field_id}/")
    kind = _select_kind(before)
    if kind is None:
        raise HTTPException(422, {"message": "Only select and plain-text fields can be re-linked by name", "error": "not_a_select"})

    # Same collector bug class as S5, just with the shape change reversed
    # (scalar text -> jsonb array): refuse while cross-table dependants exist.
    blockers = _cross_table_dependants(field_id, table_id, ())
    if blockers:
        _lst = "; ".join(f'"{b["name"]}" (table "{b["table"]}")' for b in blockers[:8])
        _more = "" if len(blockers) <= 8 else f" and {len(blockers) - 8} more"
        raise HTTPException(422, {
            "message": f"Cannot convert \"{before.get('name') or f'field {field_id}'}\": "
                       f"{len(blockers)} field(s) in other tables read this field and "
                       f"Baserow cannot rebuild them during the conversion: {_lst}{_more}. "
                       f"Delete or repoint those fields first, then try again.",
            "error": "dependant_fields",
            "fields": blockers,
        })

    per_row = _select_values_per_row(table_id, field_id, kind)
    multi_rel = (body or {}).get("link_row_multiple_relationships")
    multi_cells = sum(1 for vals in per_row.values() if len(vals) > 1)
    if multi_rel is False and multi_cells:
        raise HTTPException(422, {
            "error": "multi_value_cells",
            "message": f"{multi_cells} row(s) hold more than one value -- a single-relationship "
                       f"link cannot keep them. Allow multiple relationships instead.",
            "multiCells": multi_cells,
            "suggest": "multiple_relationships",
        })

    pmap, ambiguous = _target_primary_map(rtid)
    matches, unmatched_values, unmatched_rows = {}, set(), 0
    for rid, vals in per_row.items():
        ids, seen = [], set()
        for v in vals:
            norm = str(v).strip()
            did = pmap.get(norm)
            if did is None:
                unmatched_values.add(norm)
            elif did not in seen:
                ids.append(did)
                seen.add(did)
        if ids:
            matches[rid] = ids
        else:
            unmatched_rows += 1

    try:
        snap = sm.create_snapshot(
            current.get("tenant_id"),
            'Auto: before converting "{}" to link'.format(before.get("name") or f"field {field_id}"),
            _actor(current))
    except Exception as e:
        raise HTTPException(502, "Safety snapshot failed -- conversion aborted, nothing was changed: " + _pe.public_text(e, "the server could not make the snapshot", "router_rawdata_convert.snapshot"))
    snap_info = {"id": snap.get("id"), "schema": snap.get("schema_name"), "label": snap.get("label")}

    _schema_audit("convert_select_to_link", table_id, field_id, {
        "before": before,
        "link_row_table_id": rtid,
        "snapshot": snap_info,
        "values": {str(rid): vals for rid, vals in per_row.items()},
        "matches": {str(rid): ids for rid, ids in matches.items()},
        "unmatched_values": sorted(unmatched_values),
    }, current)

    patch_body = {"type": "link_row", "link_row_table_id": rtid, **({"link_row_limit_selection_view_id": _lv} if _lv else {})}
    if multi_rel is not None:
        patch_body["link_row_multiple_relationships"] = bool(multi_rel)
    _nm = (body or {}).get("name")
    if isinstance(_nm, str) and _nm.strip():
        patch_body["name"] = _nm.strip()
    _ds = (body or {}).get("description")
    if isinstance(_ds, str):
        patch_body["description"] = _ds.strip()

    try:
        after = _br_j(f"/api/database/fields/{field_id}/", method="PATCH",
                      body=patch_body, raise_400_as_422=True)
    except HTTPException as exc:
        if exc.status_code >= 500:
            raise HTTPException(502,
                f"Baserow rejected the conversion with a server error -- nothing was "
                f"converted and the select is intact (the safety snapshot "
                f"'{snap_info['label']}' was kept). This usually means another field "
                f"depends on this one in a way Baserow cannot rebuild.")
        raise
    invalidate_schema_cache(table_id, field_id)
    _rfid = after.get("link_row_related_field_id")   # the flip creates a reverse field
    invalidate_schema_cache(rtid, int(_rfid) if _rfid else None)

    items = [{"id": rid, f"field_{field_id}": ids} for rid, ids in matches.items()]
    done = 0
    try:
        for i in range(0, len(items), 200):     # Baserow's per-request row cap
            _br_j(f"/api/database/rows/table/{table_id}/batch/", method="PATCH",
                  body={"items": items[i:i + 200]})
            done += len(items[i:i + 200])
    except HTTPException as exc:
        # Field PATCH and every batch share one native undo group (session-tagged
        # _br_j) -- one undo puts the select back, so a mid-re-link failure never
        # strands a half-converted field.
        rolled = False
        if undo_session:
            try:
                br_schema_undo_redo("undo", undo_session, table_id)
                invalidate_schema_cache(table_id, field_id)
                invalidate_schema_cache(rtid, int(_rfid) if _rfid else None)
                rolled = True
            except Exception:
                rolled = False
        if rolled:
            raise HTTPException(502, f"Re-linking failed after {done}/{len(items)} rows: {exc.detail} "
                                     f"-- the conversion was rolled back and the select restored "
                                     f"(safety snapshot kept).")
        raise HTTPException(502, f"Field converted but re-linking stopped after {done}/{len(items)} "
                                 f"rows: {exc.detail} -- the captured matches are in the schema "
                                 f"audit ('convert_select_to_link') and the pre-conversion data "
                                 f"in snapshot '{snap_info['label']}'.")

    return {"field": after, "rows": len(per_row), "linked": len(items),
            "unmatchedRows": unmatched_rows,
            "unmatchedValues": sorted(unmatched_values)[:30],
            "unmatchedCount": len(unmatched_values),
            "ambiguous": ambiguous, "snapshot": snap_info}


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/convert-select-to-link")
def convert_select_to_link(table_id: int, field_id: int, body: dict,
                           _user=Depends(get_current_user),
                           x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    """Server-authoritative single/multiple select -> link_row conversion,
    re-linked BY NAME (S6): capture option values -> auto-snapshot -> flip the
    type (Baserow 2.2.2 wipes the cells and never matches by name itself) ->
    batch-link every row whose value equals a target-table primary (trimmed,
    exact). Unmatched values are dropped and reported, never invented as new
    target rows; the whole request forms ONE native Baserow undo step, so an
    undo right after converting restores the select with its values. Body:
    {link_row_table_id, link_row_multiple_relationships?,
    link_row_limit_selection_view_id?, name?, description?}.
    Schema-edit gated, tenant-guarded (both tables), role-blocked 404."""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"], field_id)   # T2688
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    # T136 S5 machinery: the field PATCH *and* the re-link batches register
    # under the caller's per-tab session + ONE group id -> a single undo step.
    set_undo_session(x_edablo_session)
    return JSONResponse(_do_select_to_link(table_id, field_id, body, _user,
                                           undo_session=sanitize_session_id(x_edablo_session) or None))


# ── T89-S8: universal pre-conversion checker ───────────────────────────────────
# One read-only endpoint the field editor calls for EVERY type change, so the
# user approves (or cancels) with the real numbers in front of them. Verdicts
# mirror the empirically nailed native semantics of Baserow 2.2.2 (2026-07-12
# scratch matrix): unparseable values land NULL for number/date/duration,
# boolean TRANSFORMS everything (true-ish -> checked, rest -> unchecked,
# nothing deleted), rating clamps numerics into 1..max and drops the rest, the
# string family / select->text / number->text preserve verbatim. Custom paths
# (relational <-> select/text, X -> link by name) have their own exact previews
# -- the checker just points at them. Native undo restores every conversion
# right after saving (Baserow backs the column up on update_field; S4 sonda).

_STRINGY_TARGETS = {"text", "long_text", "url", "email", "phone_number"}
_PRESERVE_ALL_SOURCES_FOR_TEXT = _STRINGY_TARGETS | {
    "number", "rating", "boolean", "date", "duration", "single_select"}

_TRUEISH = {"true", "yes", "on", "1", "y", "t", "checked"}


def _num_ok(s: str) -> bool:
    s = s.strip().replace(" ", "").replace(",", ".", 1)
    try:
        float(s)
        return True
    except ValueError:
        return False


def _date_ok(s: str) -> bool:
    from datetime import datetime
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%d.%m.%Y",
                "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            datetime.strptime(s[:len(fmt) + 6], fmt)
            return True
        except ValueError:
            continue
    return False


def _duration_ok(s: str) -> bool:
    import re as _re
    s = s.strip()
    return bool(_re.match(r"^\d+(:[0-5]?\d){0,2}([.,]\d+)?$", s)) or _num_ok(s)


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/convert-check")
def convert_check(table_id: int, field_id: int, body: dict, _user=Depends(get_current_user)):
    """Read-only verdict for converting this field to body.target_type:
    {path, preserves: all|partial|transform|unknown, rows, keep, drop,
    dropSamples, clamped, checked, estimated, note}. `path` tells the modal
    which machinery will run ('native' passthrough vs the custom endpoints,
    which carry their own exact previews). Schema-edit gated, tenant-guarded,
    role-blocked 404."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    target = (body or {}).get("target_type")
    if not target:
        raise HTTPException(422, {"message": "target_type is required", "error": "no_target_type"})

    fdef = _br_j(f"/api/database/fields/{field_id}/")
    src = fdef.get("type")

    def out(**kw):
        base = {"path": "native", "preserves": "unknown", "rows": 0, "keep": 0, "drop": 0,
                "dropSamples": [], "clamped": 0, "checked": 0, "estimated": False, "note": ""}
        base.update(kw)
        return JSONResponse(base)

    # Custom-machinery pairs: point the modal at the exact preview it already has.
    if src in ("link_row", "lookup"):
        return out(path="custom_relational",
                   note="Handled by the relational migration -- the red notice carries the exact preview.")
    if target == "link_row":
        if _select_kind(fdef):
            return out(path="custom_link",
                       note="Handled by the by-name re-link -- pick the target table to see the match preview.")
        return out(path="unsupported", preserves="none",
                   note="This type cannot be re-linked by name directly -- convert it to Single line text first, then to Link.")

    # Gather per-cell scalar strings (REST pager: values arrive display-resolved).
    kind = _select_kind(fdef) or ("multi" if src == "multiple_select" else None)
    vals = []
    if kind in ("single", "scalar"):
        for labs in _select_values_per_row(table_id, field_id, kind).values():
            vals.extend(labs)
    elif src in ("boolean", "date", "duration"):
        key = f"field_{field_id}"
        for r in _rest_rows(table_id):
            v = r.get(key)
            if v in (None, "", False):
                continue
            vals.append(str(v))
    rows = len(vals)

    if src == "multiple_select":
        if target in ("single_select", "text", "long_text"):
            return out(preserves="all", note="Option values carry over.")
        return out(note="No preview available for this pair -- values that do not fit the new type are cleared.")

    if target in _STRINGY_TARGETS and src in _PRESERVE_ALL_SOURCES_FOR_TEXT:
        return out(preserves="all", rows=rows, keep=rows,
                   note="Values become their text form -- nothing is lost.")
    if target in ("single_select", "multiple_select"):
        # The T79 preserving-conversion preview (distinct values + cap) already
        # drives this pair in the modal; report a pass-through verdict.
        return out(path="custom_select", preserves="all", rows=rows, keep=rows,
                   note="Handled by the preserving select conversion -- distinct values become options (cap 200).")

    checkers = {"number": _num_ok, "date": _date_ok, "duration": _duration_ok,
                "rating": lambda s: _num_ok(s)}
    if target == "boolean":
        checked = sum(1 for s in vals if s.strip().lower() in _TRUEISH)
        return out(preserves="transform", rows=rows, keep=rows, checked=checked, estimated=True,
                   note="Nothing is deleted -- true-like values become checked, everything else unchecked.")
    if target in checkers and rows:
        ok = [s for s in vals if checkers[target](s)]
        bad = [s for s in vals if not checkers[target](s)]
        clamped = 0
        if target == "rating":
            _max = int(fdef.get("max_value") or 5)
            clamped = sum(1 for s in ok if _num_ok(s) and float(s.replace(",", ".", 1)) > _max)
        return out(preserves="all" if not bad else "partial", rows=rows,
                   keep=len(ok), drop=len(bad), dropSamples=sorted(set(bad))[:8],
                   clamped=clamped, estimated=True,
                   note="Values that do not parse are cleared." if bad else "Every value parses.")
    if target in checkers:
        return out(preserves="all", rows=0, note="The field has no values -- nothing to lose.")

    return out(note="No preview available for this pair -- values that do not fit the new type are cleared.")


# ── T134: two-hop lookup-of-link → target rows (record-detail table render) ────
# A Lookup whose looked-up field is itself a link_row ("lookup of a link") bridges
# a TWO-HOP relation: host --through_field--> intermediate --target_field--> target.
# The materialized lookup value only carries the INTERMEDIATE row id + a flattened
# display of the 2nd hop ([{id: intermediate_row_id, value: <link display>}]); the
# real TARGET row ids live ONLY in the 2nd-hop junction. LinkedViewWidget renders
# any (table_id, row_ids) pair through the scoped ViewRouter, so to show these
# related records as a real table we resolve the target row ids for ONE host record
# and hand back (target_table_id, row_ids). Render-time READ: tenant + field-in-table
# + host-field role-block gated (NOT schema-edit — regular viewers use it).
_LOOKUP_LINK_TARGET_CAP = 500


def _lookup_link_meta(fdef: dict):
    """(kind, through_field_id, target_field_id, reason). kind='lookup_link' only
    when fdef is a lookup carrying both a through and a target field id."""
    if fdef.get("type") != "lookup":
        return None, None, None, "Field is not a lookup"
    thr = fdef.get("through_field_id")
    tgt = fdef.get("target_field_id")
    if not thr or not tgt:
        return None, None, None, "Lookup is missing its through/target field"
    return "lookup_link", thr, tgt, None


@router.get("/api/raw/tables/{table_id}/rows/{row_id}/lookup-link/{field_id}/target-rows")
def lookup_link_target_rows(table_id: int, row_id: int, field_id: str,
                            layoutId: str = Query(None),
                            recordWidgetId: str = Query(None),
                            draft: int = Query(0),
                            _user=Depends(get_current_user)):
    """Resolve the TARGET row ids of a two-hop lookup-of-link field for a single
    host record (T134), so a linked-records widget can render them as a full
    table. Returns {target_table_id, row_ids, kind, truncated}, or {kind:null,
    reason} when the field is not a lookup whose looked-up field is a link.

    T1141 S7: the caller identifies WHICH record-layout widget is asking (layoutId/recordWidgetId,
    ids only -- the allowlist itself is read from the stored layout, so an end user cannot widen
    anything by editing the request). That makes the record layout's Access chips bite on the server
    here, where before they were a browser-side render filter only. No ids: today's behaviour (T1953: table must be reachable)."""
    # The frontend passes the field id in its "field_XXXX" form; accept both.
    try:
        field_id = int(str(field_id).replace("field_", ""))
    except (TypeError, ValueError):
        raise HTTPException(422, "Invalid field id")
    require_table_in_tenant(table_id, _user["tenant_id"])
    require_row_access(_user, table_id, [row_id])   # T1953: no way to the table -> 403; T2371: row outside the rule -> 404
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    # T1141 S7: 404, not 403 -- the same no-existence-leak posture the blocked
    # field check above already takes. A role shut out of the widget learns
    # nothing about what it would otherwise have returned.
    if not is_record_widget_accessible(_user, table_id=table_id, layout_id=layoutId,
                                       record_widget_id=recordWidgetId, draft=draft):
        raise HTTPException(404, "Field not found")

    def _na(reason, ttid=None):
        return JSONResponse({"kind": None, "reason": reason,
                             "target_table_id": ttid, "row_ids": [], "truncated": False})

    fdef = _br_j(f"/api/database/fields/{field_id}/")
    kind, through_id, target_id, reason = _lookup_link_meta(fdef)
    if kind is None:
        return _na(reason)

    # Through link is on the HOST table; target link is on the INTERMEDIATE table.
    thr = _br_j(f"/api/database/fields/{through_id}/")
    inter_tbl = thr.get("link_row_table_id")
    if not inter_tbl:
        return _na("The lookup's through field is not a linked-record field")
    tgt = _br_j(f"/api/database/fields/{target_id}/")
    if tgt.get("type") != "link_row":
        return _na("The looked-up field is not a linked-record field")
    target_tbl = tgt.get("link_row_table_id")
    if not target_tbl:
        return _na("The looked-up link has no target table")
    require_table_in_tenant(int(target_tbl), _user["tenant_id"])

    conn = pg_connect()
    try:
        cur = conn.cursor()
        m1 = _link_relation_meta(cur, table_id, through_id)       # host <-> intermediate
        m2 = _link_relation_meta(cur, int(inter_tbl), target_id)  # intermediate <-> target
        if not m1 or not m2:
            return _na("Relation metadata unavailable", int(target_tbl))
        rel1, s1, d1 = m1   # s1 = host side, d1 = intermediate side
        rel2, s2, d2 = m2   # s2 = intermediate side, d2 = target side
        cur.execute(
            f'SELECT DISTINCT j2."{d2}" AS tid '
            f'FROM "{rel1}" j1 '
            f'JOIN "{rel2}" j2 ON j2."{s2}" = j1."{d1}" '
            f'JOIN "{_sid.tbl(target_tbl)}" t ON t.id = j2."{d2}" AND t.trashed = false '
            f'WHERE j1."{s1}" = %s '
            f'ORDER BY tid',
            (row_id,),
        )
        ids = visible_ids(_user, target_tbl, [row[0] for row in cur.fetchall()])   # T2371
    finally:
        conn.close()

    return JSONResponse({
        "kind": "lookup_link",
        "target_table_id": int(target_tbl),
        "row_ids": ids[:_LOOKUP_LINK_TARGET_CAP],
        "truncated": len(ids) > _LOOKUP_LINK_TARGET_CAP,
    })
