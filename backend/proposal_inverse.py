# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_inverse.py -- T2097: the server checks every reported inverse
# against the proposal it belongs to.
#
# WHY. inverse_ops are DATA that run LATER, run by SOMEBODY ELSE: the review
# page's Undo a day later, in the owner's browser, with the owner's credential
# (ai_proposals.py, "INVERSE OPS ARE DATA"). Until T2097 the server checked only
# their `kind`, so a designer token could apply a harmless field.create and
# report `applied` with {kind:'row.delete', tableId:<any>, rowId:<any>}; one
# click on Undo by the owner then deleted that row under the owner's name. A
# designer scope that cannot delete rows was turned into a staging area for
# deletes fired by the owner's hand.
#
# THE RULE. Each inverse must be the inverse of ONE op of the stored, validated
# proposal -- matched in execution order, each op used at most once -- and it
# must name exactly what that op touched:
#
#   op                  inverse                 must match
#   row.update          row.patch               tableId, rowId, pageId/widgetId; restore + applied keys within the op's payload keys
#   row.create          row.delete              tableId; rowId NEW (above the floor) and in that table, or null
#                                               pageId/widgetId = the op's (T2135)
#   row.update_many     row.patch_many          tableId, pageId/widgetId; every value is the server's own (T2579)
#   row.shift           row.patch_many          the same; each record has its own dates (T2580)
#   row.duplicate       row.delete              like row.create: a NEW row of that table (T2577)
#   row.move            row.move_back           tableId, rowId, widget; where to: ai_row_move.plan (T2580)
#   row.trash           row.restore             tableId, rowId; `record` = the op's own (T2577)
#   comment.create      comment.delete          tableId, rowId; commentId NEW, with the op's body (T2578)
#   comment.resolve     comment.set_resolved    tableId, rowId, commentId; `resolved` = the other state (T2578)
#   table.create        table.delete_if_seed    tableId NEW, in the tenant; `seeded` clamped to today's row count
#   field.create        field.delete_if_empty   tableId; fieldId NEW and in that table
#   field.update        field.patch             tableId, fieldId; restore keys within the payload, never type/primary
#   page.create         page.delete_orphan      pageId
#   page.save           page.restore            pageId
#   sidebar.save        sidebar.restore         -
#   record_layout.save  collection.restore      resource 'record-layouts', tableId
#   record_form.save    collection.restore      resource 'record-forms', tableId
#   template.apply / automation.*   -- none (no data form; undo lives in that tab only)
#   -- T2113 (high-risk, panel-only; the backup the server made at `applying`
#      is what the restore reaches for -- ai_backup.py) --
#   field.type_change   field.restore_type      tableId, fieldId; `before` is the field def
#                                                the executor read; proposalId stamped HERE
#   field.delete        field.restore_trashed   tableId, fieldId (Baserow trash, 72 h)
#   table.delete        table.restore_trashed   tableId (Baserow trash, 72 h)
#   -- T2116 --
#   field_meta.save     field_meta.restore      tableId, fieldId; restore keys within the payload
#                                                (value None = "the key was absent before")
#   -- T2562 --
#   table_access.save   table_access.restore    tableId; restore = the roles the SERVER read under the lock
#   -- T2228 --
#   page.delete         page.restore_menu       pageId; `before` = the draft menu, `rev` its revision
#
# Fewer inverses than ops is legal (less undo is never a risk). An inverse no op
# accounts for is refused with 400.
#
# NEW IDS. table/field/row creates hand back an id the server never saw. "It is
# in the tenant" is not enough -- any table of the tenant is. So when a proposal
# takes the `applying` lock, the server records the highest table, field and
# (per row.create table) row id that exists (capture_floor -> id_floor column).
# Baserow ids come from sequences, so an object the apply created has an id
# ABOVE the floor and an object that existed before cannot. T2676: a table or field
# must also be in the server's own record of what this apply created (proposal_run).
#
# SERVER-SIDE `before` (T2434). page.restore, sidebar.restore, collection.restore
# and page.restore_menu write a WHOLE document back under the owner's session; a
# token used to report that document itself, so it could apply a harmless
# change and hand in a `before` with visibleTo removed or a foreign fileName,
# which the owner's Undo then wrote. Now capture_floor reads each document the
# proposal's ops will overwrite (the draft as GET ?draft=1 serves it) at the
# moment the `applying` lock is taken, and check_against REPLACES the reported
# `before` with it. field.restore_type takes the field definition from the
# backup the server made under the same lock. A proposal locked before this
# shipped has no stored `before`: its document inverses are dropped (less undo
# is never a risk), never accepted from the client.
#
# SERVER-SIDE `restore` (T2468). The same for the three PARTIAL inverses:
# field.patch, field_meta.restore and row.patch wrote back the values the client
# (or, for a record, the model's target.before) reported -- only the KEYS were
# checked, so a wider roleAccess could wait in the history for the owner's Undo.
# capture_floor now reads the keys each op will change (floor["values"]) and
# check_against stores those, for every such key; `applied` is the op's own
# payload. No value read under the lock = no undo for that step.
#
# Shape of what is stored: the descriptor as reported, restricted to the keys
# its kind defines (DOCS_backend.md "AI Builder D") -- kind + tableId/fieldId
# stay where pat_inverse_guard reads them. Still DATA: nothing here executes.

from . import proposal_comments, proposal_row_many, proposal_row_move, proposal_run
from .proposal import FIELD_UPDATE_FORBIDDEN_KEYS, _fid

_KEYS = {
    # T2135: pageId/widgetId = the widget the create went through; a session DELETE
    # with no widget is refused by _require_widget_op, so the undo needs it too.
    # T2452: `applied` = the record as it stood right after the create; Undo keeps the row
    # when it differs now (edited, linked, file attached). Read-only, never written back.
    "row.delete": ("kind", "tableId", "rowId", "applied", "pageId", "widgetId"),
    # T2141: `applied` = the values the op wrote; Undo's precheck reads the row and
    # refuses (409) when they are no longer there. Read-only, never written back.
    "row.patch": ("kind", "tableId", "rowId", "restore", "applied", "pageId", "widgetId"),
    "row.patch_many": ("kind", "tableId", "pageId", "widgetId"),   # T2579: rows, applied, proposalId are put in here
    "row.move_back": ("kind", "tableId", "rowId", "pageId", "widgetId"),   # T2580: record, proposalId are put in here
    "row.restore": ("kind", "tableId", "rowId", "record"),   # T2577: out of the trash, links included
    "comment.delete": ("kind", "tableId", "rowId", "commentId"),   # T2578
    "comment.set_resolved": ("kind", "tableId", "rowId", "commentId", "resolved"),
    "table.delete_if_seed": ("kind", "tableId", "seeded", "name", "fields"),
    # T2519: relatedFieldId = the way back a link field put into the OTHER table (checked
    # against the database when reported) -- the undo of that table does not call it foreign.
    "field.delete_if_empty": ("kind", "tableId", "fieldId", "name", "type", "relatedFieldId"),
    "field.patch": ("kind", "tableId", "fieldId", "restore"),
    "page.delete_orphan": ("kind", "pageId", "rev"),
    "page.restore": ("kind", "pageId", "before", "rev"),
    "sidebar.restore": ("kind", "before", "rev"),
    "collection.restore": ("kind", "resource", "tableId", "before", "rev"),
    "field.restore_type": ("kind", "tableId", "fieldId", "before", "afterType", "proposalId"),
    "field.restore_trashed": ("kind", "tableId", "fieldId", "name", "type"),
    "table.restore_trashed": ("kind", "tableId", "name"),
    "field_meta.restore": ("kind", "tableId", "fieldId", "restore", "applied"),   # T2452: applied = what the op wrote, per key
    "page.restore_menu": ("kind", "pageId", "before", "rev"),   # T2228
    "table_access.restore": ("kind", "tableId", "restore", "applied"),   # T2562: {"roles": [...]} each
}

# op kind -> the inverse kind its executor produces (proposalApply.js EXECUTORS,
# the connector's builder.EXECUTORS). Absent = the op has no data-form inverse.
INVERSE_OF = {
    "row.update": "row.patch",
    "row.update_many": "row.patch_many",   # T2579
    "row.shift": "row.patch_many",   # T2580
    "row.move": "row.move_back",   # T2580
    "row.create": "row.delete",
    "row.duplicate": "row.delete",   # T2577
    "row.trash": "row.restore",
    "comment.create": "comment.delete",   # T2578
    "comment.resolve": "comment.set_resolved",
    "table.create": "table.delete_if_seed",
    "field.create": "field.delete_if_empty",
    "field.update": "field.patch",
    "page.create": "page.delete_orphan",
    "page.save": "page.restore",
    "sidebar.save": "sidebar.restore",
    "record_layout.save": "collection.restore",
    "record_form.save": "collection.restore",
    "field.type_change": "field.restore_type",
    "field.delete": "field.restore_trashed",
    "table.delete": "table.restore_trashed",
    "field_meta.save": "field_meta.restore",
    "table_access.save": "table_access.restore",
    "page.delete": "page.restore_menu",   # T2228: the menu as it was; refused once Publish deleted the page
}
_RESOURCE = {"record_layout.save": "record-layouts", "record_form.save": "record-forms"}


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _tid(d):
    return _int(d.get("tableId", d.get("table_id")))


def _page(d):
    return str(d.get("pageId") or d.get("page_id") or "").strip()


def _payload_keys(payload):
    if isinstance(payload, dict):
        return set(payload)
    keys = set()
    for item in payload or []:
        if isinstance(item, dict):
            keys |= set(item)
    keys.discard("id")
    return keys


def _restore_ok(inv, op, forbidden=()):
    restore = inv.get("restore")
    if restore is None:
        return True
    if not isinstance(restore, dict):
        return False
    keys = set(restore)
    return keys <= _payload_keys(op.get("payload")) and not (keys & set(forbidden))


def _same(a, b):
    return (a is None and b is None) or (a is not None and b is not None and str(a) == str(b))


def _matches(inv, op, probe, floor, made=()):
    """Why `inv` is NOT the inverse of `op` (a sentence), or None when it is."""
    kind, t = op.get("kind"), op.get("target") or {}
    if INVERSE_OF.get(kind) != inv.get("kind"):
        return "not the inverse of %s" % kind
    if kind in ("row.update", "row.update_many", "row.shift", "row.move", "row.create", "row.duplicate", "row.trash", "comment.create",
                "comment.resolve", "field.create", "field.update",
                "record_layout.save", "record_form.save",
                "field.type_change", "field.delete", "table.delete", "field_meta.save", "table_access.save"):
        if _tid(inv) is None or _tid(inv) != _tid(t):
            return "tableId %r is not the table op %s acts on" % (inv.get("tableId"), kind)
    if kind in proposal_comments.KINDS:
        return proposal_comments.inverse_reason(inv, op, probe, floor)
    if kind in proposal_row_many.KINDS:   # T2579, T2580
        return proposal_row_many.inverse_reason(inv, op)
    if kind == proposal_row_move.KIND:   # T2580
        return proposal_row_move.inverse_reason(inv, op)
    if kind == "row.trash" and (_int(inv.get("rowId")) is None or _int(inv.get("rowId")) != _int(t.get("rowId"))):
        return "rowId %r is not the row the op deleted" % inv.get("rowId")
    if kind == "row.update":
        if _int(inv.get("rowId")) is None or _int(inv.get("rowId")) != _int(t.get("rowId", t.get("row_id"))):
            return "rowId %r is not the row the op updated" % inv.get("rowId")
        if not (_same(inv.get("pageId"), t.get("pageId")) and _same(inv.get("widgetId"), t.get("widgetId"))):
            return "pageId/widgetId differ from the op's"
        if not _restore_ok(inv, op):
            return "restore names fields the op did not change"
        applied = inv.get("applied")
        if applied is not None and (not isinstance(applied, dict)
                                    or not set(applied) <= _payload_keys(op.get("payload"))):
            return "applied names fields the op did not change"
    elif kind in ("row.create", "row.duplicate"):
        rid = inv.get("rowId")
        if rid is not None:   # null = "no id came back"; runInverse refuses it, harmless
            rid = _int(rid)
            tid = _tid(t)
            low = ((floor or {}).get("rows") or {}).get(str(tid))
            if rid is None or low is None or rid <= int(low) or not probe.row_exists(tid, rid):
                return "rowId %r is not a row this apply created" % inv.get("rowId")
        if inv.get("applied") is not None and not isinstance(inv.get("applied"), dict):
            return "applied must be an object (the record right after the create)"
        if not (_same(inv.get("pageId"), t.get("pageId")) and _same(inv.get("widgetId"), t.get("widgetId"))):
            return "pageId/widgetId differ from the op's"
    elif kind == "table.create":
        tid = _tid(inv)
        low = (floor or {}).get("table")
        if tid is None or low is None or tid <= int(low) or not probe.table_in_tenant(tid):
            return "tableId %r is not a table this apply created" % inv.get("tableId")
        if proposal_run.find(made, "table", tid) is None:   # T2676
            return "tableId %r is not recorded as created by this proposal" % inv.get("tableId")
    elif kind == "field.create":
        fid = _fid(inv.get("fieldId"))
        low = (floor or {}).get("field")
        if fid is None or low is None or fid <= int(low) or probe.field_table(fid) != _tid(t):
            return "fieldId %r is not a field this apply created in table %s" % (inv.get("fieldId"), _tid(t))
        rec = proposal_run.find(made, "field", fid)   # T2676
        if rec is None or _int(rec.get("tableId")) != _tid(t):
            return "fieldId %r is not recorded as created by this proposal" % inv.get("fieldId")
        rel = inv.get("relatedFieldId")
        if rel is not None and (_fid(rel) is None or probe.link_related(fid) != _fid(rel)):
            return "relatedFieldId %r is not the way back of field %s" % (rel, fid)
    elif kind == "field.update":
        if _fid(inv.get("fieldId")) is None or _fid(inv.get("fieldId")) != _fid(t.get("fieldId", t.get("field_id"))):
            return "fieldId %r is not the field the op updated" % inv.get("fieldId")
        if not _restore_ok(inv, op, FIELD_UPDATE_FORBIDDEN_KEYS):
            return "restore names keys the op did not change (or type/primary)"
    elif kind in ("field.type_change", "field.delete"):
        if _fid(inv.get("fieldId")) is None or _fid(inv.get("fieldId")) != _fid(t.get("fieldId", t.get("field_id"))):
            return "fieldId %r is not the field the op acted on" % inv.get("fieldId")
        if kind == "field.type_change" and not isinstance(inv.get("before"), dict):
            return "field.restore_type needs `before` (the field definition the executor read)"
    elif kind == "field_meta.save":
        # The undo runs later under the OWNER's hand (the review page): a restore
        # naming a key the op never set would let a token stage a roleAccess /
        # editRoles change for the owner to fire. Same rule as field.patch.
        if _fid(inv.get("fieldId")) is None or _fid(inv.get("fieldId")) != _fid(t.get("fieldId", t.get("field_id"))):
            return "fieldId %r is not the field the op configured" % inv.get("fieldId")
        if not isinstance(inv.get("restore"), dict) or not _restore_ok(inv, op):
            return "restore must name only the settings the op changed"
        applied = inv.get("applied")   # T2452
        if applied is not None and (not isinstance(applied, dict)
                                    or not set(applied) <= _payload_keys(op.get("payload"))):
            return "applied names settings the op did not change"
    elif kind == "table_access.save":
        if not isinstance(inv.get("restore"), dict) or not _restore_ok(inv, op):
            return "restore must name only the roles of the table"
    elif kind in ("page.create", "page.save", "page.delete"):   # T2228: page.delete names its page too
        if not _page(t) or _page(inv) != _page(t):
            return "pageId %r is not the page the op wrote" % inv.get("pageId")
    elif kind in _RESOURCE:
        if inv.get("resource") != _RESOURCE[kind]:
            return "resource %r does not belong to %s" % (inv.get("resource"), kind)
    return None


_DOC_INVERSES = ("page.restore", "sidebar.restore", "collection.restore", "page.restore_menu")


def _before_key(inv_or_op, kind=None):
    """Key of the document an inverse restores / an op overwrites."""
    k = kind or inv_or_op.get("kind")
    if k in ("page.restore", "page.save"):
        return "page:%s" % _page(inv_or_op if k == "page.restore" else (inv_or_op.get("target") or {}))
    if k in ("sidebar.restore", "page.restore_menu", "sidebar.save", "page.delete"):
        return "sidebar"
    if k == "collection.restore":
        return "coll:%s:%s" % (inv_or_op.get("resource"), _tid(inv_or_op))
    if k in _RESOURCE:
        return "coll:%s:%s" % (_RESOURCE[k], _tid(inv_or_op.get("target") or {}))
    return None


def _read_before(tenant_id, key):
    """The document behind `key` as the executor's GET ?draft=1 would return it."""
    import json as _json
    import os as _os
    from . import tenant_paths as tp
    if key.startswith("page:"):
        from .router_pageconfig import draft_for_restore
        return draft_for_restore(key[5:], tenant_id)
    if key == "sidebar":
        path = _os.path.join(tp.sidebar_config_dir(tenant_id, tp.NS_DRAFT), "full_config.json")
        if not _os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return _json.load(f)
    _c, res, tid = key.split(":", 2)
    tid = int(tid)
    from .recordlayout_schema import (default_record_layouts, normalize_record_layouts,
                                      normalize_record_forms, scale_grid_vertical_records)
    d = tp.record_layouts_dir if res == "record-layouts" else tp.record_forms_dir
    path = _os.path.join(d(tenant_id, tp.NS_DRAFT), "%d.json" % tid)
    if not _os.path.exists(path):
        if res == "record-layouts":
            return default_record_layouts(tid)
        return scale_grid_vertical_records(normalize_record_forms({}, tid))
    with open(path, encoding="utf-8") as f:
        cfg = _json.load(f)
    norm = normalize_record_layouts if res == "record-layouts" else normalize_record_forms
    doc = scale_grid_vertical_records(norm(cfg, tid))
    if res == "record-layouts":
        return doc
    from .public_form_free import told   # T2744: as the GET says it
    return told(doc)


def snapshot_befores(tenant_id, proposal):
    """{key: document} for every document an op of `proposal` overwrites, read
    once each, at the moment the proposal takes the `applying` lock."""
    out = {}
    for op in (proposal or {}).get("ops") or []:
        if not isinstance(op, dict) or INVERSE_OF.get(op.get("kind")) not in _DOC_INVERSES:
            continue
        key = _before_key(op)
        if key and key not in out and "None" not in key:
            out[key] = _read_before(tenant_id, key)
    return out


# T2468: inverses that write back VALUES (`restore`), not a whole document.
_VALUE_INVERSES = ("field.patch", "field_meta.restore", "row.patch", "table_access.restore")


def _value_key(op):
    """Key in floor["values"] of the object a partial op changes, or None."""
    t, kind = op.get("target") or {}, op.get("kind")
    tid = _tid(t)
    if tid is None:
        return None
    if kind in ("field.update", "field_meta.save"):
        fid = _fid(t.get("fieldId", t.get("field_id")))
        return None if fid is None else "%s:%d:%d" % ("field" if kind == "field.update" else "fm", tid, fid)
    if kind == "table_access.save":
        return "ta:%d" % tid
    if kind == "row.update":
        rid = _int(t.get("rowId", t.get("row_id")))
        return None if rid is None else "row:%d:%d" % (tid, rid)
    return None


def _row_want(op):
    t = op.get("target") or {}
    return (_tid(t), _int(t.get("rowId", t.get("row_id"))), t.get("pageId"), t.get("widgetId"))


def snapshot_values(proposal, probe):
    """{key: {name: value}} -- what the server holds, at the `applying` lock, for
    the keys every partial op is about to change. An object that cannot be read
    has no entry. A setting absent from a field's entry is None ("remove it")."""
    ops = [op for op in (proposal or {}).get("ops") or [] if isinstance(op, dict)
           and INVERSE_OF.get(op.get("kind")) in _VALUE_INVERSES
           and isinstance(op.get("payload"), dict) and _value_key(op)]
    wanted = list(dict.fromkeys(_row_want(op) for op in ops if op["kind"] == "row.update"))
    rows = probe.row_values(wanted) if wanted else {}
    out, read = {}, {}
    for op in ops:
        key, kind = _value_key(op), op["kind"]
        if kind == "row.update":
            now = rows.get(_row_want(op))
        elif kind == "table_access.save":
            now = probe.table_access(_tid(op["target"]))
        else:
            if key not in read:
                _k, tid, fid = key.split(":")
                read[key] = (probe.field_def if kind == "field.update" else probe.field_meta)(int(tid), int(fid))
            now = read[key]
        if now is None:
            continue
        if kind == "field_meta.save":
            vals = {k: now.get(k) for k in op["payload"]}
        else:
            vals = {k: now[k] for k in op["payload"] if k in now and
                    not (kind == "field.update" and k in FIELD_UPDATE_FORBIDDEN_KEYS)}
        out.setdefault(key, {}).update(vals)
    return out


def _server_restore(d, op, values):
    """Put the server's values into the partial inverse `d` of `op`. False when the
    server read none: then there is no undo for this step."""
    have = values.get(_value_key(op)) if isinstance(values, dict) else None
    payload = op.get("payload")
    restore = {k: have[k] for k in payload if k in have} \
        if isinstance(have, dict) and isinstance(payload, dict) else {}
    if not restore:
        return False
    d["restore"] = restore
    if d["kind"] != "field.patch":
        d["applied"] = dict(payload)
    return True


def check_against(inverse_ops, proposal, probe, floor, proposal_id=None, backup_field=None, made=()):
    """The inverses as they will be STORED, or ValueError naming the first that
    no op of `proposal` accounts for. Matching is in execution order, each op
    consumed at most once. `probe` answers the few DB questions (BaserowProbe);
    `floor` is the proposal's id_floor (None for a proposal that took the lock
    before T2097 -- then no inverse for a NEW id can be accepted).
    T2113: `proposal_id` is stamped onto field.restore_type, so the undo finds
    the backup row by the id the SERVER knows, never one the client reported.
    T2434: the `before` of a document inverse is the server's (floor["before"]),
    of field.restore_type the backup's field definition (`backup_field`); an
    inverse the server has no `before` for is dropped, never taken as sent.
    T2468: the same for the `restore` of a partial inverse (floor["values"]).
    T2676: `made` = what the server recorded as created for this apply (proposal_run).
    The Undo of a create names one of these, each once, and carries ITS facts: the
    rows and fields a table was born with, the way back of a link field."""
    left = list(made or ())
    befores = (floor or {}).get("before") if isinstance(floor, dict) else None
    ops = list((proposal or {}).get("ops") or [])
    out, j = [], 0
    for i, inv in enumerate(inverse_ops):
        why = "no op of this proposal produces a %s" % inv.get("kind")
        while j < len(ops):
            op = ops[j]
            j += 1
            if INVERSE_OF.get(op.get("kind")) == inv.get("kind"):
                why = _matches(inv, op, probe, floor, left)
                if why is None:
                    break
        if why is not None:
            raise ValueError("inverse_ops[%d] (%s) refused: %s" % (i, inv.get("kind"), why))
        d = {k: inv[k] for k in _KEYS[inv["kind"]] if k in inv}
        if d["kind"] == "table.delete_if_seed":
            # T2676: what the undo may delete together with the table is what it was
            # born with, as the server read it in the request that created it.
            rec = proposal_run.find(left, "table", _tid(d))
            left.remove(rec)
            d.update(name=rec.get("name"), seeded=_int(rec.get("seeded")) or 0,
                     fields=sorted(int(f) for f in rec.get("fields") or ()))
        if d["kind"] == "field.delete_if_empty":
            rec = proposal_run.find(left, "field", _fid(d.get("fieldId")))
            left.remove(rec)
            d.update({k: rec[k] for k in ("name", "type", "relatedFieldId") if rec.get(k) is not None})
        if d["kind"] == "row.restore":
            d["record"] = (op.get("target") or {}).get("record")   # T2577: the name on the card
        if d["kind"] == proposal_row_many.INVERSE:
            proposal_row_many.fill_inverse(d, op, proposal_id or (proposal or {}).get("id"))   # T2579
        if d["kind"] == proposal_row_move.INVERSE:
            proposal_row_move.fill_inverse(d, op, proposal_id or (proposal or {}).get("id"))   # T2580
        if d["kind"] == "comment.set_resolved":
            d["resolved"] = not op["payload"]["resolved"]   # T2578: Apply found the other state
        if d["kind"] == "field.restore_type":
            d["proposalId"] = proposal_id or (proposal or {}).get("id")
            if not isinstance(backup_field, dict) or not backup_field:
                continue   # no server copy of the definition: no undo, not the client's
            d["before"] = backup_field
        if d["kind"] in _DOC_INVERSES:
            key = _before_key(d)
            if not isinstance(befores, dict) or key not in befores:
                continue   # locked before T2434, or a document no op named: no undo
            d["before"] = befores[key]
        if d["kind"] in _VALUE_INVERSES and \
                not _server_restore(d, op, (floor or {}).get("values") if isinstance(floor, dict) else None):
            continue
        out.append(d)
    return out


def capture_floor(proposal, probe):
    """Highest existing ids at the moment the proposal takes the `applying` lock."""
    kinds = {op.get("kind") for op in (proposal or {}).get("ops") or []}
    floor = {}
    if "table.create" in kinds:
        floor["table"] = probe.max_table_id()
    if "field.create" in kinds:
        floor["field"] = probe.max_field_id()
    if "comment.create" in kinds:
        floor["comment"] = probe.max_comment_id()   # T2578
    rows = {}
    for op in (proposal or {}).get("ops") or []:
        if op.get("kind") in ("row.create", "row.duplicate"):
            tid = _tid(op.get("target") or {})
            if tid is not None and str(tid) not in rows:
                rows[str(tid)] = probe.max_row_id(tid)
    if rows:
        floor["rows"] = rows
    values = snapshot_values(proposal, probe)   # T2468
    if values:
        floor["values"] = values
    tenant_id = getattr(probe, "tenant_id", None)
    if tenant_id:
        floor["before"] = snapshot_befores(tenant_id, proposal)   # T2434
    return floor


class BaserowProbe:
    """The DB answers check_against/capture_floor need. Tables named here come
    from validated ops (already in the tenant) or are checked with
    require_table_in_tenant before any row table is read."""

    def __init__(self, tenant_id, connect, current=None):
        self.tenant_id = tenant_id
        self._connect = connect
        self._current = current   # T2468: the person applying; records are read as them

    def field_def(self, tid, fid):
        """T2468: the field as GET /api/raw/tables/{t}/fields/{f} returns it, or None
        when it is not a live field of that table in this tenant."""
        if self.field_table(fid) != int(tid):
            return None
        from .baserow_admin import _br_j
        return _br_j("/api/database/fields/%d/" % int(fid))

    def field_meta(self, tid, fid):
        """T2468: the stored EDABLO settings of one field ({} = none), or None for
        a table outside the tenant."""
        if not self.table_in_tenant(tid):
            return None
        from .atomic_json import read_json_or_empty
        from .field_meta_schema import normalize_field_meta
        from .router_recordform import _fm_path
        cfg = normalize_field_meta(read_json_or_empty(_fm_path(int(tid), self.tenant_id)), int(tid))
        return (cfg.get("fields") or {}).get("field_%d" % int(fid)) or {}

    def table_access(self, tid):
        """T2562: {"roles": [...]} of one table as stored now, or None outside the tenant."""
        if not self.table_in_tenant(tid):
            return None
        from .proposal_access import roles_now
        return {"roles": roles_now(self.tenant_id, tid)}

    def row_values(self, wanted):
        """T2468: {(tableId, rowId, pageId, widgetId): {title and field_N: value}} in
        the shape a PATCH takes, read as the person applying, through the op's own
        widget -- so hidden fields and rows out of reach have no value here."""
        if self._current is None:
            return {}
        from fastapi import HTTPException
        from . import ai_data_tools as dt
        from .ai_data_write import write_shape
        from .router_baserow import get_table_data
        from .row_exact import exact
        groups, out, fields = {}, {}, {}
        for tid, rid, page, widget in wanted:
            groups.setdefault((tid, page, widget), []).append(rid)
        for (tid, page, widget), rids in groups.items():
            try:
                if tid not in fields:
                    fields[tid] = dt._fields(self._current, tid)
                rows = dt._json(get_table_data(
                    table_id=str(tid), row_ids=",".join(str(r) for r in rids), limit=len(rids),
                    pageId=page, widgetId=widget, current=self._current)).get("list") or []
            except HTTPException as e:
                if e.status_code in (403, 404):
                    continue   # deny-ok: no value read = no undo stored; the op's own route decides the write
                raise
            for row in exact(self._current, tid, fields[tid], rows):   # T2579
                vals = {}
                for f in fields[tid]:
                    if f.get("title") in row:
                        v = write_shape(f.get("uidt"), row[f["title"]])
                        vals[f["title"]] = vals["field_%s" % str(f.get("id")).replace("field_", "")] = v
                out[(tid, _int(row.get("id", row.get("Id"))), page, widget)] = vals
        return out

    def _one(self, sql, args=()):
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                r = cur.fetchone()
                return r[0] if r else None
        finally:
            conn.close()

    def table_in_tenant(self, tid):
        from fastapi import HTTPException
        from .tenant_context import require_table_in_tenant
        try:
            require_table_in_tenant(int(tid), self.tenant_id)
        except HTTPException as e:
            if e.status_code == 404:
                return False
            raise
        return True

    def max_table_id(self):
        return int(self._one("SELECT COALESCE(MAX(id), 0) FROM database_table") or 0)

    def max_field_id(self):
        return int(self._one("SELECT COALESCE(MAX(id), 0) FROM database_field") or 0)

    def max_row_id(self, tid):
        if not self.table_in_tenant(tid):
            return None
        return int(self._one('SELECT COALESCE(MAX(id), 0) FROM "database_table_%d"' % int(tid)) or 0)

    def row_exists(self, tid, rid):
        if not self.table_in_tenant(tid):
            return False
        return self._one('SELECT 1 FROM "database_table_%d" WHERE id=%%s' % int(tid), (int(rid),)) == 1

    def row_count(self, tid):
        if tid is None or not self.table_in_tenant(tid):
            return 0
        return int(self._one('SELECT COUNT(*) FROM "database_table_%d" WHERE NOT trashed' % int(tid)) or 0)

    def row_count_except(self, tid, own):
        """T2519: live rows of the table other than `own` (row ids)."""
        if tid is None or not self.table_in_tenant(tid):
            return 0
        return int(self._one('SELECT COUNT(*) FROM "database_table_%d" WHERE NOT trashed AND NOT (id = ANY(%%s))'
                             % int(tid), ([int(x) for x in own],)) or 0)

    def max_comment_id(self):
        from .comments import ensure_comments_table
        ensure_comments_table()
        return int(self._one("SELECT COALESCE(MAX(id), 0) FROM panel.comments", ()) or 0)

    def comment_ids(self, tid, rid, body):
        """T2578: the comments of one record with exactly this body."""
        ids = self._one("SELECT array_agg(id) FROM panel.comments WHERE tenant_id=%s AND table_id=%s AND row_id=%s "
                        "AND body=%s", (self.tenant_id, int(tid), int(rid), body))
        return {int(x) for x in ids or ()}

    def link_related(self, fid):
        """T2519: the field a link field created in the other table, or None."""
        v = self._one("SELECT link_row_related_field_id FROM database_linkrowfield WHERE field_ptr_id=%s", (int(fid),))
        return int(v) if v is not None else None

    def rows_edited(self, tid):
        """T2456: live rows somebody changed after they were created -- a seed
        row that was typed into counts as data, though the row count is the seed's."""
        if tid is None or not self.table_in_tenant(tid):
            return 0
        return int(self._one('SELECT COUNT(*) FROM "database_table_%d" WHERE NOT trashed '
                             "AND updated_on > created_on + interval '2 seconds'" % int(tid)) or 0)

    def field_ids(self, tid):
        if tid is None or not self.table_in_tenant(tid):
            return []
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM database_field WHERE table_id=%s AND NOT trashed", (int(tid),))
                return [int(r[0]) for r in cur.fetchall()]
        finally:
            conn.close()

    def field_table(self, fid):
        tid = self._one("SELECT table_id FROM database_field WHERE id=%s AND NOT trashed", (int(fid),))
        return int(tid) if tid is not None and self.table_in_tenant(tid) else None
