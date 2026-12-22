#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_package.py
# T2519 -- one proposal for a whole small app (proposal_package.py).
# Run from repo root:  python3 backend/scripts/test_proposal_package.py
#
# Pure: a fake context stands for the tenant (table 938 exists, 999 is outside).
# What is proved here:
#   A. a package is accepted whole, with its names, and counted;
#   B. order and names: a reference reaches only BACKWARDS, into this package;
#   C. SAFETY (the ticket's own test): nothing a single proposal is refused can be
#      reached through a package -- every refusal of the single-op rules still fires
#      on a step of a package, with real or with planned objects;
#   D. the resolver replaces only what was verified, and `pristine` gives the names back;
#   E. taking a part out is refused while a later step needs it.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_schema                                    # noqa: E402
from backend import proposal_package as P                             # noqa: E402
from backend.proposal import OpError, validate_proposal_semantic     # noqa: E402

FAILS = []


def check(name, cond, extra=None):
    print(('PASS ' if cond else 'FAIL ') + name + ('' if cond or extra is None else '  -> %r' % (extra,)))
    if not cond:
        FAILS.append(name)


def refused(body, ctx=None):
    try:
        P.check(body, ctx or Live())
        return None
    except OpError as e:
        return str(e)


class Live:
    """Table 938 "Employees" (7012 Name, 7013 Secret hidden for this role); 999 outside."""
    current = {"tenant_id": "t"}
    hidden = ("7013",)
    high_risk = False
    limit = None

    def visible_fields(self, tid):
        if int(tid) != 938:
            return None
        allf = {7012: {"id": "field_7012", "title": "Name", "uidt": "SingleLineText"},
                7013: {"id": "field_7013", "title": "Secret", "uidt": "SingleLineText"}}
        return {f: v for f, v in allf.items() if str(f) not in self.hidden}

    def page_exists(self, pid):
        return pid == "x_old"

    def page_in_draft_menu(self, pid):
        return pid == "x_old"

    def high_risk_enabled(self):
        return self.high_risk

    def field_def(self, tid, fid):
        return {"id": int(fid), "table_id": int(tid), "type": "text", "name": "Name"} if int(fid) == 7012 else None

    def field_meta_entry(self, tid, fid):
        return {}

    def stored_page(self, pid):
        return None

    def stored_table_config(self, skind, tid):
        return None

    def table_name_taken(self, name):
        return "Employees" if name.strip().lower() == "employees" else None

    def record_limit_reason(self, n):
        return ("the plan of this workspace allows %d records" % self.limit) if self.limit is not None and n > self.limit else None

    def structure_errors(self, skind, payload, stored=None):
        from backend import builder_partial
        cat = self.catalog(builder_schema.table_ids_in(skind, payload))
        return builder_partial.validate_strict(skind, payload, cat).get("errors") or []

    def catalog(self, table_ids):
        tables = {}
        for t in table_ids:
            f = self.visible_fields(t) if str(t).isdigit() else None
            if f is not None:
                tables[str(t)] = list(f.values())
        return builder_schema.catalog_from_fields(tables)


def op(kind, target, payload=None, **kw):
    ends = {"table.create": ("POST", "/api/raw/tables"),
            "field.create": ("POST", "/api/raw/tables/{table_id}/fields"),
            "field.update": ("PATCH", "/api/raw/tables/{table_id}/fields/{field_id}"),
            "field.delete": ("DELETE", "/api/raw/tables/{table_id}/fields/{field_id}"),
            "table.delete": ("DELETE", "/api/raw/tables/{table_id}"),
            "field_meta.save": ("PUT", "/api/field-meta/{table_id}"),
            "page.create": ("POST", "/api/page-config/{page_id}"),
            "page.save": ("POST", "/api/page-config/{page_id}"),
            "sidebar.save": ("POST", "/api/sidebar/config/full"),
            "record_form.save": ("PUT", "/api/record-forms/{table_id}"),
            "row.create": ("POST", "/api/baserow/tables/{table_id}/rows"),
            "row.update": ("PATCH", "/api/baserow/tables/{table_id}/data/{row_id}"),
            "automation.create": ("POST", "/api/automations")}
    m, e = ends[kind]
    d = {"kind": kind, "method": m, "endpoint": e, "target": target}
    if payload is not None:
        d["payload"] = payload
    d.update(kw)
    return d


def page(table, field):
    return {"pageId": "x_tools", "_v": 3, "views": [{"id": "v1", "label": "Main", "sections": [{
        "id": "sec_1", "header": {"visible": False, "title": ""},
        "body": {"kind": "composer", "layout": [{
            "id": "w_1", "type": "stat", "x": 0, "y": 0, "w": 4, "h": 6,
            "config": {"tableId": table, "aggregation": "count_filled", "field": field}}]}}]}]}


TOOLS = op("table.create", {"table": "new"}, {"name": "Tools", "fields": ["Tool"]}, **{"as": "tools"})
LOANS = op("table.create", {"table": "new"}, {"name": "Loans", "fields": ["Loan"]}, **{"as": "loans"})
F_SERIAL = op("field.create", {"tableId": "$table:tools"}, {"name": "Serial", "type": "text"})
F_TOOL = op("field.create", {"tableId": "$table:loans"},
            {"name": "Tool", "type": "link_row", "link_row_table_id": "$table:tools"})
F_WHO = op("field.create", {"tableId": "$table:loans"},
           {"name": "Who", "type": "link_row", "link_row_table_id": 938})
F_SINCE = op("field.create", {"tableId": "$table:loans"}, {"name": "Since", "type": "date"})
ROW_T = op("row.create", {"tableId": "$table:tools"}, {"Tool": "Laser level", "Serial": "A-1"}, **{"as": "laser"})
ROW_L = op("row.create", {"tableId": "$table:loans"}, {"Loan": "L-1", "Tool": ["$row:laser"], "Since": "2026-12-01"})
APP = [TOOLS, LOANS, F_SERIAL, F_TOOL, F_WHO, F_SINCE, ROW_T, ROW_L]

# ════════════════════════════════════════════════════════════════
# A. accepted whole
# ════════════════════════════════════════════════════════════════
why = refused({"summary": "tools", "ops": APP})
check("A1 two tables, links between them and to an existing table, fields, example rows: accepted", why is None, why)
norm = P.check({"summary": "tools", "ops": APP}, Live())
check("A2 the stored proposal keeps the NAMES (ids come while applying)",
      norm["ops"][2]["target"]["tableId"] == "$table:tools" and norm["ops"][0]["as"] == "tools")
check("A3 counted as one thing: 2 tables, 6 fields, 2 example rows",
      (norm["package"]["tables"], norm["package"]["fields"], norm["package"]["rows"]) == (2, 6, 2), norm["package"])
check("A4 a proposal without names is not a package (old proposals keep their path)",
      not P.is_package({"ops": [op("table.create", {"table": "new"}, {"name": "X"})]}))
plan = P.build_plan(APP)
check("A5 the link gives the other table its way back, named after this table",
      "loans" in plan.tables["tools"]["fields"])
why = refused({"ops": [TOOLS, F_SERIAL,
                       op("field_meta.save", {"tableId": "$table:tools", "fieldId": "$field:tools.Serial"},
                          {"displayLabel": "Serial no."})]})
check("A6 a setting of a field an earlier step makes is accepted", why is None, why)

why = refused({"ops": [TOOLS, F_SERIAL, op("page.create", {"pageId": "x_tools"},
                                             page("$tableText:tools", "$field:tools.Serial")),
                       op("record_form.save", {"tableId": "$table:tools"}, {"_v": 1, "tableId": "$table:tools", "forms": []})]})
check("A7 a page and a form on a table and a field that do not exist yet: accepted", why is None, why)
why = refused({"ops": [op("field.create", {"tableId": 938}, {"name": "Due", "type": "date"}),
                       op("page.create", {"pageId": "x_due"}, page("938", "$field:938.Due"))]})
check("A8 a new field of an EXISTING table, used by a page in the same proposal: accepted", why is None, why)

# ════════════════════════════════════════════════════════════════
# B. order and names
# ════════════════════════════════════════════════════════════════
why = refused({"ops": [F_SERIAL, TOOLS]})
check("B1 a reference to a LATER step is refused", why and "$table:tools" in why, why)
why = refused({"ops": [TOOLS, op("field.create", {"tableId": "$table:nope"}, {"name": "A", "type": "text"})]})
check("B2 a name no step gives is refused", why and "$table:nope" in why, why)
why = refused({"ops": [TOOLS, dict(LOANS, **{"as": "tools"})]})
check("B3 a name given twice is refused", why and "twice" in why, why)
why = refused({"ops": [TOOLS, op("row.create", {"tableId": "$table:tools"}, {"Nope": "x"})]})
check("B4 a record for a field the new table will not have is refused", why and "Nope" in why, why)
why = refused({"ops": [TOOLS, op("field.create", {"tableId": "$table:tools"}, {"name": "tool", "type": "text"})]})
check("B5 the same field name twice in a new table is refused", why and "twice" in why, why)
why = refused({"ops": [op("table.create", {"table": "new"}, {"name": "employees"}, **{"as": "e"}), F_SERIAL][:1]
                      + [op("field.create", {"tableId": "$table:e"}, {"name": "A", "type": "text"})]})
check("B6 a table name that exists is refused BEFORE anything is written", why and "already exists" in why, why)
why = refused({"ops": [TOOLS, op("field.create", {"tableId": "$table:tools"}, {"name": "A", "type": "telepathy"})]})
check("B7 an unknown field type is refused", why and "not a field type" in why, why)
why = refused({"ops": [TOOLS, op("field.create", {"tableId": "$table:tools"}, {"name": "L", "type": "link_row"})]})
check("B8 a link without a table is refused", why and "link_row_table_id" in why, why)
why = refused({"ops": [TOOLS, op("field.create", {"tableId": 938}, {"name": "name", "type": "text"})]})
check("B9 a field name the existing table already has is refused", why and "already has a field" in why, why)
why = refused({"ops": [TOOLS, op("page.create", {"pageId": "x_tools"}, page("$tableText:tools", "$field:tools.Missing"))]})
check("B10 a page naming a field no step makes is refused", why and "Missing" in why, why)
lim = Live()
lim.limit = 1
why = refused({"ops": APP}, lim)
check("B11 more example records than the plan allows: refused", why and "plan of this workspace" in why, why)
why = refused({"ops": [dict(F_SERIAL, **{"as": "f"}), TOOLS][::-1]})
check("B12 only a table or a record can be given a name", why and "\"as\"" in why, why)

# ════════════════════════════════════════════════════════════════
# C. SAFETY: no way through a package to what a single proposal is refused
# ════════════════════════════════════════════════════════════════
def both(name, single, in_package, needle):
    """`single` alone must be refused by the ordinary path, and the same step inside a
    package must be refused too, for the same reason."""
    try:
        validate_proposal_semantic({"ops": [single]}, Live())
        alone = None
    except OpError as e:
        alone = str(e)
    packed = refused({"ops": [TOOLS, F_SERIAL] + in_package})
    check("C %s: refused alone" % name, alone is not None and needle in alone, alone)
    check("C %s: refused inside a package as well" % name, packed is not None and needle in packed, packed)


both("a table of another workspace",
     op("field.create", {"tableId": 999}, {"name": "A", "type": "text"}),
     [op("field.create", {"tableId": 999}, {"name": "A", "type": "text"})], "does not exist in this tenant")
both("a link to a table of another workspace",
     op("field.create", {"tableId": 938}, {"name": "L", "type": "link_row", "link_row_table_id": 999}),
     [op("field.create", {"tableId": "$table:tools"}, {"name": "L", "type": "link_row", "link_row_table_id": 999})],
     "does not exist in this tenant")
both("a field hidden from this role, in a record",
     op("row.create", {"tableId": 938}, {"field_7013": "x"}),
     [op("row.create", {"tableId": 938}, {"field_7013": "x"})], "not visible to this user")
both("a type change dressed as an update",
     op("field.update", {"tableId": 938, "fieldId": 7012}, {"type": "number"}),
     [op("field.update", {"tableId": 938, "fieldId": 7012}, {"type": "number"})], "may not change")
both("a delete (travels alone, and is switched off here)",
     op("field.delete", {"tableId": 938, "fieldId": 7012}),
     [op("field.delete", {"tableId": 938, "fieldId": 7012})], "high-risk")
both("a page that already exists, created again",
     op("page.create", {"pageId": "x_old"}, page("938", "field_7012")),
     [op("page.create", {"pageId": "x_old"}, page("$tableText:tools", "$field:tools.Tool"))], "already exists")
both("a page naming a field hidden from this role",
     op("page.create", {"pageId": "x_new"}, page("938", "field_7013")),
     [op("page.create", {"pageId": "x_new"}, page("938", "field_7013"))], "field_7013")
both("a setting only a person may change",
     op("field_meta.save", {"tableId": 938, "fieldId": 7012}, {"roleAccess": {"driver": "edit"}}),
     [op("field_meta.save", {"tableId": "$table:tools", "fieldId": "$field:tools.Serial"},
         {"roleAccess": {"driver": "edit"}})], "may not change")
why = refused({"ops": [TOOLS, op("row.update", {"tableId": "$table:tools", "rowId": 1}, {"Tool": "x"})]})
check("C a kind that may not point at an earlier step (row.update) is refused", why and "cannot point" in why, why)
why = refused({"ops": [TOOLS, op("automation.create", {"automation": "new"},
                                 {"service": {"table_id": "$table:tools"}})]})
check("C automations are not part of a package", why and "cannot point" in why, why)
why = refused({"ops": [TOOLS, dict(op("field.create", {"tableId": "$table:tools"}, {"name": "A", "type": "text"}),
                                   endpoint="/api/raw/tables/{table_id}")]})
check("C a step naming a route that is not on the list is refused as ever", why and "allowlist" in why, why)
why = refused({"ops": [TOOLS, op("field.create", {"tableId": "$table:tools"},
                                 {"name": "A", "type": "text"})] * 30})
check("C the ceiling on the number of steps holds", why and "ceiling" in why, why)
virtual, missing = P.virtualise(APP, P.build_plan(APP))
check("C every virtual id is far above any real id, and nothing is left unnamed",
      not missing and virtual[2]["target"]["tableId"] > P.VBASE and "$" not in repr(virtual), missing)

# ════════════════════════════════════════════════════════════════
# D. resolving while applying
# ════════════════════════════════════════════════════════════════
FIELDS = {(501, "tool"): 9001, (501, "serial"): 9002, (502, "loan"): 9003, (502, "tool"): 9004, (502, "since"): 9005}
fid = lambda t, n: FIELDS.get((t, n.strip().lower()))                   # noqa: E731
ops, pending = P.resolve_ops(norm["ops"], {}, fid)
check("D1 nothing known yet: every step that names something is pending", pending == [2, 3, 4, 5, 6, 7], pending)
ops, pending = P.resolve_ops(norm["ops"], {"tools": 501}, fid)
check("D2 one table known: its steps carry the real id, the others wait",
      ops[2]["target"]["tableId"] == 501 and ops[6]["target"]["tableId"] == 501 and 3 in pending and 2 not in pending,
      pending)
ops, pending = P.resolve_ops(norm["ops"], {"tools": 501, "loans": 502, "laser": 7}, fid)
check("D3 everything known: no name is left, link and record point at real ids",
      not pending and ops[3]["payload"]["link_row_table_id"] == 501 and ops[7]["payload"]["Tool"] == [7]
      and ops[7]["target"]["tableId"] == 502, ops[7])
ops, pending = P.resolve_ops([TOOLS, F_SERIAL, op("field_meta.save",
                             {"tableId": "$table:tools", "fieldId": "$fieldId:tools.Serial"}, {"unique": True}),
                              op("page.create", {"pageId": "x_tools"}, page("$tableText:tools", "$field:tools.Serial"))],
                             {"tools": 501}, fid)
check("D4 a field is found by its name: $fieldId -> number, $field -> field_<id>",
      ops[2]["target"]["fieldId"] == 9002 and "field_9002" in repr(ops[3]["payload"]) and not pending, pending)
ops, pending = P.resolve_ops(norm["ops"], {"laser": 7}, fid)
check("D5 a name bound to the wrong kind of thing is not followed", ops[2]["target"]["tableId"] == "$table:tools")
stored = dict(norm, ops=ops, template=norm["ops"])
check("D6 pristine() gives the names back and drops the template",
      P.pristine(stored)["ops"] == norm["ops"] and "template" not in P.pristine(stored))
check("D7 a resolved proposal is still known as a package", P.is_package(stored))

# ════════════════════════════════════════════════════════════════
# E. taking a part out
# ════════════════════════════════════════════════════════════════
check("E1 the table other steps build on cannot go", P.dependents_of(APP, 0) != [])
check("E2 a field nothing later names can go", P.dependents_of([TOOLS, F_SERIAL], 1) == [])
check("E3 a field a page names cannot go",
      P.dependents_of([TOOLS, F_SERIAL, op("page.create", {"pageId": "x_tools"},
                                           page("$tableText:tools", "$field:tools.Serial"))], 1) != [])
check("E4 the last example record can go", P.dependents_of(APP, 7) == [])
check("E5 a record a later record links to cannot go", P.dependents_of(APP, 6) != [])
MENU = op("sidebar.save", {"menu": "draft"}, {"sections": [{"id": "s", "label": "Yard", "subs": [{"id": "x_tools", "label": "Tools"}]}]})
PAGE = op("page.create", {"pageId": "x_tools"}, page("$tableText:tools", "$field:tools.Tool"))
check("E6 a page the menu step lists cannot go; the menu step can",
      P.dependents_of([TOOLS, PAGE, MENU], 1) != [] and P.dependents_of([TOOLS, PAGE, MENU], 2) == [])

# ════════════════════════════════════════════════════════════════
# F. example records without a widget: ONLY into the proposal's own new table
# ════════════════════════════════════════════════════════════════
from backend import ai_proposals as _AP, provenance as _PV, tenant_settings as _TS  # noqa: E402
ADD, DEL, BULK = [("allowAddRow", "allowAdd")], [("allowDelete", None)], [("allowBulkEdit", None)]
ME = {"tenant_id": "t1", "session": {"login": "ann@x"}}
_state = {"status": "applying", "by": "ann@x", "pid": "prp_1", "design": True}
_AP.get = lambda tenant, pid: ({"status": _state["status"], "status_by": _state["by"]}
                               if (tenant, pid) == ("t1", "prp_1") else None)
_AP._stored = lambda tenant, pid: ((_state["status"], {"template": [TOOLS, F_SERIAL]}, {"bindings": {"tools": 501}})
                                   if (tenant, pid) == ("t1", "prp_1") else None)
_PV.get_provenance = lambda: {"proposalId": _state["pid"]} if _state["pid"] else {}
_TS.can_edit_schema = lambda cur: _state["design"]
check("F1 while applying, the applier adds and deletes records in the table the proposal made",
      P.own_new_table(ME, 501, ADD) and P.own_new_table(ME, 501, DEL))
check("F2 ... in NO other table", not P.own_new_table(ME, 938, ADD))
check("F3 ... and no other operation", not P.own_new_table(ME, 501, BULK))
check("F4 somebody else's session is not let in", not P.own_new_table({"tenant_id": "t1", "session": {"login": "bob@x"}}, 501, ADD))
check("F5 another workspace is not let in", not P.own_new_table({"tenant_id": "t2", "session": {"login": "ann@x"}}, 501, ADD))
_state["pid"] = None
check("F6 a request that names no proposal is not let in", not P.own_new_table(ME, 501, ADD))
_state.update(pid="prp_1", design=False)
check("F7 a person who may not edit the structure is not let in", not P.own_new_table(ME, 501, ADD))
_state.update(design=True, status="applied")
check("F8 after applying: delete (Undo) yes, add no", P.own_new_table(ME, 501, DEL) and not P.own_new_table(ME, 501, ADD))
_state["status"] = "proposed"
check("F9 a proposal that only waits opens nothing", not P.own_new_table(ME, 501, ADD) and not P.own_new_table(ME, 501, DEL))

print("\n-- G. a step without a route; a menu stored with the server's own keys --")
_g = P.fill_routes({"ops": [{"kind": "row.create"}, {"kind": "row.update", "method": "patch"},
                            {"kind": "automation.node"}, {"kind": "field.create", "endpoint": "/x"},
                            {"kind": "table.create", "method": "DELETE"}, {"kind": "nope"}, "junk"]})["ops"]
check("G1 row.create without a route gets the single-row route",
      (_g[0]["method"], _g[0]["endpoint"]) == ("POST", "/api/baserow/tables/{table_id}/rows"))
check("G2 a method alone picks the route of that method",
      _g[1]["endpoint"] == "/api/baserow/tables/{table_id}/data/{row_id}" and _g[1]["method"] == "PATCH")
check("G3 an automation step is never guessed", "endpoint" not in _g[2])
check("G4 a step that names an endpoint is left as sent", _g[3] == {"kind": "field.create", "endpoint": "/x"})
check("G5 a method the kind does not have fills nothing", "endpoint" not in _g[4])
check("G6 an unknown kind and a non-object pass through untouched", _g[5] == {"kind": "nope"} and _g[6] == "junk")
from backend import router_ai_package as _RP, builder_schema as _BS
_menu = {"ops": [{"kind": "sidebar.save", "method": "POST", "endpoint": "/api/sidebar/config/full",
                  "target": {"scope": "menu"},
                  "payload": {"sections": [{"id": "s1", "label": "Yard", "system": True}, {"id": "s2", "label": "X"}]}}]}
_sent = _RP._as_sent(_menu)
check("G7 the stored menu carries a server key the contract refuses",
      any("internal key" in e for e in _BS.validate_strict("sidebar_config", _menu["ops"][0]["payload"])["errors"]))
check("G8 judged at apply, that key is cut first: no refusal",
      not _BS.validate_strict("sidebar_config", _sent["ops"][0]["payload"])["errors"])
check("G9 the stored proposal itself is not changed", _menu["ops"][0]["payload"]["sections"][0].get("system") is True)

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("OK")
