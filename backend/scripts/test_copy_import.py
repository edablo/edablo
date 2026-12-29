#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 stage 3 -- putting a copy back, on a small made-up company and a fake Baserow.

  A. a damaged, incomplete, newer or foreign file is refused before anything changes
  B. tables, options, links, formulas in need of each other, rows, files, people
  C. every number in pages, per-table files, menu, access and row rules is a new one;
     unknown ones are in the report and do not stay in the files
  D. it only adds: a page and a table of the same name stay as they were
  E. a failure at EVERY single step leaves nothing behind; undo too
  F. the routes: owner only, not with a token
  G. (real Postgres, EDABLO_TEST_PG_DSN, a THROWAWAY database as in test_copy_package.py)
     parts, another company's upload, the process: no backup = nothing uploaded, a failure
     is undone, a dead process is undone by the sweep, the file is gone afterwards
"""
import copy
import hashlib
import io
import itertools
import json
import os
import sys
import tempfile
import zipfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import copy_import as ci  # noqa: E402
from backend import personal_tokens as pt  # noqa: E402
from backend import router_copy_uploads as ru  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def refused(fn, exc=ci.CopyError):
    try:
        fn()
    except exc:
        return True
    return False


def fld(i, name, kind, primary=False, options=(), **params):
    return {"id": i, "name": name, "kind": kind, "primary": primary, "params": params,
            "options": [{"id": o, "value": v, "color": "blue", "order": n} for n, (o, v) in enumerate(options)]}


TABLES = [
    {"id": 10, "database_id": 1, "name": "Orders", "fields": [
        fld(101, "Label", "formula", True, formula="concat(field('Total'),'x')"),      # needs a later one
        fld(102, "Total", "formula", formula="field('Price')*2"),
        fld(103, "Price", "number", number_decimal_places=2),
        fld(104, "Stage", "singleselect", options=((901, "New"), (902, "Done"))),
        fld(105, "Client", "linkrow", link_row_table_id=11, link_row_related_field_id=113),
        fld(106, "Papers", "file"), fld(107, "Who", "multiplecollaborators"),
        fld(108, "No", "autonumber"), fld(109, "Secret", "password"),
        fld(110, "Parent", "linkrow", link_row_table_id=10, link_row_related_field_id=None),
        fld(115, "Gone", "linkrow", link_row_table_id=77, link_row_related_field_id=None),
        fld(116, "City", "lookup", through_field_id=105, target_field_id=112)]},
    {"id": 11, "database_id": 1, "name": "Clients", "fields": [
        fld(111, "Name", "text", True), fld(112, "City", "text"),
        fld(113, "Their orders", "linkrow", link_row_table_id=10, link_row_related_field_id=105)]},
]
ROWS = {
    10: [{"id": 1, "fields": {"field_103": "1.50", "field_104": 902, "field_105": [7, 8], "field_106": [{"name": "a.pdf", "visible_name": "A.pdf"}],
                              "field_107": [5, 6], "field_108": 41, "field_110": []}},
         {"id": 2, "fields": {"field_103": None, "field_104": None, "field_105": [], "field_106": [{"name": "far.pdf"}], "field_107": [],
                              "field_108": 42, "field_110": [1]}}],
    11: [{"id": 7, "fields": {"field_111": "Ann", "field_112": "Opole", "field_113": [1]}},
         {"id": 8, "fields": {"field_111": "Bob", "field_112": None, "field_113": [1]}}],
}
PAGE = {"_rev": 4, "pageId": "home", "widgets": [
    {"id": "w1", "type": "table", "tableId": "10", "config": {"columns": ["field_103", "field_104"], "linkRowTableId": 11,
     "filters": [{"field": "field_104", "value": 902}, {"field": "field_103", "value": 902}],
     "byField": {"field_105": {"w": 1}}, "open": "/page_b", "home": {"size": "home"},
     "go": {"detailPageId": "home", "url": "/home?view=1", "far": "https://x.pl/panel/home/r/1", "text": "go home", "other": "/homely"}, "pic": {"fileName": "a.pdf"}, "ghost": {"tableId": 999, "field": "field_888"}}}]}
SIDEBAR = {"accentColor": "#123456", "sections": [
    {"id": "s1", "label": "Work", "system": False, "subs": [{"id": "home", "label": "Home"}, {"id": "page_b", "label": "B"}]},
    {"id": "sys", "label": "Workspace", "system": True, "subs": [{"id": "x"}]}]}


def package(extra=None, drop=(), manifest=None, spoil=None):
    files = {"schema.json": {"tables": TABLES},
             "data/people.json": [{"id": 5, "name": "Ann", "email": "ann@example.org"}, {"id": 6, "name": "Eve", "email": "eve@example.org"}],
             "data/comments.json": [{"id": 3, "table_id": 10, "row_id": 1, "author": "ann@example.org", "body": "hi", "created_at": "2026-01-01"}],
             "files/a.pdf": b"PDF",
             "interfaces/draft/page_configs/home.json": PAGE, "interfaces/live/page_configs/home.json": {"old": 1},
             "interfaces/live/page_configs/page_b.json": {"pageId": "page_b", "widgets": []},
             "interfaces/draft/sidebar_config/full_config.json": SIDEBAR,
             "interfaces/draft/record_layouts/10.json": {"tableId": 10, "fields": ["field_105"]},
             "interfaces/raw_views/11.json": {"views": [{"sort": "field_112"}]},
             "settings/settings.json": {"roles": {"role1": {"label": "Office", "active": True}}},
             "settings/table_access.json": {"version": 1, "tables": {"10": ["role1"]}},
             "settings/row_scope.json": {"version": 1, "tables": {"10": {"role1": {"field": "field_104", "value": 901}}},
                                           "identity": {"tableId": 11, "emailField": "field_112"}},
             "settings/users.json": [{"email": "ann@example.org", "active": True}, {"email": "new@example.org", "active": True}],
             "settings/notification_rules.json": []}
    for t in TABLES:
        files["data/%d.jsonl" % t["id"]] = "\n".join(json.dumps(r) for r in ROWS[t["id"]]).encode()
    files.update(extra or {})
    buf, sums = io.BytesIO(), {}
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in files.items():
            raw = d if isinstance(d, bytes) else json.dumps(d).encode()
            sums[n] = {"sha256": hashlib.sha256(raw).hexdigest()}
            if n not in drop:
                z.writestr(n, raw + (b" " if n == spoil else b""))
        z.writestr("manifest.json", json.dumps({
            "format": ci.FORMAT, "tenant": "old", "snapshot_at": "2026-12-01T10:00:00", "interfaces_included": True, "files": sums,
            "attachments": {"missing": [], "pictures": ["a.pdf"]}, "webhooks_removed": [],
            "tables": [{"id": t["id"], "name": t["name"], "rows": len(ROWS[t["id"]]), "file": "data/%d" % t["id"]} for t in TABLES],
            **(manifest or {})}))
    buf.seek(0)
    return buf


class Boom(Exception):
    pass


class Fake:
    """A Baserow with the rules the engine relies on, and a fuse."""
    BATCH = 2

    class Refused(Exception):
        pass

    def __init__(self, root, fuse=None):
        self.root, self.left = root, fuse
        self.ids = itertools.count(5000)
        self.t = {400: {"name": "Orders", "fields": {}, "rows": {}}}
        self.access, self.scope, self.roles, self.comments, self.rules, self.refuse = {}, {}, "own", [], [], None
        self.map = None
        self.side, self.look, self.calls, self.down = [{"id": "mine"}], {}, 0, False

    def __getattribute__(self, name):
        got = object.__getattribute__(self, name)
        if name.startswith("_") or not callable(got) or name in ("Refused",):
            return got

        def call(*a, **k):
            if not self.down:
                self.calls += 1
                if self.left is not None:
                    self.left -= 1
                    if self.left < 0:
                        self.down = True          # the network is back for the undo
                        raise Boom(name)
            return got(*a, **k)
        return call

    def table_names(self): return {t["name"].casefold() for t in self.t.values()}
    def max_table_id(self): return max(self.t)
    def list_tables(self): return [{"id": i, "name": t["name"]} for i, t in self.t.items()]

    def create_table(self, name, primary):
        i, f = next(self.ids), next(self.ids)
        self.t[i] = {"name": name, "fields": {f: {"id": f, "name": primary, "type": "text"}}, "rows": {}}
        return i, f

    def restrict_table(self, t): self.access[t] = ["owner"]

    def delete_table(self, t):
        self.t.pop(t, None)
        self.access.pop(t, None)
        self.scope.pop(t, None)

    def _ok(self, t, body):
        import re
        for n in re.findall(r"field\('([^']+)'\)", body.get("formula", "")):
            if n not in [f["name"] for f in self.t[t]["fields"].values()]:
                raise self.Refused("unknown field " + n)

    def create_field(self, t, body):
        self._ok(t, body)
        i = next(self.ids)
        f = self.t[t]["fields"][i] = {"id": i, **copy.deepcopy(body)}
        if "select_options" in f:
            f["select_options"] = [{"id": next(self.ids), **o} for o in f["select_options"]]
        if f["type"] == "link_row" and body.get("has_related_field"):
            r = next(self.ids)
            self.t[body["link_row_table_id"]]["fields"][r] = {"id": r, "name": "auto", "type": "link_row"}
            f["link_row_related_field_id"] = r
        return f

    def update_field(self, t, i, body):
        self._ok(t, body)
        self.t[t]["fields"][i].update(body)
        return self.t[t]["fields"][i]

    def create_rows(self, t, items):
        if self.refuse and any(self.refuse(x) for x in items):
            raise self.Refused("value")
        out = []
        for x in items:
            for k in x:
                assert int(k[6:]) in self.t[t]["fields"], k
            i = next(self.ids)
            self.t[t]["rows"][i] = dict(x)
            out.append(i)
        return out

    def update_rows(self, t, items):
        if self.refuse and any(self.refuse(x) for x in items):
            raise self.Refused("value")
        for x in items:
            self.t[t]["rows"][x["id"]].update({k: v for k, v in x.items() if k != "id"})

    def upload(self, name, f): return "up-" + hashlib.sha256(f.read()).hexdigest()[:6]
    def people(self): return [(71, "ANN@example.org")]
    def logins(self): return ["ann@example.org"]
    def new_page_id(self): return "x_%d" % next(self.ids)

    def add_sections(self, root, s, look):
        self.side = self.side + s
        self.look = {"accentColor": look.get("accentColor")}
        return ["accentColor"]

    def remove_sections(self, root, ids, look):
        self.side = [s for s in self.side if s["id"] not in ids]
        self.look = {}

    def adopt_roles(self, theirs, j, save):
        if self.roles == "foreign":
            return False
        j["rolesBefore"] = self.roles
        save(j)
        self.roles = "copy"
        return True

    def restore_roles(self, b): self.roles = b
    def adopt_people_table(self, t, field, j, save):
        j["peopleSet"] = t
        save(j)
        self.map = [t, field]

    def forget_people_table(self, t): self.map = None
    role_people, boundary = False, False

    def adopt_boundary(self, j, save):
        if self.role_people:
            return False
        j["boundarySet"] = True
        save(j)
        self.boundary = True
        return True

    def forget_boundary(self): self.boundary = False
    def set_table_roles(self, t, r): self.access[t] = r
    def set_row_rule(self, t, role, tree): self.scope.setdefault(t, {})[role] = tree
    def add_comments(self, rows): self.comments += rows
    def add_rules(self, rules): self.rules += rules

    def remove_rows_of(self, tables):
        self.comments = [c for c in self.comments if c["table_id"] not in tables]


def tree(root):
    return {os.path.relpath(os.path.join(d, f), root): open(os.path.join(d, f)).read()
            for d, _, fs in os.walk(root) for f in fs}


def company():
    root = tempfile.mkdtemp(prefix="t2436i-")
    os.makedirs(os.path.join(root, "draft/page_configs"))
    with open(os.path.join(root, "draft/page_configs/home.json"), "w") as f:
        f.write('{"mine": 1}')
    return root


def state(ops):
    return json.dumps([ops.boundary, ops.t, ops.access, ops.scope, ops.roles, ops.comments, ops.rules, ops.side, ops.look, ops.map], sort_keys=True)


def go(root, ops, pkg=None, journal=None, saved=None):
    j = {} if journal is None else journal
    return ci.Importer(ci.Package(pkg or package()), ops, root, j, label="2026-12-01",
                       save=lambda x: saved is None or saved.append(json.loads(json.dumps(x))),
                       attachment=lambda n: io.BytesIO(b"FAR") if n == "far.pdf" else None).run()


# ── A ────────────────────────────────────────────────────────────────────────
check("a good copy passes the check", ci.Package(package()).verify() is None)
check("a changed file is refused", refused(lambda: ci.Package(package(spoil="data/10.jsonl")).verify()))
check("a missing file is refused", refused(lambda: ci.Package(package(drop=("files/a.pdf",))).verify()))
check("a newer format is refused", refused(lambda: ci.Package(package(manifest={"format": ci.FORMAT + 1}))))
check("a stranger's zip is refused", refused(lambda: ci.Package(io.BytesIO(b"PK nonsense"))))
check("a table without rows file in the manifest is refused", refused(lambda: ci.Package(package(manifest={"tables": []}))))
pv = ci.Package(package()).preview()
check("the preview counts", (pv["tables"], pv["rows"], pv["pages"], pv["attachments"], pv["attachments_missing"]) == (2, 4, 2, 2, ["far.pdf"]), pv)

# ── B ────────────────────────────────────────────────────────────────────────
root, before = company(), None
before = tree(root)
ops = Fake(root)
clean, j = state(ops), {}
rep = go(root, ops, journal=j)
orders, clients = j["tables"]
F = {f["name"]: f for f in ops.t[orders]["fields"].values()}
C = {f["name"]: f for f in ops.t[clients]["fields"].values()}
notes = {(n["what"], n["where"]) for n in rep["notes"]}
kinds = {n["what"] for n in rep["notes"]}
check("counts in the report", (rep["tables"], rep["rows"], rep["pages"], rep["attachments"]) == (2, 4, 2, 2), rep)
check("D: a table of the same name gets the date", ops.t[orders]["name"] == "Orders (2026-12-01)" and ops.t[400]["rows"] == {})
check("formulas in need of each other, also as the first field", F["Label"]["type"] == "formula" and F["Total"]["type"] == "formula")
check("a lookup through the new link", F["City"]["through_field_id"] == F["Client"]["id"] and F["City"]["target_field_id"] == C["City"]["id"])
check("the far side of a link has its name", "Their orders" in C and "auto" not in C)
r1, r2 = ops.t[orders]["rows"].values()
col = lambda n: "field_%d" % F[n]["id"]  # noqa: E731
ann, bob = ops.t[clients]["rows"]
check("links by new row numbers", r1[col("Client")] == [ann, bob] and r2[col("Parent")] == [list(ops.t[orders]["rows"])[0]])
check("options by new numbers", r1[col("Stage")] == F["Stage"]["select_options"][1]["id"])
check("price exact", r1[col("Price")] == "1.50")
check("files from the copy and beside it", r1[col("Papers")][0]["visible_name"] == "A.pdf" and r2[col("Papers")][0]["name"].startswith("up-"))
check("a person by e-mail, a stranger in the report", r1[col("Who")] == [{"id": 71}] and "people_unknown" in kinds)
check("numbers of the old autonumber stay", r1[col("No")] == 41 and "autonumber_now_number" in kinds)
check("what is not carried is named", {"password_empty", "link_outside", "settings_kept"} <= kinds and ("invite", "new@example.org") in notes
      and ("invite", "ann@example.org") not in notes, notes)

# ── C ────────────────────────────────────────────────────────────────────────
after = tree(root)
new_page = [p for p in j["files"] if "page_configs/x_" in p][0]
page = json.loads(after[new_page])
cfg = page["widgets"][0]["config"]
check("page: table as text stays text", page["widgets"][0]["tableId"] == str(orders) and cfg["linkRowTableId"] == clients)
check("page: fields in lists and keys", cfg["columns"] == [col("Price"), col("Stage")] and list(cfg["byField"]) == [col("Client")])
check("page: an option only next to its select field", cfg["filters"][0]["value"] == F["Stage"]["select_options"][1]["id"]
      and cfg["filters"][1]["value"] == 902)
check("page: an unknown table does not point at a stranger's", cfg["ghost"]["tableId"] == 0 and "unknown_table" in kinds and "unknown_field" in kinds)
check("page: a page named with a common word is renamed only where a page is meant", cfg["home"] == {"size": "home"}
      and cfg["go"] == {"detailPageId": page["pageId"], "url": "/%s?view=1" % page["pageId"],
                        "far": "https://x.pl/panel/%s/r/1" % page["pageId"], "text": "go home", "other": "/homely"}, cfg.get("go"))
check("page: the picture under its new name", cfg["pic"]["fileName"].startswith("up-"))
check("page: draft, new id, no old revision", page["pageId"] == os.path.basename(new_page)[:-5] and "_rev" not in page)
check("D: the page that was here is untouched", after["draft/page_configs/home.json"] == before["draft/page_configs/home.json"])
lay = json.loads(after["draft/record_layouts/%d.json" % orders])
check("record layout under the new table", lay == {"tableId": orders, "fields": [col("Client")]})
check("saved views under the new table", json.loads(after["raw_views/%d.json" % clients])["views"][0]["sort"] == "field_%d" % C["City"]["id"])
check("menu: added below, system left out, new page ids", [s["id"] for s in ops.side][0] == "mine" and len(ops.side) == 2
      and ops.side[1]["subs"][0]["id"] == page["pageId"] and ops.side[1]["subs"][1]["id"] == "page_b")
check("access and row rules", ops.access[orders] == ["role1"] and ops.access[clients] == []
      and ops.scope[orders]["role1"] == {"field": col("Stage"), "value": F["Stage"]["select_options"][0]["id"]})
check("the people table", ops.map == [clients, "field_%d" % C["City"]["id"]], ops.map)
check("a comment on the new record", ops.comments[0]["row_id"] == list(ops.t[orders]["rows"])[0])
text = json.dumps([after[p] for p in j["files"]])
check("no old field number is left outside the report", not [n for n in range(100, 117) if '"field_%d"' % n in text])
ids = ci.Ids()
ids.fields, ids.links, ids.rows = {105: 205}, {105: 11}, {11: {34: 31}}
gone = set()
out = ids.rewrite({"conditions": [{"field": "field_105", "operator": "link_row_has", "value": '[{"id": 34, "label": "Acme"}]'},
                                  {"field": "field_105", "operator": "link_row_contains", "value": "34"},
                                  {"field": "field_105", "operator": "link_row_has", "value": "{{currentUser}}"},
                                  {"field": "Client", "operator": "link_row_has_not", "value": [34, 99]}]}, gone, {"Client": 11})
check("picked records of a link condition get their new numbers",
      [c["value"] for c in out["conditions"]] == ['[{"id": 31, "label": "Acme"}]', "34", "{{currentUser}}", [31, 0]]
      and gone == {("record", 99)}, (out, gone))
first = ROWS[11][0]["id"]
for picked, set_ in ((first, True), (999999, False)):
    rule = {"field": "field_105", "operator": "link_row_has", "value": json.dumps([{"id": picked}])}
    there, jj = Fake(company()), {}
    rr = go(company(), there, journal=jj, pkg=package(extra={"settings/row_scope.json": {
        "version": 1, "tables": {"10": {"role1": rule}}}}))
    o, c = jj["tables"]
    if set_:
        check("a row rule follows the record it picked", json.loads(there.scope[o]["role1"]["value"])
              == [{"id": list(there.t[c]["rows"])[0]}] and there.access[o] == ["role1"], (there.scope, there.access))
    else:
        check("a row rule with a record that did not come is not set, the table stays for owners",
              o not in there.scope and there.access[o] == ["owner"]
              and ("rule_record_missing", "%s / role1" % TABLES[0]["name"]) in {(n["what"], n["where"]) for n in rr["notes"]},
              (there.scope, there.access, rr["notes"]))
rollup = {"kind": "lookup", "linkFieldId": "field_105", "targetFieldId": "field_112", "fieldId": "field_102", "name": "Cities",
          "filter": {"logicalOperator": "and", "conditions": [
              {"type": "group", "logicalOperator": "or", "conditions": [{"field": "field_111", "operator": "contains", "value": "field_888"}]}]}}
deep = {"logicalOperator": "and", "conditions": [{"type": "group", "conditions": [{"field": "field_888", "operator": "empty"}]}]}
entries = [{**rollup, "rollupId": "cr_good"}, {**rollup, "rollupId": "cr_target", "targetFieldId": "field_888"},
           {**rollup, "rollupId": "cr_link", "linkFieldId": "field_888"}, {**rollup, "rollupId": "cr_own", "fieldId": "field_888"},
           {**rollup, "rollupId": "cr_filter", "filter": deep},
           {**rollup, "rollupId": "cr_sort", "kind": "rollup", "agg": "join", "separator": ", ", "sort": [{"fieldId": "field_888", "dir": "asc"}]},
           {**rollup, "rollupId": "cr_count", "kind": "count", "targetFieldId": "field_888"}, "not an entry"]
withr, jr = Fake(company()), {}
rep = go(withr.root, withr, package({"interfaces/conditional_rollups/10.json": {"_v": 1, "tableId": 10, "rollups": entries}}), jr)
names = {f["name"]: "field_%d" % i for t in jr["tables"] for i, f in withr.t[t]["fields"].items() if (t, f["name"]) != (jr["tables"][0], "City")}
got = json.loads(tree(withr.root)["conditional_rollups/%d.json" % jr["tables"][0]])
check("conditional lookups: only the entries whose fields came with the copy",
      [r.get("rollupId") if isinstance(r, dict) else r for r in got["rollups"]] == ["cr_good", "cr_count"], got)
good, count = got["rollups"][0], [r for r in got["rollups"] if isinstance(r, dict)][-1]
check("... with the new numbers everywhere", (good["linkFieldId"], good["targetFieldId"], good["fieldId"]) == (names["Client"], names["City"], names["Total"])
      and good["filter"]["conditions"][0]["conditions"][0]["field"] == names["Name"] and got["tableId"] == jr["tables"][0], got)
check("... a count keeps no field to show", count["targetFieldId"] is None and count["linkFieldId"] == names["Client"], count)
check("... and the rest is in the report", any(n["what"] == "unknown_field" and "Orders" in n["where"] for n in rep["notes"]), rep["notes"])
other = Fake(company())
other.roles = "foreign"
go(other.root, other)
check("other roles here: the tables stay closed", set(map(str, other.access.values())) == {"['owner']"})
check("undo: as before", ci.undo(j, ops, root) == [] and state(ops) == clean and tree(root) == before)
check("undo twice is harmless", ci.undo(j, ops, root) == [] and state(ops) == clean)
bad = Fake(company())
bad.refuse = lambda x: "1.50" in x.values()
rep = go(bad.root, bad)
check("a value Baserow refuses is named, the rest of the row stays", any(n["what"] == "value_refused" and n["where"].endswith("#1") for n in rep["notes"])
      and rep["rows"] == 4)

# T2680: the switch "What a role sees"
on = {"settings/widget_boundary.json": {"version": 1, "panel": True}}
check("boundary: a copy without the switch leaves it", ops.boundary is False and "boundary_on" not in kinds)
for people, want, note in ((False, True, "boundary_on"), (True, False, "boundary_off")):
    there, jj, place = None, {}, company()
    there = Fake(place)
    there.role_people = people
    was = state(there)
    said = {n["what"] for n in go(place, there, journal=jj, pkg=package(extra=on))["notes"]}
    check("boundary: %s when role users %s here" % (note, "are" if people else "are not"),
          there.boundary is want and note in said, said)
    ci.undo(jj, there, place)
    check("boundary: undo (%s)" % note, state(there) == was)

from backend import copy_import_ops as cio2, tenant_users as tu2, widget_boundary as wb  # noqa: E402
real = tu2.list_tenant_users, wb.panel_enforced, wb.set_panel
stored = []
wb.panel_enforced, wb.set_panel = lambda t: False, lambda t, v: stored.append((t, v))
me = cio2.ImportOps.__new__(cio2.ImportOps)
me.tenant = "acme"
owner = {"active": True, "roles": ["owner"], "designer": False}
for users, want, label in (([owner, {"active": False, "roles": ["role1"]}], True, "only owners and closed accounts"),
                           ([owner, {"active": True, "roles": ["role1"]}], False, "a role user"),
                           ([], False, "accounts that cannot be read")):
    tu2.list_tenant_users = lambda t, users=users: users
    stored.clear()
    check("boundary: " + label, me.adopt_boundary({}, lambda j: None) is want and bool(stored) is want, stored)
tu2.list_tenant_users, wb.panel_enforced, wb.set_panel = real

# ── E ────────────────────────────────────────────────────────────────────────
probe = Fake(company())
go(probe.root, probe)
dirty = []
for fuse in range(probe.calls):
    root = company()
    before, ops, saved = tree(root), Fake(root, fuse), []
    clean = state(ops)
    try:
        go(root, ops, saved=saved)
        dirty.append("no failure at %d" % fuse)
    except Boom as e:
        # only what was SAVED: the process may be dead
        left = ci.undo(saved[-1] if saved else {}, ops, root)
        if left or state(ops) != clean or tree(root) != before:
            dirty.append("%d %s %s" % (fuse, e, left))
check("a failure at each of %d steps leaves nothing" % probe.calls, probe.calls > 30 and not dirty, dirty[:5])

# ── F ────────────────────────────────────────────────────────────────────────
def who(role):
    return {"tenant_id": "t", "session": {"login": "a@example.org"}, "user": {"role": role, "roles": [role], "designer": True}}


calls = {
    "latest": lambda c: ru.latest(current=c), "begin": lambda c: ru.begin(ru.BeginRequest(size=1), current=c),
    "check": lambda c: ru.check(1, ru.BeginRequest(size=1), current=c), "recheck": lambda c: ru.recheck(1, current=c), "start": lambda c: ru.start(1, ru.StartRequest(), current=c),
    "undo": lambda c: ru.undo(1, current=c), "cancel": lambda c: ru.cancel(1, current=c)}


async def _part(c):
    return await ru.part(1, None, 0, None, current=c)


def run_part(c):
    import asyncio
    return asyncio.run(_part(c))


calls["part"] = run_part
check("every route is in this test", {r.endpoint.__name__ for r in ru.router.routes} == set(calls))
for n, fn in calls.items():
    try:
        fn(who("role1"))
        ok = False
    except HTTPException as e:
        ok = e.status_code == 403
    check("not an owner: 403 at %s" % n, ok)
for r in ru.router.routes:
    path = r.path.replace("{upload_id}", "1")
    open_to = [s for s in pt.SCOPES for m in r.methods if pt.path_allowed(m, path, s)]
    check("no token reaches %s %s" % (sorted(r.methods), path), not open_to, open_to)

# The calls to Baserow and the panel are played by Fake here, so a name that does not exist
# would be noticed only by a customer: every name those modules import must be there.
import ast  # noqa: E402
import importlib  # noqa: E402

nowhere = []
for mod in ("copy_import", "copy_import_ops", "copy_import_job", "copy_job", "copy_package", "copy_daily"):
    with open(os.path.join(_ROOT, "backend", mod + ".py"), encoding="utf-8") as fh:
        for node in ast.walk(ast.parse(fh.read())):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                home = importlib.import_module("backend" + ("." + node.module if node.module else ""))
                for a in node.names:
                    if not hasattr(home, a.name) and (node.module or not os.path.exists(
                            os.path.join(_ROOT, "backend", a.name + ".py"))):
                        nowhere.append("%s: %s.%s" % (mod, node.module, a.name))
check("every name the copy modules import exists", not nowhere, nowhere)

# ── G ────────────────────────────────────────────────────────────────────────
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if DSN:
    import psycopg2

    from backend import audit, copy_import_job as job, copy_store as store
    store._conn = lambda: psycopg2.connect(DSN)
    with store._conn() as c, c.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel; DROP TABLE IF EXISTS panel.copy_uploads")
    os.environ["EDABLO_COPIES_DIR"] = tempfile.mkdtemp(prefix="t2436c-")
    place = os.environ["EDABLO_COPIES_DIR"]
    store.copies_dir, store.SPARE_BYTES = (lambda: place), 0
    spawned, logged = [], []
    job._spawn = spawned.append
    audit.log_change = lambda action, t, r, ch, current=None, **k: logged.append((ch["result"], current["tenant_id"]))
    raw = package().getvalue()
    os.environ["PANEL_ENV"] = "live"

    def send(tenant="acme", root=None):
        u = job.begin(tenant, "a@example.org", root or company(), len(raw) + 500)
        for at in range(0, len(raw), 1000):
            job.put_part(tenant, u, at, raw[at:at + 1000])
        job.put_part(tenant, u, 0, raw[:1000])          # sent twice after a broken answer
        return u

    def put_rest(u, data=raw):
        job.put_part("acme", u, 0, data)
    u = job.begin("acme", "a@example.org", company(), 100)
    check("a part beyond the announced size", refused(lambda: put_rest(u, b"x" * 101), ValueError))
    check("a part after a gap", refused(lambda: job.put_part("acme", u, 50, b"x"), ValueError))
    check("another company does not reach it", all(refused(f, LookupError) for f in (
        lambda: job.put_part("other", u, 0, b"x"), lambda: job.check("other", u, 1), lambda: job.cancel("other", u),
        lambda: job.undo("other", u), lambda: job.start("other", u, True, True))) and job.latest("other") is None)
    check("the folder is closed to others", os.stat(job.folder(u)).st_mode & 0o77 == 0)
    root = company()
    before = tree(root)
    u2 = send(root=root)
    check("a new upload replaces an unfinished one, its file goes", not os.path.exists(job.folder(u)))
    check("a short file is refused", refused(lambda: job.check("acme", u2, len(raw)), ValueError))     # the second 1000 cut it
    for at in range(1000, len(raw), 1000):
        job.put_part("acme", u2, at, raw[at:at + 1000])
    job.check("acme", u2, len(raw))
    ops = Fake(root)
    ops.has_data = lambda: True
    clean = state(ops)
    job.run(u2, ops)
    up = job.latest("acme")
    check("checked, with a preview", up["status"] == "checked" and up["preview"]["rows"] == 4 and up["preview"]["has_data"], up)
    check("only an attachment the copy names", refused(lambda: job.put_part("acme", u2, 0, b"x", "../evil"), ValueError))
    job.put_part("acme", u2, 0, b"FAR", "far.pdf")
    check("the attachment arrived", job.still_missing("acme", u2) == 0)
    from backend import copy_import_ops as cio
    cio.ImportOps.has_data, keep = lambda self: True, cio.ImportOps.has_data
    cio.ImportOps.__init__, init = lambda self, t, l: None, cio.ImportOps.__init__
    check("with data here, no backup needs a second yes", refused(lambda: job.start("acme", u2, False, False), PermissionError))
    job.start("acme", u2, True, False)
    check("with data here the backup is made", job._run(lambda cur: (cur.execute(
        "SELECT backup FROM panel.copy_uploads WHERE id = %s", (u2,)), cur.fetchone())[1])[0] is True)

    def broken(*a):
        raise ci.CopyError("no space")
    real_backup, job.backup_now = job.backup_now, broken
    job.run(u2, ops)
    up = job.latest("acme")
    check("the backup failed: NOTHING was uploaded", up["status"] == "failed" and "Nothing was changed" in up["error"]
          and state(ops) == clean and tree(root) == before, up)
    check("the file is gone, the audit has it", not os.path.exists(job.folder(u2)) and logged[-1] == ("failed", "acme"))

    def ready(root, ops):
        with store._conn() as c, c.cursor() as cur:
            cur.execute("UPDATE panel.copy_uploads SET status = 'cancelled' WHERE status = 'checked'")
        u = job.begin("acme", "a@example.org", root, len(raw))
        put_rest(u)
        job.check("acme", u, len(raw))
        job.run(u, ops)
        job.start("acme", u, True, False)
        return u
    order = []
    job.backup_now = lambda *a: order.append(("backup", state(ops))) or 77
    u3 = ready(root, ops)
    job.run(u3, ops)
    up = job.latest("acme")
    check("uploaded, after the backup of the state before", up["status"] == "done" and up["report"]["rows"] == 4 and up["snapshot_id"] == 77
          and order == [("backup", clean)] and len(tree(root)) > len(before), up)
    job.undo("acme", u3)
    job.run(u3, ops)
    check("undo brings the state before back", job.latest("acme")["status"] == "undone" and state(ops) == clean and tree(root) == before)
    u4 = ready(root, ops)
    ops.left = 25
    job.run(u4, ops)
    up = job.latest("acme")
    check("a failure half way is undone", up["status"] == "failed" and state(ops) == clean and tree(root) == before, up)
    ops.left, ops.down = None, False
    u5 = ready(root, ops)
    job.update(u5, status="running", journal=json.dumps({"tables": [ops.create_table("half", "x")[0]]}))
    with store._conn() as c, c.cursor() as cur:
        cur.execute("UPDATE panel.copy_uploads SET heartbeat_at = now() - interval '1 hour' WHERE id = %s", (u5,))
    spawned.clear()
    # The beta process runs newer code: a customer's upload is not its business.
    os.environ["PANEL_ENV"] = "dev"
    u7 = job.begin("sandbox", "a@example.org", company(), 100)
    u8 = job.begin("other", "a@example.org", company(), 100)
    with store._conn() as c, c.cursor() as cur:
        cur.execute("UPDATE panel.copy_uploads SET status = 'running', heartbeat_at = now() - interval '1 hour' WHERE id = %s", (u7,))
        cur.execute("UPDATE panel.copy_uploads SET created_at = now() - interval '2 days' WHERE id = %s", (u8,))
    job.sweep()
    up = job.latest("acme")
    check("beta leaves a customer's dead upload alone", spawned == [u7] and up["status"] == "running"
          and job.latest("other")["status"] == "uploading" and os.path.isdir(job.folder(u5)), (spawned, up))
    with store._conn() as c, c.cursor() as cur:
        cur.execute("UPDATE panel.copy_uploads SET status = 'failed' WHERE id = %s", (u7,))
        cur.execute("UPDATE panel.copy_uploads SET status = 'cancelled' WHERE id = %s", (u8,))
    job.sweep()
    check("beta clears only its own files", not os.path.exists(job.folder(u7)) and os.path.isdir(job.folder(u8)))
    os.environ["PANEL_ENV"] = "live"
    job.sweep()
    check("the LIVE process clears everybody's", not os.path.exists(job.folder(u8)))
    spawned[:] = [i for i in spawned if i != u7]
    job.sweep()
    check("a dead process: undone once", spawned == [u5], spawned)
    up = job.latest("acme")
    check("the restart is said as a restore, with its code (T2654)", "during the restore" in up["error"]
          and [x["code"] for x in up["error_parts"]] == ["copy_restore_restarted"], up)
    job.run(u5, ops)
    check("and nothing is left of it", job.latest("acme")["status"] == "failed" and state(ops) == clean and not os.path.exists(job.folder(u5)))
    cio.ImportOps.has_data = lambda self: False
    u6 = ready(root, ops)
    order.clear()
    job.run(u6, ops)
    check("an empty company: nothing to back up, the upload goes on", job.latest("acme")["status"] == "done" and not order, order)
    cio.ImportOps.has_data, cio.ImportOps.__init__ = keep, init
else:
    print("SKIPPED G: no EDABLO_TEST_PG_DSN")

print("\n%s" % ("ALL PASS" if not FAILS else "FAILED: %d" % len(FAILS)))
sys.exit(bool(FAILS))
