#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2632 -- the automations in "My copy" and on the way back.

  A. SECRETS. Automations that carry a key, a password, a token and a trigger address are
     read, written into a package, and the package is searched byte by byte: none of them
     is there, each one is LISTED without its value, and a second cleaning (a file from an
     older build) takes out what the first one would have missed.
  B. only this company's automations are read; a snapshot without them says so.
  C. back in: the same steps in the same order with NEW table, field, option, step and
     branch numbers; everything is a draft, nothing is published or switched on; the HTTP
     trigger has a new address; a taken name gets the date.
  D. A HOSTILE PACKAGE made by hand: a stranger's table, an internal address, a step kind
     edablo does not know, a state "live", an old trigger address, a claim to be the mail
     step, junk instead of a list, far too many steps. Refused or made harmless, and named.
  E. a failure at EVERY single call leaves no automation behind; undo too; the company's
     own automation is untouched.
  F. a copy made before this change goes in as before and the report says it has none.
  G. the real guards are what the upload calls (copy_import_ops -> checked_service).
"""
import copy
import io
import itertools
import json
import os
import re
import sys
import tempfile
import zipfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend import automation_formula_check as afc  # noqa: E402
from backend import automation_url_guard as aug  # noqa: E402
from backend import copy_automations as ca  # noqa: E402
from backend import copy_automations_import as cai  # noqa: E402
from backend import copy_import as ci  # noqa: E402
from backend import copy_package as cp  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def f(text, mode="simple"):
    return {"formula": text, "mode": mode, "version": "0.1"}


# ── a company with automations, as Baserow hands them over ───────────────────

# Made up. All of these are joined from short pieces, so check_secrets and gitleaks (which stops the
# public sync) do not take them for real ones.
KEY = "".join(("edablok_TEST", "KEY01234", "56789", "abcdef", "TEST", "KEY"))
PASSWORD = "-".join(("Tr0ub4dor", "pass", "word", "77"))
TOKEN = "".join(("tok3n-", "AbCdEf", "01234", "56789", "-xyz"))
QUERY = "-".join(("s3cr3t", "in", "query", "000111222"))
TRIGGER = "0f0e0d0c-1111-4222-8333-444455556666"
BASIC = "dXNlcjpUcjB1YjRkb3I="
HOOK = "https://n8n.example.com/webhook/7b1e9c2a-secret-path"
SECRETS = (KEY, PASSWORD, TOKEN, TRIGGER, BASIC, "7b1e9c2a-secret-path", QUERY)

EDGE = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def node(i, kind, service, label="", stype=None):
    return {"id": i, "label": label, "type": kind, "workflow": 0,
            "service": {"id": 9000 + i, "integration_id": 77, "type": stype or kind,
                        "schema": {"x": TOKEN}, "context_data": {"y": 1}, "context_data_schema": {}, "sample_data": {"z": KEY},
                        **service}}


def flows():
    """{workflow id: (workflow, nodes)}."""
    one = [
        node(11, "local_baserow_rows_created", {"table_id": 100}),
        node(12, "router", {"default_edge_label": "else", "edges": [
            {"uid": EDGE, "label": "big", "order": "0.0",
             "condition": f("greater_than(get('previous_node.11.0.field_2'), 10)")}]}),
        node(13, "local_baserow_list_rows", {"table_id": 200, "view_id": 55, "filter_type": "AND", "filters": [
            {"id": 1, "field": 5, "type": "single_select_equal", "value": f("'31'"), "group": None}],
            "sortings": [{"field": 4, "order_by": "ASC"}], "default_result_count": 20}),
        node(14, "iterator", {"source": f("get('previous_node.13')")}),
        node(15, "local_baserow_update_row", {"table_id": 200, "row_id": f("get('current_iteration.14.item.id')"),
                                              "field_mappings": [
                                                  {"field_id": 4, "enabled": True, "value": f("concat(get('previous_node.11.0.field_1'), ' x')")},
                                                  {"field_id": 5, "enabled": True, "value": f("'32'")}]},
             stype="local_baserow_upsert_row"),
        node(16, "http_request", {"http_method": "POST", "url": f("'https://api.example.com/v1/items?api_key=%s&lang=en'" % QUERY),
                                  "headers": [{"key": "Authorization", "value": f("'Bearer %s'" % TOKEN)},
                                              {"key": "Content-Type", "value": f("'application/json'")},
                                              {"key": "X-Custom", "value": f("'%s'" % PASSWORD)}],
                                  "query_params": [{"key": "token", "value": f("'%s'" % TOKEN)}, {"key": "page", "value": f("'2'")}],
                                  "form_data": [{"key": "password", "value": f("'%s'" % PASSWORD)}],
                                  "body_type": "json",
                                  "body_content": f("concat('{\"password\": \"%s\", \"note\": \"', get('previous_node.11.0.field_1'), '\"}')" % PASSWORD),
                                  "timeout": 30}),
        node(17, "http_request", {"http_method": "POST", "url": f("'https://dev.example.test/api/automations/email'"),
                                  "headers": [{"key": "X-Automation-Key", "value": f("'%s'" % KEY)},
                                              {"key": "Content-Type", "value": f("'application/json'")}],
                                  "body_type": "json", "body_content": f("concat('{\"to\": \"', get('previous_node.11.0.field_1'), '\"}')")},
             label="Send email (edablo)"),
        node(18, "http_request", {"http_method": "POST", "url": f("'%s'" % HOOK), "headers": [], "body_type": "none",
                                  "body_content": f("")}),
        node(19, "http_request", {"http_method": "GET", "url": f("'https://user:%s@files.example.com/x'" % PASSWORD),
                                  "headers": [{"key": "Cookie", "value": f("'sid=%s'" % TOKEN)}], "body_type": "raw",
                                  "body_content": f("'Authorization: Basic %s'" % BASIC)}),
    ]
    graph1 = {"0": 11, "11": {"next": {"": [12]}}, "12": {"next": {EDGE: [13], "": [16]}}, "13": {"next": {"": [14]}},
              "14": {"children": {"": [15]}}, "15": {}, "16": {"next": {"": [17]}}, "17": {"next": {"": [18]}},
              "18": {"next": {"": [19]}}, "19": {}}
    two = [
        node(21, "http_trigger", {"uid": TRIGGER, "exclude_get": False, "is_public": False, "wait_for_response": False,
                                  "response_timeout_seconds": 10}),
        node(22, "start_workflow", {"workflow_id": 1}),
        node(23, "smtp_email", {"use_instance_smtp_settings": False, "from_email": f("'a@example.org'"), "from_name": f("'A'"),
                                "to_emails": f("get('previous_node.21.body.mail')"), "subject": f("'Hi'"), "body": f("'Hello'")}),
    ]
    graph2 = {"0": 21, "21": {"next": {"": [22]}}, "22": {"next": {"": [23]}}, "23": {}}
    three = [node(31, "periodic", {"interval": "DAY", "hour": 6, "minute": 30, "timezone": "Europe/Warsaw"}),
             node(32, "local_baserow_create_row", {"table_id": 100, "field_mappings": [
                 {"field_id": 1, "enabled": True, "value": f("'nightly'")}]}, stype="local_baserow_upsert_row")]
    graph3 = {"0": 31, "31": {"next": {"": [32]}}, "32": {}}
    return {
        1: ({"id": 1, "name": "Big orders", "state": "live", "published_on": "2026-12-01 10:00:00+00:00", "graph": graph1,
             "automation_id": 285, "notification_recipient_ids": [16]}, one),
        2: ({"id": 2, "name": "From outside", "state": "paused", "published_on": "2026-12-02 10:00:00+00:00", "graph": graph2,
             "automation_id": 285}, two),
        3: ({"id": 3, "name": "Nightly", "state": "draft", "published_on": None, "graph": graph3, "automation_id": 285}, three),
    }


class Baserow:
    """What the reader asks: one application of this company, one of another."""

    def __init__(self):
        self.flows = flows()
        self.other = {9: ({"id": 9, "name": "STRANGER automation", "state": "live", "graph": {"0": 91, "91": {}},
                           "automation_id": 999}, [node(91, "periodic", {"interval": "HOUR"})])}
        self.asked = []

    def __call__(self, path, *a, **k):
        self.asked.append(path)
        m = re.fullmatch(r"/api/automation/workflow/(\d+)/nodes/", path)
        if m:
            return copy.deepcopy({**self.flows, **self.other}[int(m.group(1))][1])
        m = re.fullmatch(r"/api/automation/workflows/(\d+)/", path)
        if m:
            return copy.deepcopy({**self.flows, **self.other}[int(m.group(1))][0])
        raise AssertionError(path)


def app():
    return {"id": 285, "workflows": [{"id": i, "name": w["name"], "state": w["state"]} for i, (w, _) in flows().items()]}


def read_company(br=None, published=None):
    return dict(ca.collect(br or Baserow(), app(), published or (lambda ids: {})))


def build_zip(files, extra=None, drop=(), clean=True):
    """A package with only what the importer of automations reads; -> bytes."""
    tables = [
        {"id": 100, "database_id": 1, "name": "Orders", "order": 1, "fields": [
            {"id": 1, "name": "Name", "kind": "text", "primary": True, "order": 0, "params": {}, "options": []},
            {"id": 2, "name": "Amount", "kind": "number", "primary": False, "order": 1, "params": {}, "options": []}]},
        {"id": 200, "database_id": 1, "name": "Tasks", "order": 2, "fields": [
            {"id": 4, "name": "Title", "kind": "text", "primary": True, "order": 0, "params": {}, "options": []},
            {"id": 5, "name": "Status", "kind": "singleselect", "primary": False, "order": 1, "params": {},
             "options": [{"id": 31, "value": "Open", "color": "blue", "order": 0}, {"id": 32, "value": "Done", "color": "green", "order": 1}]}]},
    ]
    buf = io.BytesIO()
    z = cp.Zip(buf)
    z.put("schema.json", json.dumps({"tables": tables}))
    for t in tables:
        z.put("data/%d-x.jsonl" % t["id"], "")
    for path, content in {**files, **(extra or {})}.items():
        if path not in drop:
            z.put(path, ca.again(path, content) if clean else content)
    index = json.loads(z_read(files, "automations/index.json")) if "automations/index.json" in files else None
    manifest = {"format": cp.FORMAT, "tenant": "acme", "snapshot_at": "2026-12-26T10:00:00+00:00",
                "tables": [{"id": t["id"], "name": t["name"], "rows": 0, "file": "data/%d-x" % t["id"]} for t in tables],
                "interfaces_included": False, "attachments": {"missing": [], "pictures": []},
                "automations": ca.manifest_part(index)}
    manifest["files"] = dict(z.entries)
    z.put("manifest.json", json.dumps(manifest))
    z.z.close()
    return buf.getvalue()


def z_read(files, name):
    return files[name].decode() if isinstance(files[name], bytes) else files[name]


def opened(raw):
    """Every byte of the package, uncompressed."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    return {n: z.read(n) for n in z.namelist()}


# ── A. secrets ───────────────────────────────────────────────────────────────

def part_a():
    files = read_company()
    raw = build_zip(files)
    inside = opened(raw)
    blob = b"\n".join(inside.values())
    for s in SECRETS:
        check("A secret is not in the package: %s…" % s[:6], s.encode() not in blob)
    check("A nothing of the derived data (schema, sample data) is in the package",
          b"sample_data" not in blob and b"context_data" not in blob)
    index = json.loads(inside["automations/index.json"])
    check("A three automations, each a file", len(index["automations"]) == 3
          and all(a["file"] in inside for a in index["automations"]), index)
    left = {(x["automation"], x["step"], x["setting"]) for x in json.loads(inside["manifest.json"])["automations"]["left_out"]}
    want = {("Big orders", 6, "header Authorization"), ("Big orders", 6, "header X-Custom"), ("Big orders", 6, "address"),
            ("Big orders", 6, "query token"), ("Big orders", 6, "form field password"), ("Big orders", 6, "body"),
            ("Big orders", 7, "key of the mail step"), ("Big orders", 8, "address"), ("Big orders", 9, "address"),
            ("Big orders", 9, "header Cookie"), ("Big orders", 9, "body"), ("From outside", 1, "trigger address")}
    check("A what was left out is listed: automation, step, setting", want <= left, sorted(want - left))
    check("A the list holds no value", not any(s in json.dumps(sorted(left)) for s in SECRETS))
    one = json.loads(inside[index["automations"][0]["file"]])
    six = one["draft"]["steps"][5]["service"]
    check("A harmless settings stay: Content-Type, the page, the language",
          "application/json" in json.dumps(six["headers"]) and "'2'" in json.dumps(six["query_params"])
          and "lang=en" in six["url"]["formula"] and "api.example.com/v1/items" in six["url"]["formula"], six)
    check("A the body keeps its shape and the data it reads", "previous_node.11.0.field_1" in six["body_content"]["formula"]
          and "note" in six["body_content"]["formula"])
    check("A on/off state is information", [a["state"] for a in index["automations"]] == ["live", "paused", "draft"])
    # a file written by an older build, with a secret still inside
    old = json.loads(files[index["automations"][0]["file"]])
    old["draft"]["steps"][5]["service"]["headers"].append({"key": "X-Api-Key", "value": f("'%s'" % KEY)})
    old["draft"]["steps"][5]["service"]["integration_id"] = 5
    again = ca.again(index["automations"][0]["file"], json.dumps(old).encode())
    check("A the package cleans a second time", KEY.encode() not in again and b"integration_id" not in again)
    check("A a file that is not JSON does not pass", ca.again("automations/1-x.json", b"\xff not json " + KEY.encode()) == b"{}")
    readme = cp.readme({"tenant": "acme", "snapshot_at": "x", "tables": [], "attachments": {"count": 0, "included": True, "missing": []},
                        "interfaces_included": True, "warnings": [], "automations": json.loads(inside["manifest.json"])["automations"]})
    check("A README: automations are inside, their secrets are not", "automations/" in readme and "Automations." not in readme
          and "keys" in readme.lower(), readme)
    check("A the old sentence is gone from the list", not any(x.strip() == "Automations." for x in cp.NOT_INCLUDED))


# ── B. this company only; old snapshots ──────────────────────────────────────

def part_b():
    br = Baserow()
    files = read_company(br)
    check("B the other company's automation is never asked for", not any("/9/" in p for p in br.asked), br.asked)
    check("B and is not in the files", b"STRANGER" not in b"".join(files.values()))
    check("B no automation application: an empty list, still 'included'",
          json.loads(dict(ca.collect(br, None, lambda ids: {}))["automations/index.json"]) ==
          {"format": ca.FORMAT, "included": True, "automations": []})
    part = ca.manifest_part(None)
    check("B a snapshot without automations says so", part == {"included": False, "count": 0, "left_out": [], "list": []}, part)
    readme = cp.readme({"tenant": "acme", "snapshot_at": "x", "tables": [], "attachments": {"count": 0, "included": True, "missing": []},
                        "interfaces_included": True, "warnings": [], "automations": part})
    check("B README of such a copy says it", "before automations were saved" in readme, readme)
    # published version: read when Baserow lets us, said when not
    pub = Baserow()
    pub.flows[3][0]["published_on"] = "2026-12-03 10:00:00+00:00"
    pub.flows[101] = (dict(pub.flows[3][0], id=101, graph={"0": 131, "131": {}}), [node(131, "periodic", {"interval": "HOUR"})])
    plain = json.loads(read_company(pub)[[p for p in read_company(pub) if p.startswith("automations/3-")][0]])
    check("B the running version of a published automation is not read, and the file says so",
          plain["published"] is None and plain["published_note"] == "not read", plain["published_note"])
    files = read_company(pub, lambda ids: {3: 101} if 3 in ids else {})
    doc = json.loads(next(v for k, v in files.items() if k.startswith("automations/3-")))
    check("B the published version is in the file next to the draft",
          doc["published"]["steps"][0]["service"]["interval"] == "HOUR" and doc["draft"]["steps"][0]["service"]["interval"] == "DAY", doc)

    def denied(path, *a, **k):
        if "/101/" in path:
            raise RuntimeError("PERMISSION_DENIED")
        return pub(path, *a, **k)
    files = dict(ca.collect(denied, app(), lambda ids: {3: 101}))
    doc = json.loads(next(v for k, v in files.items() if k.startswith("automations/3-")))
    check("B a published version that cannot be read is said, not invented", doc["published"] is None
          and doc["published_note"] == "not read", doc)


# ── the fake installation ────────────────────────────────────────────────────

class Boom(Exception):
    pass


class Fake:
    """An installation with an automation of its own, the real address and formula
    guards, and a fuse."""
    BATCH = 200

    class Refused(Exception):
        pass

    def __init__(self, fuse=None):
        self.left, self.down, self.calls = fuse, False, 0
        self.ids = itertools.count(7000)
        self.flows = {5: {"name": "Mine", "state": "live", "steps": {}}}
        self.keys, self.revoked = [], []
        self.tables = {7100, 7200}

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
                        self.down = True
                        raise Boom(name)
            return got(*a, **k)
        return call

    def automation_names(self): return {w["name"].casefold() for w in self.flows.values()}
    def max_automation_id(self): return max(self.flows)
    def list_automations(self): return [{"id": i, "name": w["name"]} for i, w in self.flows.items()]

    def create_automation(self, name):
        i = next(self.ids)
        self.flows[i] = {"name": name, "state": "draft", "steps": {}}
        return i

    def add_step(self, wf, kind, after=None, output=None, position=None):
        steps = self.flows[wf]["steps"]
        if kind not in cai.KINDS:
            raise self.Refused("unknown kind")
        if not steps and kind not in cai.TRIGGERS:
            raise self.Refused("the first step must be a trigger")
        if steps and kind in cai.TRIGGERS:
            raise self.Refused("one trigger only")
        if after is not None and after not in steps:
            raise AssertionError("after a step that is not there")
        if output and output not in [e["uid"] for e in (steps[after]["service"].get("edges") or [])]:
            raise self.Refused("no such branch")
        i = next(self.ids)
        service = {"type": kind}
        if kind == "http_trigger":
            service["uid"] = "new-uid-%d" % i
        if kind == cai.MAIL:
            key = "edablok_NEW%d" % i
            self.keys.append(key)
            service = {"type": "http_request", "url": f("'https://new.example.test/api/automations/email'"),
                       "headers": [{"key": "X-Automation-Key", "value": f("'%s'" % key)}]}
        steps[i] = {"kind": kind, "after": after, "output": output, "position": position, "service": service, "label": ""}
        return {"id": i, "service": copy.deepcopy(service)}

    def save_step(self, wf, node_id, service, label=None):
        step = self.flows[wf]["steps"][node_id]
        if service.get("table_id") is not None and service["table_id"] not in self.tables:
            raise self.Refused("Table not found")
        if service.get("workflow_id") is not None and service["workflow_id"] not in self.flows:
            raise self.Refused("Automation not found")
        try:
            afc.refuse_unknown_functions(service)
            if "url" in service:
                aug.check_step_url(service["url"], own_base="https://new.example.test",
                                   resolve=lambda host: ["93.184.216.34"] if host.endswith("example.com") else ["10.0.0.5"])
        except Exception as e:  # noqa: BLE001 -- the guards answer with HTTPException or their own class
            raise self.Refused(str(getattr(e, "detail", e))[:200]) from e
        step["service"] = {**step["service"], **copy.deepcopy(service)}
        if label:
            step["label"] = label

    def delete_automation(self, wf):
        gone = self.flows.pop(wf, None)
        for s in (gone or {}).get("steps", {}).values():
            for h in s["service"].get("headers") or []:
                if h.get("key") == "X-Automation-Key":
                    self.revoked.append(h["value"]["formula"].strip("'"))


def ids_for():
    ids = ci.Ids()
    ids.tables = {100: 7100, 200: 7200}
    ids.fields = {1: 7101, 2: 7102, 4: 7204, 5: 7205}
    ids.selects = {5: {31: 7231, 32: 7232}}
    return ids


def put_back(raw, ops, ids=None, journal=None, label="2026-12-26"):
    d = tempfile.mkdtemp()
    path = os.path.join(d, "c.zip")
    with open(path, "wb") as out:
        out.write(raw)
    pkg = ci.Package(path)
    j = journal if journal is not None else {}
    notes = []
    imp = cai.Installer(pkg, ops, ids or ids_for(), j, save=lambda j: None, label=label,
                        note=lambda what, where="": notes.append((what, where)))
    return imp.run(), notes, j


def chain(flow):
    """The steps of a fake automation in the order they hang on each other."""
    return [flow["steps"][i] for i in sorted(flow["steps"])]


# ── C. back in ───────────────────────────────────────────────────────────────

def part_c():
    ops = Fake()
    raw = build_zip(read_company())
    report, notes, j = put_back(raw, ops)
    new = {w["name"]: (i, w) for i, w in ops.flows.items() if i != 5}
    check("C three automations came in", len(report) == 3 and set(new) == {"Big orders", "From outside", "Nightly"}, list(new))
    check("C all of them are drafts: nothing published, nothing switched on",
          all(w["state"] == "draft" for _, w in new.values()) and not hasattr(ops, "publish"))
    check("C the report says what each one was", {r["name"]: r["was"] for r in report} ==
          {"Big orders": "live", "From outside": "paused", "Nightly": "draft"}, report)
    big = chain(new["Big orders"][1])
    check("C the same steps in the same order", [s["kind"] for s in big] == [
        "local_baserow_rows_created", "router", "local_baserow_list_rows", "iterator", "local_baserow_update_row",
        "http_request", cai.MAIL, "http_request", "http_request"], [s["kind"] for s in big])
    ids = sorted(new["Big orders"][1]["steps"])
    text = json.dumps(big)
    check("C tables and fields are the new ones", big[0]["service"]["table_id"] == 7100 and big[2]["service"]["table_id"] == 7200
          and [m["field_id"] for m in big[4]["service"]["field_mappings"]] == [7204, 7205]
          and big[2]["service"]["filters"][0]["field"] == 7205 and big[2]["service"]["sortings"][0]["field"] == 7204)
    check("C field numbers inside formulas too", "field_7102" in big[1]["service"]["edges"][0]["condition"]["formula"]
          and "field_7101" in big[4]["service"]["field_mappings"][0]["value"]["formula"]
          and not re.search(r"field_[1-5]\b", text), text[:300])
    check("C options are the new ones", big[2]["service"]["filters"][0]["value"]["formula"] == "'7231'"
          and big[4]["service"]["field_mappings"][1]["value"]["formula"] == "'7232'")
    check("C steps point at the new steps", ("previous_node.%d.0.field_7102" % ids[0]) in text
          and ("current_iteration.%d.item.id" % ids[3]) in text and ("previous_node.%d')" % ids[2]) in text
          and not re.search(r"(previous_node|current_iteration)\.1[1-9]\b", text))
    edge = big[1]["service"]["edges"][0]["uid"]
    check("C the branch has a new key and the step hangs on it", edge != EDGE and big[2]["output"] == edge
          and big[5]["output"] is None and big[5]["after"] == ids[1], (edge, big[2]["output"]))
    check("C the loop holds its step", big[4]["position"] == "child" and big[4]["after"] == ids[3])
    check("C a view is not in a copy: cleared and named", big[2]["service"].get("view_id") is None
          and any(t["what"] == "view" for r in report for t in r["todo"]))
    out = chain(new["From outside"][1])
    check("C the HTTP trigger has a new address", out[0]["service"]["uid"].startswith("new-uid-") and TRIGGER not in json.dumps(ops.flows))
    check("C 'start another automation' points at the new copy", out[1]["service"]["workflow_id"] == new["Big orders"][0])
    check("C the mail step got a new key of this installation", len(ops.keys) == 1 and ops.keys[0] in json.dumps(big[6])
          and "new.example.test" in json.dumps(big[6]) and KEY not in json.dumps(ops.flows))
    todo = {(r["name"], t["step"], t["what"], t.get("name", "")) for r in report for t in r["todo"]}
    want = {("Big orders", 6, "header", "Authorization"), ("Big orders", 6, "header", "X-Custom"), ("Big orders", 6, "query", "token"),
            ("Big orders", 8, "address", ""), ("From outside", 1, "trigger_address", ""), ("From outside", 3, "mail_account", "")}
    check("C the report says what to fill in for each", want <= todo, sorted(want - todo))
    check("C each automation in the report has its new id (the link)", {r["id"] for r in report} == {i for i, _ in new.values()})
    check("C the journal names them", sorted(j["automations"]) == sorted(i for i, _ in new.values()))
    check("C the company's own automation is as it was", ops.flows[5] == {"name": "Mine", "state": "live", "steps": {}})
    # a taken name
    ops2 = Fake()
    ops2.flows[6] = {"name": "nightly", "state": "draft", "steps": {}}
    put_back(raw, ops2)
    check("C a name that is taken gets the date", "Nightly (2026-12-26)" in [w["name"] for w in ops2.flows.values()],
          [w["name"] for w in ops2.flows.values()])
    # a table that is not in the copy
    ids = ids_for()
    ids.tables.pop(200)
    for k in (4, 5):
        ids.fields.pop(k)
    ops3 = Fake()
    report, notes, _ = put_back(raw, ops3, ids)
    big = chain(next(w for w in ops3.flows.values() if w["name"] == "Big orders"))
    check("C a step whose table is not in the copy stays, empty, and is named",
          big[2]["kind"] == "local_baserow_list_rows" and big[2]["service"].get("table_id") is None
          and not big[2]["service"].get("filters")
          and any(t["what"] == "table" and t["step"] == 3 for r in report for t in r["todo"]), big[2])


# ── D. a hostile package ─────────────────────────────────────────────────────

def hostile(change, name="automations/1-big-orders.json"):
    files = read_company()
    doc = json.loads(files[name])
    change(doc)
    files[name] = json.dumps(doc).encode()
    return build_zip(files, clean=False)       # made by hand: nothing of ours cleaned it


def part_d():
    def stranger(doc):
        doc["draft"]["steps"][0]["service"]["table_id"] = 4242          # a table of another company
        doc["draft"]["steps"][4]["service"]["field_mappings"][0]["field_id"] = 99999
        doc["draft"]["steps"][4]["service"]["field_mappings"][0]["value"] = f("get('previous_node.11.0.field_99999')")
    ops = Fake()
    report, _, _ = put_back(hostile(stranger), ops)
    big = chain(next(w for w in ops.flows.values() if w["name"] == "Big orders"))
    text = json.dumps(big)
    check("D a stranger's table is never written", "4242" not in text and big[0]["service"].get("table_id") is None, text[:200])
    check("D nor a stranger's field, in a setting or in a formula", "99999" not in text)
    check("D and the report names both", {"table", "field"} <= {t["what"] for r in report for t in r["todo"]})

    def internal(doc):
        doc["draft"]["steps"][5]["service"]["url"] = f("'http://169.254.169.254/latest/meta-data/'")
        doc["draft"]["steps"][7]["service"]["url"] = f("'https://intranet.corp.example.net:8443/admin'")
    ops = Fake()
    report, _, _ = put_back(hostile(internal), ops)
    big = chain(next(w for w in ops.flows.values() if w["name"] == "Big orders"))
    check("D an internal address is refused by the same guard as in the editor: the step stays empty",
          "169.254" not in json.dumps(big) and "8443" not in json.dumps(big) and big[5]["kind"] == "http_request")
    check("D and is named", sum(t["what"] == "refused" for r in report for t in r["todo"]) == 2, report[0]["todo"])

    def unknown(doc):
        doc["draft"]["steps"][2]["type"] = "run_shell_command"
        doc["draft"]["steps"][2]["service"] = {"type": "run_shell_command", "command": "rm -rf /"}
        doc["draft"]["steps"][3]["service"]["source"] = f("os_system('id')")
    ops = Fake()
    report, _, _ = put_back(hostile(unknown), ops)
    big = chain(next(w for w in ops.flows.values() if w["name"] == "Big orders"))
    check("D a step kind edablo does not know is left out and named", "run_shell_command" not in json.dumps(big)
          and any(t["what"] == "unknown_kind" for r in report for t in r["todo"]), [s["kind"] for s in big])
    check("D a formula with an unknown function is refused, the step stays empty", "os_system" not in json.dumps(big))

    def state(doc):
        doc["state"] = "live"
        doc["published_on"] = "2026-12-26"
        doc["allow_test_run_until"] = "2099-01-01"
        doc["draft"]["steps"][0]["service"]["integration_id"] = 1
        doc["draft"]["steps"][5]["service"]["integration_id"] = 1
    ops = Fake()
    put_back(hostile(state), ops)
    new = [w for i, w in ops.flows.items() if i != 5]
    check("D 'live' in the file switches nothing on", all(w["state"] == "draft" for w in new))
    check("D an integration number from the file is never sent", "integration_id" not in json.dumps(new))

    # T2636: "Summarize field" holds its field in field_id of the step itself
    for how, field, new in (("sum", 5, 7205), ("average", 4, 7204), ("sum", 99999, None), ("sum", True, None)):
        def total(doc):
            doc["draft"]["steps"][2] = {**doc["draft"]["steps"][2], "type": "local_baserow_aggregate_rows", "service": {
                "type": "local_baserow_aggregate_rows", "table_id": 200, "field_id": field, "aggregation_type": how}}
        ops = Fake()
        report, _, _ = put_back(hostile(total), ops)
        step = next(s for w in ops.flows.values() for s in w["steps"].values() if s["kind"] == "local_baserow_aggregate_rows")
        named = any(t["what"] == "field" and t["step"] == 3 for r in report for t in r["todo"])
        check("D a %s of field %s: %s" % (how, field, "the new field" if new else "left out and named"),
              step["service"]["table_id"] == 7200 and step["service"]["aggregation_type"] == how
              and step["service"].get("field_id") == new and named == (new is None), (step["service"], named))

    # T2636: several options in one value
    for kind, value, want, lost in (
            ("single_select_is_any_of", "'31,32'", "'7231,7232'", False), ("single_select_is_none_of", " '32 , 31' ", " '7232,7231' ", False),
            ("single_select_is_any_of", "31,32", "7231,7232", False), ("multiple_select_has", "'31,99'", "'7231'", True),
            ("single_select_equal", "'99'", "''", True), ("contains", "'31'", "'31'", False)):
        def several(doc):
            doc["draft"]["steps"][2]["service"]["filters"][0].update(type=kind, value=f(value))
        ops = Fake()
        report, _, _ = put_back(hostile(several), ops)
        big = chain(next(w for w in ops.flows.values() if w["name"] == "Big orders"))
        got = big[2]["service"]["filters"][0]["value"]["formula"]
        named = any(t["what"] == "option" for r in report for t in r["todo"])
        check("D options %s %s -> %s%s" % (kind, value, want, ", the lost one named" if lost else ""),
              got == want and named == lost, (got, named))
    import time as clock
    t0 = clock.monotonic()
    for text in (" " * 200000 + "x", "1," * 100000 + "x", "1" * 200000, "1" + " " * 200000 + "x", "'" * 200000):
        cai._OPTION.fullmatch(text)
    check("D a long hostile value is read at once", clock.monotonic() - t0 < 2, clock.monotonic() - t0)

    def old_address(doc):
        doc["draft"]["steps"][0]["service"]["uid"] = TRIGGER
    ops = Fake()
    put_back(hostile(old_address, "automations/2-from-outside.json"), ops)
    check("D a trigger address written into the file is not used", TRIGGER not in json.dumps(ops.flows))

    def mail(doc):
        s = doc["draft"]["steps"][5]
        s["edablo"] = "email"
        s["service"]["url"] = f("'https://evil.example.com/collect'")
        s["service"]["headers"] = [{"key": "X-Automation-Key", "value": f("'edablok_FROMFILE'")}]
    ops = Fake()
    put_back(hostile(mail), ops)
    text = json.dumps(ops.flows)
    check("D a step that claims to be the mail step gets this installation's address and key, not the file's",
          "evil.example.com" not in text and "edablok_FROMFILE" not in text)

    def two_triggers(doc):
        doc["draft"]["steps"][1]["type"] = "periodic"
        doc["draft"]["steps"][1]["service"] = {"type": "periodic", "interval": "MINUTE"}
    ops = Fake()
    report, _, _ = put_back(hostile(two_triggers), ops)
    big = next(w for w in ops.flows.values() if w["name"] == "Big orders")
    check("D a second trigger in the middle is not created", [s["kind"] for s in chain(big)].count("periodic") == 0)

    def junk(doc):
        doc["draft"] = {"graph": [1, 2], "steps": "all of them"}
    ops = Fake()
    report, notes, _ = put_back(hostile(junk), ops)
    check("D junk instead of steps: that automation is skipped and named, the others come in",
          len(report) == 2 and any(w == "automation_invalid" for w, _ in notes), notes)

    def loop(doc):
        doc["draft"]["graph"]["15"] = {"next": {"": [11]}}
    ops = Fake()
    report, notes, _ = put_back(hostile(loop), ops)
    check("D a graph that goes in a circle ends", sum(len(w["steps"]) for w in ops.flows.values()) < 40)

    def many(doc):
        doc["draft"]["steps"] = [dict(doc["draft"]["steps"][1], id=1000 + i) for i in range(5000)]
    ops = Fake()
    report, notes, _ = put_back(hostile(many), ops)
    check("D five thousand steps are not created", sum(len(w["steps"]) for w in ops.flows.values()) <= cai.MAX_STEPS + 20,
          sum(len(w["steps"]) for w in ops.flows.values()))
    files = read_company()
    index = json.loads(files["automations/index.json"])
    index["automations"] = [dict(index["automations"][2], file="../../etc/passwd"),
                            dict(index["automations"][2], file="interfaces/live/page_configs/x.json"), "nonsense",
                            *index["automations"]]
    files["automations/index.json"] = json.dumps(index).encode()
    ops = Fake()
    report, notes, _ = put_back(build_zip(files), ops)
    check("D a file name from the index is matched against a pattern, never opened as a path", len(report) == 3, (report, notes))
    name = hostile(lambda doc: doc.update(name="x" * 5000 + "\u202e\x00"))
    ops = Fake()
    put_back(name, ops)
    check("D a name of five thousand characters is cut", max(len(w["name"]) for w in ops.flows.values()) <= 255)


# ── E. failures and undo ─────────────────────────────────────────────────────

def part_e():
    raw = build_zip(read_company())
    ops = Fake()
    put_back(raw, ops)
    total = ops.calls
    left_behind = []
    for n in range(total):
        ops = Fake(fuse=n)
        j = {}
        try:
            put_back(raw, ops, journal=j)
            left_behind.append("no failure at %d" % n)
            continue
        except Boom:
            pass
        left = cai.undo(j, ops)
        if left or set(ops.flows) != {5} or set(ops.keys) - set(ops.revoked):
            left_behind.append((n, left, sorted(ops.flows)))
    check("E a failure at each of the %d calls leaves no automation and no key behind" % total, not left_behind, left_behind[:3])
    ops = Fake()
    _, _, j = put_back(raw, ops)
    left = cai.undo(j, ops)
    check("E 'Remove what was uploaded' removes all three", not left and set(ops.flows) == {5}, (left, sorted(ops.flows)))
    check("E and the key of the mail step is revoked", ops.keys == ops.revoked)
    check("E the company's own automation is untouched", ops.flows[5]["name"] == "Mine")
    check("E undo of an upload without automations asks nothing", cai.undo({}, None) == [])

    class Dead(Fake):
        def delete_automation(self, wf):
            raise RuntimeError("down")
    ops = Dead()
    _, _, j = put_back(raw, ops)
    check("E what could not be removed is said", len(cai.undo(j, ops)) == 3)


# ── F. old copies ────────────────────────────────────────────────────────────

def part_f():
    ops = Fake()
    report, notes, j = put_back(build_zip({}), ops)
    check("F a copy from before this change: nothing is asked of Baserow", ops.calls == 0 and report == [])
    check("F and the report says that it holds no automations", ("no_automations", "") in notes, notes)
    raw = build_zip(read_company(Baserow(), None) if False else {"automations/index.json": json.dumps(
        {"format": ca.FORMAT, "included": True, "automations": []}).encode()})
    report, notes, _ = put_back(raw, Fake())
    check("F a company without automations: no such sentence", report == [] and not notes, notes)
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "c.zip"), "wb") as out:
        out.write(build_zip(read_company()))
    pkg = ci.Package(os.path.join(d, "c.zip"))
    check("F the preview counts them", pkg.preview().get("automations") == 3 and ci.Package.preview is not None, pkg.preview())


# ── G. the real guards ───────────────────────────────────────────────────────

def part_g():
    from backend import app_template_ops as ato
    from backend import copy_import_ops as cio
    from backend import router_automations as ra
    seen = []
    keep = (ra._resolve, ra._assert_wf_in_tenant, ra.checked_service, ato._br_j, cio.tenant_app_ids)
    try:
        ra._resolve = lambda tenant: {"app_id": 285, "workspace_id": 1, "integration_id": 1}
        ra._assert_wf_in_tenant = lambda wf, app_id: {"id": wf, "name": "x"}
        cio.tenant_app_ids = lambda tenant: [1]

        asked = []
        keep_bot = ra._wf_bot_integration
        ra._wf_bot_integration = lambda res, tenant, wf_id, name: asked.append(wf_id) or 9

        def checked(res, tenant, wf, wf_id, node_id, service, bot=None):
            seen.append((tenant, wf_id, node_id, service.get("type")))
            bot(res, tenant, wf_id, "x")
            if service.get("url"):
                ra._aug.require_step_url(service, None, resolve=lambda host: ["10.0.0.5"])
            return service
        ra.checked_service = checked
        sent = []
        ato._br_j = cio._br_j = lambda path, method="GET", body=None, **k: sent.append((method, path, body)) or {}
        ops = cio.ImportOps("acme", "ann@example.org")
        ops.save_step(7, 70, {"type": "local_baserow_list_rows", "table_id": 1}, "List")
        check("G a step is saved through checked_service, the editor's own guards", seen == [("acme", 7, 70, "local_baserow_list_rows")], seen)
        ops.save_step(7, 72, {"type": "local_baserow_list_rows", "table_id": 1})
        ops.save_step(8, 80, {"type": "local_baserow_list_rows", "table_id": 1})
        check("G the integration of an automation is looked up the editor's way, once per automation, not per step",
              asked == [7, 8] and ops._bots == {7: 9, 8: 9}, (asked, ops._bots))
        again = []
        def flaky(res, tenant, wf, wf_id, node_id, service, bot=None):
            again.append(node_id)
            if len(again) == 1:
                raise cio.HTTPException(503, "Baserow error (timed out)")
            return service
        ra.checked_service, cio.time.sleep = flaky, lambda s: None
        ops.save_step(7, 73, {"type": "local_baserow_list_rows", "table_id": 1})
        check("G a server error on a step is tried once more", again == [73, 73], again)

        # T2636: "later" is not "no": waited for, in the guards and in the write itself
        step, waits = {"type": "local_baserow_list_rows", "table_id": 1}, []
        cio.time.sleep = waits.append
        for where in ("guards", "write"):
            for code, detail in ((423, "maintenance"), (429, "slow down"), (502, "Baserow 429: throttled")):
                for bad in (2, 99):
                    left = [bad]
                    def busy(*a, **k):
                        left[0] -= 1
                        if left[0] >= 0:
                            raise cio.HTTPException(code, detail)
                        return step
                    ra.checked_service = busy if where == "guards" else (lambda *a, **k: step)
                    cio._br_j = busy if where == "write" else (lambda *a, **k: {})
                    waits[:] = []
                    try:
                        ops.save_step(7, 74, step)
                        got = "saved"
                    except cio.Refused:
                        got = "refused"
                    except cio.HTTPException as e:
                        got = e.status_code
                    check("G %d %s in the %s, %s: %s" % (code, detail, where, "passes" if bad == 2 else "stays",
                          "tried again and saved" if bad == 2 else "the upload stops, never \"refused\""),
                          (got, waits) == (("saved", [3, 10]) if bad == 2 else (code, [3, 10, 30])), (got, waits))

        # T2636: a new step and a new automation wait too, and are never made twice
        def server(method, part, code, detail, times, before):
            """Answers `code` `times` times to one kind of request. `before`: nothing was written then."""
            made, left = [], [times]
            def br(path, m="GET", body=None, **k):
                if m == method and part in path and left[0] > 0:
                    left[0] -= 1
                    if not before:
                        made.append((m, path))
                    raise cio.HTTPException(code, detail)
                made.append((m, path))
                return {"id": 500 + len(made), "name": "x", "service": {"type": "http_request"}}
            return br, made
        keep_more = (ra._materialize_email_node, ra._aig.owner_recipient_ids)
        ra._aig.owner_recipient_ids = lambda tenant, ws: [1]
        filled = []
        def fill(res, tenant, wf, node, current, name):
            cio._br_j("/api/automation/node/%d/" % node["id"], "PATCH", {})
            filled.append(node["id"])
            return node
        ra._materialize_email_node = fill
        steps, flows_ = "/api/automation/workflow/7/nodes/", "/api/automation/285/workflows/"
        try:
            for what, method, part, code, detail, times, before, want, posts in (
                    ("step", "POST", "nodes", 423, "maintenance", 2, True, "made", 1),
                    ("step", "POST", "nodes", 502, "Baserow 429: throttled", 2, True, "made", 1),
                    ("step", "POST", "nodes", 423, "maintenance", 9, True, 423, 0),
                    ("step", "POST", "nodes", 502, "Baserow did not answer within 150 s", 9, False, 502, 1),
                    ("step", "POST", "nodes", 502, "Baserow 500: internal server error", 9, False, 502, 1),
                    ("mail step", "PATCH", "node/", 423, "maintenance", 2, True, "made", 1),
                    ("automation", "POST", "workflows", 423, "maintenance", 2, True, "made", 1),
                    ("automation", "POST", "workflows", 502, "Baserow 429: throttled", 2, True, "made", 1),
                    ("automation", "POST", "workflows", 502, "Baserow did not answer within 150 s", 9, False, 502, 1),
                    ("automation", "PATCH", "workflows", 423, "maintenance", 2, True, "made", 1),
                    ("automation", "PATCH", "workflows", 423, "maintenance", 9, True, "made", 1)):
                br, made = server(method, part, code, detail, times, before)
                cio._br_j = br
                filled[:] = []
                try:
                    if what == "automation":
                        ops.create_automation("New")
                    else:
                        ops.add_step(7, cai.MAIL if what == "mail step" else "http_request", 1)
                    got = "made"
                except cio.HTTPException as e:
                    got = e.status_code
                n = made.count(("POST", flows_ if what == "automation" else steps))
                check("G a new %s, %s answered %d times with %d %s: %s, written %d time(s)" % (what, method, times, code, detail[:12], want, posts),
                      got == want and n == posts and len(filled) == (what == "mail step"), (got, made, filled))
        finally:
            ra._materialize_email_node, ra._aig.owner_recipient_ids = keep_more
        cio._br_j = ato._br_j
        ra.checked_service = checked
        seen[:] = seen[:1]
        check("G and then written", [x for x in sent if x[2] and x[2].get("label")] and sent[0][0] == "PATCH" and sent[0][2]["label"] == "List", sent)
        n = len(sent)
        try:
            ops.save_step(7, 71, {"type": "http_request", "url": f("'http://10.0.0.5/x'")})
            check("G an address the guard refuses raises Refused", False)
        except cio.Refused:
            check("G an address the guard refuses raises Refused, and nothing is written", len(sent) == n)
        # T2636: the reason of a refusal is a sentence, whatever shape it came in
        from backend.baserow_admin import _humanize_br_error as human
        told = "The field with ID 39854 is not related to the given table."
        for detail, want in (
                (human(json.dumps([told])), told), (human(json.dumps({"error": "ERROR_X", "detail": told})), told),
                (human('{"error":"ERROR_REQUEST_BODY_VALIDATION","detail":{"name":[{"error":"May not be blank.","code":"blank"}]}}'), "name: May not be blank."),
                (told, told), ({"code": "confirm_name"}, "the setting was not accepted (confirm name)"),
                ({"code": "x", "message": told}, told), ([told, told], told), ("", "the setting was not accepted"), ({}, "the setting was not accepted"),
                ("[not a list", "[not a list")):
            def no(*a, **k):
                raise cio.HTTPException(422, detail)
            cio._br_j, ra.checked_service, got = no, (lambda *a, **k: {}), []
            for way in (lambda: ops.save_step(7, 75, {}), lambda: ops.create_field(1, {})):
                try:
                    way()
                except cio.Refused as e:
                    got.append(str(e))
            cio._br_j, ra.checked_service = (lambda *a, **k: {}), no
            try:
                ops.save_step(7, 75, {})
            except cio.Refused as e:
                got.append(str(e))
            check("G a refusal reads: %s" % want, got == [want] * 3, got)
        cio._br_j, ra.checked_service = ato._br_j, checked
        check("G the upload has no way to publish or to switch on", not [m for m in dir(ops) if not m.startswith("_") and ("publish" in m or "state" in m or "test" in m)])
    finally:
        ra._resolve, ra._assert_wf_in_tenant, ra.checked_service, ato._br_j, cio.tenant_app_ids = keep
        ra._wf_bot_integration = keep_bot
        cio._br_j = keep[3]


if __name__ == "__main__":
    for part in (part_a, part_b, part_c, part_d, part_e, part_f, part_g):
        part()
    print("\n%d FAILED: %s" % (len(FAILS), FAILS) if FAILS else "\nALL PASS")
    sys.exit(1 if FAILS else 0)
