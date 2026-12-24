#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2133 (AI Builder H1, "Ask" mode): the assistant's data read tools, with no model
and no database.

backend/ai_data_tools.py executes edablo_tables / edablo_search / edablo_record by
calling the panel's own row routes with the signed-in user's `current`. This test
replaces those routes with fakes that RECORD what they were asked, and pins:
  1. tables   -- only the reachable set is named (T1953/T2060: an unreachable table is
                 "no such table", never a field list); fields carry primary, description,
                 links_to, choices, read_only;
  2. search   -- the filter vocabulary compiles exactly like the connector (operators per
                 field kind, dates, links by id, select options validated, unknown operator
                 refused BEFORE any read), query = OR over text fields, fields/sort/limit
                 reach get_table_data as that route expects them; a hidden field cannot be
                 filtered, sorted or returned; rows are cut with a note, every row carries
                 the record card's path, values are marked as user data;
  3. record   -- one row through get_table_record, 404 -> "not found", long text capped;
  4. link     -- /<pageId>/r/<tid>/<rid>/<layoutId> (T1940): a page of the ROLE'S MENU
                 only (an off-menu page renders "doesn't exist" for a non-designer), the
                 row-click pin, then the default layout; '/' in the menu -> no page segment;
                 no menu page -> no link + link_note; no layout -> no layout segment.
Negative controls are marked NEG.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_tools, router_baserow, router_baserow_schema, table_reach, tenant_paths  # noqa: E402
from backend import widget_scope as WS  # noqa: E402  (T2144: the widget boundary rides on `current`)

FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  => " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        FAILS.append(name)


def refuses(fn, *a, contains="", **kw):
    try:
        fn(*a, **kw)
        return False
    except dt.ToolError as e:
        return contains in str(e)


# ---------------------------------------------------------------- fixtures
TABLES = [{"id": "10", "title": "Zamowienia", "base_id": 1, "base_label": "northwind"},
          {"id": "11", "title": "Kontrahenci", "base_id": 1, "base_label": "northwind"},
          {"id": "90", "title": "Rozliczenia miesieczne", "base_id": 1, "base_label": "northwind"}]
# What list_fields answers for the ROLE: the hidden "Stawka" of table 10 is simply absent.
FIELDS = {
    10: [{"id": "field_1", "title": "Numer", "uidt": "SingleLineText", "primary": True, "description": "Z. nnnn",
          "options": [], "link_row_table_id": None},
         {"id": "field_2", "title": "Opis", "uidt": "LongText", "primary": False, "description": None, "options": []},
         {"id": "field_3", "title": "Ilosc", "uidt": "Number", "primary": False, "description": None, "options": []},
         {"id": "field_4", "title": "Pilne", "uidt": "Checkbox", "primary": False, "options": []},
         {"id": "field_5", "title": "Data", "uidt": "Date", "primary": False, "options": []},
         {"id": "field_6", "title": "Status", "uidt": "SingleSelect", "primary": False,
          "options": [{"id": 1, "title": "Nowe", "color": ""}, {"id": 2, "title": "Wyslane", "color": ""}]},
         {"id": "field_7", "title": "Kontrahent", "uidt": "LinkToAnotherRecord", "primary": False, "options": [],
          "link_row_table_id": 11},
         {"id": "field_8", "title": "Pliki", "uidt": "Attachment", "primary": False, "options": []},
         {"id": "field_9", "title": "Suma", "uidt": "FormulaNumber", "primary": False, "options": []},
         {"id": "field_12", "title": "Mail", "uidt": "Email", "primary": False, "options": []}],
    11: [{"id": "field_20", "title": "Nazwa", "uidt": "SingleLineText", "primary": True, "options": []}],
}
calls = []


def fake_list_tables(include_system=False, current=None):
    calls.append(("tables", include_system, current))
    return JSONResponse({"tables": TABLES})


def fake_list_fields(table_id, pageId=None, widgetId=None, current=None):
    calls.append(("fields", int(table_id), current))
    return JSONResponse({"fields": FIELDS[int(table_id)]})


ROWS = {}
TOTAL = {}


def fake_get_table_data(table_id, limit=200, fields="", filters="", row_id=None, row_ids="", pageId=None,
                        widgetId=None, offset=0, count=0, sort="", current=None):
    calls.append(("data", dict(table_id=table_id, limit=limit, fields=fields, filters=filters, row_id=row_id,
                               offset=offset, count=count, sort=sort, current=current)))
    tid = int(table_id)
    rows = ROWS.get(tid, [])
    if row_id is not None:
        rows = [r for r in rows if r["id"] == row_id]
    body = {"list": rows[offset:offset + limit] if limit > 0 else rows}
    if count:
        body["total"] = TOTAL.get(tid, len(rows))
    return JSONResponse(body)


tmp = tempfile.mkdtemp()
live = os.path.join(tmp, "live")
for d in ("page_configs", "record_layouts", "sidebar_config"):
    os.makedirs(os.path.join(live, d))


def dump(rel, obj):
    with open(os.path.join(live, rel), "w") as f:
        json.dump(obj, f)


def page(pid, widgets):
    v = {"id": "v1", "sections": [{"id": "sec", "header": {}, "body": {"kind": "composer", "layout": widgets}}]}
    dump("page_configs/%s.json" % pid, {"pageId": pid, "_v": 3, "views": [v]})


dump("sidebar_config/full_config.json", {"sections": [
    {"id": "s1", "label": "Sprzedaz", "subs": [{"id": "pg_kontr", "url": "/pg_kontr"}, {"id": "pg_zam", "url": "/pg_zam"}]},
    {"id": "s2", "label": "Prv", "ownerOnly": True, "subs": [{"id": "pg_prv", "url": "/pg_prv"}]},
]})
page("pg_kontr", [{"id": "w1", "type": "data", "config": {"tableId": 11}},
                  {"id": "w2", "type": "linked", "config": {"linkRowTableId": 10}}])   # links to 10, does not show it
page("pg_zam", [{"id": "w3", "type": "data", "config": {"tableId": 10}}])             # shows 10 directly
page("pg_prv", [{"id": "w9", "type": "data", "config": {"tableId": 90}}])
dump("record_layouts/10.json", {"clickLayoutId": "rl_pin", "layouts": [
    {"layoutId": "rl_default", "name": "Default", "default": True, "sections": []},
    {"layoutId": "rl_pin", "name": "Pinned", "sections": []}]})
dump("record_layouts/11.json", {"layouts": [
    {"layoutId": "rl_x", "name": "X", "sections": []},
    {"layoutId": "rl_def", "name": "Default", "default": True, "sections": []}]})

saved = (router_baserow_schema.list_tables, router_baserow_schema.list_fields, router_baserow.get_table_data,
         table_reach.reachable_tables, tenant_paths.page_configs_dir, tenant_paths.sidebar_config_dir,
         tenant_paths.record_layouts_dir, table_reach.page_configs_dir, table_reach.sidebar_config_dir,
         table_reach.record_layouts_dir)
router_baserow_schema.list_tables = fake_list_tables
router_baserow_schema.list_fields = fake_list_fields
router_baserow.get_table_data = fake_get_table_data
REACH = {"set": {10, 11}}
table_reach.reachable_tables = lambda current: REACH["set"]
for m in (tenant_paths, table_reach):
    m.page_configs_dir = lambda t, ns=None: os.path.join(live, "page_configs")
    m.sidebar_config_dir = lambda t, ns=None: os.path.join(live, "sidebar_config")
    m.record_layouts_dir = lambda t, ns=None: os.path.join(live, "record_layouts")

CUR = {"tenant_id": "t", "user": {"roles": ["role1"], "email": "p@x"}, "session": {"login": "p@x"}}

try:
    h = dt.handlers(CUR)
    check("handlers: the three data tools, bound to current", sorted(h) == ["edablo_record", "edablo_search", "edablo_tables"])
    check("ai_tools.handlers offers them to the assistant too",
          {"edablo_tables", "edablo_search", "edablo_record"} <= set(ai_tools.handlers(CUR)))

    print("[1] edablo_tables")
    r = h["edablo_tables"]({})
    check("only the reachable tables are listed (90 Rozliczenia is not)", [t["id"] for t in r["tables"]] == [10, 11])
    check("list_tables was called as the signed-in user, system tables excluded", ("tables", False, CUR) in calls)
    r = h["edablo_tables"]({"query": "kontr"})
    check("query filters by (normalised) name", [t["name"] for t in r["tables"]] == ["Kontrahenci"])
    r = h["edablo_tables"]({"table": "zamowienia"})
    f = {x["name"]: x for x in r["fields"]}
    check("table by name -> its fields, the hidden one absent", r["id"] == 10 and "Stawka" not in f and "Numer" in f)
    check("key fields: primary + description + links_to + choices", f["Numer"].get("primary") is True
          and f["Numer"].get("description") == "Z. nnnn"
          and f["Kontrahent"].get("links_to") == "Kontrahenci" and f["Status"].get("choices") == ["Nowe", "Wyslane"]
          and "primary" not in f["Opis"] and "description" not in f["Opis"], f)
    check("T2143: a field outside the row summary is one 'Name (Type)' string, read-only said",
          "Suma" not in f and "Pliki" not in f
          and r["other_fields"] == ["Pliki (Attachment)", "Suma (FormulaNumber, read-only)"], r.get("other_fields"))
    FIELDS[10][0]["description"] = "d" * 400
    FIELDS[10][5]["options"] = [{"id": i, "title": "o%d" % i, "color": ""} for i in range(30)]
    f = {x["name"]: x for x in dt.tables(CUR, table="zamowienia")["fields"]}
    check("T2143: a long description is cut at DESC_MAX, choices at TABLE_CHOICES_MAX",
          f["Numer"]["description"] == "d" * dt.DESC_MAX + "..."
          and len(f["Status"]["choices"]) == dt.TABLE_CHOICES_MAX + 1 and f["Status"]["choices"][-1] == "...")
    FIELDS[10][0]["description"] = "Z. nnnn"
    FIELDS[10][5]["options"] = [{"id": 1, "title": "Nowe", "color": ""}, {"id": 2, "title": "Wyslane", "color": ""}]
    check("NEG: an unreachable table BY ID is 'no such table' -- not a field list",
          refuses(dt.tables, CUR, table="90", contains="No such table"))
    check("NEG: ... and by name too", refuses(dt.tables, CUR, table="Rozliczenia", contains="No such table"))
    check("NEG: an ambiguous name is refused with the candidates",
          refuses(dt.tables, CUR, table="a", contains="several tables"))
    REACH["set"] = None
    check("owner (unrestricted): every table", [t["id"] for t in dt.tables(CUR)["tables"]] == [10, 11, 90])
    REACH["set"] = {10, 11}

    print("[2] edablo_search -- what reaches get_table_data")
    ROWS[10] = [
        {"id": 7, "Id": 7, "order": "1", "Numer": "Z. 1379", "Opis": "x" * 500, "Ilosc": 3, "Pilne": False,
         "Data": None, "Status": "Nowe", "Kontrahent": [{"id": 2, "value": "ACME"}],
         "Pliki": [{"name": "a1b2.pdf", "visible_name": "oferta.pdf", "size": 10, "mime_type": "application/pdf",
                    "sig": "SECRET", "exp": 1}],
         "Stawka": 99.5, "_sectionRules": {"s": True}},
        {"id": 8, "Id": 8, "Numer": "Z. 1380", "Opis": "", "Ilosc": 0, "Pilne": True, "Kontrahent": []},
    ]
    TOTAL[10] = 120
    calls.clear()
    r = h["edablo_search"]({"table": "Zamowienia", "query": "1379",
                            "filters": [{"field": "Ilosc", "op": ">", "value": "2"},
                                        {"field": "Pilne", "op": "=", "value": "nie"},
                                        {"field": "Data", "op": ">=", "value": "days_ago::7"},
                                        {"field": "Status", "op": "any_of", "value": "nowe, Wyslane"},
                                        {"field": "Kontrahent", "op": "=", "value": [2, "3"]},
                                        {"field": "Opis", "op": "is_empty"}],
                            "fields": ["Opis", "Ilosc", "Pilne", "Data", "Kontrahent", "Pliki"],
                            "sort": "-Data, id", "limit": 500, "offset": 0})
    d = [c for c in calls if c[0] == "data"][-1][1]
    tree = json.loads(d["filters"])
    conds = {c.get("field"): c for c in tree["conditions"] if c.get("type") == "condition"}
    group = [c for c in tree["conditions"] if c.get("type") == "group"]
    check("one AND tree with the compiled conditions + the query group", tree["logicalOperator"] == "and"
          and len(conds) == 6 and len(group) == 1)
    check("number > -> higher_than with a numeric string", conds["field_3"]["operator"] == "higher_than" and conds["field_3"]["value"] == "2")
    check("checkbox 'nie' -> boolean false", conds["field_4"]["operator"] == "boolean" and conds["field_4"]["value"] == "false")
    check("date >= days_ago::7 -> date_is_on_or_after with the N-token", conds["field_5"]["operator"] == "date_is_on_or_after"
          and conds["field_5"]["value"] == "days_ago::7")
    check("select any_of -> canonical option labels (case/diacritics folded)",
          conds["field_6"]["operator"] == "single_select_is_any_of" and conds["field_6"]["value"] == "Nowe,Wyslane")
    check("link = ids -> link_row_has with [{id}] json", conds["field_7"]["operator"] == "link_row_has"
          and json.loads(conds["field_7"]["value"]) == [{"id": 2}, {"id": 3}])
    check("empty needs no value; alias is_empty resolved", conds["field_2"]["operator"] == "empty" and "value" not in conds["field_2"])
    check("every leaf carries fieldUidt (the backend's date/bool formula branch key)",
          all(c.get("fieldUidt") is not None for c in conds.values()))
    _ops = {c["field"]: c["operator"] for c in group[0]["conditions"]}
    check("query -> OR 'contains' over primary + text fields, link names via link_row_contains (T2143); not number/date",
          group[0]["logicalOperator"] == "or"
          and _ops == {"field_1": "contains", "field_12": "contains", "field_2": "contains", "field_7": "link_row_contains"}
          and all(c["value"] == "1379" for c in group[0]["conditions"]), _ops)
    check("fields -> requested cols + the primary", d["fields"] == "field_2,field_3,field_4,field_5,field_7,field_8,field_1")
    check("asked fields -> no summary note", "fields_note" not in r)
    check("sort -> '-field_5,id' (row_sort syntax)", d["sort"] == "-field_5,id")
    check("limit is capped at MAX_ROWS, count=1 asks for total, no page/widget context", d["limit"] == dt.MAX_ROWS
          and d["count"] == 1 and WS.is_ask(d["current"]) and d["current"]["user"] is CUR["user"]
          and not WS.is_ask(CUR) and d["table_id"] == "10")   # T2144: the Ask marker on a COPY of current
    check("the answer says it was cut and how to narrow it", r["total"] == 120 and r["count"] == 2 and "Cut" in r.get("note", ""))
    row = r["rows"][0]
    check("row: empty cells dropped, false checkbox kept only for Checkbox, hidden title never echoed",
          "Data" not in row and "Opis" in row and "Stawka" not in row and "_sectionRules" not in row
          and r["rows"][1].get("Pilne") is True and "Kontrahent" not in r["rows"][1])
    check("row: link cell stays [{id, value}], file cell loses the signed proxy tokens",
          row["Kontrahent"] == [{"id": 2, "value": "ACME"}] and row["Pliki"] == [{"file": "a1b2.pdf", "name": "oferta.pdf", "size": 10, "mime": "application/pdf"}])
    check("row: long text cut at SEARCH_TEXT_MAX with the marker, and named in cut_fields",
          row["Opis"].startswith("x" * dt.SEARCH_TEXT_MAX) and row["Opis"].endswith(dt._CUT) and r["cut_fields"] == ["Opis"])
    check("row: `link` = /<sidebar page showing the table>/r/<tid>/<rid>/<row-click pin>", row["link"] == "/pg_zam/r/10/7/rl_pin", row["link"])
    check("values are marked as user data", r["user_data"] == dt.USER_DATA_NOTE)
    ROWS[10] = []
    TOTAL[10] = 0
    r = h["edablo_search"]({"table": "10"})
    check("no rows -> no note, no user-data marker", r["count"] == 0 and "note" not in r and "user_data" not in r)

    print("[2b] edablo_search -- refusals happen BEFORE any read (never a wider answer)")
    calls.clear()
    for case, why in ((dict(filters=[{"field": "Stawka", "op": "=", "value": 1}]), "No such field"),
                      (dict(filters=[{"field": "Pilne", "op": ">", "value": 1}]), "does not work for field"),
                      (dict(filters=[{"field": "Ilosc", "op": "between", "value": "x"}]), "Unknown filter operator"),
                      (dict(filters=[{"field": "Status", "op": "=", "value": "Zamkniete"}]), "has no option"),
                      (dict(filters=[{"field": "Kontrahent", "op": "=", "value": "ACME"}]), "take record ids"),
                      (dict(filters=[{"field": "Data", "op": "=", "value": "jutro"}]), "unreadable"),
                      (dict(filters=[{"field": "Ilosc", "op": ">", "value": "duzo"}]), "needs a number"),
                      (dict(filters=[{"field": "Opis", "op": "contains"}]), "needs a value"),
                      (dict(filters=["Opis = x"]), "is an object"),
                      (dict(fields=["Stawka"]), "No such field"),
                      (dict(sort="-Stawka"), "No such field"),
                      (dict(table="Rozliczenia miesieczne"), "No such table")):
        kw = dict(table="Zamowienia")
        kw.update(case)
        check("NEG: %s -> %s" % (json.dumps(case, ensure_ascii=False)[:60], why), refuses(dt.search, CUR, **kw, contains=why))
    check("... and get_table_data was never called for any of them", not [c for c in calls if c[0] == "data"])

    print("[2c] T2143 -- the row summary when the model names no fields")
    _f10 = FIELDS[10]
    FIELDS[10] = _f10 + [
        {"id": "field_30", "title": "Opis HTML", "uidt": "LongText", "primary": False, "options": []},
        {"id": "field_31", "title": "Historia mailowa", "uidt": "LongText", "primary": False, "options": []},
        {"id": "field_32", "title": "url do maila", "uidt": "FormulaButton", "primary": False, "options": []},
        {"id": "field_33", "title": "RecordID Baserow", "uidt": "FormulaNumber", "primary": False, "options": []},
        {"id": "field_34", "title": "Skrot projektu", "uidt": "Lookup", "primary": False, "options": []},
        {"id": "field_35", "title": "Auto Nr", "uidt": "AutoNumber", "primary": False, "options": []},
        {"id": "field_36", "title": "Data utworzenia", "uidt": "CreatedTime", "primary": False, "options": []},
        {"id": "field_37", "title": "Powiazane", "uidt": "LinkToAnotherRecord", "primary": False, "options": [],
         "link_row_table_id": 11}]
    ROWS[10] = [{"id": 7, "Id": 7, "Numer": "Z. 1379", "Opis": "krotko", "Opis HTML": "<p>krotko</p>",
                 "Historia mailowa": "m" * 3000, "Status": "Nowe", "Suma": 5, "Data utworzenia": "2026-11-01",
                 "Kontrahent": [{"id": 2, "value": "ACME"}],
                 "Powiazane": [{"id": i, "value": "R%d" % i} for i in range(8)]}]
    TOTAL[10] = 1
    calls.clear()
    r = h["edablo_search"]({"table": "Zamowienia"})
    d = [c for c in calls if c[0] == "data"][-1][1]
    want = d["fields"].split(",")
    check("summary: primary, short text, numbers, checkbox, dates, select, links, e-mail",
          want == ["field_1", "field_2", "field_3", "field_4", "field_5", "field_6", "field_7", "field_12", "field_37"], want)
    check("NEG summary: no files, formulas, lookups, HTML twin, long history, buttons, RecordID, AutoNumber, CreatedTime",
          not set(want) & {"field_8", "field_9", "field_30", "field_31", "field_32", "field_33", "field_34",
                           "field_35", "field_36"}, want)
    row = r["rows"][0]
    check("summary row: what the route returned outside the summary is not echoed",
          "Historia mailowa" not in row and "Opis HTML" not in row and "Suma" not in row and "Data utworzenia" not in row)
    check("link cell capped at SEARCH_LINKS_MAX with a 'more' marker",
          len(row["Powiazane"]) == dt.SEARCH_LINKS_MAX + 1 and "+3 more" in row["Powiazane"][-1])
    check("the answer says it is a summary and how to get the rest",
          "Summary: 9 of 18 fields" in r.get("fields_note", "") and "edablo_record" in r["fields_note"], r.get("fields_note"))
    check("default page = DEFAULT_ROWS (10)", d["limit"] == dt.DEFAULT_ROWS == 10)
    h["edablo_search"]({"table": "Zamowienia", "filters": [{"field": "Data utworzenia", "op": ">=", "value": "this_month"}],
                        "sort": "-Auto Nr"})
    want = [c for c in calls if c[0] == "data"][-1][1]["fields"].split(",")
    check("a field used in filters or sort joins the summary", "field_36" in want and "field_35" in want, want)
    ROWS[10][0]["Historia mailowa"] = "m" * 300
    r = h["edablo_search"]({"table": "Zamowienia", "fields": ["Historia mailowa"]})
    check("named long text comes back on request", r["rows"][0].get("Historia mailowa") == "m" * 300)
    _t = h["edablo_tables"]({"table": "Zamowienia"})
    names = [x["name"] for x in _t["fields"]] + [o.rsplit(" (", 1)[0] for o in _t.get("other_fields", [])]
    check("edablo_tables(table): no button, no HTML twin, no RecordID copy -- the rest kept",
          not {"url do maila", "Opis HTML", "RecordID Baserow"} & set(names)
          and {"Historia mailowa", "Auto Nr", "Data utworzenia", "Skrot projektu"} <= set(names), names)
    rec = h["edablo_record"]({"table": "Zamowienia", "id": 7})["record"]
    check("edablo_record: the HTML twin is left out, the plain history stays",
          "Opis HTML" not in rec and "Historia mailowa" in rec and rec["Opis"] == "krotko")
    FIELDS[10] = [f for f in FIELDS[10] if f["id"] != "field_2"]
    _t = dt.tables(CUR, table="Zamowienia")
    names = [x["name"] for x in _t["fields"]] + [o.rsplit(" (", 1)[0] for o in _t.get("other_fields", [])]
    check("NEG: an HTML field with no plain twin is kept (it is the only copy)", "Opis HTML" in names, names)
    FIELDS[10] = _f10
    ROWS[10] = [{"id": i, "Id": i, "Numer": "Z. %d" % i, "Opis": "o" * 290, "Status": "Nowe"} for i in range(1, 51)]
    TOTAL[10] = 50
    r = h["edablo_search"]({"table": "Zamowienia", "limit": 50})
    _sz = len(json.dumps(r["rows"], ensure_ascii=False))
    check("T2143 r3: 50 asked rows stop at SEARCH_RESULT_MAX_CHARS, the note says so and where to page",
          0 < r["count"] < 50 and _sz <= dt.SEARCH_RESULT_MAX_CHARS + 2
          and "answer size limit" in r["note"] and "offset=%d" % r["count"] in r["note"], (r["count"], _sz))
    ROWS[10] = [{"id": 1, "Id": 1, "Numer": "Z. 1", "Opis": "o" * 290 * 30}]
    r = h["edablo_search"]({"table": "Zamowienia", "fields": ["Opis"]})
    check("NEG: one row is always shown, even past the size limit", r["count"] == 1)

    print("[3] edablo_record")
    ROWS[11] = [{"id": 5, "Id": 5, "Nazwa": "ACME " + "y" * 5000}]
    r = h["edablo_record"]({"table": "Kontrahenci", "id": "5"})
    rec = r["record"]
    check("one row through get_table_record (row_id, limit 1), as the signed-in user",
          [c for c in calls if c[0] == "data"][-1][1]["row_id"] == 5 and rec["id"] == 5)
    check("long text capped at RECORD_TEXT_MAX with a note naming the field",
          len(rec["Nazwa"]) == dt.RECORD_TEXT_MAX + len(dt._CUT) and r["cut_fields"] == ["Nazwa"] and "Nazwa" in r["cut_detail"])
    _hist = "OLDEST 15.10 " + "h" * 4990 + " NEWEST 21.10"
    ROWS[11] = [{"id": 5, "Id": 5, "Nazwa": "ACME " + "y" * 5000, "Historia mailowa": _hist, "Log": "l" * 5000}]
    FIELDS[11] = FIELDS[11] + [{"id": "field_21", "title": "Historia mailowa", "uidt": "LongText", "options": []},
                               {"id": "field_22", "title": "Log", "uidt": "LongText", "options": []}]
    r2 = h["edablo_record"]({"table": "Kontrahenci", "id": 5})
    _rec = r2["record"]
    _sz = len(json.dumps(_rec, ensure_ascii=False))
    check("T2143 r3/r4: three long texts fit RECORD_RESULT_MAX_CHARS, each cut named, none below the minimum",
          _sz <= dt.RECORD_RESULT_MAX_CHARS + 50 and set(r2["cut_fields"]) == {"Nazwa", "Historia mailowa", "Log"}
          and all(len(_rec[k]) >= dt.RECORD_TEXT_MIN for k in ("Nazwa", "Historia mailowa", "Log")), _sz)
    check("T2143 r4: the e-mail history keeps its END (newest mails), marked as older part omitted",
          _rec["Historia mailowa"].startswith(dt._CUT_HEAD) and _rec["Historia mailowa"].endswith("NEWEST 21.10")
          and "OLDEST" not in _rec["Historia mailowa"])
    check("T2143 r4: the log is cut FIRST, down to the minimum; the history stays at RECORD_TEXT_MAX",
          len(_rec["Log"]) == len(dt._CUT_HEAD) + dt.RECORD_TEXT_MIN
          and len(_rec["Historia mailowa"]) == len(dt._CUT_HEAD) + dt.RECORD_TEXT_MAX)
    check("T2143 r4: cut_detail says what is shown; the note never invites 'I did not read it'",
          "older part omitted" in r2["cut_detail"]["Historia mailowa"]
          and r2["cut_detail"]["Nazwa"].startswith("the first") and "Never say you did not read" in r2["note"])
    ROWS[11] = [{"id": 5, "Id": 5, "Nazwa": "ACME", "Historia mailowa": "m" * 2018, "Log": "l" * 5000}]
    r2 = h["edablo_record"]({"table": "Kontrahenci", "id": 5})
    check("T2143 r4: a history under RECORD_TEXT_MAX (2018 chars, PRJ.4074) is never cut",
          r2["record"]["Historia mailowa"] == "m" * 2018 and "Historia mailowa" not in r2.get("cut_fields", []))
    ROWS[11] = [{"id": 5, "Id": 5, "Nazwa": "ACME", "Historia mailowa": "m" * 2018}]
    r2 = h["edablo_record"]({"table": "Kontrahenci", "id": 5})
    check("NEG: nothing cut -> no cut_fields, no note", "cut_fields" not in r2 and "note" not in r2)
    FIELDS[11] = FIELDS[11][:1]
    check("record link: table shown on the first sidebar page, default layout (no pin)", rec["link"] == "/pg_kontr/r/11/5/rl_def", rec["link"])
    check("record marked as user data", r["user_data"] == dt.USER_DATA_NOTE)
    check("NEG: a missing row (404 from the route) -> not found", refuses(dt.record, CUR, "Kontrahenci", 6, contains="Not found"))
    check("NEG: a non-numeric id is refused", refuses(dt.record, CUR, "Kontrahenci", "abc", contains="id must be"))
    check("NEG: a table outside reach is 'no such table' even with a valid id",
          refuses(dt.record, CUR, "90", 1, contains="No such table"))

    print("[4] the record link -- a page of the ROLE'S MENU only (Verify T2133 pt 3)")
    dt._link_cache.clear()
    WS._cache.clear()
    check("table 10: direct widget page beats the page that only links to it, pin beats default",
          dt.record_link(CUR, 10, 1) == "/pg_zam/r/10/1/rl_pin")
    os.remove(os.path.join(live, "page_configs", "pg_zam.json"))
    page("pg_loose", [{"id": "w7", "type": "data", "config": {"tableId": 10}}])   # shows 10, but is in NO menu
    dt._link_cache.clear()
    WS._cache.clear()
    check("no menu page shows it directly -> the menu page that links to it (never the off-menu page)",
          dt.record_link(CUR, 10, 1) == "/pg_kontr/r/10/1/rl_pin")
    dump("page_configs/pg_kontr.json", {"pageId": "pg_kontr", "_v": 3, "views": [{"id": "v1", "sections": [
        {"id": "sec", "header": {}, "body": {"kind": "composer", "layout": [{"id": "w1", "type": "data", "config": {"tableId": 11}}]}}]}]})
    dt._link_cache.clear()
    WS._cache.clear()
    check("NEG: only an off-menu page shows it -> NO link (the frontend answers 'doesn't exist' to this role)",
          dt.record_link(CUR, 10, 1) is None)
    ROWS[10] = [{"id": 7, "Id": 7, "Numer": "Z. 1379"}]
    TOTAL[10] = 1
    # T2144: for this role the table is then shown by NO widget it can open, so the
    # widget boundary refuses the read outright (before T2144: rows without a link).
    check("... T2144: search on it refuses -- no widget of the role's menu shows the table",
          refuses(dt.search, CUR, "Zamowienia", contains="no widget"))
    check("... T2144: record likewise", refuses(dt.record, CUR, "Zamowienia", 7, contains="no widget"))
    page("pg_zam", [{"id": "w3", "type": "data", "config": {"tableId": 10}}])
    dump("sidebar_config/full_config.json", {"sections": [
        {"id": "s1", "label": "Sprzedaz", "subs": [{"id": "pg_kontr", "url": "/pg_kontr"}, {"id": "pg_zam", "url": "/pg_zam"}]},
        {"id": "s2", "label": "Prv", "ownerOnly": True, "subs": [{"id": "pg_prv", "url": "/pg_prv"}]}]})
    dt._link_cache.clear()
    WS._cache.clear()
    _rl = WS.page_for_rows
    WS.page_for_rows = lambda current, tid, ids: {}   # the boundary admits the row on no page
    r = dt.search(CUR, "Zamowienia")
    check("... search: a row no page admits has no `link`, the answer carries link_note naming the table",
          "link" not in r["rows"][0] and "Zamowienia" in r.get("link_note", ""))
    r = dt.record(CUR, "Zamowienia", 7)
    check("... record: no `link`, link_note present", "link" not in r["record"] and "link_note" in r)
    WS.page_for_rows = _rl
    os.remove(os.path.join(live, "page_configs", "pg_zam.json"))
    dump("sidebar_config/full_config.json", {"sections": [
        {"id": "s1", "label": "Sprzedaz", "subs": [{"id": "home", "url": "/"}, {"id": "pg_kontr", "url": "/pg_kontr"}]},
        {"id": "s2", "label": "Prv", "ownerOnly": True, "subs": [{"id": "pg_prv", "url": "/pg_prv"}]}]})
    page("home", [{"id": "w0", "type": "data", "config": {"tableId": 10}}])
    dt._link_cache.clear()
    WS._cache.clear()
    check("the home page ('/' in the menu) -> the root record path, no page segment",
          dt.record_link(CUR, 10, 1) == "/r/10/1/rl_pin")
    os.remove(os.path.join(live, "record_layouts", "10.json"))
    dt._link_cache.clear()
    WS._cache.clear()
    check("no record layout -> no layout segment (nothing invented)", dt.record_link(CUR, 10, 1) == "/r/10/1")
    dt._link_cache.clear()
    WS._cache.clear()
    owner = {"tenant_id": "t", "user": {"roles": ["owner"]}, "session": {}}
    check("owner: an owner-only menu page counts for them", dt.record_link(owner, 90, 2) == "/pg_prv/r/90/2")
    check("role1: the owner-only page does not count -> no link", dt.record_link(CUR, 90, 2) is None)
    os.remove(os.path.join(live, "page_configs", "home.json"))
    # T2135: a modern table widget keeps its table in the v2 envelope (shared.tableId)
    # and has NO config.tableId -- measured on the sandbox. It is a DIRECT widget.
    page("pg_v2", [{"id": "w_v2", "type": "data", "config": {"_initViewType": "table"},
                    "shared": {"databaseId": "baserow", "tableId": "10"}}])
    dump("sidebar_config/full_config.json", {"sections": [
        {"id": "s1", "label": "Sprzedaz", "subs": [{"id": "pg_kontr", "url": "/pg_kontr"}, {"id": "pg_v2", "url": "/pg_v2"}]}]})
    page("pg_kontr", [{"id": "w1", "type": "data", "config": {"tableId": 11}},
                      {"id": "w2", "type": "linked", "config": {"linkRowTableId": 10}}])
    got = list(dt.menu_pages_for_table(CUR, 10))
    check("T2135: a v2-envelope widget (shared.tableId) counts as showing the table DIRECTLY",
          ("pg_v2", ["w_v2"]) in [(p, [w["id"] for w in ws]) for p, ws in got], got)
    dt._link_cache.clear()
    WS._cache.clear()
    check("T2135: ...so the link prefers its page over the page that only links to it",
          dt.record_link(CUR, 10, 1) == "/pg_v2/r/10/1")

    print("[4b] T2435: a link MASKED as noAccess (target table unreachable) does not exist for the tools")
    FIELDS[10].append({"id": "field_13", "title": "Tajne", "uidt": "LinkToAnotherRecord", "primary": False,
                       "options": [], "link_row_table_id": 90, "noAccess": True})
    try:
        fs10 = dt._fields(CUR, 10)
        check("noAccess link is dropped from the field list", all(f["id"] != "field_13" for f in fs10))
        conds = dt._query_conditions(fs10, "abc")
        check("free-text search puts no link_row_contains on it (that was the 403)",
              all(c["field"] != "field_13" for c in conds[0]["conditions"]), conds)
        t10 = dt.tables(CUR, table="Zamowienia")
        check("edablo_tables does not name the hidden table as links_to",
              all(d.get("name") != "Tajne" for d in t10["fields"])
              and not any("Tajne" in o for o in t10.get("other_fields", [])), t10)
    finally:
        FIELDS[10].pop()

    print("[4c] T2570: a limit of access is said, and never names what is hidden")
    _b = WS.boundary
    _saved_rows, _saved_f = dict(ROWS), list(FIELDS[10])
    try:
        ROWS[10] = [{"id": 1, "Numer": "Z. 1", "Kontrahent": [{"id": 5, "value": "Firma"}]}]
        WS.boundary = lambda cur, tid: ("deny", []) if int(tid) == 11 else ("open", [])
        r = dt.record(CUR, "Zamowienia", 1)
        check("a filled link into a table no page shows -> access_note", r.get("access_note") == dt._LINKS_NOTE, r)
        WS.boundary = lambda cur, tid: ("open", [])
        check("NEG: the linked table is within reach -> no note", "access_note" not in dt.record(CUR, "Zamowienia", 1))
        FIELDS[10].append({"id": "field_13", "title": "Tajne", "uidt": "LinkToAnotherRecord", "primary": False,
                           "options": [], "link_row_table_id": 90, "noAccess": True})
        ROWS[10] = [{"id": 1, "Numer": "Z. 1", "Tajne": [{"id": None, "value": "No access", "noAccess": True}]}]
        r = dt.record(CUR, "Zamowienia", 1)
        check("a masked link -> the note, without the field's or the table's name",
              r.get("access_note") and "Tajne" not in json.dumps(r) and "Rozliczenia" not in json.dumps(r), r)
        ROWS[10] = [{"id": 1, "Numer": "Z. 1", "Tajne": []}]
        check("NEG: an empty masked link -> no note", "access_note" not in dt.record(CUR, "Zamowienia", 1))
        ROWS[10] = []
        TOTAL.pop(10, None)
        check("nothing found, everything in reach -> no note", "note" not in dt.search(CUR, "Zamowienia", query="x"))
        WS.boundary = lambda cur, tid: ("trees", [])
        check("nothing found among the rows of their pages -> said so",
              dt.search(CUR, "Zamowienia", query="x").get("note") == dt._SCOPE_NOTE)

        def hidden_filter(**kw):
            raise HTTPException(status_code=403, detail="No access to one or more fields used in the filter")
        _g, router_baserow.get_table_data = router_baserow.get_table_data, hidden_filter
        try:
            dt.search(CUR, "Zamowienia", query="x")
            check("a filter on a hidden field -> a way forward", False)
        except dt.ToolError as e:
            check("a filter on a hidden field -> a way forward", str(e) == dt._FILTER_MSG, e)
        finally:
            router_baserow.get_table_data = _g
    finally:
        WS.boundary = _b
        ROWS.clear()
        ROWS.update(_saved_rows)
        FIELDS[10][:] = _saved_f

    print("[5] HTTP errors other than 404 propagate (403 from the route is the route's word)")
    def forbid(**kw):
        raise HTTPException(status_code=403, detail="This table is not available for your role")
    router_baserow.get_table_data = forbid
    try:
        dt.search(CUR, "Zamowienia")
        check("a 403 from get_table_data is not swallowed", False)
    except HTTPException as e:
        check("a 403 from get_table_data is not swallowed", e.status_code == 403)
finally:
    (router_baserow_schema.list_tables, router_baserow_schema.list_fields, router_baserow.get_table_data,
     table_reach.reachable_tables, tenant_paths.page_configs_dir, tenant_paths.sidebar_config_dir,
     tenant_paths.record_layouts_dir, table_reach.page_configs_dir, table_reach.sidebar_config_dir,
     table_reach.record_layouts_dir) = saved

print()
print("FAILED: " + ", ".join(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
