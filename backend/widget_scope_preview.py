# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2161 pt 4 -- "WHAT THIS ROLE SEES": the owner's dry run of the widget boundary.

the maintainer's condition for switching the boundary on (2026-11-06): he must be able to
SEE, for a role or for one account, what the rule will do -- before it does it.
T2147 had a first version of this (widget_scope.measure): widget ids only, and
only the tables a page widget shows. That is exactly what hid the two findings
of the northwind matrix from the dry run: a table NO list shows was not in it at all,
and a tile narrowing a table looked like any other "filtered widget".

So, for the measured person, EVERY table their role can reach, each with:

  mode      whole   -- a page list shows the table without a filter
            lists   -- only the rows of the lists below (pages and record cards)
            cards   -- no page list; only rows shown on record cards
            none    -- on no list and no card: closed (a link picker still
                       offers the rows by name)
            hidden  -- the table-level setting hides it from the role (T2139)
            unreachable -- (T2230) no page, no card and no link of the role
                       leads to it: "No access", 0 of the table's rows. Every
                       other data table of the tenant is listed this way, so
                       the owner sees a table is shut, not that it was skipped
  lists     the widgets that contribute rows, BY NAME: menu section / page /
            widget for a page list; table / card section / field for a card
            list or a link field; whether each carries a designer filter and
            whether that filter compiled
  admitted  "X of Y": rows left by the boundary, of the rows the row-scope
            rules leave (the layer underneath)
  numbers   the tiles, charts and pivots of the role's pages on that table --
            they are not a boundary (pt 2), they COUNT what the boundary leaves:
            `admitted` of `total` records behind each, so a figure that will
            drop is seen here first

Counts only. No row and no id leaves this module; the caller is owner-only.
The measurement runs with DRY_RUN_KEY on the measured `current`, so it shows
what ON would do whether or not the tenant's switch is on.
"""
import os

from .observability.swallow import swallow
from .permissions_common import gate_roles
from . import tenant_paths as _tp
from .tenant_paths import NS_LIVE


def _catalog(tenant, roles):
    """Every widget of the role's menu pages that names a table:
    [{tableId, page, widget, type, title, tree, rows}] in menu order."""
    from . import widget_scope as ws
    from .occurrences import _widget_label
    from .permissions import _widget_table_id
    out = []
    pdir = _tp.page_configs_dir(tenant, NS_LIVE)
    for pid in ws._menu_page_ids(tenant, roles):
        cfg = ws._load(os.path.join(pdir, pid + ".json"))
        if not isinstance(cfg, dict):
            continue
        for w in ws._role_widgets(cfg, roles):
            try:
                tid = int(_widget_table_id(w))
            except (TypeError, ValueError):
                continue
            cfgw = w.get("config") if isinstance(w.get("config"), dict) else {}
            title = _widget_label(w)
            if cfgw.get("description") and str(w.get("type")) == "stat":
                title = "%s / %s" % (title, cfgw["description"])
            out.append({"tableId": tid, "page": pid, "widget": str(w.get("id") or w.get("widgetId") or w.get("i") or ""),
                        "type": str(w.get("type") or ""), "title": title,
                        "tree": ws.designer_filter(w), "rows": ws.shows_rows(w)})
    return out


def _page_labels(tenant):
    """{page_id: (menu section label, entry label)} from the live sidebar."""
    from . import table_reach as tr
    out = {}
    for sec in (tr._sidebar_or_503(tenant) or {}).get("sections") or []:
        for sub in (sec.get("subs") or []) if isinstance(sec, dict) else []:
            if isinstance(sub, dict):
                out.setdefault(tr._page_id_of(sub), (str(sec.get("label") or ""), str(sub.get("label") or "")))
    return out


def _names(cur, tids):
    if not tids:
        return {}
    cur.execute("SELECT id, name FROM database_table WHERE id = ANY(%s)", (sorted(tids),))
    return {int(r[0]): r[1] for r in cur.fetchall()}


_MODE = {"open": "whole", "trees": "lists", "cards": "cards", "none": "none", "deny": "hidden"}


def _tenant_tables(cur, tenant):
    """T2230: every DATA table of the tenant, the same set the owner's table
    list names (GET /api/baserow/tables): all its bases, not trashed, without
    the identity / control-plane tables and the panel's internal fixtures."""
    from .tenant_manager import tenant_app_ids, is_internal_table_name
    from .platform_tables import hidden_table_ids
    app_ids = tenant_app_ids(tenant)
    if not app_ids:
        return set()
    cur.execute("SELECT id, name FROM database_table WHERE database_id = ANY(%s) AND NOT trashed",
                (list(app_ids),))
    skip = {int(i) for i in hidden_table_ids(tenant)}
    return {int(r[0]) for r in cur.fetchall()
            if int(r[0]) not in skip and not is_internal_table_name(r[1])}


def measure(current):
    """-> [{tableId, tableName, mode, total, admitted, lists: [...], numbers: [...]}]
    for every data table of the tenant (T2230: the unreachable ones too), ordered by name. See the
    module docstring for the fields. [] for an unrestricted caller."""
    from . import widget_scope as ws
    from . import table_reach as tr
    from . import card_scope
    from . import sql_ident as _sid
    from .pg import pg_connect
    from .row_scope import DENY_SQL, _compile, _rules_where
    from .schema_lookup import field_catalog
    from .tenant_context import filter_table_ids_in_tenant
    if ws.role_unrestricted(current):
        return []
    current = dict(current, **{ws.DRY_RUN_KEY: True})
    tenant, roles = current.get("tenant_id"), gate_roles(current)
    catalog = _catalog(tenant, roles)
    labels = _page_labels(tenant)
    base = tr._base_tables(current)
    tids = set(base) | set(tr._hop_tables(current, base)) | {c["tableId"] for c in catalog}
    cards = card_scope.entries(current)
    # T2688: a page config may name any table id; only this workspace's own are
    # named or counted.
    hosts = {e["host"] for es in cards.values() for e in es}
    own = {int(t) for t in filter_table_ids_in_tenant([str(t) for t in tids | hosts], tenant)}
    tids &= own
    out = []
    conn = pg_connect()
    try:
        cur = conn.cursor()
        # T2230: the tables no page, card or link of the role leads to -- listed
        # too, as "No access" (or "hidden" when the table setting shuts them).
        outside = _tenant_tables(cur, tenant) - tids
        shut = tr.hidden_for(current) if outside else set()
        names = _names(cur, tids | outside | (hosts & own))
        fields_of = {}

        def fields(tid):
            if tid not in fields_of:
                fields_of[tid] = field_catalog(cur, tid)
            return fields_of[tid]

        for tid in sorted(tids | outside, key=lambda t: (str(names.get(t, "")).lower(), t)):
            if tid in outside:
                hid = tid in shut
                row = {"tableId": tid, "tableName": names.get(tid), "mode": "hidden" if hid else "unreachable",
                       "total": None, "admitted": None if hid else 0, "lists": [], "numbers": []}
                out.append(row)
                if hid:
                    continue
                try:
                    cur.execute("SELECT COUNT(*) FROM %s t WHERE NOT t.trashed" % _sid.tbl(tid))
                    row["total"] = int(cur.fetchone()[0])
                except Exception:
                    conn.rollback()
                    swallow("widget_scope_preview.measure.outside", table_id=str(tid))
                    row["error"] = True
                continue
            mode, entries = ws.panel_boundary(current, tid)
            row = {"tableId": tid, "tableName": names.get(tid), "mode": _MODE[mode],
                   "total": None, "admitted": None, "lists": [], "numbers": []}
            out.append(row)
            by_widget = {(c["page"], c["widget"]): c for c in catalog if c["tableId"] == tid}
            try:
                if mode == "deny":
                    continue
                frows = fields(tid)
                rfrag, rparams = _rules_where(cur, tid, current, frows)
                if rfrag == DENY_SQL:
                    row["total"] = row["admitted"] = 0
                    continue
                base_sql = "SELECT COUNT(*) FROM %s t WHERE NOT t.trashed%s" % (_sid.tbl(tid), rfrag)
                cur.execute(base_sql, rparams)
                row["total"] = int(cur.fetchone()[0])
                # the page lists, by name
                for pid, wid, tree in entries:
                    c = by_widget.get((pid, wid), {})
                    item = {"where": "page", "page": pid, "menu": labels.get(pid, ("", ""))[0],
                            "pageLabel": labels.get(pid, ("", ""))[1], "widget": wid, "title": c.get("title") or wid,
                            "filtered": tree is not None, "usable": True}
                    if tree is not None:
                        lost = []
                        frag, _ps = ws._compile_as_widget(cur, tid, tree, current, frows, dropped=lost)
                        # `usable` = the filter would stand as an ASSISTANT rule; `dropped` =
                        # conditions the panel's compile lost (the list shows MORE than it says).
                        item["usable"] = _compile(cur, tid, tree, current, frows) is not None
                        item["dropped"] = len(lost)
                        if not frag:
                            item["wholeTable"] = True
                        # T2444 / T2462: what the BOUNDARY makes of it -- a filter that lost a
                        # condition adds no rows, whatever the list itself shows.
                        item["addsNothing"] = not ws._compile_as_boundary(cur, tid, tree, current, frows)[0]
                    row["lists"].append(item)
                # the card lists and link fields, by name
                named = []
                if mode in ("trees", "cards"):
                    ws._card_parts(cur, tid, current, frows, True, (), named=named)
                for e, usable in named:
                    if e["host"] not in own:
                        continue
                    hf = {f: n for f, n, _m in fields(e["host"])}
                    row["lists"].append({"where": "card", "host": e["host"], "hostName": names.get(e["host"]),
                                         "layout": e["layout"], "section": e["section"], "widget": e["widget"],
                                         "kind": e["kind"], "field": hf.get(e["fid"]),
                                         "filtered": e["tree"] is not None, "usable": usable})
                # X of Y
                wfrag, wparams = ws.widget_scope_where(cur, tid, current, frows, panel=True)
                if wfrag == DENY_SQL:
                    row["admitted"] = 0
                elif not wfrag:
                    row["admitted"] = row["total"]
                    if mode == "trees":
                        row["mode"] = "whole"      # a filter that compiles to nothing shows every row
                else:
                    cur.execute(base_sql + wfrag, [*rparams, *wparams])
                    row["admitted"] = int(cur.fetchone()[0])
                # the numbers: what each tile / chart / pivot counts, of what it counts today
                for c in catalog:
                    if c["tableId"] != tid or c["rows"] or c["type"] not in ("stat", "chart", "pivot"):
                        continue
                    nfrag, nparams = ("", [])
                    if c["tree"] is not None:
                        nfrag, nparams = ws._compile_as_widget(cur, tid, c["tree"], current, frows)
                        nfrag = (" AND (%s)" % nfrag) if nfrag else ""
                    cur.execute(base_sql + nfrag, [*rparams, *nparams])
                    n_total = int(cur.fetchone()[0])
                    if wfrag == DENY_SQL:
                        n_adm = 0
                    elif not wfrag:
                        n_adm = n_total
                    else:
                        cur.execute(base_sql + nfrag + wfrag, [*rparams, *nparams, *wparams])
                        n_adm = int(cur.fetchone()[0])
                    row["numbers"].append({"page": c["page"], "menu": labels.get(c["page"], ("", ""))[0],
                                           "pageLabel": labels.get(c["page"], ("", ""))[1], "widget": c["widget"],
                                           "title": c["title"], "type": c["type"],
                                           "total": n_total, "admitted": n_adm})
            except Exception:
                conn.rollback()
                swallow("widget_scope_preview.measure", table_id=str(tid))
                row["error"] = True
        return out
    finally:
        conn.close()
