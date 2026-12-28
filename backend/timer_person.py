# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/timer_person.py
"""T2628 -- a time entry remembers who made it.

A timer may name a PERSON field of its table (config.personFieldId): a link to the
workspace's People table, or a user field. Two things follow, both decided here:

  entry()    a row added through that timer gets the signed-in person. The value comes from
             the session; whatever the request carried in that field is dropped.
  foreign()  such a field cannot be used to write in somebody else's name. A caller whom a
             row rule limits on that table may write only their own person into it, on every
             route (validate_write asks), and not from the other side of the link either.
             Whoever has no row rule there may edit all entries, and so any person.
             While a published page cannot be read, what it names is not known: a limited
             caller then gets 503 for every field that could hold a person.

A workspace whose timers name no person is not touched by any of this: _named() is empty
and both functions leave before they ask the database anything.
"""
import json
import os

from fastapi import HTTPException

from . import tenant_paths as _tp
from .observability.swallow import swallow

_USER = "multiplecollaboratorsfield"
_SEEN = {}      # tenant -> {page file: (mtime, [(table id, person field id)])}
NOT_A_PERSON = ("Your account is not in the People list of this workspace, so your time cannot be saved "
                "under your name. Ask the owner to add you with your sign-in e-mail.")


def _fid(value):
    text = str(value or "").removeprefix("field_")
    return int(text) if text.isascii() and text.isdigit() else None


def _timers_of(path):
    """[(table id, person field id)] of one page file. Raises when it is no readable page."""
    from .pageconfig_schema import iter_widgets, normalize_page_config
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError("not a page")
    out = []
    for w in iter_widgets(normalize_page_config(cfg)):
        conf = w.get("config") if w.get("type") == "timer" else None
        fid, tid = _fid((conf or {}).get("personFieldId")), _fid((conf or {}).get("tableId"))
        if fid and tid:
            out.append((tid, fid))
    return out


def _named(tenant_id):
    """({table id: {person field ids}}, unread) over the timers of the published pages.
    `unread`: a page is there and would not read, so which fields it names is NOT known --
    never the same answer as "it names none" (row_scope_store.py says why). Each page is
    parsed once per change; one that would not read is tried again on every call."""
    folder = _tp.page_configs_dir(tenant_id, _tp.NS_LIVE)
    known, seen, out, unread = _SEEN.get(tenant_id) or {}, {}, {}, False
    try:
        names = [n for n in os.listdir(folder) if n.endswith(".json")]
    except FileNotFoundError:                       # nothing was ever published
        names = []
    for name in names:
        path = os.path.join(folder, name)
        try:
            mtime = os.stat(path).st_mtime_ns
            hit = known.get(name)
            seen[name] = hit if hit and hit[0] == mtime else (mtime, _timers_of(path))
        except (OSError, ValueError, TypeError, AttributeError, LookupError) as exc:
            swallow("timer_person.page_unreadable", file=name, error=type(exc).__name__)
            unread = True
            continue
        for tid, fid in seen[name][1]:
            out.setdefault(tid, set()).add(fid)
    _SEEN[tenant_id] = seen
    return out, unread


def _refuse_unread(table_id):
    """503, as every gate here that cannot read its own rules (T1422)."""
    from .permissions_common import refuse_unreadable
    try:
        raise LookupError("a published page could not be read, so its timers are not known")
    except LookupError:
        refuse_unreadable("timer_person.page_unreadable", table_id=str(table_id))


def _limited(current, table_id):
    """Does a row rule limit this caller on the table? 503 when the rules cannot be read."""
    from .row_scope import rules_for_request
    return rules_for_request(current, table_id)[0] != "open"


def _me(current, model, target):
    """(value for a write, message). (None, None) = this account is no person of the list."""
    from . import form_submitter, people_map
    if model == _USER:
        return [{"id": form_submitter.resolve_current_uid(current["tenant_id"], current)}], None
    if not people_map.is_people_table(current["tenant_id"], target):
        return None, None
    value, message = form_submitter.resolve_person_link(current["tenant_id"], current, {"link_row_table_id": target})
    return ([v["id"] for v in value] if value else None), message


def _timer_field(current, table_id, page_id, widget_id):
    """The person field id of the timer the request names, or None."""
    from .permissions import can_design, resolve_op_context
    # a designer tries the setting before it is published; for everybody else draft reads live
    for draft in (False, True) if can_design(current) else (False,):
        kind, w = resolve_op_context(current, page_id, widget_id, draft=draft)
        cfg = (w.get("config") or {}) if kind == "widget" and w.get("type") == "timer" else {}
        if _fid(cfg.get("personFieldId")) and _fid(cfg.get("tableId")) == int(table_id):
            return _fid(cfg["personFieldId"])
    return None


def entry(current, table_id, page_id, widget_id, body):
    """What create_row_core gets for a row added through a widget: {"body"} as it came, or, for a
    timer with a person field, with the signed-in person in it. The field gate then judges the
    other fields: this one is written by the server, as in a form."""
    fid = _timer_field(current, table_id, page_id, widget_id)
    if fid is None:
        return {"body": body}
    from . import schema_lookup as sl
    from .baserow_rows_common import _reject_hidden_write
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        title, model = next(((n, m) for i, n, m in sl.field_catalog(cur, table_id) if i == fid), (None, None))
        target = (sl.link_meta_many(cur, [fid]).get(fid) or (None,))[0] if model == "linkrowfield" else None
    finally:
        conn.close()
    if model not in (_USER, "linkrowfield"):        # the field is gone, or cannot hold a person
        return {"body": body}
    value, message = _me(current, model, target)
    if message is None and value is None and _limited(current, table_id):
        message = NOT_A_PERSON                      # the entry would be invisible to its author
    if message:
        raise HTTPException(status_code=422, detail=message)
    body = {k: v for k, v in body.items() if k != title}
    if value is not None:
        body[title] = value
    from .link_targets import LinkCheck
    return {"body": body, "links": LinkCheck(current, table_id, page_id, widget_id, own=[title]), "write_gate": lambda tid, keys: _reject_hidden_write(
        current, page_id, widget_id, tid, [k for k in keys if k != title])}


def _ids(value):
    return [x.get("id") if isinstance(x, dict) else x for x in value] if isinstance(value, list) else [value]


def foreign(cur, table_id, payload, schema, current):
    """Titles in `payload` that would put somebody else's name on a time entry."""
    from .people_map import is_people_table
    tenant = (current or {}).get("tenant_id")
    named, unread = _named(tenant) if tenant else ({}, False)
    if not named and not unread:
        return []
    out, back = [], {}
    for title, value in payload.items():
        f = schema.get(title) or {}
        if f.get("id") in named.get(int(table_id), ()):
            if f.get("model") in (_USER, "linkrowfield") and _limited(current, table_id):
                me = _me(current, f["model"], f.get("link_target"))[0]
                if me is None or _ids(value) != _ids(me):
                    out.append(title)
            continue
        link = f.get("link_target") if f.get("model") == "linkrowfield" else None
        if unread and ((f.get("model") == _USER or (link and is_people_table(tenant, link))) and _limited(current, table_id)
                       or link and is_people_table(tenant, table_id) and _limited(current, link)):
            _refuse_unread(table_id)
        if link in named:
            back[f["id"]] = title
    if back:
        from . import schema_lookup as sl
        for fid, (target, _rel, twin, _many) in sl.link_meta_many(cur, list(back)).items():
            if twin in named.get(target, ()) and _limited(current, target):
                out.append(back[fid])
    return out
