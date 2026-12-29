# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2462 (R2-05) -- may this caller delete rows of table T ANYWHERE in the panel?

A row delete is judged by the widget it is pressed in (_require_widget_op). Its
undo, POST /api/trash/restore, names no widget, so nothing asked whether the role
still has Delete: a switch taken away at noon left every delete of the morning
reversible. This asks the delete route's own question of every place the caller
could have pressed the button -- the widgets of the pages and of the record cards
they can open. One place that offers Delete on T is enough; a page or a card that
will not read offers nothing.

T2473 (R2-42) -- the same walk answers for a personal TOKEN of a regular role, whose
requests name no widget: may_write_rows. Stricter than the session question in one
way: the switch itself has to be ON. In the panel a switched-off Delete is a button
that is not there; a token has no buttons, so "nobody narrowed it" is not an offer.
"""
import json
import os

from . import tenant_paths as _tp
from .observability.swallow import swallow
from .permissions import page_section_header, widget_op_allowed
from .permissions_common import gate_roles

_OPS = [("allowDelete", None)]
_ADD = frozenset(("allowAddRow", "allowCreateRecord", "allowAdd"))
_TOKEN_OPS = _ADD | {"allowDelete", "allowBulkEdit", "allowImport"}   # linking has no such switch
_SWITCHED = _ADD | {"allowDelete", "allowCopy", "allowImport"}        # T2706: also for a signed-in person


def _page_widgets(current, ns):
    from .table_reach import nav_page_blocked
    from .widget_scope import _role_widgets
    pdir, roles = _tp.page_configs_dir(current.get("tenant_id"), ns), gate_roles(current)
    for name in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else ():
        if not name.endswith(".json") or nav_page_blocked(current, name[:-5]):
            continue
        try:
            with open(os.path.join(pdir, name), encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError) as exc:
            swallow("op_reach.page_unreadable", page=name, error=type(exc).__name__)
            continue
        if isinstance(cfg, dict):
            for w in _role_widgets(cfg, roles):
                yield None, w
            for view in cfg.get("views") or []:       # a form button on a section header
                for sec in (view.get("sections") or []) if isinstance(view, dict) else []:
                    hdr = page_section_header(current, name[:-5], sec.get("id")) if isinstance(sec, dict) else None
                    if hdr is not None:
                        yield None, {"_header": True, **(hdr.get("config") or {})}


def _card_widgets(current, ns):
    from .card_scope import layout_widgets
    from .recordlayout_perms import strip_record_layouts_for_role
    from .recordlayout_schema import normalize_record_layouts
    from .table_reach import reachable_tables
    ldir = _tp.record_layouts_dir(current.get("tenant_id"), ns)
    for host in sorted(reachable_tables(current) or ()):
        try:
            with open(os.path.join(ldir, "%d.json" % host), encoding="utf-8") as f:
                cfg = strip_record_layouts_for_role(normalize_record_layouts(json.load(f), host), current)
        except FileNotFoundError:
            continue
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            swallow("op_reach.card_unreadable", table_id=str(host), error=type(exc).__name__)
            continue
        for _l, _s, _wid, w in layout_widgets(cfg):
            yield host, w
        for lay in cfg.get("layouts") or []:          # a Delete button on a section header
            for sec in (lay.get("sections") or []) if isinstance(lay, dict) else []:
                if isinstance(sec, dict) and isinstance(sec.get("header"), dict):
                    yield host, {"_header": True, **sec["header"]}


def may_delete_rows(current, table_id, offered=True):
    """Is Delete on table T open to this person anywhere? `offered=False` asks only the
    roles: enough for a record they have just added themselves (T2706, own_new_rows)."""
    from .permissions import header_op_granted
    from .table_reach import unrestricted
    from .widget_context import bound
    if unrestricted(current) or ((current or {}).get("session") or {}).get("pat"):
        return True                      # no widget switch binds them (T1864: a token names no widget)
    for host, w in _places(current):
        if w.get("_header"):
            if header_op_granted(current, w, _OPS, table_id=table_id, record_table_id=host):
                return True
        elif widget_op_allowed(current, w, "allowDelete") and bound(current, w, table_id, _OPS, host) \
                and (not offered or widget_offers(current, w, table_id, _OPS, host)):
            return True
    return False


def _places(current):
    from .widget_context import namespaces
    for ns in namespaces(current):
        for places in (_page_widgets, _card_widgets):
            yield from places(current, ns)


def _view_configs(w):
    """(settings, view id, kind) of every view of a widget: a switch that is on in any view
    is something the person can reach on screen."""
    cfg = w.get("config") if isinstance(w.get("config"), dict) else {}
    src = w if w.get("views") else (cfg.get("envelope") if isinstance(cfg.get("envelope"), dict) else {})
    views = [v for v in src.get("views") or [] if isinstance(v, dict)]
    return [(v.get("typeConfig") if isinstance(v.get("typeConfig"), dict) else {}, v.get("viewId"), v.get("type"))
            for v in views] or [(cfg, None, w.get("type"))]


def _switched_on(kind, cfg, op):
    """Is `op` ON in these settings? The defaults are the renderers' own."""
    from .add_targets import resolve_add_actions
    if kind == "timer" and (op == "allowDelete" or op in _ADD):
        return True                      # a timer adds and removes entries; it has no switch for it
    if kind == "wizard" and op in _ADD:
        return True                      # a wizard IS a form that adds a record
    if kind == "scheduler" and op == "allowImport":
        return cfg.get("allowDragEdit") is not False    # "Copy week" adds the blocks in one request
    if kind == "scanner" and op in _ADD:
        return cfg.get("allowAppend") is not False
    if op in _ADD:
        acts = resolve_add_actions(cfg)
        return acts["addRow"] if op == "allowAddRow" else acts["createRecord"] if op == "allowCreateRecord" else False
    if op == "allowImport":
        return cfg.get("allowExcelImport") is True
    return cfg.get(op) is True


def widget_offers(current, w, table_id, ops, host=None):
    """Does this widget (or section header) give this caller one of `ops` on table T:
    by a switch that is on and granted to the role, or by a button they may press?"""
    from .permissions import _widget_table_id, header_op_granted
    from .widget_context import _as_int, widget_buttons
    tid = _as_int(table_id)
    if tid is None:
        return False
    if w.get("_header") or w.get("_section_header"):
        hdr = w if w.get("_header") else (w.get("config") or {})
        return header_op_granted(current, hdr, ops, table_id=tid, record_table_id=host)
    shows = _as_int(_widget_table_id(w)) == tid
    # a Delete button in the rows of a list deletes a row of the table it shows
    if header_op_granted(current, {"buttons": widget_buttons(w)}, ops, table_id=tid,
                         record_table_id=tid if shows else host):
        return True
    if not shows:
        return False
    for cfg, view_id, kind in _view_configs(w):
        for op, fallback in ops:
            on = _switched_on(kind, cfg, op)
            if kind == "scheduler" and op == "allowImport":            # its roles are those of dragging
                op = "allowDragEdit"
            # fill and paste in a table are bulk edits too, behind the same roles
            if op == "allowBulkEdit" and not on:
                on = cfg.get("allowFillHandle") is True and widget_op_allowed(
                    current, w, "allowFillHandle", None, view_id)
            if on and widget_op_allowed(current, w, op, fallback, view_id):
                return True
    return False


def offered(current, widgets, table_id, ops, host=None):
    """T2706: is one of `ops` switched ON for this person in one of `widgets`? The page
    shows the button by the same switch, so a request can do what the page offers and no
    more. Asked AFTER the roles (_require_widget_op), it only narrows. Owner, and a designer
    as themselves, are not bound; an operation without a switch is not asked about.
    A list of widgets = one block in several card layouts: the person sees one of them."""
    from .table_reach import unrestricted
    if not any(op in _SWITCHED for op, _fb in ops) or unrestricted(current):
        return True
    return any(widget_offers(current, w, table_id, ops, host) for w in widgets if isinstance(w, dict))


OWN_NEW = ("EXISTS (SELECT 1 FROM panel.audit_log c WHERE c.tenant_id = %s AND c.action = 'create' "
           "AND c.table_id = %s AND c.row_id = {row} AND lower(c.actor) = %s "
           "AND c.ts > now() - interval '24 hours')")


def own_new_rows(current, table_id, row_ids):
    """Did this person add ALL these records in the last 24 hours? Then they may take them
    back (Undo of an add, a copy, an import) through a list that offers no Delete, while
    the roles do not close Delete to them. The history says who; no history = no."""
    from .audit import _actor
    from .pg import pg_connect
    me, ids = (_actor(current) or "").strip().lower(), sorted({int(i) for i in row_ids or []})   # int-ok: checked by the routes
    if not me or not ids:
        return False
    conn = pg_connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM unnest(%s::bigint[]) AS r(id) WHERE " + OWN_NEW.format(row="r.id"),
                        (ids, str(current["tenant_id"]), int(table_id), me))   # int-ok: the route's own table id
            return cur.fetchone()[0] == len(ids)
    finally:
        conn.close()


def token_bound(current, ops):
    """Is this a token of a regular role asking for an operation that has a switch?"""
    from .table_reach import unrestricted
    return bool(((current or {}).get("session") or {}).get("pat")) \
        and any(op in _TOKEN_OPS for op, _fb in ops) and not unrestricted(current)


def may_write_rows(current, table_id, ops):
    """One of `ops` on table T, for a caller that names no widget (a personal token):
    yes when some place this role can open offers it. Kept with the reach answers, so a
    saved page, menu or card empties it."""
    from . import table_reach as _tr
    if not token_bound(current, ops):
        return True
    key = ("op", str(table_id), tuple(op for op, _fb in ops)) + _tr._key(current)
    hit = _tr._cache.get(key)
    if hit is None:
        hit = any(widget_offers(current, w, table_id, ops, host) for host, w in _places(current))
        _tr._cache.put(key, hit)
    return hit
