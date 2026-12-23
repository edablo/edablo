# SPDX-License-Identifier: AGPL-3.0-or-later
"""edablo MCP server, designer part: applies and undoes a stored proposal.

edablo only VALIDATES and STORES a proposal (POST /api/ai-builder/proposals). The
client applies it, step by step, over the same routes a designer's clicks use, with the
designer token of one person. So there is no second way to write: every step passes the
permission checks of the panel.

This module is the Python twin of frontend/src/state/proposalApply.js:
  * every executor returns its INVERSE as data, in the shape backend/ai_proposals.py
    stores, so the panel can undo what this server applied and the other way round;
  * inverses are CONDITIONAL: a table goes only while it holds nothing but its seed
    rows, a field only while it is empty, a page only while nobody edited it. Otherwise
    the step stays and the answer says why;
  * a failure in step N undoes steps 1..N-1, newest first;
  * EXCEPT when edablo did not answer a write (timeout, dropped connection, 502-504:
    `outcome_unknown` on the exception). Then step N may have happened. Nothing is
    rolled back, the run stops, and the inverses of steps 1..N-1 are stored with the
    status `failed`, where edablo_undo finds them.

No HTTP of its own: everything goes through the injected
`api(method, path, body=None, params=None, headers=None)`, so tests run it on a fake.
"""
import contextvars
import json
import os
import re
import sys
import time

# Kinds this server applies. Others (rows, templates, automations) are valid in a
# proposal, and are applied in the panel. One exception (T2519): example records
# (row.create) in a table the SAME proposal creates -- see `unsupported`.
SUPPORTED = ("table.create", "field.create", "field.update", "page.create", "page.save",
             "sidebar.save", "record_layout.save", "record_form.save", "field_meta.save",
             "table_access.save",   # T2562: who sees a table; opening waits for a person's click
             # one section / widget / view: the panel expands each into the whole-config
             # kind above when it stores the proposal
             "record_layout.section.save", "page.section.save", "page.widget.save",
             "page.view.save",
             # high risk: only the owner's token, and only when the owner allowed it in
             # Workspace > AI. The panel checks that when it locks the proposal.
             "field.type_change", "field.delete", "table.delete", "page.delete")

TYPE_UNDO_PANEL = ("a changed field type is undone in the panel (the proposal's page > Undo): "
                   "the values come back from the copy")
PAGE_GONE = ('the page "%s" was already removed by Publish; restore it in the panel. '
             "The menu stays as it is")


class Stranded(Exception):
    """An inverse refused (data arrived since): the change stays, with the reason."""


def provenance_headers(prop):
    o = (prop or {}).get("origin") or {}
    h = {"X-Edablo-Origin": "ai", "X-Edablo-Origin-Feature": str(o.get("feature") or "builder")}
    if o.get("instance"):
        h["X-Edablo-Origin-Instance"] = str(o["instance"])
    if o.get("promptHash"):
        h["X-Edablo-Origin-Prompt-Hash"] = str(o["promptHash"])
    if prop.get("id"):
        h["X-Edablo-Origin-Proposal"] = str(prop["id"])
    return h


def _fid(v):
    """A field id as a number. It goes into a URL path, so anything else is refused. T2477"""
    m = re.fullmatch(r"(?:field_)?([0-9]{1,18})", str(v if v is not None else "").strip())
    if not m:
        raise SelectRefused("fieldId must be the number of a field (e.g. 123 or field_123)")
    return int(m.group(1))


def _page(t):
    """The page id of a target or an inverse. It goes into a URL path: letters, digits, - and _
    only (what the panel accepts in a page id), so it needs no quoting. T2514"""
    pid = str(t.get("pageId") or t.get("page_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", pid):
        raise SelectRefused("pageId is not the id of a page (letters, digits, - and _ only)")
    return pid


def _tid(t):
    return int(t.get("tableId", t.get("table_id")))


# ---------------------------------------------------------------- a whole small app (T2519)
# A step may name what an EARLIER step of the same proposal makes ("$table:tools",
# "$field:tools.Serial", "$row:laser"). edablo puts the real ids in (POST .../resolve),
# after it checked every id this server reports; nothing here turns a name into an id.
_REF = re.compile(r"^\$(table|tableText|field|fieldId|row):.+", re.S)
_META_KEY = re.compile(r"^(id|order|_.*|created.*|updated.*|last_modified.*)$", re.I)
# What the proposal being undone made itself in its own tables: (rows per table that
# nobody touched, tables with a touched row, field ids). Set by undo_all_or_nothing.
OWN = contextvars.ContextVar("edablo_undo_own", default=None)


def has_refs(v):
    if isinstance(v, str):
        return bool(_REF.match(v))
    if isinstance(v, (list, tuple)):
        return any(has_refs(x) for x in v)
    if isinstance(v, dict):
        return any(_REF.match(str(k)) or has_refs(x) for k, x in v.items())
    return False


def op_has_refs(op):
    return has_refs(op.get("target")) or has_refs(op.get("payload"))


def is_package(prop):
    ops = (prop or {}).get("ops") or []
    return isinstance((prop or {}).get("template"), list) or any(
        isinstance(op, dict) and (op.get("as") is not None or op_has_refs(op)) for op in ops)


def _own():
    return OWN.get() or ({}, {}, set())


def _cell(v):
    return json.dumps(v, sort_keys=True, default=str) if v not in (None, "", []) else ""


def _created_row_touched(api, inv):
    """Why a record this proposal created has to stay (edited, linked, commented), or None."""
    applied = inv.get("applied") if isinstance(inv.get("applied"), dict) else {}
    if not applied:
        return None
    at = f"record {inv['rowId']} of table {inv['tableId']}"
    try:
        cur = api("GET", f"/api/baserow/tables/{inv['tableId']}/data/{inv['rowId']}") or {}
    except Exception as e:  # noqa: BLE001
        if "404" in str(e):
            return None
        return f"{at} could not be read ({e}): it stays"
    if any(_cell(v) != _cell(cur.get(k)) for k, v in applied.items() if not _META_KEY.match(k)):
        return f"{at} was edited or linked after the AI created it: it stays"
    try:
        c = api("GET", "/api/comments", params={"table_id": inv["tableId"], "row_id": inv["rowId"]}) or {}
    except Exception as e:  # noqa: BLE001
        return f"{at}: its comments could not be read ({e}): it stays"
    return f"{at} has comments: it stays" if c.get("items") else None


def own_rows(api, inverses):
    """(rows, touched, fields) -- see OWN. Only for tables the same proposal created."""
    made = {int(i["tableId"]) for i in inverses if i.get("kind") == "table.delete_if_seed"}
    fields = {int(i[k]) for i in inverses if i.get("kind") == "field.delete_if_empty"
              for k in ("fieldId", "relatedFieldId") if i.get(k) is not None}
    rows, touched = {}, {}
    for inv in inverses:
        if inv.get("kind") != "row.delete" or inv.get("rowId") is None or int(inv["tableId"]) not in made:
            continue
        t = int(inv["tableId"])
        if _created_row_touched(api, inv):
            touched[t] = True
        else:
            rows[t] = rows.get(t, 0) + 1
    return rows, touched, fields


def _target_field(t):
    return _fid(t.get("fieldId", t.get("field_id")))


def _row_count(api, tid):
    r = api("GET", f"/api/baserow/tables/{tid}/data", params={"limit": 1, "count": 1}) or {}
    n = r.get("total", r.get("count"))
    if n is None and isinstance(r.get("rows"), list):
        n = len(r["rows"])
    if n is None:
        raise RuntimeError(f"the number of rows of table {tid} could not be read")
    return int(n)


def _field_ids(api, tid):
    r = api("GET", f"/api/raw/tables/{tid}/schema") or {}
    return sorted(int(f["id"]) for f in (r.get("fields") or []) if f.get("id") is not None)


def _fields_added_since(api, inv):
    """Fields the table did not have when it was created. They belong to somebody else."""
    seed = inv.get("fields")
    if not isinstance(seed, list):
        return []
    seed = {int(x) for x in seed} | _own()[2]   # T2519: fields the same proposal added are its own
    r = api("GET", f"/api/raw/tables/{inv['tableId']}/schema") or {}
    return [f for f in (r.get("fields") or []) if int(f.get("id", -1)) not in seed]


def _field_holds_data(api, inv):
    """None when the field may go; otherwise the sentence that says why not."""
    name = inv.get("name") or inv.get("fieldId")
    u = api("GET", f"/api/raw/tables/{inv['tableId']}/fields/{inv['fieldId']}/usage") or {}
    if u.get("checkable") is not True:
        return (f'it cannot be checked whether the field "{name}" is empty '
                f'({inv.get("type") or u.get("model") or "this type"}): it stays')
    n = int(u.get("rows_with_value") or 0)
    if n > 0:
        return f'the field "{name}" has a value in {n} rows: it stays (delete it in the field editor if needed)'
    return None


# ---------------------------------------------------------------- executors: op -> (result, inverse)
def _table_create(api, op, h):
    created = api("POST", "/api/raw/tables", body=op["payload"], headers=h) or {}
    tid = created.get("id")
    if tid is None:
        raise RuntimeError("table.create: no table id came back")
    try:
        seeded = _row_count(api, tid)
    except Exception:  # noqa: BLE001 - the count only makes the inverse stricter
        seeded = 0
    try:
        fields = _field_ids(api, tid)
    except Exception:  # noqa: BLE001
        fields = []
    return created, {"kind": "table.delete_if_seed", "tableId": int(tid), "seeded": seeded,
                     "name": created.get("name") or op["payload"].get("name"), "fields": fields}


def _field_create(api, op, h):
    tid = _tid(op["target"])
    created = api("POST", f"/api/raw/tables/{tid}/fields", body=op["payload"], headers=h) or {}
    if created.get("id") is None:
        raise RuntimeError("field.create: no field id came back")
    inv = {"kind": "field.delete_if_empty", "tableId": tid, "fieldId": int(created["id"]),
           "name": created.get("name") or op["payload"].get("name"),
           "type": created.get("type") or op["payload"].get("type")}
    if created.get("link_row_related_field_id") is not None:
        # T2519: a link also puts a field into the OTHER table; the undo of that table (same
        # proposal) then knows it as this proposal's own, not as "added later".
        inv["relatedFieldId"] = int(created["link_row_related_field_id"])
    return created, inv


def _row_create(api, op, h):
    """T2519: an example record, ONLY in a table the same proposal creates (`unsupported`
    lets no other through). `applied` = the record right after the create: the undo
    deletes it only while it still looks like that."""
    tid = _tid(op["target"])
    row = api("POST", f"/api/baserow/tables/{tid}/rows", body=op.get("payload") or {}, headers=h) or {}
    rid = row.get("Id", row.get("id"))
    if rid is None:
        raise RuntimeError("row.create: no record id came back")
    try:
        cur = api("GET", f"/api/baserow/tables/{tid}/data/{rid}") or {}
        applied = {k: v for k, v in cur.items() if not _META_KEY.match(k)}
    except Exception:  # noqa: BLE001 - without the picture the undo deletes as before
        applied = {}
    return row, {"kind": "row.delete", "tableId": tid, "rowId": int(rid), "applied": applied}


def _field_update(api, op, h):
    tid, fid = _tid(op["target"]), _target_field(op["target"])
    url = f"/api/raw/tables/{tid}/fields/{fid}"
    before = api("GET", url) or {}
    payload = op["payload"] or {}
    snap = rep = None
    if isinstance(payload, dict) and "select_options" in payload and before.get("type") in SELECT_TYPES:
        # The field is read NOW (the proposal may have waited), its values are copied
        # before the write, and a change that would drop an option in use is refused.
        try:
            snap = field_values(api, tid, before.get("name"), cap=MAX_VALUE_ROWS)
            payload, rep = select_plan(api, tid, fid, payload, values=snap)
        except SelectRefused as e:
            raise RuntimeError(str(e))
        _save_backup(_pid(h), tid, fid, before.get("name"), snap)
    restore = {k: before[k] for k in payload if k in before}
    after = api("PATCH", url, body=payload, headers=h)
    if snap:
        name = (after or {}).get("name") if isinstance(after, dict) and after.get("name") else \
            payload.get("name") or before.get("name")
        want = {k: _renamed(v, (rep or {}).get("rename_map")) for k, v in snap.items()}
        _back, errs = restore_values(api, tid, name, want, h)
        if errs:
            raise RuntimeError(f'field "{name}": after the options changed, {len(errs)} values could '
                               f"not be put back ({errs[0]}); the change is being undone")
    return after, {"kind": "field.patch", "tableId": tid, "fieldId": fid, "restore": restore}


def _page_create(api, op, h):
    pid = _page(op["target"])
    cur = api("GET", f"/api/page-config/{pid}", params={"draft": 1}) or {}
    if cur and cur.get("_missing") is not True:
        raise RuntimeError(f'page.create: the page "{pid}" already exists; use page.save')
    saved = api("POST", f"/api/page-config/{pid}", body=op["payload"], headers=h) or {}
    return saved, {"kind": "page.delete_orphan", "pageId": pid, "rev": saved.get("_rev")}


def _page_save(api, op, h):
    pid = _page(op["target"])
    before = api("GET", f"/api/page-config/{pid}", params={"draft": 1}) or {}
    base = op["target"].get("baseRev", before.get("_rev"))
    body = dict(op["payload"], _rev=base) if base is not None else op["payload"]
    saved = api("POST", f"/api/page-config/{pid}", body=body, headers=h) or {}
    return saved, {"kind": "page.restore", "pageId": pid, "before": before,
                   "rev": saved.get("_rev", base)}


def _sidebar_save(api, op, h):
    cfg = api("GET", "/api/sidebar/config", params={"draft": 1}) or {}
    before = cfg.get("full")
    base = op["target"].get("baseRev", (before or {}).get("_rev"))
    body = dict(op["payload"], _rev=base) if base is not None else op["payload"]
    saved = api("POST", "/api/sidebar/config/full", body=body, headers=h) or {}
    return saved, {"kind": "sidebar.restore", "before": before, "rev": saved.get("_rev", base)}


def _collection(resource):
    def run(api, op, h):
        tid = _tid(op["target"])
        base_url = f"/api/{resource}/{tid}"
        before = api("GET", base_url, params={"draft": 1})
        base = op["target"].get("baseRev", (before or {}).get("_rev") if isinstance(before, dict) else None)
        params = {"baseRev": base} if base is not None else None
        saved = api("PUT", base_url, body=op["payload"], params=params, headers=h) or {}
        return saved, {"kind": "collection.restore", "resource": resource, "tableId": tid,
                       "before": before, "rev": saved.get("rev", saved.get("_rev", base))}
    return run


def _merge_meta(entry, patch):
    """As backend/field_meta_schema.merge_entry_patch: None removes a key."""
    out = dict(entry or {})
    for k, v in (patch or {}).items():
        if v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def _write_meta_patch(api, tid, fid, patch, h):
    """PUT /api/field-meta/{table} carries the whole envelope of the table, so it is read
    now, one entry is changed, and it is sent back. -> (entry before, answer)."""
    env = api("GET", f"/api/field-meta/{tid}") or {}
    fields = dict(env.get("fields") or {})
    key = f"field_{fid}"
    before = fields.get(key) or {}
    nxt = _merge_meta(before, patch)
    if nxt:
        fields[key] = nxt
    else:
        fields.pop(key, None)
    saved = api("PUT", f"/api/field-meta/{tid}", body=dict(env, fields=fields), headers=h)
    return before, saved


def _field_meta_save(api, op, h):
    tid, fid = _tid(op["target"]), _target_field(op["target"])
    before, saved = _write_meta_patch(api, tid, fid, op["payload"], h)
    restore = {k: before.get(k) for k in (op["payload"] or {})}   # None = the key was not there
    return saved, {"kind": "field_meta.restore", "tableId": tid, "fieldId": fid, "restore": restore,
                   "applied": dict(op["payload"] or {})}


# ---------------------------------------------------------------- who sees a table (T2562)
def _roles_now(api, tid):
    """The roles a table is open to now: [] = everyone, ["owner"] = the owner only."""
    return list(((api("GET", "/api/table-access") or {}).get("tables") or {}).get(str(tid)) or [])


def _table_access_save(api, op, h):
    tid, roles = _tid(op["target"]), op["payload"]["roles"]
    before = _roles_now(api, tid)
    saved = api("PUT", f"/api/table-access/{tid}", body={"roles": roles}, headers=h)
    return saved, {"kind": "table_access.restore", "tableId": tid, "restore": {"roles": before},
                   "applied": {"roles": roles}}


def _check_access_undo(api, inv):
    now, back = _roles_now(api, inv["tableId"]), (inv.get("restore") or {}).get("roles")
    if not isinstance(back, list):
        raise Stranded(f"who saw table {inv['tableId']} before is not recorded")
    if sorted(now) != sorted((inv.get("applied") or {}).get("roles") or []):
        raise Stranded(f"who may see table {inv['tableId']} was changed after it was applied")
    if now and (not back or set(back) - set(now) - {"owner"}):
        raise Stranded(f"undoing this opens table {inv['tableId']} again: a person does that on the "
                       "proposal's page in edablo (Undo)")


def _check_field_meta_undo(api, inv):
    """The settings of a field come back only when nobody changed them since (T2565, as the
    panel does), and a role list only when that opens nothing (T2562). An inverse stored
    before `applied` was recorded has nothing to compare with."""
    applied = inv.get("applied") if isinstance(inv.get("applied"), dict) else {}
    back = {k: v or [] for k, v in (inv.get("restore") or {}).items() if k in ("roleAccess", "editRoles", "addRoles")}
    if not back and not applied:
        return
    entry = ((api("GET", f"/api/field-meta/{inv['tableId']}") or {}).get("fields") or {}) \
        .get(f"field_{inv['fieldId']}") or {}
    moved = [k for k, v in applied.items() if entry.get(k) != v]
    if moved:
        raise Stranded(f"field {inv['fieldId']} of table {inv['tableId']}: {', '.join(moved)} changed after it was applied")
    for k, old in back.items():
        now = entry.get(k) or []
        if now and (not old or set(old) - set(now) - {"owner"}):
            raise Stranded(f"undoing this opens field {inv['fieldId']} of table {inv['tableId']} again: a person "
                           "does that on the proposal's page in edablo (Undo)")


# ---------------------------------------------------------------- high risk
# Safety does not live here. The panel gave the lock only to the owner, with both
# switches of Workspace > AI on, after the typed name of the object, and it copied the
# data BEFORE this code runs. Each route below is held by the panel to this proposal and
# this object; a bare call is refused.
def _field_type_change(api, op, h):
    t = op["target"]
    tid, fid = _tid(t), _target_field(t)
    url = f"/api/raw/tables/{tid}/fields/{fid}"
    before = api("GET", url) or {}
    payload = op.get("payload") or {}
    after_type = payload.get("type") or payload.get("target_type")
    if str(op.get("endpoint") or "").endswith("/convert-relational-to-select"):
        after = api("POST", url + "/convert-relational-to-select", body=payload, headers=h)
    else:
        after = api("PATCH", url, body=payload, headers=h)
    return after, {"kind": "field.restore_type", "tableId": tid, "fieldId": fid, "before": before,
                   "afterType": after_type, "proposalId": None}


def _field_delete(api, op, h):
    t = op["target"]
    tid, fid = _tid(t), _target_field(t)
    before = api("GET", f"/api/raw/tables/{tid}/fields/{fid}") or {}
    res = api("DELETE", f"/api/raw/tables/{tid}/fields/{fid}", headers=h)
    return res, {"kind": "field.restore_trashed", "tableId": tid, "fieldId": fid,
                 "name": before.get("name"), "type": before.get("type")}


def _table_delete(api, op, h):
    tid = _tid(op["target"])
    name = None
    try:
        lst = api("GET", "/api/raw/tables")
        lst = lst if isinstance(lst, list) else (lst or {}).get("tables") or []
        name = next((x.get("name") for x in lst if str(x.get("id")) == str(tid)), None)
    except Exception:  # noqa: BLE001 - the name is only for the message
        name = None
    res = api("DELETE", f"/api/raw/tables/{tid}", headers=h)
    return res, {"kind": "table.restore_trashed", "tableId": tid, "name": name}


def _page_delete(api, op, h):
    """The page leaves the DRAFT of the menu and waits for the next Publish, which a person
    clicks. The inverse puts the menu back."""
    pid = _page(op["target"])
    cfg = api("GET", "/api/sidebar/config", params={"draft": 1}) or {}
    before = cfg.get("full")
    if not isinstance(before, dict) or not isinstance(before.get("sections"), list):
        raise RuntimeError("page.delete: the draft of the menu could not be read")
    sections = [dict(s, subs=[x for x in s["subs"] if str((x or {}).get("id")) != pid])
                if isinstance(s, dict) and isinstance(s.get("subs"), list) else s
                for s in before["sections"]]
    body = dict(before, sections=sections, deletePagesOnPublish=[pid])
    saved = api("POST", "/api/sidebar/config/full", body=body, headers=h) or {}
    return saved, {"kind": "page.restore_menu", "pageId": pid, "before": before, "rev": saved.get("_rev")}


def _page_gone(api, pid):
    cur = api("GET", f"/api/page-config/{pid}", params={"draft": 1}) or {}
    return not cur or cur.get("_missing") is True


EXECUTORS = {
    "row.create": _row_create,   # T2519: only inside a package, in its own table
    "page.delete": _page_delete,
    "field.type_change": _field_type_change,
    "field.delete": _field_delete,
    "table.delete": _table_delete,
    "table.create": _table_create,
    "field.create": _field_create,
    "field.update": _field_update,
    "page.create": _page_create,
    "page.save": _page_save,
    "sidebar.save": _sidebar_save,
    "record_layout.save": _collection("record-layouts"),
    "record_form.save": _collection("record-forms"),
    "field_meta.save": _field_meta_save,
    "table_access.save": _table_access_save,
}


# ---------------------------------------------------------------- inverses (data -> call)
def run_inverse(api, inv, h):
    """Run one inverse. Stranded = refused with a reason (the change stays)."""
    k = inv.get("kind")
    if k == "row.delete":   # T2519: a record somebody touched since stays, with the reason
        why = _created_row_touched(api, inv)
        if why:
            raise Stranded(why)
        api("DELETE", f"/api/baserow/tables/{inv['tableId']}/rows/{inv['rowId']}", headers=h)
    elif k == "table.delete_if_seed":
        tid = inv["tableId"]
        now = _row_count(api, tid)
        if now > int(inv.get("seeded") or 0):
            raise Stranded(f'the table "{inv.get("name") or tid}" has {now - int(inv.get("seeded") or 0)} '
                           "new rows: it stays (delete it in Databases if needed)")
        added = _fields_added_since(api, inv)
        if added:
            raise Stranded(f'the table "{inv.get("name") or tid}" has {len(added)} fields added later '
                           f'({", ".join(str(f.get("name") or f.get("id")) for f in added)}): it stays')
        # never force=true: a token does not skip the snapshot check (48 h); edablo answers
        # 409 without a fresh snapshot and the table stays, with that reason
        api("DELETE", f"/api/raw/tables/{tid}", headers=h)
    elif k == "field.delete_if_empty":
        why = _field_holds_data(api, inv)
        if why:
            raise Stranded(why)
        api("DELETE", f"/api/raw/tables/{inv['tableId']}/fields/{inv['fieldId']}", headers=h)
    elif k == "field.patch":
        if inv.get("restore"):
            body = inv["restore"]
            if "select_options" in body:
                try:
                    body, _rep = select_plan(api, inv["tableId"], inv["fieldId"], body, undo=True)
                except SelectRefused as e:
                    raise Stranded(f"undoing the change of options: {e}")
            api("PATCH", f"/api/raw/tables/{inv['tableId']}/fields/{inv['fieldId']}",
                body=body, headers=h)
            if "select_options" in body:
                bk = _load_backup(_pid(h), inv["tableId"], inv["fieldId"])
                if bk and bk.get("values"):
                    name = body.get("name") or _field_raw(api, inv["tableId"], inv["fieldId"]).get("name")
                    _back, errs = restore_values(api, inv["tableId"], name, bk["values"], h)
                    if errs:
                        raise Stranded(f'the options of "{name}" are back, but {len(errs)} values are not '
                                       f"({errs[0]})")
    elif k == "page.delete_orphan":
        pid = _page(inv)
        cur = api("GET", f"/api/page-config/{pid}", params={"draft": 1}) or {}
        if cur.get("_missing") is True:
            return
        if inv.get("rev") is not None and cur.get("_rev") != inv.get("rev"):
            raise Stranded(f'the page "{pid}" was edited after it was applied: it stays')
        api("DELETE", f"/api/sidebar/unlinked-pages/{pid}", headers=h)
    elif k == "page.restore":
        if not inv.get("before") or (inv.get("before") or {}).get("_missing") is True:
            raise Stranded(f'the page "{inv["pageId"]}" had no draft before the change: it stays')
        body = dict(inv.get("before") or {})
        body["_rev"] = inv.get("rev")
        api("POST", f"/api/page-config/{_page(inv)}", body=body, headers=h)
    elif k == "sidebar.restore":
        if not inv.get("before"):
            raise Stranded("the menu had no saved configuration before the change: it stays as it is")
        api("POST", "/api/sidebar/config/full", body=dict(inv["before"], _rev=inv.get("rev")), headers=h)
    elif k == "collection.restore":
        params = {"allowEmpty": 1}
        if inv.get("rev") is not None:
            params["baseRev"] = inv["rev"]
        api("PUT", f"/api/{inv['resource']}/{inv['tableId']}", body=inv.get("before"),
            params=params, headers=h)
    elif k == "field_meta.restore":
        _write_meta_patch(api, inv["tableId"], inv["fieldId"], inv.get("restore") or {}, h)
    elif k == "table_access.restore":
        api("PUT", f"/api/table-access/{inv['tableId']}", body={"roles": inv["restore"]["roles"]}, headers=h)
    elif k == "field.restore_trashed":
        try:
            api("POST", f"/api/raw/tables/{inv['tableId']}/fields/{inv['fieldId']}/restore", body={}, headers=h)
        except Exception as e:  # noqa: BLE001
            raise Stranded(f'the field "{inv.get("name") or inv["fieldId"]}" did not come back from the '
                           f"trash ({e}); the copy is on the proposal's page (Download backup)")
    elif k == "table.restore_trashed":
        try:
            api("POST", f"/api/raw/tables/{inv['tableId']}/restore", body={}, headers=h)
        except Exception as e:  # noqa: BLE001
            raise Stranded(f'the table "{inv.get("name") or inv["tableId"]}" did not come back from the '
                           f"trash ({e}); the snapshot and the copy are on the proposal's page")
    elif k == "field.restore_type":
        raise Stranded(TYPE_UNDO_PANEL)
    elif k == "page.restore_menu":
        if _page_gone(api, inv["pageId"]):
            raise Stranded(PAGE_GONE % inv["pageId"])
        api("POST", "/api/sidebar/config/full", body=dict(inv.get("before") or {}, _rev=inv.get("rev")), headers=h)
    else:
        raise Stranded(f"unknown kind of inverse {k!r}")


def check_inverse(api, inv):
    """Would this inverse pass? No write. Stranded with the reason when not."""
    k = inv.get("kind")
    rows, touched = _own()[:2]
    if k == "table.delete_if_seed":
        # T2519: the untouched example records of the same proposal are deleted before it
        t = int(inv["tableId"])
        if _row_count(api, t) - rows.get(t, 0) > int(inv.get("seeded") or 0):
            raise Stranded(f'the table "{inv.get("name") or t}" has new rows'
                           + (" or example records somebody edited" if touched.get(t) else ""))
        added = _fields_added_since(api, inv)
        if added:
            raise Stranded(f'the table "{inv.get("name") or inv["tableId"]}" has fields added later: '
                           + ", ".join(str(f.get("name") or f.get("id")) for f in added))
    elif k == "field.delete_if_empty":
        t = int(inv["tableId"])
        if rows.get(t) and not touched.get(t) and _row_count(api, t) == rows[t]:
            return   # T2519: only the proposal's own records hold values, and they go first
        why = _field_holds_data(api, inv)
        if why:
            raise Stranded(why)
    elif k in ("page.delete_orphan", "page.restore"):
        if k == "page.restore" and (not inv.get("before") or inv["before"].get("_missing") is True):
            raise Stranded(f'the page "{inv["pageId"]}" had no draft before the change')
        cur = api("GET", f"/api/page-config/{_page(inv)}", params={"draft": 1}) or {}
        if not (k == "page.delete_orphan" and cur.get("_missing") is True) \
                and inv.get("rev") is not None and cur.get("_rev") != inv["rev"]:
            raise Stranded(f'the page "{inv["pageId"]}" was edited after it was applied')
    elif k == "field.patch" and "select_options" in (inv.get("restore") or {}):
        try:
            select_plan(api, inv["tableId"], inv["fieldId"], inv["restore"], undo=True)
        except SelectRefused as e:
            raise Stranded(f"undoing the change of options: {e}")
    elif k == "field.restore_type":
        raise Stranded(TYPE_UNDO_PANEL)
    elif k == "table_access.restore":
        _check_access_undo(api, inv)
    elif k == "field_meta.restore":
        _check_field_meta_undo(api, inv)
    elif k == "page.restore_menu":
        if _page_gone(api, inv["pageId"]):
            raise Stranded(PAGE_GONE % inv["pageId"])
        cur = (api("GET", "/api/sidebar/config", params={"draft": 1}) or {}).get("full") or {}
        if inv.get("rev") is not None and cur.get("_rev") != inv["rev"]:
            raise Stranded("the menu was edited after it was applied")
    elif k == "sidebar.restore":
        if not inv.get("before"):
            raise Stranded("the menu had no saved configuration before the change")
        cur = (api("GET", "/api/sidebar/config", params={"draft": 1}) or {}).get("full") or {}
        if inv.get("rev") is not None and cur.get("_rev") != inv["rev"]:
            raise Stranded("the menu was edited after it was applied")
    elif k == "collection.restore":
        cur = api("GET", f"/api/{inv['resource']}/{inv['tableId']}", params={"draft": 1})
        if inv.get("rev") is not None and isinstance(cur, dict) and cur.get("_rev") != inv["rev"]:
            raise Stranded(f"{inv['resource']} of table {inv['tableId']} was edited after it was applied")


def dependents(api, proposal_id):
    """Later proposals that build on what this one created. They are undone FIRST."""
    r = api("GET", f"/api/ai-builder/proposals/{proposal_id}/dependents") or {}
    return list(r.get("dependents") or [])


def undo_all_or_nothing(api, inverses, h, proposal_id=None):
    """Check every inverse FIRST, write only when all pass. One refusal = no write at all
    (a half-undone proposal would stay `applied` with a shifted revision).
    -> (undone, [refusals])."""
    refused = []
    if proposal_id:
        deps = dependents(api, proposal_id)
        if deps:
            refused.append({"kind": "proposal.dependents", "ids": [d.get("id") for d in deps],
                            "reason": "later proposals build on what this one created; undo first: "
                                      + ", ".join(str(d.get("id")) for d in deps)})
            return 0, refused
    try:
        own = own_rows(api, inverses)
    except Exception:  # noqa: BLE001 - without it the check is only stricter
        own = None
    tok = OWN.set(own)
    try:
        for inv in inverses:
            try:
                check_inverse(api, inv)
            except Exception as e:  # noqa: BLE001 - every refusal goes into the report
                refused.append({"kind": inv.get("kind"), "reason": str(e)})
        if refused:
            return 0, refused
        return unwind(api, inverses, h)
    finally:
        OWN.reset(tok)


def unwind(api, inverses, h):
    """Inverses, newest first. Never raises: -> (undone, [stranded...])."""
    done, stranded = 0, []
    for inv in reversed(inverses):
        try:
            run_inverse(api, inv, h)
            done += 1
        except Exception as e:  # noqa: BLE001 - every failed inverse goes into the report
            stranded.append({"kind": inv.get("kind"), "reason": str(e), "inverse": inv})
    return done, stranded


def _own_table_row(prop, i, op):
    """T2519: row.create is applied here only in a table THIS proposal creates: its target
    is the name of a table.create step ($table:<name>)."""
    if op.get("kind") != "row.create":
        return False
    tpl = prop.get("template") if isinstance(prop.get("template"), list) else prop.get("ops") or []
    t = (tpl[i].get("target") or {}) if i < len(tpl) and isinstance(tpl[i], dict) else {}
    ref = str(t.get("tableId", t.get("table_id")) or "")
    names = {str(o.get("as")) for o in tpl if isinstance(o, dict) and o.get("kind") == "table.create" and o.get("as")}
    return ref.startswith("$table:") and ref[len("$table:"):] in names


def unsupported(prop):
    return [op.get("kind") for i, op in enumerate(prop.get("ops") or [])
            if isinstance(op, dict) and op.get("kind") not in SUPPORTED and not _own_table_row(prop, i, op)]


def apply_ops(api, prop):
    """Run the ops in order.
    -> {ok, inverse_ops, failedAt?, error?, rolledBack, stranded, unknown?, kept_inverse_ops?}
    `kept_inverse_ops` = inverses of the steps that STAYED: all of them when the outcome
    is unknown, the stranded ones after an ordinary failure."""
    h = provenance_headers(prop)
    inverses = []
    ops = prop.get("ops") or []
    # T2519: before a step that names an earlier one, edablo puts the real ids in (and
    # checks every id reported here).
    pkg = is_package(prop)
    names = [op.get("as") for op in ops]
    bindings = {}
    for i, op in enumerate(ops):
        try:
            if pkg and op_has_refs(op):
                res = api("POST", f"/api/ai-builder/proposals/{prop.get('id')}/resolve",
                          body={"bindings": bindings}) or {}
                if len(res.get("ops") or []) != len(ops):
                    raise RuntimeError("edablo returned no steps to run")
                ops = res["ops"]
                op = ops[i]
                if op_has_refs(op):
                    raise RuntimeError("what this step builds on was not created")
            _result, inv = EXECUTORS[op["kind"]](api, op, h)
            inverses.append(inv)
            if pkg and names[i] is not None:
                made = (_result or {}).get("id") if op["kind"] == "table.create" else \
                    (_result or {}).get("Id", (_result or {}).get("id"))
                if made is None:
                    raise RuntimeError(f'no id came back for "{names[i]}"')
                bindings[str(names[i])] = int(made)
        except Exception as e:  # noqa: BLE001 - reported to the caller with the step number
            err = f"step {i + 1} ({op.get('kind')}): {e}"
            if getattr(e, "outcome_unknown", False):
                return {"ok": False, "unknown": True, "failedAt": i, "total": len(ops), "error": err,
                        "rolledBack": 0, "stranded": [], "inverse_ops": inverses,
                        "kept_inverse_ops": list(inverses)}
            back, stranded = unwind(api, inverses, h)
            return {"ok": False, "failedAt": i, "total": len(ops), "error": err,
                    "rolledBack": back, "stranded": stranded, "inverse_ops": inverses,
                    "kept_inverse_ops": [s["inverse"] for s in reversed(stranded) if s.get("inverse")]}
    return {"ok": True, "inverse_ops": inverses, "rolledBack": 0, "stranded": []}


# ---------------------------------------------------------------- choice fields
# Baserow reads a list of options WITHOUT ids as "all new": it deletes the old ones and
# clears their value in every record. So this server:
#   * matches an option without an id to an existing one by name, so values stay;
#   * NEVER removes an option that a record uses (SelectRefused, with the numbers);
#   * copies the values of the field before the change (BACKUP_DIR), checks afterwards
#     that none went missing, and puts back at once what did;
#   * refuses an undo that would remove an option in use.
SELECT_TYPES = ("single_select", "multiple_select")
PALETTE = ("blue", "green", "orange", "red", "yellow", "dark-blue", "dark-green", "brown",
           "dark-orange", "light-blue", "light-green", "dark-red", "light-gray")
BACKUP_DIR = None          # set by server.py; None = no copy on disk (tests)
MAX_VALUE_ROWS = 50_000    # T2514: 100 records a request
BACKUP_DAYS = 90           # T2514: older copies are removed when the next one is written
ADD_OPTION = "field.select_option.add"
# Per request, not per process: with several users on one http server a module global would
# let parallel calls overwrite each other's proposal id. T2400
CURRENT_PROPOSAL = contextvars.ContextVar("edablo_current_proposal", default=None)  # set by server.py around apply / undo


class SelectRefused(Exception):
    """A field.update refused by this server before anything was written."""


def _opt_val(o):
    if isinstance(o, dict):
        v = o.get("value") if o.get("value") is not None else o.get("title")
        return str(v if v is not None else "").strip()
    return str(o if o is not None else "").strip()


def _cf(s):
    return str(s or "").strip().casefold()


def _field_raw(api, tid, fid):
    return api("GET", f"/api/raw/tables/{int(tid)}/fields/{_fid(fid)}") or {}


def field_values(api, tid, fname, cap=0):
    """{record id: value} of the field named `fname`, filled cells only. cap: SelectRefused for a
    table with more records, before they are read (0 = no limit: putting values back). T2514"""
    out, off = {}, 0
    while True:
        r = api("GET", f"/api/baserow/tables/{int(tid)}/data",
                params={"limit": 100, "offset": off, "count": 1}) or {}
        if cap and max(int(r.get("total") or 0), off) > cap:
            raise SelectRefused(f'field "{fname}": the table has more than {cap} records. This server copies the '
                                "values before it changes the options, and does not do that for a table of this "
                                "size: a person changes the options in the panel")
        page = r.get("list") or r.get("rows") or []
        for row in page:
            v = row.get(fname)
            if v not in (None, "", []):
                out[int(row["id"])] = v
        off += len(page)
        if not page or off >= int(r.get("total") or 0):
            break
    return out


def _names(v):
    items = v if isinstance(v, list) else [v]
    return {n for n in (_opt_val(x) for x in items) if n}


def select_plan(api, tid, fid, payload, values=None, undo=False):
    """field.update with select_options -> (safe payload, report). SelectRefused when the
    change would remove an option in use, or names an id the field does not have (with
    undo=True such an id is dropped: the option comes back as a new one)."""
    if not isinstance(payload, dict) or "select_options" not in payload:
        return payload, None
    cur = _field_raw(api, tid, fid)
    if cur.get("type") not in SELECT_TYPES:
        return payload, None
    name = cur.get("name") or f"field_{fid}"
    old = [o for o in (cur.get("select_options") or []) if isinstance(o, dict) and o.get("id") is not None]
    by_id = {int(o["id"]): o for o in old}
    want = payload.get("select_options")
    if not isinstance(want, list):
        raise SelectRefused(f'field "{name}": select_options must be a list of options')
    used, new = set(), []
    rep = {"field": name, "tableId": int(tid), "fieldId": int(_fid(fid)), "kept": [],
           "matched_by_name": [], "renamed": [], "added": [], "removed_empty": [], "rename_map": {}}
    taken = {o.get("color") for o in old}
    for o in want:
        val = _opt_val(o)
        if not val:
            raise SelectRefused(f'field "{name}": an option without a name ({o!r})')
        color = o.get("color") if isinstance(o, dict) else None
        oid = o.get("id") if isinstance(o, dict) else None
        src = None
        if oid is not None:
            try:
                oid = int(oid)
            except (TypeError, ValueError):
                raise SelectRefused(f'field "{name}": bad option id {oid!r}')
            if oid in used:
                raise SelectRefused(f'field "{name}": the option with id {oid} is given twice')
            if oid not in by_id:
                if not undo:
                    raise SelectRefused(f'field "{name}": it has no option with id {oid}; '
                                        "take the ids from edablo_schema")
                oid = None
            else:
                src = by_id[oid]
                if _opt_val(src) == val:
                    rep["kept"].append(val)
                else:
                    rep["renamed"].append(f"{_opt_val(src)} -> {val}")
                    rep["rename_map"][_opt_val(src)] = val
        if oid is None:
            hit = [x for x in old if int(x["id"]) not in used and _opt_val(x) == val] or \
                  [x for x in old if int(x["id"]) not in used and _cf(_opt_val(x)) == _cf(val)]
            if hit:
                src, oid = hit[0], int(hit[0]["id"])
                rep["matched_by_name"].append(val)
                if _opt_val(src) != val:
                    rep["rename_map"][_opt_val(src)] = val
        if oid is not None:
            used.add(oid)
        if not color:
            color = (src or {}).get("color") or next((c for c in PALETTE if c not in taken), "blue")
        taken.add(color)
        item = {"value": val, "color": color}
        if oid is not None:
            item["id"] = oid
        else:
            rep["added"].append(val)
        new.append(item)
    removed = [o for o in old if int(o["id"]) not in used]
    if removed:
        vals = field_values(api, tid, name, cap=MAX_VALUE_ROWS) if values is None else values
        cnt = {}
        for v in vals.values():
            for n in _names(v):
                cnt[n] = cnt.get(n, 0) + 1
        busy = [(_opt_val(o), cnt[_opt_val(o)]) for o in removed if cnt.get(_opt_val(o))]
        if busy:
            lost = sum(n for _v, n in busy)
            raise SelectRefused(
                f'field "{name}": the change REMOVES options that records use: '
                + ", ".join(f'"{v}" ({n} records)' for v, n in busy)
                + f". {lost} records would lose their value. This server does not remove an option "
                  "in use. Send all existing options (with the ids from edablo_schema) or use "
                  f"{ADD_OPTION}. A person removes such an option in the panel, after moving the records.")
        rep["removed_empty"] = [_opt_val(o) for o in removed]
    return dict(payload, select_options=new), rep


def plan_lines(rep):
    """The report of select_plan as sentences for the person."""
    if not rep:
        return []
    n = len(rep["kept"]) + len(rep["matched_by_name"]) + len(rep["renamed"])
    out = [f'field "{rep["field"]}": {n} existing options stay; the values in records do not change']
    if rep["matched_by_name"]:
        out.append("matched to existing options by name: " + ", ".join(rep["matched_by_name"]))
    if rep["renamed"]:
        out.append("options renamed (records keep the option): " + ", ".join(rep["renamed"]))
    if rep["added"]:
        out.append("new options: " + ", ".join(rep["added"]))
    if rep["removed_empty"]:
        out.append("REMOVES options no record uses: " + ", ".join(rep["removed_empty"]))
    return out


def add_option_payload(api, tid, fid, value, color=None):
    """field.select_option.add -> a field.update payload with ALL existing options and the new one."""
    cur = _field_raw(api, tid, fid)
    if cur.get("type") not in SELECT_TYPES:
        raise SelectRefused(f'field {fid} of table {tid} is not a choice field ({cur.get("type")})')
    val = _opt_val(value)
    if not val:
        raise SelectRefused(f"{ADD_OPTION}: give payload.value (the name of the new option)")
    old = [o for o in (cur.get("select_options") or []) if isinstance(o, dict) and o.get("id") is not None]
    if any(_cf(_opt_val(o)) == _cf(val) for o in old):
        raise SelectRefused(f'field "{cur.get("name")}": the option "{val}" already exists')
    keep = [{"id": int(o["id"]), "value": _opt_val(o), "color": o.get("color") or "blue"} for o in old]
    nxt = {"value": val}
    if color:
        nxt["color"] = color
    return {"select_options": keep + [nxt]}


def prepare_ops(api, prop):
    """Before a proposal is stored: field.select_option.add becomes a field.update with the
    full list, and a field.update with select_options gets the ids (select_plan).
    -> (proposal, sentences for the preview). SelectRefused = nothing is stored."""
    ops, lines = [], []
    for op in (prop.get("ops") or []):
        if not isinstance(op, dict):
            ops.append(op)
            continue
        if op.get("kind") == ADD_OPTION:
            t = op.get("target") or {}
            p = op.get("payload") or {}
            tid, fid = _tid(t), _target_field(t)
            op = {"kind": "field.update", "method": "PATCH",
                  "endpoint": "/api/raw/tables/{table_id}/fields/{field_id}",
                  "target": {"tableId": tid, "fieldId": fid},
                  "payload": add_option_payload(api, tid, fid, p.get("value"), p.get("color"))}
        if op.get("kind") == "field.update" and isinstance(op.get("payload"), dict) \
                and "select_options" in op["payload"]:
            t = op.get("target") or {}
            tid, fid = _tid(t), _target_field(t)
            payload, rep = select_plan(api, tid, fid, op["payload"])
            op = dict(op, payload=payload)
            lines += plan_lines(rep)
        ops.append(op)
    return dict(prop, ops=ops), lines


def _pid(h):
    return (h or {}).get("X-Edablo-Origin-Proposal") or CURRENT_PROPOSAL.get()


def _backup_path(prop_id, tid, fid):
    if not BACKUP_DIR:
        return None
    os.makedirs(BACKUP_DIR, mode=0o700, exist_ok=True)
    safe = "".join(ch for ch in str(prop_id or "no-id") if ch.isalnum() or ch in "-_")
    return os.path.join(BACKUP_DIR, f"{safe}_{int(tid)}_{int(_fid(fid))}.json")


def _drop_old_backups():
    """Copies of record values do not stay for ever: they are the customer's data."""
    limit = time.time() - BACKUP_DAYS * 86400
    for e in os.scandir(BACKUP_DIR):
        try:
            if e.name.endswith(".json") and e.is_file(follow_symlinks=False) and e.stat().st_mtime < limit:
                os.unlink(e.path)
        except OSError as err:   # another call removed it first, or no right to: the change goes on
            print(f"[edablo-mcp] old copy {e.name} not removed: {type(err).__name__}", file=sys.stderr, flush=True)


def _save_backup(prop_id, tid, fid, name, vals):
    p = _backup_path(prop_id, tid, fid)
    if not p:
        return None
    _drop_old_backups()
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # no process-wide umask (threads)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"ts": time.time(), "proposal": prop_id, "tableId": int(tid), "fieldId": int(_fid(fid)),
                   "field": name, "values": {str(k): v for k, v in vals.items()}}, f, ensure_ascii=False)
    return p


def _load_backup(prop_id, tid, fid):
    p = _backup_path(prop_id, tid, fid)
    if not p:
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _renamed(v, rmap):
    if not rmap:
        return v
    if isinstance(v, list):
        return [rmap.get(_opt_val(x), _opt_val(x)) for x in v]
    return rmap.get(_opt_val(v), _opt_val(v))


def restore_values(api, tid, name, want, h=None):
    """Write the values {id: value} that the field `name` lacks or holds differently.
    -> (restored, [errors])."""
    now = field_values(api, tid, name)
    done, errs = 0, []
    for rid, v in want.items():
        rid = int(rid)
        if _names(now.get(rid)) == _names(v):
            continue
        try:
            api("PATCH", f"/api/baserow/tables/{int(tid)}/data/{rid}", body={name: v}, headers=h)
            done += 1
        except Exception as e:  # noqa: BLE001 - collected and reported
            errs.append(f"record {rid}: {e}")
    return done, errs
