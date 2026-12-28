# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2144 -- THE WIDGET BOUNDARY, for the in-panel assistant ("Ask" mode) only.

WHAT WAS WRONG (pilot T2136, northwind, 2026-11-03). An owner in View-As as the five
production roles asked the assistant about ACMEVEND invoices and got 215 rows of
table 861 (Faktury przychodzace). In the panel, Produkcja sees none of them: the
Faktury page shows the table through a widget whose DESIGNER FILTER says
`Kontrahent link_row_has_not [ACMEVEND, ...]`. That filter is PRESENTATION -- the
browser composes it into the request (T1744 kept it that way on purpose) -- and
ai_data_tools reads through get_table_data with no widget context, so nothing
applied it. The row boundary (row_scope) did not help: northwind has no rules file,
and the maintainer does not want one. His decision of 2026-11-03: the assistant sees
EXACTLY what the worker sees in their widgets, and nobody maintains a second,
parallel set of per-role rules for every hiding a designer did with a view
filter (invoices, orders, service, settlements -- too many places, nobody would
keep them in step). Change a widget's filter or its visibility, and both the
panel AND the assistant change, with no further step.

THE MODEL. For a caller who is NOT unrestricted (table_reach.unrestricted: owner
outside View-As, a designer as themselves -- NOT a personal token, T2229), the
rows of table T the assistant may return are

    UNION over every ROW widget W (a table, a list, cards, a kanban, a
    calendar, master-detail... -- NOT a stat tile, a chart, a pivot or a form:
    T2161 pt 2, see ROW_WIDGET_TYPES) on a page of THIS ROLE SET'S MENU that the
    role set may open (sidebar section + entry gates, the page VIEW's visibleTo,
    the SECTION header's, the WIDGET's own) and whose data table is T:
        W has a designer filter  -> the rows that filter admits
        W has no designer filter -> the whole table

    AND the row boundary (row_scope), exactly as every other read.

A table no such widget shows -- reached only through a link hop, a record card
or an off-menu page -- is DENIED here, with the caller telling the model why
(version 1 of ticket point 3; the full form, "only the rows linked from rows
the source widget shows", is a separate decision). USER filters -- quick
filters, the search box, a view's userFilter, saved filter sets -- are NOT a
boundary and are ignored: the worker can take those off themselves.

WHY A MARKER ON `current` AND A HOOK IN row_scope_where, not a parameter. The
assistant calls the panel's own route functions in-process (T2133: zero second
island), and a route parameter is a QUERY parameter -- a client could send it.
`current` is built server-side by get_current_user and never from the request,
so a key on it (ASK_KEY, set only by ai_data_tools) cannot be forged, and the
one function every read path already goes through (row_scope_where, the
boundary) is where the widget boundary joins: one SQL statement, the model's
filter AND row scope AND (widget1 OR widget2 OR ...). Ticket point 6.

COMPILED LIKE A ROW-SCOPE RULE, not like a client filter. row_scope._compile is
reused as is: {{currentUser}} resolved first (identity on a link, then text),
a condition naming a deleted field, an unresolvable token or a leaf the
compiler drops makes the WIDGET unusable -- it is removed from the OR with a
swallow() breadcrumb, never widened. Every widget unusable -> DENY. The panel,
for the same stale condition, shows MORE (warn_dropped) -- that divergence is
deliberate: a boundary that fails open is not one, and the breadcrumb names
the widget to fix.

WHICH PAGE A ROW'S LINK OPENS (ticket point 5). With the boundary a row may be
visible on page A and not on page B; a link to B would open a card the user
cannot reach. page_for_rows() answers per row: a widget without a filter admits
every row, so its page serves them all; otherwise ONE query evaluates every
widget's predicate for the returned ids and the first page (menu order) whose
widget admits the row wins. That query reads ids the caller ALREADY received
through a scoped read and returns booleans -- it is registered as exempt in
check_row_scope_coverage for that reason.
"""
import json
import os
import logging

from .observability.swallow import swallow
from .permissions_common import gate_roles, gate_namespace, can_access_widget, _widget_perms, _iter_widgets_any
from . import tenant_paths as _tp   # by module, so a test that stubs tenant_paths reaches this reader too
from .tenant_paths import NS_LIVE
from .scoped_cache import ScopedTTLCache

_log = logging.getLogger("edablo.widget_scope")

# The marker ai_data_tools puts on `current` for the duration of ONE tool call.
# Nothing else writes it; row_scope_where reads it (is_ask) and nothing else.
ASK_KEY = "_ask_widget_scope"

_TTL = 30.0
_cache = ScopedTTLCache("widget_scope", _TTL, maxsize=2000)   # T2432: bounded + locked; see table_reach.invalidate_access_caches


def ask_current(current):
    """`current` for a read made ON BEHALF OF THE ASSISTANT: the same session,
    plus the marker that makes row_scope_where add the widget boundary. A
    shallow copy -- the caller's own dict is never marked."""
    return dict(current or {}, **{ASK_KEY: True})


def is_ask(current):
    return isinstance(current, dict) and bool(current.get(ASK_KEY))


# T2161 pt 3: the marker router_links puts on `current` for the read a LINK PICKER
# makes of the table it offers. Same reasoning as ASK_KEY -- `current` is built
# server-side, so a client cannot send it. For a table the role has NO page list
# of, the picker answers with every row's NAME (and nothing else: the route drops
# its extended search): choosing a contractor for a new order must not need a
# page of contractors. A table the role does have a page list of keeps the union,
# as since T2147.
PICKER_KEY = "_link_picker"
# The owner's dry run (widget_scope_preview) measures somebody else's boundary
# with the switch possibly OFF; this marker, on the session-shaped `current` the
# route builds for that person, makes every panel_boundary of the measurement
# answer as if it were ON -- including the ones reached through a host card.
DRY_RUN_KEY = "_boundary_dry_run"


def picker_current(current):
    return dict(current or {}, **{PICKER_KEY: True})


def is_picker(current):
    return isinstance(current, dict) and bool(current.get(PICKER_KEY))


def picker_names_only(current, tid):
    """True when a link picker serves this caller the table's rows BY NAME ONLY:
    the boundary is on and no page list of the role shows the table, or (T2692,
    switch on or off) nothing on the role's pages leads to the table at all."""
    from .table_reach import reachable_tables
    reach = reachable_tables(current)
    if reach is not None and int(tid) not in reach:
        return True
    return panel_boundary(current, tid)[0] in ("cards", "none")


# ---------------------------------------------------------------- the widgets
_BROKEN = object()   # a page config that EXISTS and will not read (see _role_index)


def _load(path, broken=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        swallow("widget_scope._load", path=path)   # a broken file shows nothing
        return broken


def designer_filter(w):
    """The designer's saved filter tree of a widget, or None when it has none
    or it holds no real condition (the empty {logicalOperator, conditions:[]}
    seed is not a filter). Same reader the occurrence finder uses
    (occurrences._widget_source: envelope shared.developerFilter, master-detail
    one level down, flat config.filters for stat / legacy), so "has a filter"
    means the same thing on every surface."""
    from .occurrences import _widget_source, _filter_active
    _tid, flt = _widget_source(w)
    return flt if _filter_active(flt) else None


# ---------------------------------------------------------------- which widgets SHOW ROWS
# T2161 pt 2 (the maintainer, 2026-11-06, after the role x table matrix on northwind). The union
# is built from the widgets in which a person SEES RECORDS -- the rule he can keep
# in his head is "people see everywhere what they see in their own tables and
# lists". A stat tile shows a number, a chart bars, a pivot a summary: nobody
# reads a row off them, and counting them made a tile the boundary of a whole
# table. Measured on the northwind draft (8 role slots x 24 tables): with tiles in the
# union, the shared "Przeglad" page cut Zadania to "overdue only" for every role
# without a Zadania page, while next to a "not Ewa" list the same tile WIDENED the
# role to Ewa's overdue tasks; taking stat out changes 38 role x table cells and
# taking chart + pivot out changes none (the one pivot sits on a table every role
# has in full) -- they go out with stat for the same reason, before a chart can
# repeat the paradox on the next page somebody builds.
#
# What a number widget then SHOWS: its own read is bounded like every other read,
# so the tile counts the rows the role can open elsewhere, and the list behind a
# click (stat `filtered_list`, a chart drill) holds exactly the rows the number
# counted. "No widget shows less than before" (T2147) therefore holds for ROW
# widgets only -- a number may drop the day the switch goes on, and the owner's
# dry run is where that is seen first.
#
# An ALLOWLIST, not "everything but stat": a type nobody classified adds no rows
# (fail closed, T1422) and test_widget_scope.py refuses a registry entry that is
# in none of the three sets, so a new widget type cannot ship unclassified.
ROW_WIDGET_TYPES = frozenset({"data", "table", "master_detail", "map", "matrix",
                              "scanner", "scheduler", "timer", "tree"})
# Name a table, show none of its rows: three aggregates and a form.
ROWLESS_WIDGET_TYPES = frozenset({"stat", "chart", "pivot", "wizard"})
# No widget-level table at all (alerts / activity carry tables per rule, not per widget).
TABLELESS_WIDGET_TYPES = frozenset({"section_header", "text", "image", "calculator",
                                    "activity", "alerts"})


def shows_rows(w):
    """True for a widget in which the viewer sees RECORDS of its table."""
    return isinstance(w, dict) and str(w.get("type") or "") in ROW_WIDGET_TYPES


def _role_widgets(cfg, roles):
    """Every widget of a page the role set may OPEN: page view visibleTo /
    ownerOnly, then the v3 section header's allowlist, then the widget's own
    perms. The same three gates, in the same order, is_widget_accessible and
    table_reach._page_tables apply -- this yields the widgets instead of the
    table ids they name."""
    for view in (cfg.get("views") or []):
        if not isinstance(view, dict):
            continue
        vt = view.get("visibleTo") if isinstance(view.get("visibleTo"), list) else view.get("roles")
        if not can_access_widget(roles, {"visibleTo": vt if isinstance(vt, list) else None,
                                         "ownerOnly": bool(view.get("ownerOnly"))}):
            continue
        parts = view.get("sections") if isinstance(view.get("sections"), list) else None
        probes = ([{"_v": cfg.get("_v"), "views": [{"sections": [s]}]} for s in parts
                   if isinstance(s, dict) and can_access_widget(roles, s.get("header") or {})]
                  if parts is not None else [{"_v": cfg.get("_v"), "views": [view]}])
        for probe in probes:
            for w in _iter_widgets_any(probe):
                if isinstance(w, dict) and can_access_widget(roles, _widget_perms(w)):
                    yield w


def _menu_page_ids(tenant, roles, ns=NS_LIVE):
    """Page ids of this role set's MENU, in sidebar order, pages the nav shuts
    excluded and pages without a config file skipped. Menu pages ONLY, for the
    reason ai_data_tools._page_for_table measured on beta (Verify T2133 pt 3):
    a non-designer who opens a page off their menu gets "This page doesn't
    exist", so a widget there shows them nothing. `ns`: the interface
    namespace (T2232: the draft for a designer's View-As, gate_namespace)."""
    from . import table_reach as tr
    full = tr._sidebar_or_503(tenant, ns)   # T2147: one reader of the menu; unreadable -> 503
    shut = tr.blocked_pages(roles, full)
    pdir = _tp.page_configs_dir(tenant, ns)
    names = {n[:-5] for n in os.listdir(pdir) if n.endswith(".json")} if os.path.isdir(pdir) else set()
    return [p for p in tr.menu_page_ids(full) if p in names and p not in shut]


def _role_index(tenant, roles, ns=NS_LIVE):
    """{table_id: [(page_id, widget_id, tree-or-None), ...]} -- for every table a
    ROW widget (shows_rows) of this role set's menu shows directly, the widgets
    that show it, in menu order. The one place the union is collected, for the
    panel and for Ask alike. ONE pass over the menu pages, cached briefly per (tenant, role
    set): since T2147 the panel asks this for every read of every table, and a
    walk per table would re-read every page config for each of them.
    T2232: `ns` = the interface namespace the pages are read from (live, or
    the draft a designer previews in View-As); part of the cache key."""
    from .permissions import _widget_table_id
    key = (tenant, frozenset(roles)) if ns == NS_LIVE else (tenant, frozenset(roles), ns)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    index = {}
    pdir = _tp.page_configs_dir(tenant, ns)
    for pid in _menu_page_ids(tenant, roles, ns):
        cfg = _load(os.path.join(pdir, pid + ".json"), broken=_BROKEN)
        if cfg is _BROKEN:
            # Its widgets are unknown, so the union is. Ask reads "no widget"
            # as deny; the panel reads it as OPEN -- and a page that will not
            # parse must not be what opens a table (panel_boundary refuses).
            index.setdefault(_BROKEN, []).append(pid)
            continue
        if not isinstance(cfg, dict):
            continue
        for w in _role_widgets(cfg, roles):
            if not shows_rows(w):
                continue          # T2161 pt 2: a tile, a chart, a pivot, a form -- no rows, no boundary
            try:
                tid = int(_widget_table_id(w))
            except (TypeError, ValueError):
                continue
            wid = str(w.get("id") or w.get("widgetId") or w.get("i") or "")
            index.setdefault(tid, []).append((pid, wid, designer_filter(w)))
    _cache.put(key, index)
    return index


def widget_entries(current, tid):
    """[(page_id, widget_id, tree-or-None), ...] -- every widget of this role
    set's menu that shows table `tid` directly (permissions._widget_table_id,
    the reader the field gate resolves tables with), in menu order, each with
    its designer filter (None = shows the whole table)."""
    tenant = (current or {}).get("tenant_id")
    return _role_index(tenant, gate_roles(current), gate_namespace(current)).get(int(tid), [])


def role_unrestricted(current):
    """Owner, or a designer viewing as themselves -- NOT a personal token: a
    token is somebody's role with another transport, and the maintainer's decision of
    2026-11-05 names "personal tokens" among the reads the widget filter binds.
    Since T2229 table_reach.unrestricted gives the same answer (its token
    exemption is gone); this stays the name the row boundary calls."""
    from .permissions_common import can_design, effective_roles
    roles = gate_roles(current)
    if "owner" in roles:
        return True
    return bool(can_design(current)) and roles == effective_roles(current)


def panel_boundary(current, tid, enforced=None):
    """T2147 (S-19) -- the widget boundary for a PANEL read (and a personal
    token): the same union as `boundary`, with ONE difference.

    T2161 pt 1: BEHIND A PER-TENANT SWITCH, off by default (widget_boundary.py
    says why). With the switch off this answers 'open' for everybody and a
    panel read is what it was before T2147. `enforced=True` skips the switch --
    for the owner's dry run, which has to show what turning it ON would do.

      'open'  -- an owner / a designer as themselves; OR a row widget of the
                 role's menu shows the whole table.
      'trees' -- every row widget of the role's menu that shows the table is
                 filtered: the rows are the UNION of those filters, on EVERY
                 read -- with or without a widget in the request -- PLUS what
                 the role's record cards show of it (below).
      'cards' -- T2161 pt 3: no page list, but a record card the role can open
                 displays the table -- a list of linked records or a link
                 field. The rows are the ones LINKED, through that field, to a
                 record the role can read, cut by the list's own designer
                 filter (card_scope says why this and not "any link").
      'none'  -- T2161 pt 3: on no page list and no card of the role. Closed
                 (it was 'open' until the maintainer's decision of 2026-11-06); a link
                 picker still offers its rows by name (picker_current).
      'deny'  -- the table-level setting hides the table from the role (T2139).

    `entries` are the PAGE widgets only; the card entries are card_scope's.
    """
    from .permissions_common import FieldMetaUnreadable, refuse_unreadable
    from .table_reach import hidden_for
    from . import widget_boundary as _wb
    if role_unrestricted(current):
        return "open", []
    if enforced is None and isinstance(current, dict) and current.get(DRY_RUN_KEY):
        enforced = True          # the owner's dry run: what ON would do, whatever the switch says
    if enforced is None:
        try:
            enforced = _wb.panel_enforced((current or {}).get("tenant_id"))
        except _wb.WidgetBoundaryUnreadable:
            # Fail closed (T1422): the file may be the one that says "on".
            # Reading it as "off" would open every table the boundary cuts.
            refuse_unreadable("widget_scope.switch_unreadable",
                              tenant=str((current or {}).get("tenant_id")))
    if not enforced:
        return "open", []
    if int(tid) in hidden_for(current):
        return "deny", []
    broken = _role_index((current or {}).get("tenant_id"), gate_roles(current),
                         gate_namespace(current)).get(_BROKEN)
    if broken:
        # Fail closed (T1422): which widgets show this table cannot be known
        # while a page of the role's menu will not read, and "none" would mean
        # "the whole table". 503, like every gate whose rules are unreadable.
        try:
            raise FieldMetaUnreadable("page config(s) of this role's menu could not be read: %s"
                                      % ", ".join(broken[:5]))
        except FieldMetaUnreadable:
            refuse_unreadable("widget_scope.page_unreadable", pages=",".join(broken[:5]))
    entries = widget_entries(current, tid)
    if any(tree is None for _p, _w, tree in entries):
        return "open", entries
    if entries:
        return "trees", entries
    return ("cards" if _card_entries(current, tid) else "none"), []


def _card_entries(current, tid):
    from . import card_scope
    return card_scope.entries_for(current, tid)


def _compile_as_widget(cur, tid, tree, current, field_rows, dropped=None, boundary=False):
    """A widget's designer filter compiled THE WAY THE WIDGET'S OWN READ compiles
    it -- the three steps of row_scope.scoped_where, in its order -- as a bare
    predicate ('' when it admits every row).

    Deliberately NOT row_scope._compile, which the assistant's boundary uses.
    That one is a RULE compiler: a condition it cannot stand behind (a dropped
    leaf, `{{currentUser}}` matched as a substring on a link) makes the widget
    unusable, and for Ask that is right -- nothing is shown rather than too
    much. For the PANEL it would be wrong in the one place that matters: the
    widget itself shows what the lenient compile admits, so a stricter boundary
    would empty a table in the role's own widget the day this is switched on.
    The boundary is "what the role's widgets show" -- so it is compiled exactly
    as they are. T2444: with one exception, made by the callers -- a filter of
    which NOTHING is left admits no rows. "The designer's only condition broke"
    must not read as "the designer shows the whole table"."""
    from .filters_sql import _build_where_from_br_filters
    from .row_scope import blank_unresolved_me, leaves, resolve_identity_leaves
    from . import user_tokens as _utok
    # T2669: a boundary keeps reading "not me" as before; only the widget's own read negates it.
    tree, unres = resolve_identity_leaves(cur, tid, tree, current, field_rows, keep_not=not boundary)
    if boundary and unres:
        names = {f for f, _why in unres}
        for leaf in leaves(tree):
            if leaf.get("field") in names and _utok.has_token(leaf.get("value")):
                leaf["operator"] = "always_false"
    elif unres:
        blank_unresolved_me(cur, tid, tree, unres, current, field_rows)   # T2659: as the widget's own read
    filters = _utok.resolve_filters(json.dumps(tree), _utok.identity_of(current))
    frag, params = _build_where_from_br_filters(
        cur, tid, filters, field_rows, (current or {}).get("tenant_id"), dropped=dropped)
    frag = (frag or "").strip()
    if frag.startswith("AND "):
        frag = frag[len("AND "):]
    return frag, list(params or [])


def _compile_as_boundary(cur, tid, tree, current, field_rows):
    """_compile_as_widget for a filter that decides WHICH ROWS A ROLE MAY READ; ''
    when it cannot be trusted to. T2462 (R2-10): "Status != Archive AND Worker =
    {{currentUser}}" for a person with no row in the people table compiled to the
    first half, and that person read everybody's rows. Two conditions less lenient
    than the widget's own read: an identity that does not resolve matches nothing,
    and a lost condition that WIDENS the filter (filter_drops) drops the widget
    from the boundary. One lost out of an OR only narrows and is left alone."""
    lost = []
    frag, params = _compile_as_widget(cur, tid, tree, current, field_rows, dropped=lost, boundary=True)
    if any(e.get("widens") for e in lost):
        return "", []
    return frag, params


def _panel_union(cur, tid, current, field_rows, entries):
    """-> [(frag, params)] for a `trees` table, identical predicates once. A
    widget whose filter compiles to nothing adds no rows (T2444: it used to open
    the whole table); when that leaves no part at all the caller denies."""
    from .row_scope import denial_fallback
    seen, out = set(), []
    for pid, wid, tree in entries:
        frag, params = _compile_as_boundary(cur, tid, tree, current, field_rows)
        if not frag:
            denial_fallback(current, "widget_scope.widget_filter_empty", table_id=str(tid), page=str(pid), widget=str(wid))
            continue
        key = (frag, json.dumps(params, default=str))
        if key not in seen:
            seen.add(key)
            out.append((frag, params))
    return out


def boundary(current, tid):
    """-> (mode, entries) for this caller and table, before any SQL:
      'open'  -- no widget boundary applies (unrestricted caller, or a visible
                 widget shows the whole table)
      'trees' -- every visible widget is filtered; `entries` carries the trees
                 (the rows the role's record cards show are added in the SQL)
      'cards' -- T2161 pt 3: no page list, a record card displays the table
      'deny'  -- neither a page list nor a card of this role set shows the table"""
    from .table_reach import unrestricted, hidden_for
    if unrestricted(current):
        return "open", []
    if int(tid) in hidden_for(current):
        return "deny", []          # T2139: the table-level setting shuts the whole table
    entries = widget_entries(current, tid)
    if not entries:
        return ("cards" if _card_entries(current, tid) else "deny"), []
    if any(tree is None for _p, _w, tree in entries):
        return "open", entries
    return "trees", entries


# ---------------------------------------------------------------- the SQL
def _compiled(cur, tid, current, field_rows, entries):
    """[(page_id, widget_id, sql_fragment_without_AND, params)] for the entries
    whose tree compiles; an unusable one is dropped with a breadcrumb."""
    from .row_scope import _compile, denial_fallback
    out = []
    for pid, wid, tree in entries:
        built = _compile(cur, tid, tree, current, field_rows)
        if built is None:
            denial_fallback(current, "widget_scope.widget_filter_unusable", table_id=str(tid), page=str(pid), widget=str(wid))
            continue
        frag, params = built
        out.append((pid, wid, frag[len(" AND "):] if frag.startswith(" AND ") else "(%s)" % frag, params))
    return out


_MAX_HOPS = 3     # host cards followed from a table: card of a card of a card, then stop


def _host_where(cur, host, current, panel, path):
    """The rows of a HOST table this caller can read, as a fragment against `t`
    (DENY_SQL = none): the row-scope rules AND the widget boundary of the host,
    computed with `path` so a chain of cards cannot loop."""
    from .row_scope import DENY_SQL, _rules_where
    from .schema_lookup import field_catalog
    fields = field_catalog(cur, host)
    rfrag, rparams = _rules_where(cur, host, current, fields)
    if rfrag == DENY_SQL:
        return DENY_SQL, []
    wfrag, wparams = widget_scope_where(cur, host, current, fields, panel=panel, _path=path)
    if wfrag == DENY_SQL:
        return DENY_SQL, []
    return rfrag + wfrag, [*rparams, *wparams]


def _card_parts(cur, tid, current, field_rows, panel, path, named=None):
    """[(predicate against `t`, params)] -- one per (host, link field, filter)
    a record card of this role displays for table `tid` (card_scope):

        t.id IN (the ids that field links FROM a host row the role can read)
        [AND the list's designer filter]

    The host subquery aliases the host table `t` in its own scope, which is what
    lets the host's fragment (written against `t`) be spliced in unchanged.
    A host already on `path` contributes nothing (a card that lists its own
    table, two cards that list each other): the first pass over that host is
    the one that counts, so "duplicates of an invoice I can read" works and the
    recursion ends. `named`, when given, collects (entry, usable) for the dry run."""
    from .row_scope import DENY_SQL, _compile, denial_fallback
    from . import sql_ident as _sid
    out, seen = [], set()
    if len(path) >= _MAX_HOPS:
        return out
    for e in _card_entries(current, tid):
        host = e["host"]
        if host in path:
            continue
        hfrag, hparams = _host_where(cur, host, current, panel, path + (tid,))
        if hfrag == DENY_SQL:
            if named is not None:
                named.append((e, False))
            continue
        ffrag, fparams = "", []
        if e["tree"] is not None:
            if panel:
                ffrag, fparams = _compile_as_boundary(cur, tid, e["tree"], current, field_rows)
                if not ffrag:          # T2444: as in _panel_union -- a filter of nothing adds no rows
                    denial_fallback(current, "widget_scope.card_filter_empty", table_id=str(tid),
                                    host=str(host), widget=str(e["widget"]))
                    if named is not None:
                        named.append((e, False))
                    continue
            else:
                built = _compile(cur, tid, e["tree"], current, field_rows)
                if built is None:      # the assistant never widens: an unusable filter drops the list
                    denial_fallback(current, "widget_scope.card_filter_unusable", table_id=str(tid),
                                    host=str(host), widget=str(e["widget"]))
                    if named is not None:
                        named.append((e, False))
                    continue
                ffrag, fparams = built[0].strip(), list(built[1])
                ffrag = ffrag[len("AND "):] if ffrag.startswith("AND ") else ffrag
        src, dst = _sid.link_relation_cols(host, tid, e["fid"], e["related_fid"])
        sql = ('t.id IN (SELECT j."%s" FROM "%s" j WHERE j."%s" IN '
               '(SELECT t.id FROM %s t WHERE NOT t.trashed%s))'
               % (dst, _sid.rel(e["rel"]), src, _sid.tbl(host), hfrag))
        if ffrag:
            sql = "(%s) AND (%s)" % (sql, ffrag)
        params = [*hparams, *fparams]
        if named is not None:
            named.append((e, True))
        key = (sql, json.dumps(params, default=str))
        if key not in seen:
            seen.add(key)
            out.append(("(%s)" % sql, params))
    return out


def widget_scope_where(cur, table_id, current, field_rows=None, panel=False, _path=()):
    """The widget boundary as a WHERE fragment, same contract as
    row_scope_where: ' AND (...)' against the base table aliased `t`, '' when
    nothing restricts this caller, row_scope.DENY_SQL when nothing admits them.
    Called from row_scope_where: `panel=False` for a read carrying the Ask
    marker (`boundary`), `panel=True` for every other read (`panel_boundary`).
    `_path` is internal: the tables a chain of record cards has already passed."""
    from .row_scope import DENY_SQL, denial_fallback
    from .schema_lookup import field_catalog
    tid = int(table_id)
    mode, entries = (panel_boundary if panel else boundary)(current, tid)
    if mode == "open":
        return "", []
    if mode == "deny":
        return DENY_SQL, []
    if mode in ("cards", "none") and panel and not _path and is_picker(current):
        return "", []          # a link picker: every row, by name (picker_current)
    if mode == "none":
        return DENY_SQL, []
    if field_rows is None:
        field_rows = field_catalog(cur, tid)
    parts, params = [], []
    if mode == "trees" and panel:
        for f, p in _panel_union(cur, tid, current, field_rows, entries):
            parts.append("(%s)" % f)
            params.extend(p)
    elif mode == "trees":
        for _pid, _wid, frag, p in _compiled(cur, tid, current, field_rows, entries):
            parts.append(frag)
            params.extend(p)
    # T2161 pt 3: what the role's record cards show of this table -- the whole
    # boundary of a `cards` table, and an addition to the page lists of a
    # `trees` one (a card list must not come back shorter than it is shown
    # because a page of the same role lists the table with another filter).
    for frag, p in _card_parts(cur, tid, current, field_rows, panel, tuple(_path)):
        parts.append(frag)
        params.extend(p)
    if not parts:
        # T2231 (GlitchTip #327-#329): only a TOP-LEVEL `trees` table whose every
        # widget failed to compile is a fallback worth an ERROR -- the role was
        # meant to see rows and a broken filter took them away. The other two
        # empties are the designed answer, not a fallback: a `cards` table whose
        # hosts are all unreadable is closed by rule (T2161 pt 3), and inside a
        # host chain (`_path`) the host that led here is skipped on purpose, so a
        # card table listed only from the table being read contributes nothing.
        # Measured on northwind LIVE: every personal-token read of 861 filed 871/1480
        # this way, several times per request, with 861 itself correctly scoped.
        if mode == "trees" and not _path:
            denial_fallback(current, "widget_scope.every_widget_unusable", table_id=str(tid))
        else:
            _log.info("widget_scope: %s table_id=%s closed (no readable host%s)", mode, tid,
                      ", via %s" % ",".join(map(str, _path)) if _path else "")
        return DENY_SQL, []
    return " AND (%s)" % " OR ".join(parts), params


def page_for_rows(current, table_id, row_ids):
    """{row_id: page_id} -- for each of `row_ids` (rows the caller ALREADY
    received through a scoped read) the first menu page whose widget admits
    it, or absent when none does. None for an unrestricted caller: the legacy
    "first menu page showing the table" answer stays right for them.

    One query for the whole page of results; none at all when a widget shows
    the table unfiltered (its page admits every row) or the list is empty."""
    from .pg import pg_connect
    from .schema_lookup import field_catalog
    tid = int(table_id)
    mode, entries = boundary(current, tid)
    if mode == "open" and not entries:
        return None
    ids = []
    for r in row_ids or []:
        try:
            ids.append(int(r))
        except (TypeError, ValueError):
            continue
    if mode in ("deny", "cards") or not ids:
        return {}          # `cards`: a record card shows the row, no page does
    if mode == "open":
        pid = next(p for p, _w, tree in entries if tree is None)
        return {r: pid for r in ids}
    conn = pg_connect()
    try:
        cur = conn.cursor()
        comp = _compiled(cur, tid, current, field_catalog(cur, tid), entries)
        if not comp:
            return {}
        cols = ", ".join("(%s)" % frag for _p, _w, frag, _params in comp)
        params = [x for _p, _w, _frag, ps in comp for x in ps]
        cur.execute('SELECT t.id, %s FROM "database_table_%d" t WHERE NOT t.trashed AND t.id IN (%s)'
                    % (cols, tid, ",".join(["%s"] * len(ids))), [*params, *ids])
        out = {}
        for row in cur.fetchall():
            for (pid, _w, _f, _p), hit in zip(comp, row[1:]):
                if hit:
                    out[row[0]] = pid
                    break
        return out
    finally:
        conn.close()
