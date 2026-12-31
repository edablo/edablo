# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawdata_fields.py -- T81-S1 split: field-scoped /api/raw
# endpoints extracted verbatim from router_rawdata.py -- conditional rollups
# (T9 sidecar), field CRUD (create/update/delete/duplicate/move), distinct
# values + value-preserving select conversion, the Baserow views listing for
# the link_row limit-to-view picker, and set-primary-field. Mounted by
# router_rawdata.router.include_router(...) -- the public /api/raw surface is
# unchanged. Shared guards/cache/audit live in rawdata_common.

import json
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Header
from fastapi.responses import JSONResponse
from .public_errors import upstream_error   # T2513
from .deps import get_current_user
from .pg import pg_connect
from . import sql_ident as _sid
from .access_audit import copy_field_roles   # T2735
from .tenant_context import require_table_in_tenant, require_table_for_schema_edit
from .platform_tables import refuse_registry_schema_change
from .tenant_ids import request_int, require_field_in_tenant, require_definition_refs   # T2430
from .tenant_manager import tenant_app_ids  # T38: multi-base table listing
from .permissions import blocked_cols_for_request
from .tenant_paths import conditional_rollups_dir
from .baserow_admin import _br_j, set_undo_session, br_schema_undo_redo, sanitize_session_id
from . import conditional_rollup as _cr
from . import rollup_schema as _crs   # T709: live schema of the sidecar, sort support, role gate of sort keys
from .proposal_run import note_field
from .pat_inverse_guard import guard_field_delete, guard_field_update, guard_field_create, guard_field_restore, guard_table_restore   # T2095/T2096; T2147 (S-20); T2227

from .rawdata_common import (   # noqa: F401 -- shared guards/cache/audit (T81-S1)
    _num, _require_raw_browse, _require_schema_edit,
    _require_field_in_table, invalidate_schema_cache, _schema_audit, _require_field_has_column,
)
from .atomic_json import write_json_atomic
from .select_options_plan import keep_option_ids as _keep_option_ids   # T2302
from .option_history import watch as _watch_options   # T2475

router = APIRouter()

# ════════════════════════════════════════════════════════════════
# T9: conditional rollups (Airtable-style filtered rollup / count)
# Stored as a per-table sidecar (conditional_rollups/{tableId}.json) — the
# single source of truth; each entry is COMPILED into a real Baserow Formula
# field on save. The pure generator + normalize/validate live in
# conditional_rollup.py; this owns the I/O: resolve field_XXXX -> live names
# (host table + each referenced target table), build the formula, create or
# patch the Baserow Formula field (Baserow validates -> 422), persist. Names are
# resolved fresh on every save, so a renamed field flows through automatically
# (rename-safe); a DELETED referenced field -> a broken verdict (no Baserow
# write), surfaced per entry. Owner / schema-edit gated, tenant-guarded.
# ════════════════════════════════════════════════════════════════

def _cr_path(table_id: int, tenant_id=None) -> str:
    return os.path.join(conditional_rollups_dir(tenant_id), f"{table_id}.json")


def _cr_ensure_helper(target_tid, helper, cache, tenant_id):
    """T188: ensure the scalar count() helper for a link empty/not_empty condition
    exists on the target table. A lookup() of a link sub-field collapses to an
    aggregate inside filter(), so per-row emptiness is tested via this materialised
    count(field(<link>)) instead. Idempotent: create if missing, PATCH if the inner
    field name drifted (rename-safety). Returns True if it wrote to Baserow."""
    require_table_in_tenant(target_tid, tenant_id)
    fields = cache.get(target_tid)
    if fields is None:
        listed = _br_j(f"/api/database/fields/table/{target_tid}/?limit=1000") or []
        fields = {f.get("name"): f for f in listed}
        cache[target_tid] = fields
    want = helper["formula"]
    existing = fields.get(helper["name"])
    if existing is None:
        created = _br_j(f"/api/database/fields/table/{target_tid}/", method="POST",
                        body={"type": "formula", "name": helper["name"], "formula": want},
                        raise_400_as_422=True, timeout=120)
        fields[helper["name"]] = created
        return True
    if existing.get("formula") != want:
        _br_j(f"/api/database/fields/{existing['id']}/", method="PATCH",
              body={"type": "formula", "formula": want}, raise_400_as_422=True, timeout=120)
        existing["formula"] = want
        return True
    return False


@router.get("/api/raw/tables/{table_id}/conditional-rollups")
def get_conditional_rollups(table_id: int, _user=Depends(get_current_user)):
    """Stored conditional-rollup sidecar, re-evaluated against the LIVE schema so
    the UI sees current broken-state and a fresh formula preview per entry.
    Read-only (never writes Baserow)."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    path = _cr_path(table_id, _user["tenant_id"])
    raw = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            raw = {}
    cfg = _cr.normalize(raw, table_id)
    names, types, fields = _crs.resolve_schema(cfg, table_id)
    status = _crs.evaluate(cfg, names, types, fields)
    _crs.mask_sort_keys(cfg, status, fields, _user)
    return JSONResponse({"rollups": cfg.get("rollups", []), "status": status})


@router.get("/api/raw/tables/{table_id}/rollup-sort-support")
def get_rollup_sort_support(table_id: int, _user=Depends(get_current_user)):
    """T709: can this Baserow keep a joined rollup sorted? supported = true | false |
    null (it did not answer). Asks Baserow itself, writes nothing."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    return JSONResponse(_crs.sort_support(table_id))


@router.put("/api/raw/tables/{table_id}/conditional-rollups")
def put_conditional_rollups(table_id: int, body: dict, _user=Depends(get_current_user)):
    """Save the sidecar AND (re)generate the underlying Baserow Formula field for
    every entry.

    Per entry: resolve field_XXXX -> live names; build the formula; a referenced
    field that is gone -> broken (kept in the sidecar, NOT pushed to Baserow);
    otherwise create (no fieldId) or patch (existing fieldId) the Formula field.
    Baserow validates the formula — a 400 surfaces as a per-entry error and the
    rest of the batch still saves. The sidecar is written back with any
    newly-created fieldId plus the broken / error verdicts."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    cfg = _cr.normalize(body, table_id)
    errs = _cr.validate(cfg)
    if errs:
        raise HTTPException(422, {"errors": errs})

    names, types, host_by_id = _crs.resolve_schema(cfg, table_id)
    status, touched, _refused = [], False, {}
    _helper_cache = {}
    # T192: previous sidecar, read ONCE up front -- the no-op skip below compares
    # every incoming entry against it, and the T190 orphan cleanup reuses it.
    _old_cfg = {}
    _old_path = _cr_path(table_id, _user["tenant_id"])
    if os.path.exists(_old_path):
        try:
            with open(_old_path, encoding="utf-8") as _of:
                _old_cfg = json.load(_of)
        except Exception:
            _old_cfg = {}
    _old_rollups = [o for o in (_old_cfg.get("rollups") or []) if isinstance(o, dict)]
    _old_by_rid = {o.get("rollupId"): o for o in _old_rollups if o.get("rollupId")}
    _old_by_fid = {o.get("fieldId"): o for o in _old_rollups if o.get("fieldId")}
    _stored = lambda r: _old_by_rid.get(r.get("rollupId")) or _old_by_fid.get(r.get("fieldId"))
    _instead = _crs.settle_targets(cfg["rollups"], _stored, host_by_id, _user["tenant_id"])   # T2675
    for _i, r in enumerate(cfg["rollups"]):
        res = _cr.build_formula(r, names, types, host_by_id)
        entry = {"rollupId": r["rollupId"], "kind": r["kind"], "fieldId": r.get("fieldId"),
                 "formula": res["formula"], "broken": res["broken"],
                 "missingFields": res["missingFields"],
                 "unsupportedOps": res["unsupportedOps"], "error": res["error"]}
        _old_e = _stored(r)
        if _i in _instead:
            status.append({**entry, "formula": None, "error": _crs.NOT_IN_LINKED})
            _refused[id(r)] = _instead[_i]
            continue
        _no_sort = _crs.sort_refusal(r, _old_e, host_by_id, table_id, _user)   # T709
        if _no_sort:
            status.append({**entry, "formula": None, "error": _no_sort})
            _refused[id(r)] = _old_e
            continue
        if res["broken"] or res["error"] or not res["formula"]:
            status.append(entry)
            continue
        if _cr.target_outside(host_by_id, r, _user["tenant_id"]): status.append({**entry, "error": "The linked table is not part of this workspace"}); continue   # T2428
        # T188: provision scalar count() helpers for link empty/not_empty
        # conditions on the target table before pushing (the formula references
        # them). A failure here surfaces per-entry and skips only this rollup.
        try:
            for h in res.get("requiredHelpers", []):
                link = host_by_id.get(r.get("linkFieldId")) or {}
                target_tid = link.get("link_row_table_id")
                if not target_tid:
                    raise HTTPException(422, f"cannot resolve target table for helper {h['name']}")
                if _cr_ensure_helper(int(target_tid), h, _helper_cache, _user["tenant_id"]):
                    touched = True
        except HTTPException as he:
            entry["error"] = he.detail if isinstance(he.detail, str) else str(he.detail)
            status.append(entry)
            continue
        # T192 no-op skip: an entry the user did NOT touch (identical to its old
        # sidecar incarnation) whose LIVE Baserow field already matches the
        # generated artefact is not pushed at all. Before this, EVERY save
        # re-PATCHed EVERY rollup of the table, and Baserow recomputes a formula
        # column synchronously per PATCH -- 28 rollups on table 859 made a
        # one-field edit take ~51 s (measured 2026-07-20). A CHANGED entry is
        # always pushed (guaranteed recompute of what the user edited); live
        # drift (manual Baserow edit) also fails the match and heals as before.
        if r.get("fieldId"):
            if (_old_e is not None and _cr.entry_unchanged(r, _old_e)
                    and _cr.live_field_matches(host_by_id.get(r["fieldId"]),
                                               res["formula"], r.get("name"),
                                               r.get("format"))):
                entry["error"] = None
                status.append(entry)
                continue
        if r.get("fieldId"):   # T2688: the same two refusals as the field editor's own update
            try:
                _fid = int(r["fieldId"].split("_", 1)[1])
                refuse_registry_schema_change(table_id, _user["tenant_id"], _fid)
                _refuse_blocked_field(_user, table_id, _fid)
            except HTTPException as he:
                status.append({**entry, "error": he.detail})
                _refused[id(r)] = _old_e
                continue   # deny-ok: the refusal itself, nothing is written for this entry
        payload = {"type": "formula", "formula": res["formula"]}
        if r.get("name"):
            payload["name"] = r["name"]
        try:
            if r.get("fieldId"):
                fid = int(r["fieldId"].split("_", 1)[1])
                _require_field_in_table(fid, table_id)   # 404 if the field is gone
                after = _br_j(f"/api/database/fields/{fid}/", method="PATCH",
                              body=payload, raise_400_as_422=True, timeout=120)
                _schema_audit("update_field", table_id, fid,
                              {"conditional_rollup": r, "formula": res["formula"]}, _user)
            else:
                if not payload.get("name"):
                    entry["error"] = "A field name is required to create the field"
                    status.append(entry)
                    continue
                after = _br_j(f"/api/database/fields/table/{table_id}/", method="POST",
                              body=payload, raise_400_as_422=True, timeout=120)
                r["fieldId"] = f"field_{after.get('id')}"
                _schema_audit("create_field", table_id, after.get("id"),
                              {"conditional_rollup": r, "formula": res["formula"]}, _user)
            # T173: apply the numeric display format ONLY after Baserow resolved the
            # field's real result type. A conditional rollup created from scratch has
            # no saved type for the client to gate on, so the client sends the format
            # optimistically and we confirm it here -- number_* on a non-number formula
            # would 422, so skip unless the field truly resolved to `number`. Also
            # skips a redundant PATCH when the format already matches (a rename-only or
            # unchanged edit stays a single write).
            fmt = r.get("format")
            _rt = after.get("array_formula_type") or after.get("formula_type")
            if isinstance(fmt, dict) and fmt and _rt == "number":
                nf = {
                    "number_decimal_places": fmt.get("decimals", 0),
                    "number_separator": fmt.get("separator") or "",
                    "number_prefix": fmt.get("prefix") or "",
                    "number_suffix": fmt.get("suffix") or "",
                }
                if any(after.get(k) != v for k, v in nf.items()):
                    _ffid = int(r["fieldId"].split("_", 1)[1])
                    # T181: Baserow runs the formula field's full validation on a
                    # field-update when `type` is omitted, so a number-format-only PATCH
                    # 422s with "formula: This field is required". Carry type + formula
                    # through so the display format applies in a single write.
                    after = _br_j(f"/api/database/fields/{_ffid}/", method="PATCH",
                                  body={"type": "formula", "formula": res["formula"], **nf},
                                  raise_400_as_422=True, timeout=120)
            touched = True
            entry["fieldId"] = r.get("fieldId")
            entry["error"] = None
            status.append(entry)
        except HTTPException as he:
            # Baserow rejected the formula (422) or the target field vanished
            # (404) -> per-entry error; the rest of the batch is unaffected.
            entry["fieldId"] = r.get("fieldId")
            entry["error"] = he.detail if isinstance(he.detail, str) else str(he.detail)
            status.append(entry)

    # A refused target or order is not stored either: next time it would pass as one already there.
    cfg["rollups"] = [k for k in (_refused.get(id(r), r) for r in cfg["rollups"]) if k]

    # T190: orphan cleanup -- delete managed count() helpers that no rollup needs
    # any more (a link empty/not_empty condition was removed, or a whole rollup
    # deleted). Reconcile per target table across the NEW config AND the OLD sidecar
    # (the latter catches a deleted rollup whose link still resolves). Best-effort:
    # a leftover helper must never fail the save.
    try:
        _old = _old_cfg   # T192: read once at the top of the handler
        _wanted, _scan = {}, set()
        for _r in cfg["rollups"]:
            _lk = host_by_id.get(_r.get("linkFieldId")) or {}
            _tt = _lk.get("link_row_table_id")
            if not _tt:
                continue
            _tt = int(_tt); _scan.add(_tt)
            _s = _wanted.setdefault(_tt, set())
            for _h in _cr.collect_link_helpers(_r, types):
                _s.add(_h["name"])
        for _r in (_old.get("rollups") or []):
            _lk = host_by_id.get(_r.get("linkFieldId")) or {}
            _tt = _lk.get("link_row_table_id")
            if _tt:
                _scan.add(int(_tt))
        for _tt in _scan:
            try:
                require_table_in_tenant(_tt, _user["tenant_id"])
            except Exception:
                continue
            _flds = _helper_cache.get(_tt)
            if _flds is None:
                _flds = {f.get("name"): f for f in (_br_j(f"/api/database/fields/table/{_tt}/?limit=1000") or [])}
                _helper_cache[_tt] = _flds
            _keep = _wanted.get(_tt, set())
            for _name, _fdef in list(_flds.items()):
                if (isinstance(_name, str) and _name.startswith(_cr.LINK_COUNT_HELPER_PREFIX)
                        and _name not in _keep):
                    try:
                        _br_j(f"/api/database/fields/{_fdef['id']}/", method="DELETE", timeout=60)
                        del _flds[_name]
                        touched = True
                    except Exception:
                        pass
    except Exception:
        pass

    if touched:
        invalidate_schema_cache(table_id)

    path = _cr_path(table_id, _user["tenant_id"])
    write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
    _crs.mask_sort_keys(cfg, status, host_by_id, _user)
    return JSONResponse({"ok": True, "rollups": cfg["rollups"], "status": status})



# ════════════════════════════════════════════════════════════════
# S1: field CRUD (read-one / create / update / delete)
# Baserow stays the write engine (locked decision 2026-06-11): every mutation
# goes through Baserow REST with the admin JWT (_br_j) so formulas/rollups
# recompute, WS events fire and last_modified_by stays correct. Baserow is the
# validator — its 400 surfaces as HTTP 422 with a readable message.
# ════════════════════════════════════════════════════════════════



# Keys never forwarded to Baserow (server-controlled or meaningless on write)
_FIELD_BODY_DROP = {"id", "table_id", "order", "primary", "read_only", "field_key",
                    "related_fields", "immutable_type", "immutable_properties",
                    # T7-S0: server-derived on recompute fields (lookup/rollup/count) --
                    # Baserow computes these from the formula/target; echoing them back
                    # from a GET prefill on PATCH would 400. Drop on write.
                    "formula_type", "array_formula_type"}


def _clean_field_body(body, current) -> dict:
    """Sanitize the client field definition before forwarding to Baserow REST.
    The endpoint is owner-only and Baserow validates the definition; here we
    only drop server-controlled keys, trim the name, and block cross-tenant
    link targets (a link_row to another tenant's table would punch through
    the isolation guard)."""
    if not isinstance(body, dict):
        raise HTTPException(422, {"code": 'body_must_be_object', "params": {"message": 'Body must be a JSON object'}})
    out = {k: v for k, v in body.items() if k not in _FIELD_BODY_DROP}
    # T2694: Baserow still accepts its older names for these two. The link target
    # goes through the check below under the current name; the reverse field is output only.
    out.pop("link_row_related_field", None)
    old_target = out.pop("link_row_table", None)
    if old_target is not None and out.get("link_row_table_id") is None:
        out["link_row_table_id"] = old_target
    if "name" in out:
        if not isinstance(out["name"], str) or not out["name"].strip():
            raise HTTPException(422, {"code": 'field_name_empty', "params": {"message": 'Field name cannot be empty'}})
        out["name"] = out["name"].strip()
    if out.get("link_row_table_id") is not None:
        try:
            link_tid = int(out["link_row_table_id"])
        except (TypeError, ValueError):
            raise HTTPException(422, {"code": 'link_row_table_id_invalid', "params": {"message": 'link_row_table_id must be a table id'}})
        require_table_in_tenant(link_tid, current["tenant_id"])
        out["link_row_table_id"] = link_tid
    # T7-S0: lookup/rollup/count reach another table through through_field_id; that link's
    # target must live in this tenant too (T2430: and so must the field itself).
    if out.get("through_field_id") is not None:
        try:
            through_fid = int(out["through_field_id"])
        except (TypeError, ValueError):
            raise HTTPException(422, {"code": 'through_field_id_invalid', "params": {"message": 'through_field_id must be a field id'}})
        out["through_field_id"] = through_fid
        require_field_in_tenant(through_fid, current["tenant_id"])   # T2430: another company's field is a 404
        link_def = _br_j(f"/api/database/fields/{through_fid}/")   # T2464: no answer = no field; it skipped the table check below
        if isinstance(link_def, dict) and link_def.get("link_row_table_id") is not None:
            require_table_in_tenant(int(link_def["link_row_table_id"]), current["tenant_id"])
    require_definition_refs(out, current["tenant_id"])   # T2430
    return out


# ── Multi -> single link flip: keep one link per row ──────────────────────────
# Baserow does NOT touch the relation data when link_row_multiple_relationships
# flips True->False (verified on live 2.2.2: every row keeps all its links, the
# field merely starts rejecting >1 on future writes). So a row with 2+ links
# stays at 2+ under a "single" field, contradicting the editor's warning. We
# enforce the single semantics ourselves -- but only for rows that actually
# violate it: snapshot the FIRST link of each row that has >1 link BEFORE the
# flip, then trim those rows to one link AFTER. Rows with 0 or 1 link are already
# valid and left completely untouched. This is the perf win over the old
# rewrite-every-linked-row approach: on the common case (no row has >1 link) the
# trim is a no-op, so the flip costs the same as Baserow's own field PATCH alone.
# The preview endpoint counts exactly these surplus rows so the editor can warn
# with the real figure BEFORE anything is written.
def _link_relation_meta(cur, table_id, field_id):
    """Junction table name + (src_col, dst_col) for a link_row field, mirroring
    the read path in router_baserow.get_table_data. Returns None when the field
    has no relation row (not a link field / relation not yet built)."""
    cur.execute(
        "SELECT link_row_table_id, link_row_relation_id, link_row_related_field_id "
        "FROM database_linkrowfield WHERE field_ptr_id=%s",
        (field_id,),
    )
    r = cur.fetchone()
    if not r or r[1] is None:
        return None
    rtid, rel_id, related_fid = r[0], r[1], r[2]
    # T1153: shared rule -- sql_ident.link_relation_cols.
    src_col, dst_col = _sid.link_relation_cols(table_id, rtid, field_id, related_fid)
    return _sid.rel(rel_id), src_col, dst_col


def _link_surplus_first_per_row(table_id, field_id) -> dict:
    """{source_row_id: first_linked_row_id} for every row that currently has >1
    link on `field_id` (the rows that would LOSE data on a multi->single flip).
    Rows with 0 or 1 link are already single and are intentionally excluded, so
    len() of this = the exact number of rows the flip would trim, and the trim
    only rewrites these. "First" = junction insertion order (junction id ASC) =
    the first chip shown in the cell (same ORDER BY id the read path uses)."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        meta = _link_relation_meta(cur, table_id, field_id)
        if not meta:
            return {}
        rel_tbl, src_col, dst_col = meta
        cur.execute(
            f'SELECT "{src_col}", (array_agg("{dst_col}" ORDER BY id ASC))[1] '
            f'FROM "{rel_tbl}" '
            f'WHERE "{src_col}" IS NOT NULL AND "{dst_col}" IS NOT NULL '
            f'GROUP BY "{src_col}" HAVING count(*) > 1'
        )
        return {row[0]: row[1] for row in cur.fetchall()
                if row[0] is not None and row[1] is not None}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _trim_links_to_first(table_id, field_id, firsts: dict):
    """Re-write one link per row via Baserow batch PATCH so each row keeps only
    its first linked record. `firsts` holds ONLY the surplus rows (>1 link), so
    rows with 0 or 1 link are absent and left completely untouched -- an empty
    `firsts` (the common case) means zero writes. Batches of 200 (Baserow's
    per-request row cap)."""
    items = [{"id": rid, f"field_{field_id}": [dst]} for rid, dst in firsts.items()]
    for i in range(0, len(items), 200):
        _br_j(f"/api/database/rows/table/{table_id}/batch/", method="PATCH",
              body={"items": items[i:i + 200]}, timeout=120)


def _refuse_blocked_field(user, table_id, field_id):
    """T2428 p.1: the read routes below refuse a column the caller's role may not
    see; the WRITE routes did not, so duplicate_data copied the values of a hidden
    column into a visible one. One check, same rule, on every route that names a
    field. Only owner and designer reach these routes, so the check follows
    blocked_cols_for_request: nothing for the owner, and for a designer whatever
    that function says -- when the maintainer's T2416 decision (a designer sees all data)
    lands THERE, these routes follow without another edit."""
    if f"field_{field_id}" in blocked_cols_for_request(user, table_id):
        raise HTTPException(status_code=403, detail="No access to this field")


@router.get("/api/raw/tables/{table_id}/fields/{field_id}")
def get_raw_field(table_id: int, field_id: int, _user=Depends(get_current_user)):
    """Full Baserow REST field object (all type-specific options) — used by
    FieldEditorModal to prefill an edit. Schema-edit gated, tenant-guarded."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    # E18-S3: a role-blocked field is invisible to non-owner schema-edit
    # grants -- 404 (no existence leak, same shape as the in-table guard).
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    return JSONResponse(_br_j(f"/api/database/fields/{field_id}/"))


@router.get("/api/raw/tables/{table_id}/fields/{field_id}/link-single-preview")
def link_single_preview(table_id: int, field_id: int, _user=Depends(get_current_user)):
    """Read-only preview for the multi->single link flip: how many rows currently
    hold >1 link on this field -- i.e. how many would keep only their first link
    (the rest unlinked) if it becomes single. Powers the FieldEditorModal warning
    shown BEFORE the flip; writes nothing. Schema-edit gated, tenant-guarded;
    a role-blocked field -> 404 (same shape/no-leak as get_raw_field). Non-link
    fields simply report 0 (no relation -> empty surplus)."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    return JSONResponse({"multi_row_count": len(_link_surplus_first_per_row(table_id, field_id))})


_DISTINCT_VALUES_CAP = 200

# Baserow 2.2.2 select-option colour tokens (mirror of the frontend OPTION_COLORS
# palette -- proven valid by the option editor). Cycles over auto-derived options
# on a value-preserving select conversion.
_SELECT_OPTION_COLORS = [
    'blue', 'darker-blue', 'cyan', 'darker-cyan', 'green', 'darker-green',
    'yellow', 'darker-yellow', 'orange', 'darker-orange', 'red', 'darker-red',
    'brown', 'darker-brown', 'purple', 'darker-purple', 'pink', 'darker-pink',
    'gray', 'darker-gray',
]

# Source types whose values survive a conversion to single/multiple select.
# Baserow maps a value to an option by exact MATCH text, which -- verified on live
# Baserow 2.2.2 -- equals the column's raw ::text for EVERY scalar (numbers ignore
# their prefix/suffix/separator formatting, durations use the interval ::text)
# EXCEPT dates, which match by their DISPLAY (date_format). Scalar-RESULT computed
# fields (count, and formula/rollup whose result is a scalar) behave like their
# result type -- Baserow renders the computed value and preserves it on convert.
# Relational / array fields (link_row, lookup, array-result formulas) are NOT
# preservable: Baserow clears them on any conversion (verified), so they're absent.
_DIRECT_SCALAR_SRC = {'text', 'long_text', 'email', 'url', 'phone_number',
                      'number', 'rating', 'boolean', 'duration'}
# Computed fields backed by the formula engine; their formula_type gives the result.
_COMPUTED_SRC = {'count', 'formula', 'rollup'}
# formula_type values we treat as a preservable scalar result (others -> not offered).
_SCALAR_RESULT_TYPES = {'number', 'text', 'char', 'boolean', 'date', 'duration',
                        'url', 'email', 'phone_number'}
_PRESERVABLE_SELECT_SRC = _DIRECT_SCALAR_SRC | _COMPUTED_SRC | {'date'}

_DATE_FMT_MASK = {'EU': 'DD/MM/YYYY', 'US': 'MM/DD/YYYY', 'ISO': 'YYYY-MM-DD'}


def _result_type(fdef: dict):
    """The scalar type a field's cells render as. For formula-engine fields (count,
    formula, rollup) that's `formula_type`; otherwise the field's own type."""
    if fdef.get("type") in _COMPUTED_SRC:
        return fdef.get("formula_type") or 'number'
    return fdef.get("type")


def _select_conv_strategy(fdef: dict):
    """How to preserve values when converting `fdef` to single/multiple select:
    'direct' (the column's ::text/display IS Baserow's match text -> derive and
    convert in place), 'twostep' (date FIELD -- matched by display; flip to text
    first on save as a safety net for exotic timezone configs), or None (not
    preservable). Date-RESULT formulas use 'direct' with a to_char match expression
    (a formula field cannot be safely round-tripped through text)."""
    t = fdef.get("type")
    if t == 'date':
        return 'twostep'
    if t in _DIRECT_SCALAR_SRC:
        return 'direct'
    if t in _COMPUTED_SRC:
        return 'direct' if _result_type(fdef) in _SCALAR_RESULT_TYPES else None
    return None


def _match_text_sql(fdef: dict, col: str):
    """SQL expression for a field's Baserow option-MATCH text, used to PREVIEW the
    options a conversion will create. A date result (date field OR date-result
    formula -- both expose date_format/date_include_time/date_time_format) matches
    by its DISPLAY, rendered with to_char (masks from a fixed enum -> safe to
    inline; times use the PG session TZ = UTC, matching Baserow's default display).
    Every other scalar result matches by raw ::text. col is `field_<int>` -> safe."""
    if _result_type(fdef) == 'date':
        dm = _DATE_FMT_MASK.get(fdef.get('date_format'), 'YYYY-MM-DD')
        if fdef.get('date_include_time'):
            tm = 'HH24:MI' if str(fdef.get('date_time_format')) == '24' else 'HH12:MI AM'
            return f"to_char({col}, '{dm} {tm}')"
        return f"to_char({col}::date, '{dm}')"
    return f"btrim({col}::text)"


def _distinct_col_values(table_id: int, field_id: int, cap: int, expr: str = None):
    """Distinct non-empty MATCH-text values of a column (LIMIT cap+1, asc). Returns
    (values[:cap], truncated). `expr` defaults to btrim(::text) (the match text for
    every scalar except dates); the endpoint passes a to_char expression for dates.
    btrim dedupes whitespace-only variants. table_id/field_id are ints and expr is
    built from field ids + fixed masks -> safe to format into the statement."""
    col = _sid.col(field_id)
    match = expr or f"btrim({col}::text)"
    tbl_name = _sid.tbl(table_id)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            f'SELECT DISTINCT {match} AS v FROM {tbl_name} '
            f'WHERE trashed = false AND {col} IS NOT NULL AND {match} <> %s '
            f'ORDER BY v ASC LIMIT %s',
            ('', cap + 1),
        )
        vals = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()
    return vals[:cap], len(vals) > cap


@router.get("/api/raw/tables/{table_id}/fields/{field_id}/distinct-values")
def field_distinct_values(table_id: int, field_id: int, _user=Depends(get_current_user)):
    """Distinct MATCH-text values of one column, so FieldEditorModal can pre-fill an
    accurate, editable preview of the options a scalar->select conversion will
    create (Baserow maps values to options by exact string; with no options every
    value is wiped). Works for EVERY preservable scalar -- non-dates ship their raw
    ::text, dates ship their to_char-rendered display. `strategy` ('direct' |
    'twostep' for dates) is echoed for clarity; the values are exact either way.
    Owner/schema-edit gated, tenant-guarded, role-blocked 404."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    fdef = _br_j(f"/api/database/fields/{field_id}/")
    strategy = _select_conv_strategy(fdef)
    if strategy is None:
        return JSONResponse({"values": [], "truncated": False, "cap": _DISTINCT_VALUES_CAP, "strategy": None})
    vals, truncated = _distinct_col_values(table_id, field_id, _DISTINCT_VALUES_CAP, expr=_match_text_sql(fdef, f"field_{field_id}"))
    return JSONResponse({"values": vals, "truncated": truncated, "cap": _DISTINCT_VALUES_CAP, "strategy": strategy})


def _derive_preserving_options(table_id: int, field_id: int, fdef: dict, strategy: str):
    """Build select_options [{value,color}] from a field's existing values so a
    conversion to single/multiple select KEEPS its data (Baserow maps a value to an
    option by exact text). 'direct' derives from the field's MATCH text directly
    (::text, or to_char for a date result). 'twostep' (date FIELD) first flips the
    field to `text` -- Baserow renders its canonical display -- then derives ::text
    from that, a safety net for exotic timezone configs to_char might not match.
    Returns the option list, or None when there is nothing to preserve (no rows).
    Raises 422 when the distinct count exceeds the cap, refused BEFORE any mutation
    so a field is never half-converted. Two-step failure mode: if the field was
    flipped to text but the final select PATCH later fails, the column stays text
    with every value intact -- safe, no data loss."""
    if strategy == 'twostep':
        # cap-check on the ORIGINAL column first -> never mutate an over-cap field
        _, pre_trunc = _distinct_col_values(table_id, field_id, _DISTINCT_VALUES_CAP)
        if pre_trunc:
            raise HTTPException(422, f"This field has more than {_DISTINCT_VALUES_CAP} distinct values -- too many to turn into select options. Reduce the distinct values first.")
        # round-trip through text so values get Baserow's canonical display text
        _br_j(f"/api/database/fields/{field_id}/", method="PATCH",
              body={"type": "text"}, raise_400_as_422=True)
        invalidate_schema_cache(table_id, field_id)
        expr = None  # column is now text -> raw ::text is the match text
    else:
        expr = _match_text_sql(fdef, f"field_{field_id}")
    vals, truncated = _distinct_col_values(table_id, field_id, _DISTINCT_VALUES_CAP, expr=expr)
    if truncated:
        raise HTTPException(422, f"This field has more than {_DISTINCT_VALUES_CAP} distinct values -- too many to turn into select options.")
    if not vals:
        return None
    return [{"value": v, "color": _SELECT_OPTION_COLORS[i % len(_SELECT_OPTION_COLORS)]}
            for i, v in enumerate(vals)]


@router.get("/api/raw/tables/{table_id}/views")
def list_raw_table_views(table_id: int, _user=Depends(get_current_user)):
    """List views (grid, gallery, kanban, …) of a table for the link_row
    limit-to-view picker in FieldEditorModal (S1b). Schema-edit gated,
    tenant-guarded. Returns [{id, name, type}] in Baserow display order."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    data = _br_j(f"/api/database/views/table/{table_id}/")
    views = data.get("results", data) if isinstance(data, dict) else (data or [])
    return JSONResponse([
        {"id": v["id"], "name": v["name"], "type": v.get("type", "")}
        for v in (views or [])
    ])


@router.post("/api/raw/tables/{table_id}/fields")
def create_raw_field(table_id: int, body: dict, _user=Depends(get_current_user),
                     x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    """Create a field via Baserow REST (admin JWT — static tokens lack schema perms).
    Schema-edit gated (S4). Baserow validates; a 400 comes back as 422 with a readable message."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    guard_field_create(_user, table_id, body)   # T2456: exactly the approved payload, once; T2147 (S-20): a PAT only while applying a proposal that names this table
    # T136 S5: everything this request writes through _br_j registers in
    # Baserow's action log under the caller's per-tab session + ONE group id
    # -> a single native undo step (sync handler => the contextvar lives in a
    # request-local context copy, no reset needed).
    set_undo_session(x_edablo_session)
    payload = _clean_field_body(body, _user)
    if not payload.get("name"):
        raise HTTPException(422, {"code": 'field_name_required', "params": {"message": 'Field name is required'}})
    if not payload.get("type"):
        raise HTTPException(422, {"code": 'field_type_required', "params": {"message": 'Field type is required'}})
    # T6: every cross-table link_row field is bidirectional. Force Baserow's
    # has_related_field=True so a matching reverse field is always created on
    # the target table (no one-sided orphan links). Default is already True,
    # but we set it explicitly so the panel can never opt out, even if a client
    # sends false. (Verified against the live Baserow: omitting the flag or
    # sending true creates the reverse field; false suppresses it.)
    # T208: self-referencing links are the exception. Baserow hard-rejects a
    # related field on them (ERROR_SELF_REFERENCING_LINK_ROW_CANNOT_HAVE_RELATED_FIELD,
    # verified empirically on table 932), so forcing the flag made every
    # self-link create fail with 422. Skip/strip the flag when the link targets
    # its own table; a reverse field cannot exist there anyway.
    if payload.get("type") == "link_row":
        if str(payload.get("link_row_table_id")) == str(table_id):
            payload.pop("has_related_field", None)
        else:
            payload["has_related_field"] = True
    created = _br_j(f"/api/database/fields/table/{table_id}/", method="POST",   # T2269: 120 s, Baserow took 64 s once
                    body=payload, raise_400_as_422=True, timeout=120)
    invalidate_schema_cache(table_id)
    note_field(_user, table_id, created, lambda: _br_j(f"/api/database/fields/{int(created['id'])}/", method="DELETE"))   # T2676
    # T6: the reverse field lands on the target table -> drop its schema cache
    # too so the next read of that table sees the new field immediately.
    rel_tid = created.get("link_row_table_id")
    rel_fid = created.get("link_row_related_field_id")
    if created.get("type") == "link_row" and rel_tid:
        invalidate_schema_cache(int(rel_tid))
        # T6: name the reverse field "<source table> - <source field>" from the
        # start (Baserow only adds the field name on a 2nd link to the same
        # table; we always do it so it is clear which source field it mirrors).
        # Fail-open: a name collision on the target leaves Baserow's default.
        if rel_fid:
            try:
                src_tbl = _br_j(f"/api/database/tables/{table_id}/").get("name", "")
                new_name = f"{src_tbl} - {created.get('name', '')}".strip(" -")
                if new_name:
                    _br_j(f"/api/database/fields/{rel_fid}/", method="PATCH",
                          body={"name": new_name}, raise_400_as_422=True)
            except Exception as exc:
                print(f"[T6] reverse-field rename skipped: {exc}")
    _schema_audit("create_field", table_id, created.get("id"), {"field": created}, _user)
    return JSONResponse(created)


@router.patch("/api/raw/tables/{table_id}/fields/{field_id}")
def update_raw_field(table_id: int, field_id: int, body: dict, _user=Depends(get_current_user),
                     x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    """Update a field (name / type / options) via Baserow REST. Schema-edit
    gated (S4). Reads the before-snapshot first so the schema audit carries
    {before, after}."""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"], field_id, body=body,   # T723 S0, T2660
                                  before=lambda: _br_j(f"/api/database/fields/{field_id}/"))
    _require_field_in_table(field_id, table_id)
    _refuse_blocked_field(_user, table_id, field_id)   # T2428 p.1
    guard_field_update(_user, table_id, field_id, body,
                       before=lambda: _br_j(f"/api/database/fields/{field_id}/"))   # T2456: what a rollback may write back; T2096: a PAT may not send type/primary; T2147: and only what its proposal names on this field
    # T136 S5: tag this mutation (incl. helper _br_j writes, e.g. the
    # multi->single link re-trim batch) with the tab session + one group id.
    set_undo_session(x_edablo_session)
    payload = _clean_field_body(body, _user)
    if not payload:
        raise HTTPException(422, {"code": 'nothing_to_update', "params": {"message": 'Nothing to update'}})
    before = _br_j(f"/api/database/fields/{field_id}/")
    # Baserow's formula serializer is NOT partial: EVERY PATCH touching a
    # formula field demands `formula` in the body -- even a rename-only edit,
    # with or without `type` (verified on live 2.2.2: {"name": ...} alone ->
    # 400 "formula: This field is required"). Inject the current formula from
    # the before-snapshot so the client may omit an unchanged one. Resending it
    # triggers Baserow's recompile (the 120s PATCH ceiling below covers it).
    # Bare `formula` fields only (count/rollup/lookup have their own params).
    if before.get("type") == "formula" and payload.get("type") in (None, "formula") \
            and "formula" not in payload:
        payload["formula"] = before.get("formula")
    # Value-preserving select conversion: turning a field into a single/multiple
    # select must keep the data (Baserow maps values to options by exact string ->
    # no matching option == every cell NULL). Every preservable field (scalars plus
    # scalar-result count/formula/rollup) is pre-filled with an accurate options
    # preview by the frontend; the save path differs by how Baserow matches:
    #  - 'direct' (non-date scalars + computed scalar results): the field's
    #    ::text/display IS the match text, so the supplied options map 1:1 -> respect
    #    them as-is; auto-derive only when none were given (removing an option then
    #    wipes those cells on purpose, like Baserow itself).
    #  - 'twostep' (date FIELD): Baserow matches by DISPLAY, so flip the field to
    #    text first (Baserow renders its canonical display) and derive from that.
    #    Keep the caller's options/colours first (the pre-filled, possibly edited
    #    preview), then append any derived value they don't have -> values always
    #    preserved, even if the to_char preview diverged on an exotic date config.
    _strategy = _select_conv_strategy(before) if payload.get("type") in ("single_select", "multiple_select") else None
    if _strategy == 'direct':
        if not payload.get("select_options"):
            _d = _derive_preserving_options(table_id, field_id, before, _strategy)
            if _d is not None:
                payload["select_options"] = _d
    elif _strategy == 'twostep':
        _d = _derive_preserving_options(table_id, field_id, before, _strategy)
        if _d is not None:
            _prov = payload.get("select_options") or []
            _have = {o.get("value") for o in _prov}
            payload["select_options"] = _prov + [o for o in _d if o.get("value") not in _have]
    _log_removed = _keep_option_ids(table_id, field_id, before, payload)   # T2302: an option without an id empties its cells
    # Multi -> single link flip: snapshot the first link of each row that has >1
    # link (surplus only) before Baserow commits the multiplicity change, then
    # trim those rows to one afterwards (see _trim_links_to_first). before/payload
    # tell us this is a true multi->single transition; anything else skips it. No
    # surplus links -> empty snapshot, no-op trim, as fast as Baserow's own flip.
    _link_to_single = (
        before.get("type") == "link_row"
        and before.get("link_row_multiple_relationships") is not False
        and payload.get("link_row_multiple_relationships") is False
    )
    _link_firsts = _link_surplus_first_per_row(table_id, field_id) if _link_to_single else None
    # A type change (esp. link multi->single) makes Baserow rewrite every row's
    # links; on a large table this runs well past _br_j's default 30s. Give the
    # schema PATCH a generous ceiling so a slow-but-legitimate conversion finishes
    # instead of surfacing a false 502 (the client mirrors this: 150s fetch
    # timeout + Save spinner). Fast conversions still return immediately.
    after = _br_j(f"/api/database/fields/{field_id}/", method="PATCH",
                  body=payload, raise_400_as_422=True, timeout=120)
    _log_removed(_user)   # T2475: a history entry on every record that lost the option
    if _link_firsts is not None:
        # Fail-open: the field is already single and Baserow keeps the data, so a batch
        # hiccup only leaves rows untrimmed (no loss) -- log, don't 500 a done update.
        try:
            _trim_links_to_first(table_id, field_id, _link_firsts)
        except Exception as exc:
            print(f"[link multi->single] trim-to-first failed for field {field_id}: {exc}")
    invalidate_schema_cache(table_id, field_id)
    action = "rename_field" if set(payload.keys()) <= {"name", "description"} else "update_field"
    _schema_audit(action, table_id, field_id, {"before": before, "after": after}, _user)
    return JSONResponse(after)


# ── T136 S5: native schema undo/redo (proxy) ────────────────────────────────
# Undoes/redoes the LATEST schema action of THIS tab on the table. Matching =
# admin-JWT user + ClientSessionId + table scope: data writes (empty session, S0)
# and other tabs are unreachable. Grid refresh rides the SSE field_* forwarding.
def _schema_undo_redo(direction: str, body: dict, session, _user) -> dict:
    _require_schema_edit(_user)
    try:
        table_id = int(body.get("tableId") or body.get("table_id") or 0)
    except (TypeError, ValueError):
        table_id = 0
    if not table_id:
        raise HTTPException(422, {"code": "table_id_required", "params": {"message": "tableId is required"}})
    require_table_in_tenant(table_id, _user["tenant_id"])
    sid = sanitize_session_id(session)
    if not sid:
        raise HTTPException(400, "Missing X-Edablo-Session header")
    log_options = _watch_options(table_id, _user)   # T2475: cells an undone option removal gives back
    res = br_schema_undo_redo(direction, sid, table_id)
    log_options()
    invalidate_schema_cache(table_id)   # the undone action may have changed the schema
    acts = [a.get("action_type") for a in (res.get("actions") or []) if isinstance(a, dict)]
    return {"result_code": res.get("result_code"), "actions": acts}


@router.post("/api/raw/schema/undo")
def schema_undo(body: dict, _user=Depends(get_current_user),
                x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    return _schema_undo_redo("undo", body, x_edablo_session, _user)


@router.post("/api/raw/schema/redo")
def schema_redo(body: dict, _user=Depends(get_current_user),
                x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    return _schema_undo_redo("redo", body, x_edablo_session, _user)


@router.delete("/api/raw/tables/{table_id}/fields/{field_id}")
def delete_raw_field(table_id: int, field_id: int, force: bool = False, _user=Depends(get_current_user)):
    """Delete a field — recoverable for the trash window (T1045; supersedes the
    "no undo" of D3=A 2026-06-11). D3's owner-only rule fell to T1151 -- the gate
    below is the schema-edit bar. The confirm lives in FieldEditorModal; the server
    snapshots the full field definition into the schema audit before deleting.
    Baserow itself refuses to delete a primary field (passthrough 422).

    Deliberately NOT wrapped in set_undo_session: Baserow's action log only
    lives MINUTES_UNTIL_ACTION_CLEANED_UP (120) and is per tab, while the trash
    entry survives HOURS_UNTIL_TRASH_PERMANENTLY_DELETED (72h) — so undo runs
    through restore_raw_field below. Tagging this call would also drop an
    untracked action on top of the native stack and make the schema undo proxy
    undo the WRONG step (invariant in state/schemaUndo.js)."""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"], field_id)   # T723 S0
    _require_field_in_table(field_id, table_id)
    _refuse_blocked_field(_user, table_id, field_id)   # T2428 p.1
    guard_field_delete(_user, field_id, table_id, force)   # T2468: `force` exists only to be refused for a token (this route has no gate to skip); T2456: + the column is empty, once; T2095: a PAT only as an applied proposal's inverse
    before = _br_j(f"/api/database/fields/{field_id}/")
    _br_j(f"/api/database/fields/{field_id}/", method="DELETE", raise_400_as_422=True)
    invalidate_schema_cache(table_id, field_id)
    _schema_audit("delete_field", table_id, field_id, {"field": before}, _user)
    return JSONResponse({"ok": True, "deleted": field_id})


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/restore")
def restore_raw_field(table_id: int, field_id: int, _user=Depends(get_current_user)):
    """Bring a deleted field back from the Baserow trash (T1045).

    Deleting a field through the panel is a Baserow SOFT delete: database_field
    keeps the row with trashed=true, core_trashentry gets an entry, and the
    physical field_XXXX column stays on the table with its values. Verified on
    live 2026-08-17 (fields 13775/13776, deleted a day earlier, columns still
    populated 2/2). Restoring therefore returns the field WITH its data, which
    neither a snapshot (browse-only) nor Recovery (rows over the intersection of
    columns) can do.

    Window: HOURS_UNTIL_TRASH_PERMANENTLY_DELETED (72h by default). Past it Baserow drops the column
    and only a snapshot/backup holds the values, hence the explicit 410 instead of a generic failure.
    Gated and tenant-guarded like the delete it reverses (a PAT: T2227 guard). Cannot resurrect
    a field from another table: the trashed row must belong to table_id."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    guard_field_restore(_user, table_id, field_id)   # T2227: a PAT only as its proposal's undo

    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT trashed FROM database_field WHERE id = %s AND table_id = %s",
            (field_id, table_id))
        row = cur.fetchone()
        if not row:
            # purged (or never this table's) — nothing left to restore
            raise HTTPException(410, {"code": "field_purged", "params": {"message":
                "This field is past the trash window and can no longer be restored. "
                "Its values may still be readable in a snapshot."}})
        if not row[0]:
            return JSONResponse({"ok": True, "restored": field_id, "already_live": True})
    finally:
        conn.close()

    # Baserow's trash API takes a parent id ONLY for item types that need one to
    # be addressed (a row needs its table). A field is addressed by its own id
    # and passing parent_trash_item_id is rejected outright with
    # ERROR_PARENT_ID_MUST_NOT_BE_PROVIDED — so the row-restore shape in
    # router_trash_api does NOT transfer here. Verified on sandbox 2026-08-17:
    # field deleted -> trashed=true, column and values kept -> restore ->
    # trashed=false with every value still in place.
    _br_j("/api/trash/restore/", method="PATCH",
          body={"trash_item_type": "field", "trash_item_id": field_id})
    invalidate_schema_cache(table_id, field_id)
    _schema_audit("restore_field", table_id, field_id, {"source": "trash"}, _user)
    return JSONResponse({"ok": True, "restored": field_id})


# Purge age is Baserow's HOURS_UNTIL_TRASH_PERMANENTLY_DELETED (docker-compose,
# service `baserow`). The panel needs it only to show a deadline, so it reads
# its own copy and falls back to the Baserow default. This value must never be
# HIGHER than Baserow's: promising a window that has already closed is the one
# direction of drift that costs data.
try:
    _TRASH_HOURS = int(os.getenv("BASEROW_TRASH_HOURS") or 72)
except (TypeError, ValueError):
    _TRASH_HOURS = 72


@router.get("/api/raw/tables/{table_id}/trashed-fields")
def list_trashed_fields(table_id: int, _user=Depends(get_current_user)):
    """Deleted fields of this table that are still restorable, newest first.

    The counterpart to restore_raw_field: undo (Ctrl+Z) covers the reflex, this
    covers the next morning - it is session independent and survives a reload,
    so the owner can find a field deleted yesterday without knowing its name.

    Only entries Baserow has not yet marked for permanent deletion are listed:
    a field whose entry is gone cannot be restored, and offering it would be a
    promise the trash can no longer keep. Owner-only and tenant-guarded like
    every other field endpoint here.
    """
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT f.id, f.name, te.trashed_at, "
            "       te.trashed_at + make_interval(hours => %s) AS purge_at "
            "FROM database_field f "
            "JOIN core_trashentry te ON te.trash_item_type = 'field' "
            "  AND te.trash_item_id = f.id "
            "WHERE f.table_id = %s AND f.trashed = true "
            "  AND te.should_be_permanently_deleted = false "
            "ORDER BY te.trashed_at DESC",
            (_TRASH_HOURS, table_id),
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    now = datetime.now(timezone.utc)
    return JSONResponse({"list": [{
        "id": r[0],
        "name": r[1],
        "trashed_at": r[2].isoformat() if r[2] else None,
        "purge_at": r[3].isoformat() if r[3] else None,
        # negative would mean the cleanup job is behind; clamp so the UI never
        # advertises a window that has already closed
        "hours_left": max(0, int((r[3] - now).total_seconds() // 3600)) if r[3] else 0,
    } for r in rows], "window_hours": _TRASH_HOURS})


# -- T1049: the same trash, one level up ------------------------------------
# Deleting a table is a soft delete too: core_trashentry holds a 'table' entry
# and database_table_XXXX survives with its rows. Its fields are marked trashed
# by CASCADE and get NO entry of their own, which is why they never show up in
# list_trashed_fields and cannot be restored one by one - the table's entry is
# what covers them. Restoring the table brings them back together.
#
# Confirmed against Baserow 2.3.3 source, not guessed: TrashableItemType
# .requires_parent_id defaults to False and TableTrashableItemType does not
# override it, so a table restore takes NO parent_trash_item_id - same shape as
# a field (which is rejected outright when a parent is supplied).


def _trashed_table_entry(table_id: int, app_ids):
    """The still-pending trash entry for a trashed table the tenant owns.

    require_table_in_tenant cannot be used here: it is written for LIVE tables
    and would 404 on every trashed one. The isolation set is the same though -
    the table's database_id must be one of the tenant's apps - so a table id
    from another tenant is indistinguishable from a non-existent one.
    """
    if not app_ids:
        return None
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT t.id, t.name, te.trashed_at "
            "FROM database_table t "
            "JOIN core_trashentry te ON te.trash_item_type = 'table' "
            "  AND te.trash_item_id = t.id "
            "WHERE t.id = %s AND t.database_id = ANY(%s) AND t.trashed = true "
            "  AND te.should_be_permanently_deleted = false",
            (table_id, list(app_ids)),
        )
        return cur.fetchone()
    finally:
        conn.close()


@router.get("/api/raw/trashed-tables")
def list_trashed_tables(_user=Depends(get_current_user)):
    """Deleted tables of this tenant that are still restorable, newest first.

    field_count is the number of fields that would come back WITH the table -
    the answer to "what exactly am I getting back", which the per-field list
    cannot give for a cascade.
    """
    _require_schema_edit(_user)
    app_ids = tenant_app_ids(_user["tenant_id"])
    if not app_ids:
        return JSONResponse({"list": [], "window_hours": _TRASH_HOURS})
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT t.id, t.name, te.trashed_at, "
            "       te.trashed_at + make_interval(hours => %s) AS purge_at, "
            "       (SELECT count(*) FROM database_field f "
            "         WHERE f.table_id = t.id AND f.trashed = true) AS field_count "
            "FROM database_table t "
            "JOIN core_trashentry te ON te.trash_item_type = 'table' "
            "  AND te.trash_item_id = t.id "
            "WHERE t.database_id = ANY(%s) AND t.trashed = true "
            "  AND te.should_be_permanently_deleted = false "
            "ORDER BY te.trashed_at DESC",
            (_TRASH_HOURS, list(app_ids)),
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    now = datetime.now(timezone.utc)
    return JSONResponse({"list": [{
        "id": r[0],
        "name": r[1],
        "trashed_at": r[2].isoformat() if r[2] else None,
        "purge_at": r[3].isoformat() if r[3] else None,
        "hours_left": max(0, int((r[3] - now).total_seconds() // 3600)) if r[3] else 0,
        "field_count": r[4],
    } for r in rows], "window_hours": _TRASH_HOURS})


@router.post("/api/raw/tables/{table_id}/restore")
def restore_raw_table(table_id: int, _user=Depends(get_current_user)):
    """Bring a deleted table back with its fields and rows (T1049 S1).

    Distinct from .../fields/{field_id}/restore one level down, and the only
    way to recover a cascade-trashed field.
    """
    _require_schema_edit(_user)
    guard_table_restore(_user, table_id)   # T2227: a PAT only as its proposal's undo
    app_ids = tenant_app_ids(_user["tenant_id"])
    if not _trashed_table_entry(table_id, app_ids):
        raise HTTPException(404, {"code": "trash_entry_gone", "params": {"message":
            "This table is not in the trash. Its rows can still be read from a "
            "Recovery point, but the table itself has to be recreated by hand."}})
    _br_j("/api/trash/restore/", method="PATCH", body={
        "trash_item_type": "table",
        "trash_item_id": int(table_id),
    }, raise_400_as_422=True)
    invalidate_schema_cache(table_id, None)
    _schema_audit("restore_table", table_id, None, {"source": "trash"}, _user)
    return JSONResponse({"ok": True, "restored": table_id})


def _pg_reorder_field(table_id: int, field_id: int, before_id):
    """Move field_id before before_id (or to end if None) via direct PG order-column update.
    Baserow 2.2.2 has no REST endpoint for field reordering — we manipulate
    database_field."order" (consecutive integers) directly.
    Creates and closes its own PG connection; raises on failure."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        if before_id is not None:
            cur.execute(
                'SELECT "order" FROM database_field WHERE id=%s AND table_id=%s AND trashed=false',
                (before_id, table_id),
            )
            row = cur.fetchone()
            if row:
                target_order = row[0]
                with conn:
                    # Shift every field at or after the target slot up by 1 (skip moving field)
                    cur.execute(
                        'UPDATE database_field SET "order"="order"+1 '
                        'WHERE table_id=%s AND "order">=%s AND id!=%s AND trashed=false',
                        (table_id, target_order, field_id),
                    )
                    cur.execute(
                        'UPDATE database_field SET "order"=%s WHERE id=%s',
                        (target_order, field_id),
                    )
        else:
            cur.execute(
                'SELECT COALESCE(MAX("order"), 0) FROM database_field '
                'WHERE table_id=%s AND trashed=false AND id!=%s',
                (table_id, field_id),
            )
            max_ord = cur.fetchone()[0]
            with conn:
                cur.execute(
                    'UPDATE database_field SET "order"=%s WHERE id=%s',
                    (max_ord + 1, field_id),
                )
    finally:
        conn.close()


def _next_field_id_in_order(table_id: int, after_id: int, exclude_id: int = None):
    """Id of the field immediately AFTER after_id in this table's live Baserow
    order (database_field."order"), or None if after_id is last. exclude_id (the
    field being moved/created) is dropped from the list so "insert right of the
    last column" correctly yields None (= move to end). Reads PG directly — the
    same source of truth Baserow uses — so positioning never depends on the
    client's per-view column order, which can differ from the PG `order`.
    Mirrors how field duplication computes its placement."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            'SELECT id FROM database_field '
            'WHERE table_id=%s AND NOT trashed ORDER BY "order" ASC, id ASC',
            (table_id,),
        )
        ids = [r[0] for r in cur.fetchall() if r[0] != exclude_id]
    finally:
        conn.close()
    try:
        i = ids.index(int(after_id))
    except ValueError:
        return None
    return ids[i + 1] if i + 1 < len(ids) else None


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/options")
def add_select_options(table_id: int, field_id: int, body: dict, _user=Depends(get_current_user),
                       x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    """Append options to a single/multiple-select field (T72-S7 — create missing
    options during Excel import). Schema-edit gated. Sends the EXISTING options
    WITH their ids (so Baserow keeps them + every row assignment) plus the new
    values (colours auto-assigned from the palette); dedups new values against
    existing (case/whitespace-insensitive) and each other; caps additions at 200.
    Returns the updated option list [{id,value}] so the client resolves value→id."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    _refuse_blocked_field(_user, table_id, field_id)   # T2428 p.1
    values = body.get("values") if isinstance(body, dict) else None
    if not isinstance(values, list) or not values:
        raise HTTPException(422, {"code": 'values_must_be_list', "params": {"message": "'values' must be a non-empty list"}})
    before = _br_j(f"/api/database/fields/{field_id}/")
    if before.get("type") not in ("single_select", "multiple_select"):
        raise HTTPException(422, {"code": 'field_not_select', "params": {"message": 'Field is not a select field'}})
    existing = before.get("select_options") or []
    have = {str(o.get("value", "")).strip().lower() for o in existing}
    additions, seen = [], set()
    for v in values:
        s = str(v).strip()
        k = s.lower()
        if not s or k in have or k in seen:
            continue
        seen.add(k)
        additions.append(s)
        if len(additions) >= 200:
            break
    if not additions:  # nothing new -> idempotent no-op: no Baserow action, added=0 tells the client to skip the undo step
        return JSONResponse({"added": 0, "select_options": [{"id": o.get("id"), "value": o.get("value")} for o in existing]})
    base = len(existing)
    payload = {"select_options": (
        [{"id": o.get("id"), "value": o.get("value"),
          "color": o.get("color") or _SELECT_OPTION_COLORS[i % len(_SELECT_OPTION_COLORS)]}
         for i, o in enumerate(existing)]
        + [{"value": s, "color": _SELECT_OPTION_COLORS[(base + i) % len(_SELECT_OPTION_COLORS)]}
           for i, s in enumerate(additions)]
    )}
    # T136 S5 tail: tag the option append with the caller tab's schema-undo
    # session -> the update_field action becomes reachable by the undo proxy.
    set_undo_session(x_edablo_session)
    after = _br_j(f"/api/database/fields/{field_id}/", method="PATCH", body=payload, raise_400_as_422=True)
    invalidate_schema_cache(table_id, field_id)
    _schema_audit("add_select_options", table_id, field_id,
                  {"added": additions, "field_type": before.get("type")}, _user)
    opts = after.get("select_options") or []
    return JSONResponse({"added": len(additions), "select_options": [{"id": o.get("id"), "value": o.get("value")} for o in opts]})


@router.post("/api/raw/tables/{table_id}/fields/{field_id}/duplicate")
def duplicate_raw_field(table_id: int, field_id: int, body: dict, _user=Depends(get_current_user),
                        x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    """Duplicate a field (schema only, or schema + data for scalar types).
    Body: {"duplicate_data": bool, "name": str (optional custom name)}.
    - Fetches ordered field list to place the copy right after the original.
    - Uses custom name if provided; otherwise auto-generates 'Name copy / copy 2 …'.
    - Scalar types (text/number/boolean/date/rating/duration/url/email/phone):
      PG UPDATE copies cell values. Select/linked/computed: structure only.
    Schema-edit gated (S4); tenant-guarded; audited."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    _refuse_blocked_field(_user, table_id, field_id)   # T2428 p.1
    # T136 S5: the create POST below registers create_field in Baserow's action
    # log -- tag it with the caller's per-tab session so the native schema-undo
    # proxy can reach it (undo trashes the copy incl. its PG-copied data; redo
    # restores it from trash). The PG reorder/data-copy steps register no
    # actions and ride along with the field's trash/restore.
    set_undo_session(x_edablo_session)
    dup_data = bool(body.get("duplicate_data", False))
    custom_name = (body.get("name") or "").strip() or None

    # 1. Fetch original field definition + all fields for name-uniqueness check
    field_def = _br_j(f"/api/database/fields/{field_id}/")
    field_type = field_def.get("type", "")
    field_name = field_def.get("name", "Field")

    existing_raw = _br_j(f"/api/database/fields/table/{table_id}/?limit=1000")
    fields_list = (existing_raw if isinstance(existing_raw, list)
                   else existing_raw.get("results") or existing_raw.get("fields") or [])
    existing_names = {f["name"].lower() for f in fields_list}

    # before_id: compute from actual PG field order — most reliable source.
    # display order (frontend localStorage) can differ from the PG `order` column,
    # so never trust the client for this.
    before_id = None
    _pg = pg_connect()
    try:
        with _pg.cursor() as _cur:
            _cur.execute(
                'SELECT id FROM database_field '
                'WHERE table_id=%s AND NOT trashed ORDER BY "order" ASC',
                (table_id,)
            )
            _ordered = [r[0] for r in _cur.fetchall()]
        _orig_idx = _ordered.index(field_id) if field_id in _ordered else -1
        if _orig_idx >= 0 and _orig_idx + 1 < len(_ordered):
            before_id = _ordered[_orig_idx + 1]
    except Exception:
        pass  # non-fatal — will append at end if order can't be determined
    finally:
        _pg.close()

    # 2. Build payload — strip Baserow-managed / immutable keys
    _STRIP = frozenset([
        "id", "order", "primary", "read_only", "field_key",
        "related_fields", "immutable_type", "immutable_properties", "table_id",
    ])
    payload = {k: v for k, v in field_def.items() if k not in _STRIP}
    payload = _clean_field_body(payload, _user)   # T2428 p.2: the same tenant checks create/update run on a link target / through field

    # 3. Determine name: custom (from dialog) or auto-generated unique name
    if custom_name:
        payload["name"] = custom_name
    else:
        base_copy = f"{field_name} copy"
        candidate = base_copy
        suffix = 2
        while candidate.lower() in existing_names:
            candidate = f"{base_copy} {suffix}"
            suffix += 1
        payload["name"] = candidate

    # 4. Strip select option IDs so Baserow assigns fresh IDs
    if isinstance(payload.get("select_options"), list):
        payload["select_options"] = [
            {k: v for k, v in o.items() if k != "id"}
            for o in payload["select_options"]
        ]

    # 5. Create the new field via Baserow REST
    created = _br_j(f"/api/database/fields/table/{table_id}/", method="POST",
                    body=payload, raise_400_as_422=True)
    new_id = created.get("id")
    invalidate_schema_cache(table_id)
    _schema_audit("duplicate_field", table_id, new_id,
                  {"original_id": field_id, "duplicate_data": dup_data,
                   "field": created}, _user)

    # 6. Move the new field to sit right after the original (non-fatal on failure)
    if new_id:
        try:
            _pg_reorder_field(table_id, new_id, before_id)
            invalidate_schema_cache(table_id)
        except Exception:
            pass  # non-fatal — wrong position beats no field

    # 7. Optionally copy data via PG UPDATE for scalar types
    _SCALAR_COPY_TYPES = frozenset([
        "text", "long_text", "url", "email", "phone_number",
        "number", "rating", "duration", "boolean", "date",
    ])
    data_copied = False
    if dup_data and new_id and field_type in _SCALAR_COPY_TYPES:
        try:
            copy_field_roles(_user["tenant_id"], table_id, field_id, new_id, (_user.get("session") or {}).get("login"))
        except Exception as exc:
            _br_j(f"/api/database/fields/{new_id}/", method="DELETE")
            raise HTTPException(503, "The field was not copied: its access settings could not be saved") from exc
        conn = pg_connect()
        try:
            with conn:
                conn.cursor().execute(
                    f'UPDATE "{_sid.tbl(table_id)}" '
                    f'SET "{_sid.col(new_id)}" = "{_sid.col(field_id)}" '
                    f'WHERE NOT trashed',
                )
            data_copied = True
        except Exception:
            pass  # non-fatal — field was created, data not copied
        finally:
            conn.close()

    return JSONResponse({**created, "data_copied": data_copied})


@router.patch("/api/raw/tables/{table_id}/fields/{field_id}/move")
def move_raw_field(table_id: int, field_id: int, body: dict, _user=Depends(get_current_user)):
    """Reorder a field via direct PG order-column manipulation.
    Baserow 2.2.2 has no REST endpoint for this — we use _pg_reorder_field.
    Body: {before_id: int|null}  — place field_id BEFORE before_id (null = end), OR
          {after_field_id: int}  — place field_id immediately AFTER after_field_id;
          the neighbouring before_id is computed server-side from the LIVE PG order
          (never the client's column order). Used by Insert-right so it positions
          as reliably as field duplication. Schema-edit gated (S4)."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    _refuse_blocked_field(_user, table_id, field_id)   # T2428 p.1
    before_id = body.get("before_id")
    after_id = body.get("after_field_id")
    if after_id is not None and before_id is None:
        before_id = _next_field_id_in_order(table_id, request_int(after_id, "after_field_id"), exclude_id=field_id)
    try:
        _pg_reorder_field(table_id, field_id, before_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise upstream_error(exc, "Failed to move field", "router_rawdata_fields.move")
    invalidate_schema_cache(table_id)
    _schema_audit("move_field", table_id, field_id, {"before_id": before_id, "after_field_id": after_id}, _user)
    return JSONResponse({"ok": True})


@router.post("/api/raw/tables/{table_id}/set-primary-field")
def set_primary_field(table_id: int, body: dict, _user=Depends(get_current_user)):
    """Change the primary field for a table via a direct PG transaction.
    Owner-only — Baserow exposes no REST endpoint for this operation.
    Atomically clears the existing primary flag and sets the new one, then
    invalidates all schema caches so the next request re-reads live state.
    The old and new field IDs are recorded in panel.schema_audit."""
    _require_schema_edit(_user)
    require_table_for_schema_edit(table_id, _user["tenant_id"])   # T723 S0
    field_id = body.get("field_id")
    if not isinstance(field_id, int) or field_id <= 0:
        raise HTTPException(422, {"code": 'field_id_invalid', "params": {"message": 'field_id must be a positive integer'}})
    _require_field_in_table(field_id, table_id)
    _refuse_blocked_field(_user, table_id, field_id)   # T2428: the primary field labels every link
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            'SELECT id FROM database_field WHERE table_id=%s AND "primary"=true AND trashed=false',
            (table_id,)
        )
        old_row = cur.fetchone()
        old_primary_id = old_row[0] if old_row else None
        if old_primary_id == field_id:
            return JSONResponse({"ok": True, "unchanged": True})
        _require_field_has_column(cur, table_id, field_id)   # T2204: Baserow's own rule never runs on this PG path
        with conn:
            cur.execute(
                'UPDATE database_field SET "primary"=false WHERE table_id=%s AND "primary"=true',
                (table_id,)
            )
            cur.execute(
                'UPDATE database_field SET "primary"=true WHERE id=%s AND table_id=%s AND trashed=false',
                (field_id, table_id)
            )
        # Move the new primary to the leftmost column. Views that follow the PG
        # field order (Raw Data builds its column order straight from the
        # schema) then show the primary first, matching the user's expectation
        # that "the primary field lives on the left". Reuses the proven
        # _pg_reorder_field helper (same path as field duplicate) which reads
        # the target slot from the live PG "order" column — never from client display order.
        # Non-fatal: the primary flag is already committed; position is cosmetic, so no 500.
        try:
            cur.execute(
                'SELECT id FROM database_field '
                'WHERE table_id=%s AND NOT trashed AND id!=%s '
                'ORDER BY "order" ASC, id ASC LIMIT 1',
                (table_id, field_id)
            )
            _first = cur.fetchone()
            if _first:
                _pg_reorder_field(table_id, field_id, _first[0])
        except Exception:
            pass
        invalidate_schema_cache(table_id)
        _schema_audit("change_primary_field", table_id, field_id,
                      {"old_primary_id": old_primary_id, "new_primary_id": field_id}, _user)
        return JSONResponse({"ok": True, "new_primary_id": field_id})
    except HTTPException:
        raise
    except Exception as exc:
        raise upstream_error(exc, "Failed to set primary field", "router_rawdata_fields.primary")
    finally:
        conn.close()
