# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_backup.py -- T2113 (AI Builder C2): the two things a HIGH-RISK
# proposal needs before a person may approve it, and before the client runs it.
#
#   impact(current, proposal)   what the op will DO to data and to the interface,
#                               read live for the review screen: how many cells
#                               hold a value, how many a type change keeps and
#                               how many it drops (with samples), which pages /
#                               widgets / formulas / automations use the field or
#                               table and will break. Nothing is written.
#   make(current, proposal, pid) the BACKUP, made by the server at the `applying`
#                               lock, one moment before the client's destructive
#                               call: the field definition and every cell value
#                               (type change, field delete) or every row (table
#                               delete), as Baserow's REST pager serves them, plus
#                               a tenant snapshot when the op is a table delete
#                               (the DELETE route itself demands one from the last
#                               48 h) or when the export had to be cut.
#
# WHY THE SERVER MAKES THE BACKUP although the CLIENT runs the op (invariant
# T1754: no server-side executor). A backup is a READ of the tenant's data into
# the proposal row -- it changes nothing in the customer's structure or rows --
# and it has to exist BEFORE the destructive call or it is not a backup. Letting
# the browser read 20 000 rows through the pager and post them back would make
# the safety net as reliable as the reviewer's Wi-Fi. The snapshot is the same
# kind of thing: snapshot_manager.create_snapshot copies the tenant's tables into
# a schema of its own, which Settings > Snapshots already lets an owner do by
# clicking, and router_rawdata_convert already does unasked before a relational
# conversion. Neither is a write to what the customer sees.
#
# WHAT THE BACKUP IS FOR. The three undos (state/proposalApply.js runInverse):
#   field.restore_type     PATCH the field back to `before`, then write the saved
#                          values back row by row (bulk-patch) -- Baserow's own
#                          type conversion is lossy both ways, so without the
#                          export an undo would restore an EMPTY column.
#   field.restore_trashed  Baserow trash restore (72 h) brings the column back
#                          WITH its values; past the window the export is what
#                          is left (downloadable from the review page).
#   table.restore_trashed  Baserow trash restore (72 h); past it, the snapshot.
# Retention: the backup lives as long as the proposal row (ai_proposals.
# PURGE_AFTER_MONTHS, 12 months). The trash window is Baserow's, 72 h by default
# (BASEROW_TRASH_HOURS). Both are said on the review screen, not assumed.
#
# LIMITS, stated rather than hidden. The export stops at MAX_ROWS rows or
# MAX_BYTES of JSON (`truncated: true`); a truncated export is NOT a backup of
# the values, so make() then takes a snapshot regardless of the op, and the
# review screen says the undo of a type change will restore only the exported
# rows. A table of 200 000 rows is a Recovery job, not a JSON blob.

import json
import time

from fastapi import HTTPException

from .public_errors import public_text   # T2513
from .observability.swallow import swallow
from .proposal import HIGH_RISK_KINDS, _fid, _tid, high_risk_op

MAX_ROWS = 20000
MAX_BYTES = 24 * 1024 * 1024
VERSION = 1

# Field kinds whose cells are COMPUTED -- nothing to export and nothing to write
# back (the formula is in the definition, which `before` keeps).
COMPUTED_TYPES = ("formula", "lookup", "rollup", "count", "created_on", "last_modified",
                  "created_by", "last_modified_by", "autonumber", "uuid")


def _target(proposal):
    """(kind, tableId, fieldId|None) of the high-risk op, or (None, None, None)."""
    op = high_risk_op(proposal)
    if not op:
        return None, None, None
    t = op.get("target") or {}
    return op["kind"], _tid(t), _fid(t.get("fieldId", t.get("field_id")))


def _field_def(fid):
    from .baserow_admin import _br_j
    return _br_j("/api/database/fields/%d/" % int(fid))


def _table_def(tid):
    from .baserow_admin import _br_j
    return _br_j("/api/database/tables/%d/" % int(tid))


def _is_gone(e):
    """T2122: Baserow answered 404 for the object itself -- deleted, or in the trash.
    _br_j wraps every Baserow HTTPError as HTTPException(502, "Baserow <code>: ...")."""
    return isinstance(e, HTTPException) and str(e.detail).startswith("Baserow 404")


def object_name(proposal):
    """The CURRENT name of the field / table the high-risk op acts on -- what the
    reviewer has to type. Read live: a rename after the proposal changes the
    answer, and the typed name must match what the person sees in Raw Data now."""
    kind, tid, fid = _target(proposal)
    if kind is None:
        return None
    try:
        if kind in ("field.type_change", "field.delete"):
            return (_field_def(fid) or {}).get("name")
        return (_table_def(tid) or {}).get("name")
    except HTTPException as e:
        # T2122: an object that is gone (applied -> in the trash, or deleted) has
        # no name to type -- an expected state, not a fallback. Any OTHER Baserow
        # failure still propagates to the caller's swallow().
        if _is_gone(e):
            return None
        raise


def _rows(tid):
    """Every live row of a table as the REST pager serves it (field_N keys,
    display-resolved cells: a select is {id,value,color}, a link [{id,value}]).
    Read as ADMIN: no row scope of the caller's role applies (T2146, audit S-14)."""
    from .router_rawdata_convert import _rest_rows
    return _rest_rows(int(tid))


def _collect(tid, key=None):
    """Export rows. key=None -> whole rows (table delete); key='field_N' ->
    {rowId: cell} for non-empty cells only. Stops at MAX_ROWS / MAX_BYTES and
    says so, rather than storing a blob nobody can load back."""
    out = {} if key else []
    n = 0
    size = 0
    truncated = False
    for r in _rows(tid):
        n += 1
        if key:
            v = r.get(key)
            if v in (None, "", [], False):
                continue
            item = {str(r["id"]): v}
            out[str(r["id"])] = v
        else:
            item = r
            out.append(r)
        size += len(json.dumps(item, default=str))
        if len(out) >= MAX_ROWS or size >= MAX_BYTES:
            truncated = True
            break
    return out, n, truncated


def make(current, proposal, pid):
    """The backup dict for a high-risk proposal (see the module header), or None
    for a proposal that carries no high-risk op. Raises HTTPException(409) when a
    required snapshot cannot be made -- then the lock must NOT be taken."""
    kind, tid, fid = _target(proposal)
    if kind is None:
        return None
    tenant = (current or {}).get("tenant_id")
    actor = ((current or {}).get("session") or {}).get("login") or ""
    table = _table_def(tid) or {}
    out = {"version": VERSION, "kind": kind, "proposalId": pid, "at": int(time.time()),
           "table": {"id": int(tid), "name": table.get("name")},
           "field": None, "values": None, "rows": None, "rowCount": 0, "exported": 0,
           "truncated": False, "snapshot": None, "trashHours": trash_hours()}
    if kind in ("field.type_change", "field.delete"):
        fdef = _field_def(fid) or {}
        out["field"] = fdef
        if fdef.get("type") in COMPUTED_TYPES:
            out["values"], out["rowCount"], out["exported"] = {}, 0, 0
            out["computed"] = True
        else:
            vals, n, trunc = _collect(tid, "field_%d" % int(fid))
            out["values"], out["rowCount"], out["exported"], out["truncated"] = vals, n, len(vals), trunc
    else:
        rows, n, trunc = _collect(tid)
        out["rows"], out["rowCount"], out["exported"], out["truncated"] = rows, n, len(rows), trunc
    # A table delete needs a snapshot (the DELETE route refuses without one from
    # the last 48 h -- T2095 keeps `force` for the seed-only inverse); a cut
    # export needs one because the values are not all in the row.
    if kind == "table.delete" or out["truncated"]:
        out["snapshot"] = _ensure_snapshot(tenant, actor, "AI %s %s (%s)" % (
            "table delete" if kind == "table.delete" else "backup",
            table.get("name") or tid, pid))
    return out


def _ensure_snapshot(tenant, actor, label):
    """A 'ready' snapshot from the last 48 h, or a new one. Fail-closed: no
    snapshot, no lock -- the caller turns the exception into a 409."""
    from .router_rawdata import _recent_snapshot_exists
    from . import snapshot_manager as sm
    if _recent_snapshot_exists(tenant):
        snaps = sm.list_snapshots(tenant)
        ready = [s for s in snaps if s.get("status") == "ready"]
        if ready:
            s = ready[0]
            return {"id": s.get("id"), "label": s.get("label"), "created_at": str(s.get("created_at")),
                    "reused": True}
    try:
        s = sm.create_snapshot(tenant, label, actor)
    except Exception as e:
        swallow("ai_backup.snapshot", tenant=tenant)
        raise HTTPException(409, "A data snapshot is required before this change and could not "
                                 "be made: %s. Create one under Settings > Snapshots and apply again."
                                 % public_text(e, "the server could not save it")[:200])
    return {"id": s.get("id"), "label": s.get("label"), "created_at": str(s.get("created_at")),
            "reused": False}


def summary(b):
    """The backup WITHOUT its payload -- what rides on the proposal row."""
    if not isinstance(b, dict):
        return None
    vals = b.get("values")
    rows = b.get("rows")
    return {k: v for k, v in b.items() if k not in ("values", "rows", "field")} | {
        "hasValues": bool(vals), "hasRows": bool(rows),
        "fieldName": ((b.get("field") or {}).get("name")),
        "fieldType": ((b.get("field") or {}).get("type")),
    }


def trash_hours():
    from .router_rawdata_fields import _TRASH_HOURS
    return int(_TRASH_HOURS)


# ── impact: what the review screen shows before the typed name ───────────────

def _json(resp):
    body = getattr(resp, "body", None)
    if body is None:
        return resp
    return json.loads(body)


def _config_usages(lst):
    out = []
    for u in lst or []:
        if not isinstance(u, dict):
            continue
        out.append({"source": u.get("source"), "label": u.get("label") or u.get("name") or u.get("page_id"),
                    "pageId": u.get("page_id"), "section": u.get("section"),
                    "kinds": u.get("kinds") or u.get("config_kinds") or [], "inMenu": u.get("in_menu")})
    return out


def _field_rows(lst):
    return [{"fieldId": r.get("field_id"), "name": r.get("name"), "type": r.get("type"),
             "tableId": r.get("table_id"), "tableName": r.get("table_name")}
            for r in (lst or []) if isinstance(r, dict)]


def impact(current, proposal):
    """What the high-risk op does, read live. Every read is a route a designer
    already clicks (field usage, convert-check, dependencies), called in-process
    with the caller's own identity. Nothing is written."""
    kind, tid, fid = _target(proposal)
    if kind is None:
        return None
    from .router_rawdata import _recent_snapshot_exists
    out = {"kind": kind, "table": {"id": int(tid)}, "trashHours": trash_hours(),
           "recentSnapshot": bool(_recent_snapshot_exists((current or {}).get("tenant_id"))),
           "maxRows": MAX_ROWS}
    # The object may be GONE by the time somebody looks (the proposal was applied:
    # the field is in the trash, the table too) -- then the impact is history, not
    # an error. Measured on sandbox (T2113 UI probe): the review page re-read the
    # impact after apply and Baserow's 404 on the trashed field came back as 502.
    try:
        out["table"]["name"] = (_table_def(tid) or {}).get("name")
    except Exception as e:
        if not _is_gone(e):   # T2122: a 404 is the expected "already applied" state, not a fallback
            swallow("ai_backup.impact.table", table=tid)
        return dict(out, missing=True, note="the table no longer exists (deleted or in the trash)")
    if kind in ("field.type_change", "field.delete"):
        from .router_rawdata_usage import field_usage
        from .router_rawdata_deps import get_field_dependencies
        try:
            fdef = _field_def(fid) or {}
        except Exception as e:
            if not _is_gone(e):   # T2122: same -- 404 = gone, anything else is a real fallback
                swallow("ai_backup.impact.field", field=fid)
            return dict(out, missing=True, note="the field no longer exists (deleted or in the trash)")
        out["field"] = {"id": int(fid), "name": fdef.get("name"), "type": fdef.get("type"),
                        "primary": bool(fdef.get("primary"))}
        out["computed"] = fdef.get("type") in COMPUTED_TYPES
        u = _json(field_usage(table_id=int(tid), field_id=int(fid), _user=current))
        out["rowsWithValue"] = u.get("rows_with_value")
        out["checkable"] = u.get("checkable")
        deps = _json(get_field_dependencies(table_id=int(tid), field_id=int(fid), _user=current))
        data = deps.get("data") or {}
        out["dependencies"] = {
            "config": _config_usages(deps.get("config")),
            "usedBy": _field_rows(data.get("used_by")),
            "deep": _field_rows(deps.get("deep")),
            "automations": deps.get("automations") or [],
            "link": data.get("link"),
        }
        if kind == "field.type_change":
            from .router_rawdata_convert import convert_check
            op = high_risk_op(proposal)
            target_type = str((op.get("payload") or {}).get("type") or "")
            out["targetType"] = target_type
            try:
                out["convert"] = _json(convert_check(table_id=int(tid), field_id=int(fid),
                                                     body={"target_type": target_type}, _user=current))
            except HTTPException as e:
                out["convert"] = {"path": "unknown", "preserves": "unknown",
                                  "note": str(e.detail)[:300], "rows": 0, "keep": 0, "drop": 0,
                                  "dropSamples": []}
            # The relational converter refuses a single select for a cell that
            # holds >1 link -- say it here, not at apply.
            out["relational"] = fdef.get("type") in ("link_row", "lookup")
    else:
        from .router_rawdata_deps import get_table_dependencies
        from .proposal_inverse import BaserowProbe
        from .ai_proposals import _conn
        probe = BaserowProbe((current or {}).get("tenant_id"), _conn)
        out["rowCount"] = probe.row_count(int(tid))
        out["fieldCount"] = len(probe.field_ids(int(tid)))
        deps = _json(get_table_dependencies(table_id=int(tid), _user=current))
        out["dependencies"] = {
            "config": _config_usages(deps.get("config")),
            "incomingLinks": _field_rows(deps.get("incoming_links")),
            "crossDependants": _field_rows(deps.get("cross_dependants")),
            "automations": deps.get("automations") or [],
        }
    return out


def impact_lines(imp):
    """One or two plain sentences for the chat / `will` list, from impact()."""
    if not imp:
        return []
    k = imp.get("kind")
    t = imp.get("table") or {}
    tname = '"%s"' % t.get("name") if t.get("name") else "table %s" % t.get("id")
    lines = []
    # T2227: the wording no longer says "panel only" -- an owner's designer
    # connector may apply it too (router_ai_builder._token_high_risk_refusal);
    # what stays true everywhere is the typed name and the backup.
    if k == "table.delete":
        lines.append("DELETE %s with %s row(s) and %s field(s) -- high risk, applied only after typing "
                     "the table name; a snapshot is made first, recoverable from the trash for %s h"
                     % (tname, imp.get("rowCount"), imp.get("fieldCount"), imp.get("trashHours")))
    else:
        f = imp.get("field") or {}
        fname = '"%s"' % f.get("name") if f.get("name") else "field %s" % f.get("id")
        n = imp.get("rowsWithValue")
        if k == "field.delete":
            lines.append("DELETE %s (%s) in %s -- %s row(s) hold a value; high risk, applied only after "
                         "typing the field name; values are backed up first, recoverable from the trash for %s h"
                         % (fname, f.get("type"), tname, n if n is not None else "?", imp.get("trashHours")))
        else:
            c = imp.get("convert") or {}
            lost = c.get("drop")
            lines.append("CHANGE TYPE of %s in %s: %s -> %s -- %s row(s) hold a value%s; high risk, "
                         "applied only after typing the field name, values are backed up before the change"
                         % (fname, tname, f.get("type"), imp.get("targetType"),
                            n if n is not None else "?",
                            (", %s will NOT fit the new type and will be lost" % lost) if lost else ""))
    deps = imp.get("dependencies") or {}
    cfg = deps.get("config") or []
    used = (deps.get("usedBy") or []) + (deps.get("crossDependants") or []) + (deps.get("incomingLinks") or [])
    autos = deps.get("automations") or []
    if cfg or used:
        lines.append("used by %d page/widget/card/form config(s) and %d dependent field(s) -- those will break"
                     % (len(cfg), len(used)))
    # T2227: NAME what breaks, so the person in the chat can say "yes" knowing
    # which formula, lookup, page, card or automation it is -- not just a count.
    if cfg:
        lines.append("configs: " + _names([
            "%s%s" % (c.get("label") or c.get("pageId") or c.get("source") or "?",
                      " (%s)" % ", ".join(str(x) for x in c.get("kinds")) if c.get("kinds") else "")
            for c in cfg]))
    if used:
        lines.append("fields: " + _names([
            "%s (%s, table %s)" % (u.get("name") or u.get("fieldId"), u.get("type") or "?",
                                   u.get("tableName") or u.get("tableId"))
            for u in used]))
    if autos:
        lines.append("automations: " + _names([
            str(a.get("name") or a.get("title") or a.get("id") or a) if isinstance(a, dict) else str(a)
            for a in autos]))
    return lines


def _names(items, limit=8):
    """T2227: up to `limit` names, then '+N more' -- one line stays readable."""
    items = [str(i) for i in items if str(i).strip()]
    more = len(items) - limit
    return ", ".join(items[:limit]) + (" +%d more" % more if more > 0 else "")


__all__ = ["make", "impact", "impact_lines", "summary", "object_name", "trash_hours",
           "HIGH_RISK_KINDS", "MAX_ROWS", "MAX_BYTES", "COMPUTED_TYPES"]
