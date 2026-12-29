#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2144 -- THE WIDGET BOUNDARY of Ask mode, with no model and no database.

backend/widget_scope.py narrows what the in-panel assistant may return to the rows
the role's OWN widgets show. This test pins, on temp page configs and a cursor that
RAISES if anything reaches for the database:

  1. the widget set: menu pages in sidebar order; a page the nav shuts, a page VIEW
     the role cannot open, a SECTION header it fails, a WIDGET whose perms exclude it
     -- each contributes nothing; the widget's table is read the way the field gate
     reads it (shared.tableId, config.tableId);
  2. the modes: unrestricted (owner, designer as themselves, personal token) -> open;
     a visible widget WITHOUT a designer filter -> open (whole table, as in the
     panel); every visible widget filtered -> OR of their trees; no visible widget ->
     deny; a table the table-level setting hides (T2139) -> deny; owner in View-As ->
     judged as the previewed role;
  3. the SQL: ' AND ((w1) OR (w2))' against `t`, {{currentUser}} resolved and never
     a literal in the params; a widget whose filter cannot compile (deleted field) is
     DROPPED from the OR with a breadcrumb, and when every widget is unusable the
     table DENIES -- never widens;
  4. the hook: row_scope_where WITHOUT the Ask marker is byte-for-byte unchanged
     (empty for an unscoped table, the rule alone for a scoped one), WITH the marker
     it carries the rule AND the widget boundary, and a widget deny wins;
  5. page_for_rows: unrestricted -> None (legacy link), deny -> {}, open -> the
     unfiltered widget's page for every id with NO query, trees -> one query over the
     given ids, the first admitting page per row, a row no widget admits absent;
  6. ai_data_tools: search/record read with the marked `current` (the caller's own
     dict untouched), refuse a denied table BEFORE any read with a message naming
     the reason, and link each row to the page page_for_rows answered (none ->
     no link + link_note).
Negative controls are marked NEG.

Run: python3 backend/scripts/test_widget_scope.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi.responses import JSONResponse  # noqa: E402

from backend import widget_scope as WS  # noqa: E402
from backend import row_scope as RS  # noqa: E402
from backend import table_reach as TR  # noqa: E402
from backend import tenant_paths as TP  # noqa: E402
from backend import ai_data_tools as dt  # noqa: E402
from backend import router_baserow, router_baserow_schema  # noqa: E402
from backend.observability import swallow as SW  # noqa: E402

FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  => " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        FAILS.append(name)


class NoDbCursor:
    def execute(self, *a, **k):
        raise AssertionError("cursor touched: " + repr(a[:1]))

    def fetchone(self):
        raise AssertionError("cursor touched (fetchone)")

    def fetchall(self):
        raise AssertionError("cursor touched (fetchall)")


# ---------------------------------------------------------------- fixtures
TENANT = "t2144test"
tmp = tempfile.mkdtemp(prefix="t2144ws_")
live = os.path.join(tmp, "live")
for d in ("page_configs", "record_layouts", "sidebar_config"):
    os.makedirs(os.path.join(live, d))


def dump(rel, obj):
    with open(os.path.join(live, rel), "w") as f:
        json.dump(obj, f)


def cond(field, op, value):
    return {"id": "c" + field, "type": "condition", "field": field, "fieldUidt": "SingleLineText",
            "operator": op, "value": value}


def tree(*conds, logic="and"):
    return {"logicalOperator": logic, "conditions": list(conds)}


def widget(wid, tid, flt=None, perms=None, flat=False, kind="scheduler"):
    if flat:
        # config.tableId + config.filters: the shape of every non-enveloped widget.
        # `kind` decides whether it SHOWS ROWS (T2161 pt 2): a scheduler does, a
        # stat tile / chart / pivot / wizard does not.
        cfg = {"tableId": tid}
        if flt is not None:
            cfg["filters"] = flt
        if perms:
            cfg.update(perms)
        return {"id": wid, "type": kind, "config": cfg}
    return {"id": wid, "type": "data", "config": {}, "_v": 2,
            "shared": {"databaseId": "baserow", "tableId": tid,
                       "developerFilter": flt if flt is not None else tree(),
                       "permissions": perms or {}},
            "views": [{"viewId": "v", "name": "Grid", "type": "table"}]}


def page(pid, views):
    """views = [(visibleTo-or-None, [sections]) ], section = (header-dict, [widgets])"""
    vs = []
    for i, (vt, secs) in enumerate(views):
        v = {"id": "v%d" % i, "sections": [
            {"id": "s%d%d" % (i, j), "header": hdr or {}, "body": {"kind": "composer", "layout": ws}}
            for j, (hdr, ws) in enumerate(secs)]}
        if vt is not None:
            v["visibleTo"] = vt
        vs.append(v)
    dump("page_configs/%s.json" % pid, {"pageId": pid, "_v": 3, "views": vs})


dump("sidebar_config/full_config.json", {"sections": [
    {"id": "s1", "label": "Praca", "subs": [
        {"id": "pg_a", "url": "/pg_a"}, {"id": "pg_h", "url": "/pg_h"}, {"id": "pg_b", "url": "/pg_b"},
        {"id": "pg_c", "url": "/pg_c", "visibleTo": ["role9"]}, {"id": "pg_d", "url": "/pg_d"},
        {"id": "pg_e", "url": "/pg_e"}, {"id": "pg_f", "url": "/pg_f"}, {"id": "pg_g", "url": "/pg_g"},
        {"id": "pg_n", "url": "/pg_n"}]},
    {"id": "s2", "label": "Prv", "ownerOnly": True, "subs": [{"id": "pg_prv", "url": "/pg_prv"}]},
]})
# table 10: wa (filtered, everyone) on pg_a; wb (filtered with {{currentUser}}, role5) on pg_h;
# wc (unfiltered, role9 only) on pg_a -> ignored; pg_b: unfiltered widgets behind a view
# the role cannot open and behind a section header it fails; pg_c: shut by the nav.
page("pg_a", [(None, [({}, [widget("wa", 10, tree(cond("field_201", "not_equal", "X"))),
                             widget("wc", 10, None, {"visibleTo": ["role9"]})])])])
page("pg_h", [(None, [({}, [widget("wb", 10, tree(cond("field_202", "equal", "{{currentUser}}")),
                                   {"visibleTo": ["role5"]})])])])
page("pg_b", [(["role9"], [({}, [widget("wd", 10)])]),
              (None, [({"visibleTo": ["role9"]}, [widget("we", 10)])])])
page("pg_c", [(None, [({}, [widget("wf", 10)])])])
# table 20: only on the owner-only page.  table 30: unfiltered flat ROW widget (config.tableId).
page("pg_prv", [(None, [({}, [widget("wp", 20)])])])
page("pg_d", [(None, [({}, [widget("wg", 30, None, None, flat=True),
                            {"id": "wl", "type": "linked", "config": {"linkRowTableId": 40}}])])])
# table 50: the only widget filters on a field the table no longer has.
page("pg_e", [(None, [({}, [widget("wh", 50, tree(cond("field_999", "equal", "gone")))])])])
# table 60: filtered on pg_f, unfiltered on pg_g.
page("pg_f", [(None, [({}, [widget("wi", 60, tree(cond("field_201", "equal", "A")))])])])
page("pg_g", [(None, [({}, [widget("wj", 60)])])])
# T2161 pt 2 -- widgets that name a table and show NONE of its rows.
#   table 70: a filtered LIST plus a tile with a different filter and an UNFILTERED tile
#             (the northwind "Zadania" page: a "not Ewa" grid next to an "overdue" tile).
#   table 80: tiles only -- the shared "Przeglad" page seen by a role without the list.
#   table 90: a chart, a pivot and a wizard, all unfiltered.
page("pg_n", [(None, [({}, [
    widget("wn_list", 70, tree(cond("field_202", "not_equal", "Ewa"))),
    widget("wn_tile", 70, tree(cond("field_201", "equal", "Overdue")), flat=True, kind="stat"),
    widget("wn_all", 70, None, flat=True, kind="stat"),
    widget("wn_only", 80, tree(cond("field_201", "equal", "Overdue")), flat=True, kind="stat"),
    widget("wn_chart", 90, None, flat=True, kind="chart"),
    widget("wn_pivot", 90, None, flat=True, kind="pivot"),
    widget("wn_form", 90, None, flat=True, kind="wizard")])])])

FIELD_ROWS = [(201, "Status", "textfield"), (202, "Owner", "textfield"), (203, "Kontrahent", "textfield")]
RULES = {}            # (tid) -> {role: tree}  (row_scope_store stand-in)
HIDDEN = {"set": set()}

for m in (TP, TR):
    m.page_configs_dir = lambda t, ns=None: os.path.join(live, "page_configs")
    m.sidebar_config_dir = lambda t, ns=None: os.path.join(live, "sidebar_config")
TP.record_layouts_dir = lambda t, ns=None: os.path.join(live, "record_layouts")
TR.record_layouts_dir = TP.record_layouts_dir
# T2161 pt 3: card_scope reads the role's record cards. Its three inputs that would
# reach the database -- the reachable set, the field catalogue, the link metadata --
# are stubbed here; the layouts themselves are real files (section 2e writes them).
from backend import card_scope as CS  # noqa: E402
from backend import permissions_fields as PF  # noqa: E402
from backend import schema_lookup as SL  # noqa: E402
from backend import pg as PG  # noqa: E402
REACH = {"set": set()}
LINKS = {}            # link field id -> (target table, relation id, related field id, multiple)
CATALOG = {}          # table id -> field rows (default FIELD_ROWS)
BLOCKED = {}          # host table id -> {"field_N", ...}
TR.reachable_tables = lambda current: None if TR.unrestricted(current) else set(REACH["set"])
SL.link_meta_many = lambda c, fids: {f: LINKS[f] for f in fids if f in LINKS}
SL.field_catalog = lambda c, tid: CATALOG.get(int(tid), FIELD_ROWS)
PF.field_role_blocked_cols = lambda tid, roles, tenant=None: BLOCKED.get(int(tid), set())


class _MetaConn:
    def cursor(self):
        return NoDbCursor()

    def close(self):
        pass


PG.pg_connect = lambda: _MetaConn()
RS.rules_for_table = lambda tenant, tid: RULES.get(int(tid), {})
TR.hidden_for = lambda current: HIDDEN["set"]
# T2161 pt 1: the panel boundary sits behind a per-tenant switch, OFF by default.
# Everything below that pins the boundary runs with it ON; section 2c pins OFF and
# the unreadable file. (The store itself: test_widget_boundary_switch.py.)
from backend import widget_boundary as WB  # noqa: E402
SWITCH = {"on": True, "unreadable": False}


def _switch(tenant):
    if SWITCH["unreadable"]:
        raise WB.WidgetBoundaryUnreadable("widget_boundary.json unreadable")
    return SWITCH["on"]


WB.panel_enforced = _switch
breadcrumbs = []
SW.swallow = lambda where, **ctx: breadcrumbs.append((where, ctx))
WS.swallow = SW.swallow
RS.swallow = SW.swallow
CS.swallow = SW.swallow


def user(roles, name="Jan Kowalski", view_as=None):
    sess = {"login": "jan@example.com"}
    if view_as is not None:
        sess["view_as"] = view_as
    return {"tenant_id": TENANT, "user": {"roles": roles, "name": name, "email": "jan@example.com"},
            "session": sess}


ROLE5 = user(["role5"])
OWNER = user(["owner"])
OWNER_AS5 = user(["owner"], view_as=["role5"])
cur = NoDbCursor()

# ---------------------------------------------------------------- 1 + 2: the widget set and the modes
mode, entries = WS.boundary(ROLE5, 10)
check("role5 / table 10: every visible widget is filtered -> trees", mode == "trees")
check("the entries are the two visible filtered widgets, in menu order (pg_a before pg_h)",
      [(p, w) for p, w, _t in entries] == [("pg_a", "wa"), ("pg_h", "wb")], entries)
check("NEG: wc (role9), wd (view role9), we (section role9), wf (page shut) contribute nothing",
      not {w for _p, w, _t in entries} & {"wc", "wd", "we", "wf"})
check("owner -> open, no entries consulted", WS.boundary(OWNER, 10) == ("open", []))
check("owner in View-As role5 -> judged as role5 (trees)", WS.boundary(OWNER_AS5, 10)[0] == "trees")
check("T2229: personal token of role5 -> judged as role5 (trees; was open)",
      WS.boundary(dict(ROLE5, session={"pat": "tok"}), 10)[0] == "trees")
check("table 30 (unfiltered flat row widget, config.tableId) -> open with its entry",
      WS.boundary(ROLE5, 30) == ("open", [("pg_d", "wg", None)]))
check("table 40 (only a linked widget names it) -> deny", WS.boundary(ROLE5, 40) == ("deny", []))
check("table 20 (only on the owner-only page) -> deny for role5", WS.boundary(ROLE5, 20) == ("deny", []))
check("table 20 -> open for the owner", WS.boundary(OWNER, 20)[0] == "open")
check("table 60 (filtered on pg_f, unfiltered on pg_g) -> open", WS.boundary(ROLE5, 60)[0] == "open")
HIDDEN["set"] = {30}
check("T2139: a table the table-level setting hides -> deny even with an unfiltered widget",
      WS.boundary(ROLE5, 30) == ("deny", []))
HIDDEN["set"] = set()

# ---------------------------------------------------------------- 2b: the PANEL boundary (T2147, S-19)
# the maintainer 2026-11-05: the widget filter is a boundary on EVERY read. Same union as
# `boundary`, with one difference -- a table NO widget of the role's menu shows
# directly stays open (a link picker, a chip and the card it opens have no
# designer filter to enforce; table_reach decides those), where Ask denies it.
print("panel boundary")
PAT5 = dict(ROLE5, session={"login": "jan@example.com", "pat": "tok"})
check("panel / table 10: every visible widget filtered -> trees, the same two entries",
      WS.panel_boundary(ROLE5, 10) == WS.boundary(ROLE5, 10) and WS.panel_boundary(ROLE5, 10)[0] == "trees")
check("panel / table 30: an unfiltered widget -> open", WS.panel_boundary(ROLE5, 30) == ("open", [("pg_d", "wg", None)]))
check("panel / table 60: filtered here, whole there -> open", WS.panel_boundary(ROLE5, 60)[0] == "open")
check("panel / table 40 (on no page list and no card of the role): 'none' -- closed since T2161 pt 3",
      WS.panel_boundary(ROLE5, 40) == ("none", []))
check("panel / table 20 (only on a page shut to the role): 'none' as well",
      WS.panel_boundary(ROLE5, 20) == ("none", []))
check("panel / owner -> open", WS.panel_boundary(OWNER, 10) == ("open", []))
check("panel / owner in View-As role5 -> trees", WS.panel_boundary(OWNER_AS5, 10)[0] == "trees")
check("NEG panel / a personal token of role5 is BOUND -- in both boundaries since T2229 (Ask-mode used to exempt it)",
      WS.panel_boundary(PAT5, 10)[0] == "trees" and WS.boundary(PAT5, 10)[0] == "trees")
DESIGNER5 = user(["role5"])
DESIGNER5["user"]["designer"] = True
check("panel / a designer as themselves -> open (they build the filters)",
      WS.panel_boundary(DESIGNER5, 10) == ("open", []), WS.panel_boundary(DESIGNER5, 10))
HIDDEN["set"] = {10}
check("T2139: hidden for the role -> deny on the panel as well", WS.panel_boundary(ROLE5, 10) == ("deny", []))
HIDDEN["set"] = set()
pfrag, pparams = WS.widget_scope_where(cur, 10, ROLE5, FIELD_ROWS, panel=True)
afrag, aparams = WS.widget_scope_where(cur, 10, ROLE5, FIELD_ROWS)
check("panel SQL for a `trees` table: the same two predicates and params as Ask's union",
      pfrag.startswith(" AND (") and " OR " in pfrag and '"field_201"' in pfrag and '"field_202"' in pfrag
      and pparams == aparams, (pfrag, pparams, aparams))
check("panel SQL for a table no list and no card shows: DENY_SQL, as for Ask (it was '' until pt 3)",
      WS.widget_scope_where(cur, 40, ROLE5, FIELD_ROWS, panel=True) == (RS.DENY_SQL, [])
      and WS.widget_scope_where(cur, 40, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
# The panel boundary is compiled the way the widget's OWN read compiles its filter
# (row_scope.scoped_where) -- except when NOTHING is left of the filter (T2444).
# Table 50's only widget filters on a field that no longer exists: that used to open
# the whole table to the role; now it admits no rows, as in the assistant's boundary.
check("panel / table 50 (filter on a deleted field): no rows, not the whole table (T2444)",
      WS.widget_scope_where(cur, 50, ROLE5, FIELD_ROWS, panel=True) == (RS.DENY_SQL, [])
      and WS.widget_scope_where(cur, 50, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
wfrag_own, wparams_own = RS.scoped_where(cur, 10, json.dumps(tree(cond("field_201", "not_equal", "X"))),
                                         FIELD_ROWS, OWNER)
check("the union contains widget wa's predicate exactly as wa's own read compiles it",
      wfrag_own.strip()[len("AND "):] in pfrag and all(p_ in pparams for p_ in wparams_own),
      (wfrag_own, pfrag))
nob = user(["role5"], name="")
nob["session"] = {}
nob["user"]["email"] = ""
nfrag, nparams = WS.widget_scope_where(cur, 10, nob, FIELD_ROWS, panel=True)
check("NEG panel / {{currentUser}} that resolves to nobody admits NO row through that widget "
      "(never the literal token, never the whole table)",
      nfrag.startswith(" AND (") and not any("{{" in str(x) for x in nparams) and "X" in nparams, (nfrag, nparams))
check("the index is built once per role set: one entry in the cache for every table",
      len([k for k in WS._cache._data if k[1] == (TENANT, frozenset({"role5"}))]) == 1)

# ---------------------------------------------------------------- 2d: number widgets are not a boundary (T2161 pt 2)
# the maintainer, 2026-11-06: only the widgets in which a person sees RECORDS count. Pinned
# for the panel and for Ask at once -- both read the one index.
print("number widgets")
m70, e70 = WS.panel_boundary(ROLE5, 70)
check("table 70 / panel: the LIST alone is the boundary -- trees with one entry",
      m70 == "trees" and [w for _p, w, _t in e70] == ["wn_list"], (m70, e70))
check("NEG table 70: the UNFILTERED tile does not open the table", m70 != "open")
f70, p70 = WS.widget_scope_where(cur, 70, ROLE5, FIELD_ROWS, panel=True)
check("NEG table 70 / SQL: the tile's filter is not in the union (it used to WIDEN the list to overdue rows of anyone)",
      '"field_202"' in f70 and '"field_201"' not in f70 and p70 == ["Ewa"], (f70, p70))
check("table 70 / Ask: the same single entry", WS.boundary(ROLE5, 70) == (m70, e70))
check("table 80 (tiles only) / Ask: no row widget -> deny", WS.boundary(ROLE5, 80) == ("deny", []))
check("table 80 / panel: 'no list shows it' -- NOT the tile's filter as the table's only boundary",
      WS.panel_boundary(ROLE5, 80) == ("none", []) and
      '"field_201"' not in WS.widget_scope_where(cur, 80, ROLE5, FIELD_ROWS, panel=True)[0])
check("table 90 (chart + pivot + wizard, unfiltered): none of them opens the table for Ask",
      WS.boundary(ROLE5, 90) == ("deny", []))
check("...and none is an entry for the panel", WS.panel_boundary(ROLE5, 90) == ("none", []))
check("page_for_rows never sends a row link to a page that only counts the table",
      WS.page_for_rows(ROLE5, 80, [1, 2]) == {})
check("shows_rows: a legacy 'table' widget and master_detail are row widgets; junk is not",
      WS.shows_rows({"type": "table"}) and WS.shows_rows({"type": "master_detail"})
      and not WS.shows_rows({"type": "brand_new_type"}) and not WS.shows_rows({}) and not WS.shows_rows(None))
# The classification is closed: every type the frontend registry can put on a page is
# in exactly one of the three sets. A new widget type that names a table and is in
# none of them would add no rows (fail closed) -- and its own list would then come
# back empty for every role, so it must not ship unclassified.
import re as _re  # noqa: E402
with open(os.path.join(ROOT, "frontend", "src", "widgets", "registry.js"), encoding="utf-8") as _f:
    _src = _f.read()
_reg = set(_re.findall(r"^  ([a-z_]+): \{$", _src, _re.M)) | set(_re.findall(r"^WIDGET_REGISTRY\.([a-z_]+) = ", _src, _re.M))
_sets = (WS.ROW_WIDGET_TYPES, WS.ROWLESS_WIDGET_TYPES, WS.TABLELESS_WIDGET_TYPES)
check("the registry was read (stat, data, master_detail and >= 15 types found)",
      {"stat", "data", "master_detail"} <= _reg and len(_reg) >= 15, sorted(_reg))
check("every widget type of the registry is classified (rows / no rows / no table)",
      not (_reg - set().union(*_sets)), sorted(_reg - set().union(*_sets)))
check("the three sets are disjoint",
      not (_sets[0] & _sets[1]) and not (_sets[0] & _sets[2]) and not (_sets[1] & _sets[2]))
check("NEG a type the registry does not have is in no set of row widgets by accident",
      not (WS.ROW_WIDGET_TYPES - _reg), sorted(WS.ROW_WIDGET_TYPES - _reg))

# ---------------------------------------------------------------- 2e: record cards (T2161 pt 3)
# the maintainer, 2026-11-06, variant A: a role sees what it can CLICK THROUGH TO. A list of
# linked records on a record card counts like a list on a page -- with its filter,
# and only for rows linked to a record the role can read; a link field on a card
# (the chip) the same way; a table on no list and no card is closed.
#
#   100 orders     page list (Status != X)                       -> trees
#   110 invoices   card of 100, list via 301, filter Kontrahent != ACMEVEND;
#                  its own card lists duplicates via 305 (self)  -> cards
#   120 payroll    card of 100, list via 302 in a role9 section  -> none
#   130 clients    card of 100, a link FIELD 303 (a chip)        -> cards
#   140 payments   card of 110, list via 304 (a card of a card)  -> cards, two hops
#   150 rates      card of 100, list via 306 -- field blocked    -> none
#   10             also listed on the card of 100 via 307        -> trees + a card part
print("record cards")


def linked(wid, fid, tid, flt=None, perms=None):
    w = {"id": wid, "type": "linked", "config": {"fieldId": "field_%d" % fid, "envelope": {
        "_v": 2, "type": "data", "shared": {"databaseId": "baserow", "tableId": tid,
                                           "developerFilter": flt if flt is not None else tree(),
                                           "permissions": {}},
        "views": [{"viewId": "v", "name": "Table", "type": "table"}]}}}
    if perms:
        w["config"].update(perms)
    return w


def field_w(wid, fid):
    return {"id": wid, "type": "field", "config": {"fieldId": "field_%d" % fid}}


def card(tid, sections):
    """sections = [(header-dict, [widgets])]"""
    dump("record_layouts/%d.json" % tid, {"_v": 2, "tableId": tid, "layouts": [{
        "layoutId": "rl_%d" % tid, "name": "Details", "default": True, "headerWidgets": {}, "headerGrid": [],
        "sections": [{"id": "sec%d" % i, "header": dict({"title": "S%d" % i}, **hdr),
                      "body": {"kind": "grid", "grid": [], "widgets": {w["id"]: w for w in ws}}}
                     for i, (hdr, ws) in enumerate(sections)]}]})


page("pg_r", [(None, [({}, [widget("wr", 100, tree(cond("field_201", "not_equal", "X")))])])])
_sb = json.load(open(os.path.join(live, "sidebar_config", "full_config.json")))
_sb["sections"][0]["subs"].append({"id": "pg_r", "url": "/pg_r"})
dump("sidebar_config/full_config.json", _sb)
TR._SIDEBAR.clear()
card(100, [({}, [linked("cl_inv", 301, 110, tree(cond("field_203", "not_equal", "ACMEVEND"))),
                 field_w("cf_cli", 303), field_w("cf_txt", 201),
                 linked("cl_rate", 306, 150), linked("cl_t10", 307, 10)]),
           ({"visibleTo": ["role9"]}, [linked("cl_pay", 302, 120)])])
card(110, [({}, [linked("cl_dup", 305, 110), linked("cl_pmt", 304, 140)])])
LINKS.update({301: (110, 901, 401, True), 302: (120, 902, 402, True), 303: (130, 903, 403, True),
              304: (140, 904, 404, True), 305: (110, 905, None, True), 306: (150, 906, 406, True),
              307: (10, 907, 407, True)})
LINK_ROWS = [(f, "L%d" % f, "linkrowfield") for f in (301, 302, 303, 306, 307)]
CATALOG.update({100: FIELD_ROWS + LINK_ROWS,
                110: FIELD_ROWS + [(304, "Payments", "linkrowfield"), (305, "Duplicates", "linkrowfield")]})
BLOCKED[100] = {"field_306"}
REACH["set"] = {10, 100, 110, 120, 130, 140, 150}
WS._cache.clear()
CS._cache.clear()

e110 = CS.entries_for(ROLE5, 110)
check("card_scope / invoices: the list on the order card (with its filter) and the duplicates list on its own card",
      sorted((e["host"], e["fid"], e["kind"], e["tree"] is not None) for e in e110)
      == [(100, 301, "list", True), (110, 305, "list", False)], e110)
check("card_scope / clients: a link FIELD on a card is an entry (the chip), without a filter",
      [(e["host"], e["fid"], e["kind"], e["tree"]) for e in CS.entries_for(ROLE5, 130)] == [(100, 303, "field", None)])
check("NEG card_scope: a text field on a card is not an entry anywhere",
      not any(e["fid"] == 201 for es in CS.entries(ROLE5).values() for e in es))
check("NEG card_scope: a list in a section the role cannot open is not an entry (payroll)",
      CS.entries_for(ROLE5, 120) == [])
check("NEG card_scope: a list on a link field hidden from the role is not an entry (rates)",
      CS.entries_for(ROLE5, 150) == [])
check("card_scope / owner: nothing collected (no boundary to build)", CS.entries(OWNER) == {})
check("modes: invoices, clients, payments -> cards; payroll and rates -> none",
      [WS.panel_boundary(ROLE5, t)[0] for t in (110, 130, 140, 120, 150)] == ["cards", "cards", "cards", "none", "none"])
check("Ask sees the same split: cards for the three, deny for the two",
      [WS.boundary(ROLE5, t)[0] for t in (110, 130, 140, 120, 150)] == ["cards", "cards", "cards", "deny", "deny"])

f110, p110 = WS.widget_scope_where(cur, 110, ROLE5, FIELD_ROWS, panel=True)
_via_order = ('t.id IN (SELECT j."table110model_id" FROM "database_relation_901" j WHERE j."table100model_id" IN '
              '(SELECT t.id FROM database_table_100 t WHERE NOT t.trashed AND (')
check("invoices / SQL: linked, through the card's field, to an ORDER the role can read...", _via_order in f110, f110)
check("...where 'can read' is the order page list's own filter (Status != X)",
      '"field_201"' in f110.split("database_table_100", 1)[1].split("database_relation_905", 1)[0] and "X" in p110,
      (f110, p110))
check("...AND the card list's designer filter (Kontrahent != ACMEVEND), params in placeholder order",
      '"field_203"' in f110 and p110.index("X") < p110.index("ACMEVEND"), (f110, p110))
check("invoices / the duplicates list (a card listing its OWN table): one pass over the invoices the role "
      "can read, and the inner pass does not follow the self link again",
      f110.count("database_relation_905") == 1 and f110.count("database_relation_901") == 2, f110)
check("NEG invoices: never the whole table and never DENY", f110.startswith(" AND (") and f110 != RS.DENY_SQL)
f130, p130 = WS.widget_scope_where(cur, 130, ROLE5, FIELD_ROWS, panel=True)
check("clients / SQL: the chip -- linked from a readable order, no filter of its own",
      'database_relation_903' in f130 and 'database_table_100' in f130 and '"field_203"' not in f130, f130)
f140, p140 = WS.widget_scope_where(cur, 140, ROLE5, FIELD_ROWS, panel=True)
check("payments / SQL: a card of a card -- payments of invoices of readable orders, ACMEVEND filter carried along",
      f140.index("database_relation_904") < f140.index("database_relation_901") < f140.index("database_table_100")
      and "ACMEVEND" in p140, (f140, p140))
check("payroll and rates / SQL: DENY_SQL",
      WS.widget_scope_where(cur, 120, ROLE5, FIELD_ROWS, panel=True) == (RS.DENY_SQL, [])
      and WS.widget_scope_where(cur, 150, ROLE5, FIELD_ROWS, panel=True) == (RS.DENY_SQL, []))
f10c, p10c = WS.widget_scope_where(cur, 10, ROLE5, FIELD_ROWS, panel=True)
check("table 10 (page lists AND a card list): the page union is still there, the card list is ADDED to it",
      pfrag[len(" AND ("):-1] in f10c and "database_relation_907" in f10c and f10c != pfrag, (pfrag, f10c))
check("row_scope_where carries it: a bare read of invoices = the card boundary",
      RS.row_scope_where(cur, 110, ROLE5, FIELD_ROWS) == (f110, p110))
RULES[100] = {"role5": tree(cond("field_202", "equal", "Jan"))}
fr, pr = WS.widget_scope_where(cur, 110, ROLE5, FIELD_ROWS, panel=True)
check("a row-scope RULE on the host narrows what its card can show (rule AND list filter inside the host subquery)",
      "Jan" in pr and pr.index("Jan") < pr.index("X") and fr != f110, (fr, pr))
RULES.pop(100)
# the picker
PICK5 = WS.picker_current(ROLE5)
check("picker / payroll (no list, no card): every row BY NAME -- '' for the picker's read only",
      WS.widget_scope_where(cur, 120, PICK5, FIELD_ROWS, panel=True) == ("", [])
      and WS.picker_names_only(ROLE5, 120) and "_link_picker" not in ROLE5)
check("picker / invoices (cards only): names of every row as well",
      WS.widget_scope_where(cur, 110, PICK5, FIELD_ROWS, panel=True) == ("", []) and WS.picker_names_only(ROLE5, 110))
check("NEG picker / table 10 (has page lists): the union stays -- the marker opens nothing there",
      WS.widget_scope_where(cur, 10, PICK5, FIELD_ROWS, panel=True) == (f10c, p10c)
      and not WS.picker_names_only(ROLE5, 10))
check("NEG picker: the marker does not reach the assistant's boundary",
      WS.widget_scope_where(cur, 120, PICK5, FIELD_ROWS) == (RS.DENY_SQL, []))
HIDDEN["set"] = {120}
check("NEG picker: a table the table-level setting hides stays denied",
      WS.widget_scope_where(cur, 120, PICK5, FIELD_ROWS, panel=True) == (RS.DENY_SQL, []))
HIDDEN["set"] = set()
check("NEG picker: the marker does not open the HOST of a card either (clients via a picker read "
      "is names-only, but invoices read normally are still cut by the order list)",
      RS.row_scope_where(cur, 110, ROLE5, FIELD_ROWS) == (f110, p110))
# the assistant
a110, ap110 = WS.widget_scope_where(cur, 110, ROLE5, FIELD_ROWS)
check("Ask / invoices: the same two card parts, the host cut by the order list",
      "database_relation_901" in a110 and "database_relation_905" in a110 and '"field_203"' in a110
      and "ACMEVEND" in ap110 and "X" in ap110, (a110, ap110))
card(100, [({}, [linked("cl_inv", 301, 110, tree(cond("field_999", "equal", "gone")))])])
CS._cache.clear()
breadcrumbs.clear()
ag, _agp = WS.widget_scope_where(cur, 110, ROLE5, FIELD_ROWS)
pg_, _pgp = WS.widget_scope_where(cur, 110, ROLE5, FIELD_ROWS, panel=True)
check("a card list filtered on a deleted field: Ask DROPS the list (never widens) and leaves a breadcrumb...",
      "database_relation_901" not in ag.split("database_relation_905")[0]
      and any(w == "widget_scope.card_filter_unusable" for w, _c in breadcrumbs), (ag, breadcrumbs))
check("...and so does the panel (T2444): a filter of which nothing is left adds no rows",
      "database_relation_901" not in pg_.split("database_relation_905")[0] and '"field_999"' not in pg_, pg_)
check("page_for_rows / a table only cards show: no page to link to, no query",
      WS.page_for_rows(ROLE5, 110, [1, 2]) == {})
# fail closed: an unreadable card adds nothing
with open(os.path.join(live, "record_layouts", "100.json"), "w") as _f:
    _f.write("{ not json")
CS._cache.clear()
breadcrumbs.clear()
check("an unreadable card file: its lists widen nobody (clients -> none) and it is logged",
      WS.panel_boundary(ROLE5, 130) == ("none", [])
      and any(w == "card_scope.layout_unreadable" for w, _c in breadcrumbs), breadcrumbs)
# the chain ends
card(100, [({}, [linked("c1", 311, 160)])])
card(160, [({}, [linked("c2", 312, 170)])])
card(170, [({}, [linked("c3", 313, 180)])])
card(180, [({}, [linked("c4", 314, 190)])])
LINKS.update({311: (160, 911, None, True), 312: (170, 912, None, True), 313: (180, 913, None, True),
              314: (190, 914, None, True)})
for _h, _f2 in ((100, 311), (160, 312), (170, 313), (180, 314)):
    CATALOG[_h] = FIELD_ROWS + [(_f2, "L", "linkrowfield")]
REACH["set"] |= {160, 170, 180, 190}
CS._cache.clear()
check("three cards deep is followed (100 -> 160 -> 170 -> 180)...",
      "database_table_100" in WS.widget_scope_where(cur, 180, ROLE5, FIELD_ROWS, panel=True)[0])
check("NEG ...a fourth is not: the chain is cut and the table is closed, never opened",
      WS.widget_scope_where(cur, 190, ROLE5, FIELD_ROWS, panel=True) == (RS.DENY_SQL, []))
SWITCH["on"] = False
check("the switch OFF: none of this applies -- payroll reads as before T2147",
      WS.widget_scope_where(cur, 120, ROLE5, FIELD_ROWS, panel=True) == ("", []))
SWITCH["on"] = True
# T2231 (GlitchTip #327-#329, northwind 861 <-> 871): a card table listed ONLY on the
# card of the table being read, whose own card lists that table back. Inside the
# read of 100 the host 210 is closed on purpose (100 is on the path) -- that is the
# designed answer and must not file an ERROR per table; 100 keeps its page list.
print("card loop back to the table being read (T2231)")
card(100, [({}, [linked("cb_fwd", 321, 210)])])
card(210, [({}, [linked("cb_back", 322, 100)])])
LINKS.update({321: (210, 921, 422, True), 322: (100, 922, 421, True)})
CATALOG[100] = FIELD_ROWS + [(321, "L", "linkrowfield")]
CATALOG[210] = FIELD_ROWS + [(322, "L", "linkrowfield")]
REACH["set"] |= {210}
CS._cache.clear()
WS._cache.clear()
check("fixture: 210 is a cards table, 100 a trees table (panel and Ask alike)",
      WS.panel_boundary(ROLE5, 210)[0] == "cards" and WS.boundary(ROLE5, 210)[0] == "cards"
      and WS.boundary(ROLE5, 100)[0] == "trees")
for _panel in (True, False):
    breadcrumbs.clear()
    f100l, _p = WS.widget_scope_where(cur, 100, ROLE5, FIELD_ROWS, panel=_panel)
    check("panel=%s / reading 100: still its page list, never DENY" % _panel,
          f100l.startswith(" AND (") and '"field_201"' in f100l, f100l)
    check("panel=%s / ...and the closed loop host 210 files NO every_widget_unusable swallow" % _panel,
          not any(w == "widget_scope.every_widget_unusable" for w, _c in breadcrumbs), breadcrumbs)
    f210l, _p = WS.widget_scope_where(cur, 210, ROLE5, FIELD_ROWS, panel=_panel)
    check("panel=%s / reading 210 itself: linked from a readable 100 row" % _panel,
          "database_relation_921" in f210l and "database_table_100" in f210l, f210l)
# NEG: a top-level trees table whose every widget is unusable stays an ERROR.
breadcrumbs.clear()
_orig_compiled = WS._compiled
WS._compiled = lambda *a, **k: []
try:
    out = WS.widget_scope_where(cur, 100, ROLE5, FIELD_ROWS, panel=False)
finally:
    WS._compiled = _orig_compiled
check("NEG top-level trees, every widget unusable: DENY_SQL and the swallow stays",
      out == (RS.DENY_SQL, []) and any(w == "widget_scope.every_widget_unusable" for w, _c in breadcrumbs),
      (out, breadcrumbs))
os.remove(os.path.join(live, "record_layouts", "210.json"))
for _t in (100, 110, 160, 170, 180):
    os.remove(os.path.join(live, "record_layouts", "%d.json" % _t))
CS._cache.clear()
WS._cache.clear()

# ---------------------------------------------------------------- 2c: the switch (T2161 pt 1)
# the maintainer, 2026-11-06, after the role x table matrix on northwind: the rule in this shape is
# held back. OFF (the default for every tenant) must be EXACTLY the panel before
# T2147 -- no boundary, no deny, no 503 -- while the assistant's boundary (T2144)
# does not move.
from fastapi import HTTPException as _HTTPException  # noqa: E402


def _code(fn):
    try:
        return fn()
    except _HTTPException as exc:
        return exc.status_code


print("the switch")
SWITCH["on"] = False
check("OFF / table 10 (every widget filtered): open, no entries -- the panel as before T2147",
      WS.panel_boundary(ROLE5, 10) == ("open", []))
check("OFF / a bare read gets NO widget boundary", RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == ("", []))
_ask10 = WS.widget_scope_where(cur, 10, PAT5, FIELD_ROWS)
check("T2229 OFF / a personal token of role5 IS bound -- the assistant's boundary, not behind the switch (was: '')",
      _ask10[0].startswith(" AND (") and RS.row_scope_where(cur, 10, PAT5, FIELD_ROWS) == _ask10, _ask10)
check("T2229 OFF / ...and a table on no list and no card of the role is DENIED to the token (strict, like Ask)",
      RS.row_scope_where(cur, 40, PAT5, FIELD_ROWS) == (RS.DENY_SQL, []))
check("T2229 OFF / ...also through a link picker (is_picker relaxes only the PANEL boundary)",
      RS.row_scope_where(cur, 40, WS.picker_current(PAT5), FIELD_ROWS) == (RS.DENY_SQL, []))
check("T2229 OFF / CONTROL the owner's own token is not bound",
      RS.row_scope_where(cur, 10, dict(OWNER, session={"login": "o@x", "pat": "tok"}), FIELD_ROWS) == ("", []))
HIDDEN["set"] = {10}
check("OFF / a table hidden for the role: this layer says nothing (table_reach refuses it, as before)",
      WS.panel_boundary(ROLE5, 10) == ("open", []))
HIDDEN["set"] = set()
check("OFF / the row-scope RULES still apply (the layer underneath is not behind the switch)",
      (RULES.__setitem__(10, {"role5": tree(cond("field_203", "equal", "Northwind"))}),
       RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS))[1] == RS._rules_where(cur, 10, ROLE5, FIELD_ROWS)
      and RS._rules_where(cur, 10, ROLE5, FIELD_ROWS)[1] == ["Northwind"])
RULES.clear()
check("OFF / the ASSISTANT's boundary is unchanged (not behind the switch)",
      RS.row_scope_where(cur, 10, WS.ask_current(ROLE5), FIELD_ROWS) == WS.widget_scope_where(cur, 10, ROLE5, FIELD_ROWS)
      and WS.boundary(ROLE5, 40) == ("deny", []))
check("OFF / the dry run still sees what ON would do (enforced=True skips the switch)",
      WS.panel_boundary(ROLE5, 10, enforced=True)[0] == "trees")
SWITCH["on"] = True
check("CONTROL ON / the same read is bound again",
      RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == (pfrag, pparams))
SWITCH["unreadable"] = True
check("NEG fail-closed: the switch file will not read -> the panel read is REFUSED (503), never 'off'",
      _code(lambda: RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS)) == 503)
check("...the owner is not held up by it", RS.row_scope_where(cur, 10, OWNER, FIELD_ROWS) == ("", []))
check("...nor is the assistant's own boundary (it does not read the switch)",
      RS.row_scope_where(cur, 10, WS.ask_current(ROLE5), FIELD_ROWS)[0].startswith(" AND ("))
SWITCH["unreadable"] = False

# ---------------------------------------------------------------- 3: the SQL
frag, params = WS.widget_scope_where(cur, 10, ROLE5, FIELD_ROWS)
check("fragment = ' AND ((wa) OR (wb))' against t",
      frag.startswith(" AND (") and " OR " in frag and '"field_201"' in frag and '"field_202"' in frag, frag)
check("params: wa's value and the RESOLVED user, never the literal token",
      "X" in params and "Jan Kowalski" in params and not any("{{" in str(p) for p in params), params)
check("open table -> empty fragment", WS.widget_scope_where(cur, 30, ROLE5, FIELD_ROWS) == ("", []))
check("deny table -> DENY_SQL", WS.widget_scope_where(cur, 40, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
breadcrumbs.clear()
check("table 50: the only widget names a deleted field -> DENY, not the whole table",
      WS.widget_scope_where(cur, 50, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
check("...with a breadcrumb naming page and widget",
      any(w == "widget_scope.widget_filter_unusable" and c.get("widget") == "wh" and c.get("page") == "pg_e"
          for w, c in breadcrumbs), breadcrumbs)
nobody = user(["role5"], name="")
nobody["session"] = {}
nobody["user"]["email"] = ""
frag2, params2 = WS.widget_scope_where(cur, 10, nobody, FIELD_ROWS)
check("{{currentUser}} that cannot resolve drops ITS widget (wb) and keeps wa",
      '"field_201"' in frag2 and '"field_202"' not in frag2 and params2 == ["X"], (frag2, params2))

# ---------------------------------------------------------------- 4: the hook in row_scope_where
# T2147 (S-19): the first check here used to read "no marker, unscoped table -> ''
# (unchanged)" -- i.e. a bare read returned the whole table to a role whose every
# widget shows a filtered part of it. That is the hole the maintainer's decision closes.
check("NEG no marker, role5, table 10 -> the PANEL boundary (was: '' -- the whole table)",
      RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == (pfrag, pparams))
check("CONTROL no marker, owner -> '' (unrestricted, unchanged)",
      RS.row_scope_where(cur, 10, OWNER, FIELD_ROWS) == ("", []))
check("CONTROL no marker, a table with an unfiltered widget -> '' (unchanged)",
      RS.row_scope_where(cur, 30, ROLE5, FIELD_ROWS) == ("", []))
check("NEG no marker, a table on no list and no card -> DENY_SQL (it was '' until T2161 pt 3)",
      RS.row_scope_where(cur, 40, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
check("CONTROL ...and '' for the read a LINK PICKER makes of it (names only -- the route's part)",
      RS.row_scope_where(cur, 40, WS.picker_current(ROLE5), FIELD_ROWS) == ("", []))
check("NEG no marker, a personal token of role5 -> bound like the role, with the ASSISTANT's boundary (T2229)",
      RS.row_scope_where(cur, 10, PAT5, FIELD_ROWS) == WS.widget_scope_where(cur, 10, PAT5, FIELD_ROWS)
      and RS.row_scope_where(cur, 10, PAT5, FIELD_ROWS)[0].startswith(" AND ("))
HIDDEN["set"] = {10}
check("NEG no marker, table hidden for the role -> DENY_SQL",
      RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
HIDDEN["set"] = set()
check("marker, unscoped table -> the assistant's boundary alone",
      RS.row_scope_where(cur, 10, WS.ask_current(ROLE5), FIELD_ROWS) == (frag, params))
RULES[10] = {"role5": tree(cond("field_203", "equal", "Northwind"))}
rfrag, rparams = RS._rules_where(cur, 10, ROLE5, FIELD_ROWS)
check("the row-scope rule alone (the layer underneath)",
      '"field_203"' in rfrag and '"field_201"' not in rfrag and rparams == ["Northwind"], (rfrag, rparams))
check("no marker, scoped table -> rule AND panel boundary, rule params first (neither replaces the other)",
      RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == (rfrag + pfrag, rparams + pparams))
bfrag, bparams = RS.row_scope_where(cur, 10, WS.ask_current(ROLE5), FIELD_ROWS)
check("marker, scoped table -> rule AND widget boundary, rule params first",
      bfrag == rfrag + frag and bparams == rparams + params, (bfrag, bparams))
RULES[10] = {"role5": tree(cond("field_999", "equal", "x"))}
check("NEG a rule that cannot compile still DENIES, with or without a widget boundary",
      RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == (RS.DENY_SQL, []))
RULES[10] = {"role5": tree(cond("field_203", "equal", "Northwind"))}
check("marker, denied table -> DENY_SQL", RS.row_scope_where(cur, 40, WS.ask_current(ROLE5), FIELD_ROWS) == (RS.DENY_SQL, []))
check("marker, owner -> nothing (unrestricted)", RS.row_scope_where(cur, 10, WS.ask_current(OWNER), FIELD_ROWS) == ("", []))
RULES.clear()
check("ask_current copies: the caller's dict carries no marker", not WS.is_ask(ROLE5) and WS.is_ask(WS.ask_current(ROLE5)))

# ---------------------------------------------------------------- 4b: fail closed (T2147)
# "No widget of the role's menu shows the table" is OPEN on the panel. So a page
# config that exists and will not parse must not be what produces that answer:
# with pg_a and pg_h unreadable, table 10 would have no known widget -> the whole
# table. The panel boundary refuses instead (503), like every gate whose rules are
# unreadable (T1422); the assistant's boundary keeps denying.
from fastapi import HTTPException  # noqa: E402


def _status(fn):
    try:
        return fn()
    except HTTPException as exc:
        return exc.status_code


_pg_h = os.path.join(live, "page_configs", "pg_h.json")
_good = open(_pg_h, encoding="utf-8").read()
with open(_pg_h, "w", encoding="utf-8") as _f:
    _f.write('{"_v": 3, "views": [')            # truncated mid-write
WS._cache.clear()
check("NEG a page of the role's menu will not parse -> the panel read is REFUSED (503), not widened",
      _status(lambda: RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS)) == 503)
check("...for every table of that role, not only the ones the broken page showed",
      _status(lambda: RS.row_scope_where(cur, 40, ROLE5, FIELD_ROWS)) == 503)
check("the owner is not held up by it", RS.row_scope_where(cur, 10, OWNER, FIELD_ROWS) == ("", []))
check("the assistant's boundary still answers (and counts the readable page only)",
      WS.boundary(ROLE5, 10)[0] == "trees" and [w for _p, w, _t in WS.boundary(ROLE5, 10)[1]] == ["wa"])
with open(_pg_h, "w", encoding="utf-8") as _f:
    _f.write(_good)
WS._cache.clear()
check("CONTROL the page restored -> the same boundary as before",
      RS.row_scope_where(cur, 10, ROLE5, FIELD_ROWS) == (pfrag, pparams))

# ---------------------------------------------------------------- 5: page_for_rows
from backend import pg as PG  # noqa: E402
executed = []


class FakeCur:
    def execute(self, sql, params):
        executed.append((sql, list(params)))

    def fetchall(self):
        # id, wa admits?, wb admits?
        return [(1, True, False), (2, False, True), (3, False, False)]


class FakeConn:
    def cursor(self):
        return FakeCur()

    def close(self):
        pass


PG.pg_connect = lambda: FakeConn()
from backend import schema_lookup as SL  # noqa: E402
SL.field_catalog = lambda c, tid: FIELD_ROWS
check("unrestricted -> None (legacy link)", WS.page_for_rows(OWNER, 10, [1, 2]) is None)
check("deny -> {}", WS.page_for_rows(ROLE5, 40, [1, 2]) == {})
check("open -> the unfiltered widget's page for every id, no query",
      WS.page_for_rows(ROLE5, 60, [1, 2]) == {1: "pg_g", 2: "pg_g"} and not executed)
got = WS.page_for_rows(ROLE5, 10, [1, 2, 3])
check("trees -> first admitting page per row; a row nobody admits is absent", got == {1: "pg_a", 2: "pg_h"}, got)
check("...with ONE query over database_table_10 and exactly the given ids",
      len(executed) == 1 and 'FROM "database_table_10" t' in executed[0][0] and executed[0][1][-3:] == [1, 2, 3]
      and executed[0][0].count("%s") == 2 + 3, executed)
check("empty id list -> {} and no query", WS.page_for_rows(ROLE5, 10, []) == {} and len(executed) == 1)

# ---------------------------------------------------------------- 6: ai_data_tools
TABLES = [{"id": "10", "title": "Zamowienia", "base_id": 1, "base_label": "t"},
          {"id": "40", "title": "Tylko link", "base_id": 1, "base_label": "t"}]
FIELDS = [{"id": "field_201", "title": "Status", "uidt": "SingleLineText", "primary": True, "options": []},
          {"id": "field_202", "title": "Owner", "uidt": "SingleLineText", "primary": False, "options": []}]
seen = []
router_baserow_schema.list_tables = lambda include_system=False, current=None: JSONResponse({"tables": TABLES})
router_baserow_schema.list_fields = lambda table_id, pageId=None, widgetId=None, current=None: JSONResponse({"fields": FIELDS})


def fake_get_table_data(table_id, limit=200, fields="", filters="", row_id=None, row_ids="", pageId=None,
                        widgetId=None, offset=0, count=0, sort="", current=None):
    seen.append(current)
    rows = [{"id": 1, "Status": "A"}, {"id": 2, "Status": "B"}]
    if row_id is not None:
        rows = [r for r in rows if r["id"] == row_id]
    return JSONResponse({"list": rows, "total": len(rows)})


router_baserow.get_table_data = fake_get_table_data
TR.reachable_tables = lambda current: {10, 40}
WS.page_for_rows = lambda current, tid, ids: {1: "pg_h"}
out = dt.search(ROLE5, "Zamowienia")
check("search reads with the Ask marker on current", seen and WS.is_ask(seen[-1]) and seen[-1]["user"] is ROLE5["user"])
check("...and the caller's own current stays unmarked", not WS.is_ask(ROLE5))
check("row 1 links to the page page_for_rows answered (pg_h), row 2 has no link + link_note",
      out["rows"][0].get("link") == "/pg_h/r/10/1" and "link" not in out["rows"][1] and out.get("link_note"), out)
check("record reads with the marker and links the same way",
      dt.record(ROLE5, "Zamowienia", 1)["record"].get("link") == "/pg_h/r/10/1" and WS.is_ask(seen[-1]))
n = len(seen)
try:
    dt.search(ROLE5, "Tylko link")
    check("search on a denied table refuses", False)
except dt.ToolError as e:
    check("search on a denied table refuses BEFORE any read, naming the reason",
          "no widget" in str(e) and "linked names" in str(e) and len(seen) == n, str(e))
try:
    dt.record(ROLE5, "Tylko link", 1)
    check("record on a denied table refuses", False)
except dt.ToolError as e:
    check("record on a denied table refuses the same way", "no widget" in str(e) and len(seen) == n)
WS.page_for_rows = lambda current, tid, ids: None
out = dt.search(OWNER, "Zamowienia")
check("owner: legacy link (first menu page showing the table = pg_a) on every row",
      [r.get("link") for r in out["rows"]] == ["/pg_a/r/10/1", "/pg_a/r/10/2"], out["rows"])

# ---------------------------------------------------------------- T2462 (R2-10): a condition lost out of an AND
print("a lost condition of a boundary")
W_ROWS = FIELD_ROWS + [(204, "Worker", "linkrowfield"), (205, "Client", "linkrowfield")]


class EmptyCur(NoDbCursor):
    def execute(self, *a, **k):
        pass

    def fetchone(self):
        return None

    def fetchall(self):
        return []


def part(flt, current=ROLE5):
    return WS._panel_union(EmptyCur(), 10, current, W_ROWS, [("p", "w", flt)])


_people_saved = (RS._people.mapping_for, RS._people.is_people_table, RS._people.link_leaf_identity, RS._link_meta)
RS._link_meta = lambda c, fid: (500, 1, None, True)
RS._people.mapping_for = lambda t: {"tableId": 500}
RS._people.is_people_table = lambda t, tid: tid == 500
RS._people.link_leaf_identity = lambda *a: None          # signed in, but no row in the people table
NOT_X = cond("field_201", "not_equal", "X")
MINE = dict(cond("field_204", "link_row_has", "{{currentUser}}"), fieldUidt="LinkToAnotherRecord")
GONE = cond("field_999", "equal", "gone")
wide, _p = WS._compile_as_widget(EmptyCur(), 10, tree(NOT_X, MINE), ROLE5, W_ROWS)
check("CONTROL the widget's own (presentation) read still loses the condition -- the maintainer's earlier decision",
      "field_201" in wide and "false" not in wide, wide)
got = part(tree(NOT_X, MINE))
check("Status != X AND Worker = me, no person row: the boundary admits NO row (it was every Status != X)",
      len(got) == 1 and " AND false" in got[0][0], got)
got = part(tree(NOT_X, MINE, logic="or"))
check("the same two under OR: only the identity alternative is closed", len(got) == 1 and " OR false" in got[0][0], got)
check("NEG the saved filter itself is not rewritten", MINE["operator"] == "link_row_has")
RS._people.link_leaf_identity = lambda *a: [{"id": 7}]
from backend import filters_sql as FS  # noqa: E402
_meta_saved, FS._link_meta_row = FS._link_meta_row, lambda c, fid: (500, 1, None, True)
got = part(tree(NOT_X, MINE))
FS._link_meta_row = _meta_saved
check("CONTROL a person with a row: both conditions stand",
      len(got) == 1 and "false" not in got[0][0] and "field_201" in got[0][0] and 7 in [x for p_ in got[0][1]
          for x in (p_ if isinstance(p_, (list, tuple)) else [p_])], got)
(RS._people.mapping_for, RS._people.is_people_table, RS._people.link_leaf_identity, RS._link_meta) = _people_saved
check("Status != X AND <deleted field>: the widget adds nothing", part(tree(NOT_X, GONE)) == [], part(tree(NOT_X, GONE)))
check("...also one group down", part(tree(NOT_X, {"type": "group", "logicalOperator": "and",
                                                  "conditions": [NOT_X, GONE]})) == [])
check("a condition lost out of an OR only narrows: the rest stands", len(part(tree(NOT_X, GONE, logic="or"))) == 1)

# ---------------------------------------------------------------- T2462 (R2-05): is Delete still offered anywhere
print("delete right without a widget")
from backend import op_reach as OR  # noqa: E402
NO_DEL = {"allowDeletePerms": {"visibleTo": ["role9"]}}


def del_widget(wid, tid, closed):
    w = widget(wid, tid)
    w["views"][0]["typeConfig"] = {"allowDelete": True, **(NO_DEL if closed else {})}
    return w


_nav = TR.nav_page_blocked
TR.nav_page_blocked = lambda current, pid, unlinked_blocks=True: pid == "pg_shut"
_reachable = TR.reachable_tables
TR.reachable_tables = lambda current: {700, 701, 702, 703}
page("pg_del", [(None, [({}, [del_widget("d1", 700, True), del_widget("d2", 701, True), del_widget("d3", 701, False),
                               del_widget("d4", 702, True)])])])
page("pg_shut", [(None, [({}, [del_widget("d5", 700, False)])])])
check("every list of the table refuses Delete to the role -> no", OR.may_delete_rows(ROLE5, 700) is False)
check("...a list on a page shut to the role does not count (same table)", OR.may_delete_rows(ROLE5, 700) is False)
check("one list still offers it -> yes", OR.may_delete_rows(ROLE5, 701) is True)
check("a table on no list and no card -> no", OR.may_delete_rows(ROLE5, 703) is False)
off = linked("cl_702", 301, 702)
card(703, [({}, [off])])
check("T2706: the linked list has no Delete switched on -> no", OR.may_delete_rows(ROLE5, 702) is False)
check("T2706: ...but the roles do not close it (Redo of an own add asks that)", OR.may_delete_rows(ROLE5, 702, offered=False) is True)
off["config"]["envelope"]["views"][0]["typeConfig"] = {"allowDelete": True}
card(703, [({}, [off])])
check("the linked list of a record card offers it -> yes", OR.may_delete_rows(ROLE5, 702) is True)
check("owner -> yes; a personal token names no widget -> yes",
      OR.may_delete_rows(OWNER, 700) and OR.may_delete_rows(dict(ROLE5, session={"login": "a", "pat": "x"}), 700))
TR.nav_page_blocked, TR.reachable_tables = _nav, _reachable

print()
if FAILS:
    print("FAILED: %d -- %s" % (len(FAILS), "; ".join(FAILS)))
    sys.exit(1)
print("OK: test_widget_scope -- all checks passed")
