# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/button_press.py -- T2700: the server does what a "Set field values" button says.
#
# the maintainer, 2026-12-29: "if they can press the button, they can do everything that button
# does". The Roles of the button say who may press it; the button does not ask whether
# that role may edit the field. So the WRITE has to happen here: an ordinary row edit
# sent by the browser cannot be told apart from somebody typing into a locked field.
#
# A press carries a Right: exactly these fields of exactly these records, in this one
# call. It answers "may this role change / see this field" and "may this role make this
# move" in a workflow, and nothing else. Table access, row rules, required and unique
# values, and whether a move exists at all are judged as for every edit. Nobody can ask
# for a Right: it is made from the PUBLISHED button, never from the request.
#
# This holds for every published button. A designer trying a draft and a personal token
# never come here: router_actions resolves the values as before and the ordinary row edit
# judges them.
#
# UNDO. The server keeps what the press changed and gives the browser an id only, so a
# value the person may not see never leaves the server. Undo: same person, same company,
# once, within UNDO_HOURS, and only while every cell still holds what the press wrote.
import json
import secrets

from fastapi import HTTPException

from . import button_rights
from .button_write import write_many
from .observability.swallow import swallow
from .validate import BY_BUTTON      # in the role set of ONE write: this move is made by a button

UNDO_HOURS = 24
SWEEP_S = 600               # the old values of a press do not wait for the next press to go
VIA_KEY = "__button__"     # in the history entry of a press: the name of the button
_REFUSED = "This button cannot make this change to this record now. Nothing was changed."


class Right:
    """What one press may write: {(table id, row id): field titles}."""

    def __init__(self, cells, label=""):
        self.via = {VIA_KEY: str(label)[:120]} if label else {}
        self._cells = {(int(t), int(r)): frozenset(titles) for (t, r), titles in cells.items()}

    def require(self, table_id, row_id, titles):
        have = self._cells.get((int(table_id), int(row_id)), frozenset())
        if not set(titles) <= have:
            raise HTTPException(status_code=403, detail="No access to one or more fields")

    @staticmethod
    def roles(roles):
        return set(roles or ()) | {BY_BUTTON}


class FormRight:
    """A form opened by a button: the fields placed on that form, in the one record it
    makes or finds. A field the person does not see is on no form they get, so it is
    only theirs to write when the form fills it itself."""

    def __init__(self, ctx, table_id, form, button):
        from .permissions_fields import blocked_cols_for_request
        hidden = blocked_cols_for_request(ctx, int(table_id)) or set()
        self.label = str(button.get("label") or "")[:120] or "Form"
        self.via = {VIA_KEY: self.label}
        self.columns = {"field_%d" % f for f, own in button_rights.form_fields(form) if own or "field_%d" % f not in hidden}
        self._titles = {n for f, n, _m in catalog_of(table_id) if "field_%d" % f in self.columns}

    def require(self, _table_id, _row_id, titles):
        if not set(titles) <= self._titles:
            raise HTTPException(status_code=403, detail="No access to one or more fields")

    roles = staticmethod(Right.roles)


def has_right(ctx, namespace):
    """Does this press give more than the hand of the person? Every published button does,
    pressed in the panel; a draft and a token do not."""
    from .tenant_paths import NS_LIVE
    session = (ctx or {}).get("session") or {}
    return namespace == NS_LIVE and not session.get("pat")


# ── the condition of the button ──────────────────────────────────────────────
def _server(ctx):
    user = {**((ctx or {}).get("user") or {}), "roles": ["owner"], "role": "owner"}
    session = {k: v for k, v in ((ctx or {}).get("session") or {}).items() if k != "view_as"}
    return {**(ctx or {}), "user": user, "session": session, "role": "owner", "for_storage": True}


def whole_row(table_id, row_id, ctx):
    """The record with every field, for the server's own use: a condition or a copied
    value may read a field the person does not see. Never part of an answer. The caller
    has shown before that the person may see the RECORD."""
    from .router_baserow import get_table_record
    resp = get_table_record(table_id=str(table_id), row_id=int(row_id), pageId=None, widgetId=None, current=_server(ctx))
    return json.loads(resp.body)


def whole_rows(table_id, row_ids, ctx):
    """whole_row() of many records in one read: {row id: record}. 404 when one is gone."""
    from .router_baserow import get_table_data
    resp = get_table_data(table_id=str(table_id), limit=len(row_ids), row_ids=",".join(str(int(r)) for r in row_ids),
                          pageId=None, widgetId=None, current=_server(ctx))
    out = {int(r.get("id") or r["Id"]): r for r in json.loads(resp.body).get("list") or []}
    if set(out) != {int(r) for r in row_ids}:
        raise HTTPException(status_code=404, detail="Row not found")
    return out


def _place(ctx, table_id, layout_id, block_id, button_id):
    """(section, button) on the published card, or (None, None)."""
    from .ai_buttons import _layouts, _places
    for lid, sec, wid, b in _places(_layouts(ctx.get("tenant_id"), int(table_id))):
        if wid == str(block_id) and str(b.get("buttonId") or b.get("id")) == str(button_id) and layout_id in (None, "", lid):
            return sec, b
    return None, None


def hidden_by_rule(button, section, row, catalog):
    """Is the button, or the section it stands in, hidden for this record? A rule that
    nobody can answer hides nothing, as on the screen (section_rules)."""
    from .section_rules import record_rule
    head = (section or {}).get("header") or {}
    rules = [button.get("visibleWhen"), head.get("visibleWhen") if head.get("visibleWhenMode") != "collapse" else None]
    return any(record_rule(r, row, catalog) is False for r in rules if r)


def require_shown(ctx, rl, button, row, catalog):
    section, placed = _place(ctx, rl.get("tableId"), rl.get("layoutId"), rl.get("widgetId"), button.get("buttonId") or button.get("id"))
    if placed is None:      # T2715: without its place the rule of its section is not known
        raise HTTPException(status_code=404, detail="Button not found")
    if hidden_by_rule(button, section, row, catalog):
        raise HTTPException(status_code=403, detail="This button is not available for this record")


def require_delete_shown(ctx, table_id, row_id, block_id, record_table_id):
    """A record deleted through the button of its card: 403 when every such button of the
    block is hidden for this record. (The role is judged by permissions.header_op_granted.)"""
    if not block_id or str(record_table_id) != str(table_id):
        return
    from .ai_buttons import _layouts, _places
    from .permissions import button_pressable
    from .table_reach import unrestricted
    if unrestricted(ctx):
        return
    here = [(sec, b) for _lid, sec, wid, b in _places(_layouts(ctx.get("tenant_id"), int(table_id)))
            if wid == str(block_id) and (b.get("action") or {}).get("kind") == "delete" and button_pressable(b, ctx)]
    if not any(b.get("visibleWhen") or ((s or {}).get("header") or {}).get("visibleWhen") for s, b in here):
        return
    row, catalog = whole_row(table_id, row_id, ctx), catalog_of(table_id)
    if all(hidden_by_rule(b, s, row, catalog) for s, b in here):
        raise HTTPException(status_code=403, detail="This button is not available for this record")


def catalog_of(table_id):
    from .pg import pg_connect
    from .schema_lookup import field_catalog
    conn = pg_connect()
    try:
        return field_catalog(conn.cursor(), int(table_id))
    finally:
        conn.close()


def form_right(named, ctx, table_id, form, how_many, published):
    """The FormRight of the button that opened this form, or None. The request only NAMES
    the button; whether it is there, may be pressed by this person on this record, and
    opens exactly this form is read from what is published."""
    if not isinstance(named, dict) or form is None or not published:
        return None
    from .router_actions import pressable_button
    from .tenant_ids import request_int
    button, at, _page, _block = pressable_button({**named, "draft": False}, ctx)
    action = button.get("action") or {}
    opens = action.get("formId")
    if not has_right(ctx, at) or action.get("kind") != "form" or str(action.get("tableId")) != str(table_id) \
            or not (opens == form.get("formId") or (not opens and how_many == 1)):
        return None
    rl = named.get("recordLayout")
    if isinstance(rl, dict):
        host = request_int(rl.get("tableId"), "recordLayout.tableId")
        rid = request_int((named.get("context") or {}).get("rowId"), "context.rowId")
        seen(ctx, host, [rid])
        require_shown(ctx, rl, button, whole_row(host, rid, ctx), catalog_of(host))
    return FormRight(ctx, table_id, form, button)


# ── the press ────────────────────────────────────────────────────────────────
def _titled(values, catalog):
    names, out, missing = {int(f): n for f, n, _m in catalog}, {}, []
    for key, val in values.items():
        text = str(key).replace("field_", "")
        if text.isdigit() and int(text) in names:
            out[names[int(text)]] = val
        else:
            missing.append(str(key))
    if missing:
        raise HTTPException(status_code=422, detail={
            "error": "This button names field(s) that are no longer in the table", "fields": missing})
    return out


def _values(titled, row, catalog, ctx):
    from .action_dynamic_values import _resolve_dynamic_value, base_value
    names = {int(f): n for f, n, _m in catalog}
    return {t: _resolve_dynamic_value(v, ctx, base_value(v, t, row, names)) for t, v in titled.items()}


def seen(ctx, table_id, row_ids):
    """The person has a way to the table, and sees every one of these records."""
    from .baserow_rows_common import _require_rows_in_scope, _require_table_reach
    from .tenant_context import require_table_in_tenant
    require_table_in_tenant(int(table_id), ctx.get("tenant_id"))
    _require_table_reach(ctx, int(table_id))
    _require_rows_in_scope(ctx, int(table_id), list(row_ids))


def _judge(ctx, target, right):
    """Every rule of an ordinary edit, without the edit."""
    from .baserow_rows_common import _write_roles
    from .validate import validate_write
    tid, rid, values = int(target["tableId"]), target["rowId"], target["values"]
    right.require(tid, rid, values)
    errors = validate_write(tid, values, ctx.get("tenant_id"), rid, roles=_write_roles(ctx, right), current=ctx)
    if errors:
        refuse(ctx, tid, errors)


def judge_all(ctx, targets):
    right = Right({(t["tableId"], t["rowId"]): t["values"] for t in targets})
    for t in targets:
        _judge(ctx, t, right)


def refuse(ctx, table_id, errors):
    """422. When the person does not see every field of the table, a refusal that is not
    plainly about fields they do see says neither a name nor a value."""
    from .permissions_fields import blocked_cols_for_request
    hidden = blocked_cols_for_request(ctx, int(table_id)) or set()
    seen_titles = {n for f, n, _m in catalog_of(table_id) if "field_%d" % f not in hidden} if hidden else set()
    if hidden and not (isinstance(errors, dict) and set(errors) <= seen_titles):
        raise HTTPException(status_code=422, detail=_REFUSED)
    raise HTTPException(status_code=422, detail=errors)


def press_record(ctx, button, rl, row_id):
    """A button of a record card: the record, then the records it links to."""
    from . import also_set
    tid, action = int(rl["tableId"]), button["action"]
    seen(ctx, tid, [row_id])
    row, catalog = whole_row(tid, row_id, ctx), catalog_of(tid)
    require_shown(ctx, rl, button, row, catalog)
    targets = [{"tableId": tid, "rowId": int(row_id), "values": _values(_titled(action["values"], catalog), row, catalog, ctx)}]
    if also_set.has(action):
        linked = also_set.targets(action["alsoSet"], tid, row, ctx, reader=whole_row)
        for t in linked:
            seen(ctx, t["tableId"], [t["rowId"]])
        targets += linked
    return _run(ctx, button, targets)


def press_selected(ctx, button, context):
    """A button of a table, on the rows the person selected."""
    from .action_dynamic_values import VALUE_SOURCES
    from .action_selected import selected_rows
    tid, row_ids = selected_rows(context)
    seen(ctx, tid, row_ids)
    catalog = catalog_of(tid)
    titled = _titled(button["action"]["values"], catalog)
    needs_row = any(isinstance(v, dict) and v.get("src") in VALUE_SOURCES for v in titled.values())
    rows = whole_rows(tid, row_ids, ctx) if needs_row else {}
    return _run(ctx, button, [{"tableId": tid, "rowId": r, "values": _values(titled, rows.get(r, {}), catalog, ctx)}
                              for r in row_ids])


def _run(ctx, button, targets):
    """Judge all of `targets`, then write them. One refusal refuses the press."""
    label = str(button.get("label") or "Button")[:120]
    merged = {}
    for t in targets:      # one record reached through two links is written once
        key = (int(t["tableId"]), int(t["rowId"]))
        merged.setdefault(key, {"tableId": key[0], "rowId": key[1], "values": {}})["values"].update(t["values"])
    targets = list(merged.values())
    right = Right({k: t["values"] for k, t in merged.items()}, label)
    for t in targets:
        _judge(ctx, t, right)
    before = _cells(ctx, targets)
    try:
        done, failed = write_many(ctx, targets, right)
    except HTTPException as e:
        if e.status_code == 422:
            refuse(ctx, targets[0]["tableId"], e.detail)
        raise
    out = {"ok": True, "kind": "setValues", "written": True, "failed": failed,
           "touched": [{"tableId": str(t["tableId"]), "rowId": t["rowId"]} for t in done]}
    try:
        after = _cells(ctx, done) if before is not None else None
        if after is not None:
            out["pressId"] = _keep(ctx, label, [{"tableId": k[0], "rowId": k[1], "before": before[k], "after": v} for k, v in after.items()])
    except Exception as e:      # the change stands; it only cannot be taken back with one click
        swallow("button_press.keep")
    return out


# ── undo ─────────────────────────────────────────────────────────────────────
def _cells(ctx, targets):
    """{(table, row): {column: value to write back}} of the fields `targets` name, read as
    the server and in one go; None when a field cannot be read back (a password)."""
    from .import_match import snapshot
    server = _server(ctx)
    out = {}
    for tid in {t["tableId"] for t in targets}:
        mine = [t for t in targets if t["tableId"] == tid]
        cols = {n: ("field_%d" % f, model) for f, n, model in catalog_of(tid)}
        titles = sorted({x for t in mine for x in t["values"]})
        if any(cols[x][1] == "passwordfield" for x in titles):
            return None
        rows = snapshot(tid, [t["rowId"] for t in mine], titles, server) if titles else {}
        for t in mine:
            have = rows.get(t["rowId"]) or {}
            out[(tid, t["rowId"])] = json.loads(json.dumps({cols[x][0]: have.get(x) for x in t["values"]}, default=str))
    return out


def _conn():
    from .pg import pg_connect
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def _ensure(cur):
    cur.execute("SELECT to_regclass('panel.button_presses')")
    if (cur.fetchone() or [None])[0] is not None:
        return
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("CREATE TABLE IF NOT EXISTS panel.button_presses ("
                " id text PRIMARY KEY, tenant_id text NOT NULL, person text NOT NULL, label text NOT NULL,"
                " cells jsonb NOT NULL,"
                " at timestamptz NOT NULL DEFAULT now(), undone_at timestamptz)")
    cur.execute("CREATE INDEX IF NOT EXISTS button_presses_at ON panel.button_presses (at)")


def _person(ctx):
    who = ((ctx or {}).get("session") or {}).get("login")
    if not who:
        raise HTTPException(status_code=403, detail="This needs a signed-in person")
    return str(who).lower()


def _drop_old(cur):
    cur.execute("DELETE FROM panel.button_presses WHERE at < now() - make_interval(hours => %s)", (UNDO_HOURS,))
    return cur.rowcount


def sweep():
    """Delete what can no longer be undone. Nothing to do before the first press ever."""
    c = _conn()
    try:
        with c, c.cursor() as cur:
            cur.execute("SELECT to_regclass('panel.button_presses')")
            return _drop_old(cur) if (cur.fetchone() or [None])[0] is not None else 0
    finally:
        c.close()


async def loop():
    """In both processes: deleting twice is harmless."""
    import asyncio
    while True:
        try:
            await asyncio.to_thread(sweep)
        except Exception:   # a broken pass must not end the loop
            swallow("button_press.loop")
        await asyncio.sleep(SWEEP_S)


def _keep(ctx, label, cells):
    pid = secrets.token_urlsafe(18)
    c = _conn()
    try:
        with c, c.cursor() as cur:
            _ensure(cur)
            _drop_old(cur)
            cur.execute("INSERT INTO panel.button_presses (id, tenant_id, person, label, cells) "
                        "VALUES (%s, %s, %s, %s, %s::jsonb)",
                        (pid, str(ctx.get("tenant_id")), _person(ctx), label, json.dumps(cells, default=str)))
    finally:
        c.close()
    return pid


def _claim(ctx, press_id):
    """The press, marked as taken back: two clicks on Undo cannot both run."""
    c = _conn()
    try:
        with c, c.cursor() as cur:
            _ensure(cur)
            cur.execute("UPDATE panel.button_presses SET undone_at = now() WHERE id = %s AND tenant_id = %s AND person = %s "
                        "AND undone_at IS NULL AND at > now() - make_interval(hours => %s) RETURNING label, cells",
                        (str(press_id), str(ctx.get("tenant_id")), _person(ctx), UNDO_HOURS))
            return cur.fetchone()
    finally:
        c.close()


def _release(press_id):
    c = _conn()
    try:
        with c, c.cursor() as cur:
            cur.execute("UPDATE panel.button_presses SET undone_at = NULL WHERE id = %s", (str(press_id),))
    finally:
        c.close()


def undo(ctx, press_id):
    kept = _claim(ctx, press_id)
    if not kept:
        raise HTTPException(status_code=404, detail="This can no longer be undone")
    label, cells = kept
    wrote = False
    try:
        targets, names, after, gone = [], {}, {}, False
        for tid in {int(c["tableId"]) for c in cells}:
            seen(ctx, tid, [int(c["rowId"]) for c in cells if int(c["tableId"]) == tid])
            names[tid] = {"field_%d" % f: n for f, n, _m in catalog_of(tid)}
        for cell in reversed(cells):
            tid, rid = int(cell["tableId"]), int(cell["rowId"])
            back = {names[tid][k]: v for k, v in cell["before"].items() if k in names[tid] and v != cell["after"].get(k)}
            gone = gone or not set(cell["before"]) <= set(names[tid])
            after[(tid, rid)] = cell["after"]
            if back:
                targets.append({"tableId": tid, "rowId": rid, "values": back})
        now = _cells(ctx, targets)
        if gone or now is None or any(v != after[key].get(k) for key, row in now.items() for k, v in row.items()):
            raise HTTPException(status_code=409, detail="Somebody changed this record after the button. Nothing was undone.")
        right = Right({(t["tableId"], t["rowId"]): t["values"] for t in targets}, label)
        for t in targets:
            _judge(ctx, t, right)
        done, failed = write_many(ctx, targets, right)
        wrote = bool(done)
        if failed:
            raise HTTPException(status_code=409, detail="Only some of the records could be put back. Please check them.")
    except Exception:
        if not wrote:
            _release(press_id)      # nothing happened: the person may try again
        raise
    return {"ok": True, "touched": [{"tableId": str(t["tableId"]), "rowId": t["rowId"]} for t in targets]}
