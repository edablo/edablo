# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2444 -- WHICH widget a request speaks for, and WHICH TABLE that widget is about.

The first version of the T2443 helpers. Two questions every widget-scoped gate
asks, answered once:

1. `locate` / `accessible` / `hidden_cols` -- the request names (pageId,
   widgetId). Does that name something this role can open?

   It used to be answered "unknown -> allow, nothing hidden", so a made-up id
   switched off the widget's own gates. It is refused now -- but only after
   every place the panel really takes an id from has been tried. Measured on the
   LIVE access log for northwind (2026-12-17, 10 days, 7106 requests with a widget):
     3269  a widget of the named page
     3704  a widget of a RECORD CARD, sent with the host page's id
      130  neither: the table id itself (the drill list, ListPanel) and a widget
           of ANOTHER page (a record card that stayed open across a page change)
   Reading "not on this page" as "fake" would have refused half the panel.

2. `bound` -- may this widget's operation switch (Delete / Add / Duplicate /
   Export) be used on table T? Only when the widget is ABOUT T. Before this a
   role with Delete in its Tasks list named that list and deleted an invoice.

A request that names NO widget at all is not this module's business: the table
reach, field roleAccess and the row boundary still judge it.
"""
import json
import os
import re

from fastapi import HTTPException

from . import tenant_paths as _tp
from .observability.swallow import swallow
from .permissions_common import (_find_widget, _page_path, _widget_column_maps, can_access_widget,
                                 can_design, gate_namespace, gate_roles, refuse_unreadable)
from .tenant_paths import NS_DRAFT

# Ids the panel sends where there is no widget: the drill list falls back to the
# table id, a raw grid to raw_<table>, a linked list to its field or a literal.
# They claim nothing, so they are judged as "no widget named".
_PLACEHOLDER = re.compile(r"^(\d+|raw_\w+|field_\d+|linked|__linked__)$")
RAW_PAGE = "__raw"


class PageConfigUnreadable(RuntimeError):
    """A page config EXISTS and will not read: its rules are unknown, not absent."""


def names_no_widget(page_id, widget_id):
    return (not page_id or not widget_id or str(page_id) == RAW_PAGE
            or bool(_PLACEHOLDER.match(str(widget_id))))


def refuse_if_unreadable(page_id, tenant_id, ns=None):
    """Called when a page config came back empty: 503 when the file is there
    (T1422), silent when there is no such page."""
    path = _page_path(page_id, tenant_id, ns)
    if path and os.path.exists(path):
        try:
            raise PageConfigUnreadable("page config %s could not be read" % page_id)
        except PageConfigUnreadable:
            refuse_unreadable("widget_context.page_unreadable", page=str(page_id))


# ------------------------------------------------------------ the id index
_INDEX = {}      # (tenant, ns) -> (signature, {widget_id: [("page"|"record", page id | table id)]})


def _signature(dirs):
    sig = []
    for d in dirs:
        try:
            with os.scandir(d) as it:
                sig.extend((d, e.name, e.stat().st_mtime_ns) for e in it if e.name.endswith(".json"))
        except FileNotFoundError:
            continue
    return tuple(sorted(sig))


def _index(tenant_id, ns):
    """Every widget / section / view id of a tenant's pages and record cards, and
    where it lives. Rebuilt when any file changes. A file that will not read adds
    nothing, so its ids stay unknown and are refused."""
    from .card_scope import layout_widgets
    from .pageconfig_schema import iter_widgets, normalize_page_config
    from .recordlayout_schema import normalize_record_layouts
    pdir, ldir = _tp.page_configs_dir(tenant_id, ns), _tp.record_layouts_dir(tenant_id, ns)
    sig = _signature((pdir, ldir))
    hit = _INDEX.get((tenant_id, ns))
    if hit and hit[0] == sig:
        return hit[1]
    out = {}

    def add(wid, kind, where):
        if wid not in (None, ""):
            places = out.setdefault(str(wid), [])
            if (kind, where) not in places:
                places.append((kind, where))

    for d, name, _m in sig:
        stem = name[:-5]
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                cfg = json.load(f)
            if d == pdir:
                cfg = normalize_page_config(cfg)
                for w in iter_widgets(cfg):
                    add(w.get("id") or w.get("widgetId") or w.get("i"), "page", stem)
                for v in cfg.get("views") or []:
                    for sec in (v.get("sections") or []) if isinstance(v, dict) else []:
                        if isinstance(sec, dict):
                            add(sec.get("id"), "page", stem)
            elif stem.isdigit():
                cfg = normalize_record_layouts(cfg, int(stem))
                for _l, _s, wid, _w in layout_widgets(cfg):
                    add(wid, "record", int(stem))
                for lay in cfg.get("layouts") or []:
                    for zone in _zones(lay):
                        for key in zone:          # the grid key, which is what the card sends
                            add(key, "record", int(stem))
                    for sec in (lay.get("sections") or []) if isinstance(lay, dict) else []:
                        if isinstance(sec, dict):
                            add(sec.get("id"), "record", int(stem))
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            swallow("widget_context.index_unreadable", file=name, error=type(exc).__name__)
    _INDEX[(tenant_id, ns)] = (sig, out)
    return out


def _zones(lay):
    if not isinstance(lay, dict):
        return []
    zones = [lay.get("widgets"), lay.get("headerWidgets")]
    zones += [(s.get("body") or {}).get("widgets") for s in (lay.get("sections") or [])
              if isinstance(s, dict) and isinstance(s.get("body"), dict)]
    return [z for z in zones if isinstance(z, dict)]


def namespaces(current):
    """The interface versions whose rules speak for this caller, first one first."""
    ns = gate_namespace(current)
    # A designer's own unpublished page or widget (T1289); nobody else gets here.
    return [ns] if ns == NS_DRAFT or not can_design(current) else [ns, NS_DRAFT]


def locate(current, page_id, widget_id):
    """Everything this caller can OPEN that answers to `widget_id`, when the named
    page does not hold it: a view tab of that page, a record card, another page.
    -> [("page", view or widget or None) | ("record", widget)]; [] = nothing.
    503 when the answer cannot be computed (the reach needs the database)."""
    try:
        return _locate(current, page_id, widget_id)
    except Exception:
        refuse_unreadable("widget_context.locate", page=str(page_id), widget=str(widget_id))


def _locate(current, page_id, widget_id):
    from . import permissions as P
    from .recordlayout_perms import record_layout_widgets
    from .table_reach import nav_page_blocked
    tenant, roles, found = (current or {}).get("tenant_id"), gate_roles(current), []
    wid = str(widget_id)
    shut = nav_page_blocked(current, page_id)     # T2455 (R2-09): no tab of a page this caller may not open
    for ns in namespaces(current):
        cfg = None if shut else P._load_page_config(page_id, tenant, ns)
        for view in (cfg or {}).get("views") or []:      # a tab's "show when" rule asks with the view's id
            if isinstance(view, dict) and str(view.get("id") or view.get("viewId") or "") == wid \
                    and can_access_widget(roles, P._view_perms(view)):
                found.append(("page", None))
        for kind, where in _index(tenant, ns).get(wid, ()):
            if kind == "page":
                if nav_page_blocked(current, where):
                    continue
                other = P._load_page_config(where, tenant, ns)
                verdict = P._page_widget_verdict(roles, other, wid)
                if verdict:
                    found.append(("page", _find_widget(other, wid)))
                continue
            for w in record_layout_widgets(tenant, where, wid, ns, section_headers=True):
                if record_widget_open(current, where, wid, w, ns):
                    found.append(("record", w))
    return found


def record_widget_open(current, host, wid, w, ns=None):
    """May this caller open widget `w` of the record card of table `host`? The
    host is the client's word (recordTableId), so the card has to be one the role
    can reach, and the widget and its section have to admit the role."""
    from .permissions_common import _widget_perms
    from .recordlayout_perms import is_record_widget_accessible
    from .table_reach import reachable_tables, unrestricted
    if unrestricted(current):
        return True
    if _as_int(host) not in (reachable_tables(current) or ()):
        return False
    roles = gate_roles(current)
    if w.get("_section_header"):
        return can_access_widget(roles, w.get("config") or {})
    return (can_access_widget(roles, _widget_perms(w))
            and is_record_widget_accessible(current, host, None, wid, draft=1 if ns == NS_DRAFT else 0))


def require_record_block_open(current, table_id, widget_id, ns=None, detail="No access to this widget"):
    """T2455 (R2-18): 403 unless this caller can open the block `widget_id` of the
    record card of `table_id` -- a widget, or a section header (an action button on
    a header runs with the section id). The record twin of is_widget_accessible for
    a route that names a card and nothing else: /api/actions/run asked only "is the
    table in this tenant" and then the button's own roles, which default to
    everybody, so a role ran a webhook button out of an owner-only section, or off
    the card of a table no page shows it, by naming the ids.

    The card's table must be reachable for the caller and EVERY layout block
    answering to the id must admit them (record_widget_open). An owner, or a
    designer as themselves, is not bound. Rules that will not read REFUSE (503)."""
    from .baserow_rows_common import _require_table_reach
    from .recordlayout_perms import record_layout_widgets
    from .table_reach import unrestricted
    if unrestricted(current):
        return
    tid = _as_int(table_id)
    if tid is None:
        raise HTTPException(status_code=400, detail="Invalid tableId")
    _require_table_reach(current, tid)
    try:
        blocks = record_layout_widgets((current or {}).get("tenant_id"), tid, widget_id, ns, section_headers=True)
        admitted = bool(blocks) and all(record_widget_open(current, tid, widget_id, b, ns) for b in blocks)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable("widget_context.record_block_open", tid=tid, widget=str(widget_id))
    if not admitted:
        raise HTTPException(status_code=403, detail=detail)


def hidden_elsewhere(current, page_id, widget_id, roles):
    """Hidden columns of a widget found by `locate`; 403 when nothing is found."""
    from . import permissions as P
    found = locate(current, page_id, widget_id)
    if not found:
        raise HTTPException(status_code=403, detail="No access to this widget")
    out = set()
    for _kind, w in found:
        if isinstance(w, dict):
            out |= P.hidden_fields_for_role(roles, _widget_column_maps(w))
    return out


# ------------------------------------------------------------ the table binding
_BUTTON_KEYS = ("buttons", "recordButtons")
_CARD_KEY = "cardActions"     # T1836 quick actions of a card; T2396: one may open a form


def _card_form_buttons(slots):
    """The form actions of a card's two slots, as the buttons they behave like."""
    return [{"action": {"kind": "form", "tableId": a.get("tableId"), "formId": a.get("formId")},
             "roles": a.get("roles")}   # T2699
            for a in (slots.values() if isinstance(slots, dict) else ())
            if isinstance(a, dict) and a.get("type") == "form" and a.get("formId")]


def widget_buttons(w):
    """Every action button a widget carries, wherever it keeps them (the places
    router_actions._find_button reads)."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in _BUTTON_KEYS and isinstance(v, list):
                    out.extend(b for b in v if isinstance(b, dict))
                elif k == _CARD_KEY:
                    out.extend(_card_form_buttons(v))
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(w)
    return out


def _as_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def bound(current, w, table_id, ops, record_table_id=None, on_record_card=False):
    """Is the operation on THIS table something widget `w` offers?

      * the widget shows the table (permissions._widget_table_id);
      * or one of its buttons the caller may press does it there: a form button
        creating in that table, a delete button on the host record;
      * or it is the linked list of a record card and the operation edits the
        LINK, which lives on the card's own table.
    """
    from .permissions import _widget_table_id, header_op_granted
    tid = _as_int(table_id)
    if tid is None:
        return False
    if _as_int(_widget_table_id(w)) == tid:
        return True
    wanted = {o for pair in (ops or []) for o in (pair if isinstance(pair, (list, tuple)) else (pair,)) if o}
    if on_record_card and wanted & {"allowLink", "allowUnlink"} and _as_int(record_table_id) == tid:
        return True
    return header_op_granted(current, {"buttons": widget_buttons(w)}, ops,
                             table_id=tid, record_table_id=record_table_id)


def reads_table(w, table_id):
    """Does the widget read this table? Its own table, or one a metric / layer /
    level inside it names (a button's target is not read)."""
    tid = _as_int(table_id)
    return tid is not None and tid in tables_read(w)


def tables_read(w):
    """Every table id the widget reads (see reads_table)."""
    out = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("tableId", "sourceTableId"):
                    out.add(_as_int(v))
                elif k not in _BUTTON_KEYS and k != _CARD_KEY:   # a form target is not read
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(w)
    out.discard(None)
    return out


def require_host_leads_to(current, w, table_id):
    """T2417 follow-up (review of T2448 p2): a drill-list export names the widget
    it was opened from. That widget's allowExport counts only for a table the
    widget shows, or one its record card leads to through a link field the role
    may see -- never for any table of the tenant."""
    from .table_reach import unrestricted, _link_hop, gate_roles
    if unrestricted(current) or reads_table(w, table_id):
        return
    base = tables_read(w)
    if base and _as_int(table_id) in _link_hop(base, gate_roles(current),
                                              (current or {}).get("tenant_id")):
        return
    raise HTTPException(status_code=403, detail="This widget does not lead to the table you are exporting")


def require_export_table(current, w, table_id):
    """403 when a role exports table T through a widget that does not show T."""
    from .table_reach import unrestricted
    if not unrestricted(current) and not reads_table(w, table_id):
        raise HTTPException(status_code=403, detail="This widget does not show the table you are exporting")
