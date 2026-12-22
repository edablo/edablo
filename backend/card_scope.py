# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2161 pt 3 -- THE LISTS ON RECORD CARDS, as part of the widget boundary.

WHAT WAS OPEN. Until this, a table NO widget of a role's menu pages shows was
read IN FULL by that role as soon as anything led to it (widget_scope.
panel_boundary answered 'open'). Measured on the northwind draft after pt 2: 97
role x table cells in 14 tables -- among them Rozliczenia miesieczne, Rozliczenia
pracownikow, Oferty and Listy obecnosci, which no page and no card shows to those
roles at all, and Faktury przychodzace for Produkcja, which a card shows through
a list filtered "not ACMEVEND" while a bare read returned every invoice.

MAINTAINER'S DECISION (2026-11-06, variant A of three measured on his configuration):
a role sees what it can CLICK THROUGH TO. A list of linked records on a record
card counts exactly like a list on a page -- with its designer filter, and only
for the records linked to a record the role can read. A link field shown on a
card (the chip you click) counts the same way, without a filter. A table that is
on no page list and no card of the role is closed; a link picker still offers
its rows by NAME (widget_scope.picker_current), because choosing "Kontrahent"
for a new order must not need a page of contractors.

Rejected, with the numbers that rejected them:
  * "rows linked to rows the role sees", through ANY link field -- closes
    nothing: every payroll row is linked to an employee and every role sees
    the employees. The anchor has to be what the designer put on a card.
  * deny + a picker exception -- 54 role x card lists go empty and 80 role x
    chip fields stop opening on northwind until pages are built for them.
  * leave it open, the owner hides whole tables (T2139) -- fails open for a
    table nobody remembered, and cannot say "invoices without ACMEVEND".

THIS MODULE answers one question from FILES plus one metadata query: for this
role set, which (host table, link field) pairs does a record card DISPLAY, to
which table does each lead, and with which designer filter. widget_scope turns
the answer into SQL. The card is read the way the role RECEIVES it
(recordlayout_perms.strip_record_layouts_for_role: section allowlists, widget
allowlists), a role-blocked link field (field_meta.roleAccess) is not displayed,
and a card of a table the role cannot reach or that the table-level setting
hides contributes nothing.

FAIL CLOSED. A layout file that will not read yields no entry -- its lists stop
widening the role, which is the narrow direction (compare a PAGE config: there
an unknown widget set used to mean "the whole table", hence the 503 in
widget_scope; here nothing is opened by not knowing).
"""
import json
import os

from .observability.swallow import swallow
from .permissions_common import gate_roles, gate_namespace
from . import tenant_paths as _tp   # by module, so a test that stubs tenant_paths reaches this reader too
from .tenant_paths import NS_LIVE
from .scoped_cache import ScopedTTLCache   # T2404

_TTL = 30.0
_cache = ScopedTTLCache("card scope", _TTL, maxsize=500)   # T2404


def _fid(raw):
    try:
        return int(str(raw).replace("field_", ""))
    except (TypeError, ValueError):
        return None


def _zone(ws):
    """Widgets of one zone: the normalized shape is {widgetId: widget}; a legacy
    list is accepted. Yields (widget_id, widget)."""
    if isinstance(ws, dict):
        for wid, w in ws.items():
            if isinstance(w, dict):
                yield str(w.get("id") or wid), w
    elif isinstance(ws, list):
        for w in ws:
            if isinstance(w, dict):
                yield str(w.get("id") or ""), w


def layout_widgets(cfg):
    """(layout name, section title, widget id, widget) for every widget of a
    record-layout config -- sections, the legacy flat zone and the header bar."""
    for lay in (cfg or {}).get("layouts") or []:
        if not isinstance(lay, dict):
            continue
        name = str(lay.get("name") or "")
        secs = lay.get("sections")
        if isinstance(secs, list):
            for s in secs:
                if not isinstance(s, dict):
                    continue
                hdr = s.get("header") if isinstance(s.get("header"), dict) else {}
                body = s.get("body") if isinstance(s.get("body"), dict) else {}
                for wid, w in _zone(body.get("widgets")):
                    yield name, str(hdr.get("title") or ""), wid, w
        for key in ("widgets", "headerWidgets"):
            for wid, w in _zone(lay.get(key)):
                yield name, "", wid, w


def _displayed(host, cfg, blocked):
    """What the card of `host` displays to the role, as raw candidates:
    {field_id: [(kind, tree-or-None, layout, section, widget id, declared target)]}.
    `linked` = a list of the linked records (the envelope carries its table and
    designer filter); `field` = the field itself, a chip when it is a link."""
    from .widget_scope import designer_filter
    out = {}
    for lay, sec, wid, w in layout_widgets(cfg):
        c = w.get("config") if isinstance(w.get("config"), dict) else {}
        fid = _fid(c.get("fieldId"))
        if fid is None or ("field_%d" % fid) in blocked:
            continue
        kind = str(w.get("type") or "")
        if kind == "linked":
            env = c.get("envelope") if isinstance(c.get("envelope"), dict) else {}
            shared = env.get("shared") if isinstance(env.get("shared"), dict) else {}
            tree = designer_filter({"type": "data", "shared": shared})
            out.setdefault(fid, []).append(("list", tree, lay, sec, wid, _fid(shared.get("tableId"))))
        elif kind == "field":
            out.setdefault(fid, []).append(("field", None, lay, sec, wid, None))
    return out


def entries(current):
    """{target_table_id: [entry, ...]} for this caller's role set, where entry =
    {host, fid, rel, related_fid, tree, kind, layout, section, widget}: the card
    of table `host` displays link field `fid`, which leads to the target table
    through junction `rel`; `tree` is the list's designer filter (None = none,
    and always None for a chip). Cached briefly per (tenant, role set), like the
    page index -- the panel asks on every read of every table."""
    from .permissions_fields import field_role_blocked_cols
    from .pg import pg_connect
    from .recordlayout_perms import strip_record_layouts_for_role
    from .recordlayout_schema import normalize_record_layouts
    from .schema_lookup import field_catalog, link_meta_many
    from .table_reach import reachable_tables

    tenant = (current or {}).get("tenant_id")
    roles = gate_roles(current)
    ns = gate_namespace(current)            # T2232: the draft cards in a designer's View-As
    key = (tenant, frozenset(roles)) if ns == NS_LIVE else (tenant, frozenset(roles), ns)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    reach = reachable_tables(current)      # None = unrestricted: no boundary, so nothing to collect
    out = {}
    if reach:
        ldir = _tp.record_layouts_dir(tenant, ns)
        shown = {}                          # host -> {fid: [candidates]}
        for host in sorted(reach):
            path = os.path.join(ldir, "%d.json" % host)
            try:
                with open(path, encoding="utf-8") as f:
                    cfg = strip_record_layouts_for_role(normalize_record_layouts(json.load(f), host), current)
            except FileNotFoundError:
                continue
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                swallow("card_scope.layout_unreadable", table_id=str(host), error=type(exc).__name__)
                continue                    # fail closed: its lists widen nobody
            got = _displayed(host, cfg, field_role_blocked_cols(host, roles, tenant))
            if got:
                shown[host] = got
        if shown:
            conn = pg_connect()
            try:
                cur = conn.cursor()
                for host, by_fid in shown.items():
                    links = [fid for fid, _n, model in field_catalog(cur, host)
                             if model == "linkrowfield" and fid in by_fid]
                    for fid, meta in link_meta_many(cur, links).items():
                        if not meta or meta[0] is None or meta[1] is None:
                            continue
                        target = int(meta[0])
                        for kind, tree, lay, sec, wid, declared in by_fid[fid]:
                            if declared is not None and declared != target:
                                continue    # a list whose envelope names another table than its field leads to
                            out.setdefault(target, []).append({
                                "host": host, "fid": fid, "rel": int(meta[1]), "related_fid": meta[2],
                                "tree": tree, "kind": kind, "layout": lay, "section": sec, "widget": wid})
            finally:
                conn.close()
    _cache.put(key, out)
    return out


def entries_for(current, table_id):
    return entries(current).get(int(table_id), [])
