#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2570: several changes of ONE page / record card in one proposal are ONE write, and a
refusal leaves a trace without data.

  1. MERGE. Two sections of a card, two widgets of a page: one whole-config op holding
     both, pinned to the one stored revision, standing where the last of them stood.
  2. NOTHING LOST SILENTLY. A step that would erase an earlier one is refused.
  3. AROUND IT. Validation judges every changed element; the description names both; a
     newer proposal of both closes older ones of each; freshness is done only when all are.
  4. TAKING A PART OUT of a package leaves the merged write whole.
  5. THE LOG (ai_refusals): kinds + a reason with no value, name or number of the payload.

No database. Run: python3 backend/scripts/test_proposal_merge.py
"""
import asyncio
import copy
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import ai_refusals, builder_partial as bp, proposal, proposal_describe as pd  # noqa: E402
from backend import proposal_freshness as pf, proposal_package as pp, proposal_supersede as ps  # noqa: E402
from backend import proposal_expand as px, router_ai_builder as r  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


def sec(sid, title, **body):
    return {"id": sid, "header": {"visible": True, "title": title, "frameStyle": "none", "bgColor": "none",
                                  "buttons": [], "print": True},
            "body": dict({"kind": "composer"}, **body)}


def wid(i, content):
    return {"id": i, "type": "text", "x": 0, "y": 0, "w": 6, "h": 4, "config": {"content": content}}


CARD = {"layouts": [{"layoutId": "rl", "name": "Default", "default": True, "headerGrid": [], "headerWidgets": {},
                     "sections": [sec(s, s, grid=[], widgets={}) for s in ("a", "b", "c")]}],
        "clickLayoutId": "rl", "_v": 1, "tableId": 10, "_rev": 470}
PAGE = {"pageId": "p1", "_v": 3, "_rev": 7, "views": [{"id": "v1", "label": "P", "sections": [
    sec("s1", "S1", layout=[wid("w1", "one"), wid("w2", "two")]), sec("s2", "S2", layout=[])]}]}


async def served(kind, target, current):
    if kind == "record_layout.save" and str(target.get("tableId", target.get("table_id"))) == "10":
        return copy.deepcopy(CARD)
    if kind == "page.save" and target.get("pageId") == "p1":
        return copy.deepcopy(PAGE)
    return None


px.served = served


def expand(*ops):
    return asyncio.run(px.expand_partial({"summary": "s", "ops": list(ops)}, {"tenant_id": "t"}))["ops"]


def refused(*ops):
    try:
        return "NOT REFUSED: %d ops" % len(expand(*ops))
    except r.HTTPException as e:
        return " ".join(e.detail["reasons"]) if e.status_code == 422 else "status %s" % e.status_code


def csec(sid, title, **t):
    return {"kind": "record_layout.section.save", "target": dict({"tableId": 10, "sectionId": sid}, **t),
            "payload": None if t.get("remove") else sec(sid, title, grid=[], widgets={})}


def psec(sid, title, layout=(), **t):
    return {"kind": "page.section.save", "target": dict({"pageId": "p1", "sectionId": sid}, **t),
            "payload": None if t.get("remove") else sec(sid, title, layout=list(layout))}


def pwid(i, content, **t):
    return {"kind": "page.widget.save", "target": dict({"pageId": "p1", "widgetId": i}, **t),
            "payload": None if t.get("remove") else wid(i, content)}


def titles(cfg):
    return [s["header"]["title"] for s in cfg["layouts"][0]["sections"]]


FIELD = {"kind": "field.create", "target": {"tableId": 10}, "payload": {"name": "F", "type": "text"}}

print("[1] merge")
ops = expand(csec("a", "A2"), csec("c", "C2"))
check("two sections of one card -> one record_layout.save with both", len(ops) == 1
      and ops[0]["kind"] == "record_layout.save" and titles(ops[0]["payload"]) == ["A2", "b", "C2"], ops)
t = ops[0]["target"]
check("... pinned to the one stored revision", t["baseRev"] == 470)
check("... both elements listed with their paths", [(p["id"], p["path"]) for p in t["partials"]]
      == [("a", "$.layouts[0].sections[0]"), ("c", "$.layouts[0].sections[2]")] and "partial" not in t, t)
check("... on the allowlist", proposal.validate_op(ops[0])["endpoint"] == "/api/record-layouts/{table_id}")
ops = expand(pwid("w1", "ONE"), FIELD, pwid("w3", "new", sectionId="s2"))
check("two widgets of one page -> one page.save, after the step between them",
      [o["kind"] for o in ops] == ["field.create", "page.save"], ops)
v = ops[1]["payload"]["views"][0]["sections"]
check("... holding both, the third untouched", [w["config"]["content"] for w in v[0]["body"]["layout"]] == ["ONE", "two"]
      and v[1]["body"]["layout"][0]["config"]["content"] == "new")
check("... baseRev 7", ops[1]["target"]["baseRev"] == 7)
ops = expand(csec("a", "A2", remove=True), csec("c", "C2"))
check("paths are the final ones (a removal shifts what follows)",
      [p["path"] for p in ops[0]["target"]["partials"]] == [None, "$.layouts[0].sections[1]"])
ops = expand(csec("a", "A2"), pwid("w1", "ONE"))
check("a card and a page stay two writes", [o["kind"] for o in ops] == ["record_layout.save", "page.save"]
      and all("partial" in o["target"] for o in ops))
ops = expand(psec("s1", "S1b", [wid("w1", "one"), wid("w2", "two")]), pwid("w2", "TWO"))
s1 = ops[0]["payload"]["views"][0]["sections"][0]
check("a section, then a widget in it: both", s1["header"]["title"] == "S1b"
      and s1["body"]["layout"][1]["config"]["content"] == "TWO")
ops = expand(csec("a", "A", remove=True), csec("a", "A moved", after="c"))
check("remove + put back elsewhere = a move", titles(ops[0]["payload"]) == ["b", "c", "A moved"], ops)
whole = {"kind": "page.save", "method": "POST", "endpoint": "/api/page-config/{page_id}",
         "target": {"pageId": "p1"}, "payload": {k: x for k, x in PAGE.items() if k != "_rev"}}
ops = expand(whole, pwid("w1", "ONE"))
check("a whole page, then one widget: one whole write, judged whole", len(ops) == 1
      and not bp.parts_of(ops[0]["target"]) and ops[0]["target"]["baseRev"] == 7
      and ops[0]["payload"]["views"][0]["sections"][0]["body"]["layout"][0]["config"]["content"] == "ONE")
check("a single whole save is left exactly as sent", expand(whole)[0] is whole)
ops = expand(csec("a", "A2", baseRev=469), csec("b", "B2"))
check("an issuer's stale revision survives the merge (the apply answers 409)", ops[0]["target"]["baseRev"] == 469)

print("[2] nothing lost silently")
check("the same section twice", "already changed by an earlier step" in refused(csec("a", "1"), csec("a", "2")))
got = refused(pwid("w1", "ONE"), psec("s1", "S1b", [wid("w1", "one")]))
check("a widget, then its section without that change", "would erase" in got and "ops[0]" in got, got)
ops = expand(pwid("w1", "ONE"), psec("s1", "S1b", [wid("w1", "ONE")]))
check("... with the change in it: accepted", len(ops) == 1)
check("a widget, then its section removed", "would erase" in refused(pwid("w1", "ONE"), psec("s1", "", remove=True)))
check("a widget, then the whole page", "would be lost" in refused(pwid("w1", "ONE"), whole))
check("the whole page twice", "would be lost" in refused(whole, dict(whole)))
new = dict(whole, target={"pageId": "p_new"})
check("a page not stored yet is not this rule's business", len(expand(new, dict(new))) == 2)
got = refused(csec("a", "1"), csec("zz", "2", after="nope"), {"kind": "page.widget.save", "target": {}, "payload": {}})
check("every reason at once, each with its own step", "ops[1]" in got and "ops[2]" in got and "no stored page" in got, got)

print("[3] around it")
both = expand(csec("a", "A2"), csec("c", "C2"))[0]
errs = ["$.layouts[0].sections[%d].x: bad" % i for i in range(3)]
check("validation judges both changed sections, not the third",
      proposal._partial_errors(both["target"], errs) == [errs[0], errs[2]])
diff = pd.config_diff("record_layout", CARD, both["payload"], bp.parts_of(both["target"]))
check("the description names both sections", [s["id"] for s in diff["sections"]] == ["a", "c"], diff)
moved = copy.deepcopy(both["payload"])
moved["layouts"][0]["sections"][1]["header"]["title"] = "somebody else's"
diff = pd.config_diff("record_layout", CARD, moved, bp.parts_of(both["target"]))
check("... and nothing else", [s["id"] for s in diff["sections"]] == ["a", "c"])
two = expand(pwid("w1", "ONE"), pwid("w2", "TWO"))[0]
diff = pd.config_diff("page", PAGE, two["payload"], bp.parts_of(two["target"]))
check("two widgets of one section: one section entry with both", len(diff["sections"]) == 1
      and [p["id"] for p in diff["sections"][0]["changed"]] == ["w1", "w2"], diff)
one = expand(csec("a", "A1"))[0]
check("a proposal of both carries an older one of either, not the reverse",
      ps.covering(ps.keys_of({"ops": [one]}), [("n", ps._keyset({"ops": [both]}))]) == ["n"]
      and ps.covering(ps.keys_of({"ops": [both]}), [("n", ps._keyset({"ops": [one]}))]) is None)


class Structure:
    def __init__(self, cfg):
        self.cfg = cfg

    def config(self, kind, target):
        return self.cfg, self.cfg["_rev"]

    def page_exists(self, pid):
        return True


half = dict(copy.deepcopy(one["payload"]), _rev=471)
half["layouts"][0]["sections"][0] = copy.deepcopy(both["payload"]["layouts"][0]["sections"][0])
real_table_of, pf._table_of = pf._table_of, lambda op, s: (10, None)
try:
    check("unchanged card: applicable", pf._whole_config(both, Structure(CARD))["state"] == pf.APPLICABLE)
    check("a person saved the card meanwhile, one of two already there: conflict",
          pf._whole_config(both, Structure(half))["state"] == pf.CONFLICT)
    check("both already there: done",
          pf._whole_config(both, Structure(dict(both["payload"], _rev=472)))["state"] == pf.DONE)
finally:
    pf._table_of = real_table_of

print("[4] a part taken out of a package")
tbl = {"kind": "table.create", "as": "tools", "payload": {"name": "Tools"}, "target": {"new": "Tools"}}
ops = expand(tbl, pwid("w1", "$table:tools"), {"kind": "row.create", "target": {"tableId": "$table:tools"}, "payload": {}},
             pwid("w2", "TWO"))
check("package: the merged page write is one step", [o["kind"] for o in ops] == ["table.create", "row.create", "page.save"])
check("the example record can go", pp.dependents_of(ops, 1) == [])
left = pp.without(ops, 1)
check("... and the page keeps both widgets", left[1] == ops[2] and len(bp.parts_of(left[1]["target"])) == 2)
check("the table cannot: the page needs it", pp.dependents_of(ops, 0) != [])

print("[5] the refusal log")
SECRET = ["Zażółć Gęślą Sp. z o.o.", "ACME Holding", "O'Brien's order", "Kowalski", "4711-XZ", "secret note", "Kwota tajna"]
body = {"summary": SECRET[1], "ops": [
    {"kind": "row.update", "target": {"tableId": 938, "rowId": 55123}, "payload": {SECRET[6]: SECRET[0], "field_7012": SECRET[4]}},
    {"kind": SECRET[3], "payload": {"name": SECRET[2], "deep": [{"x": SECRET[5]}]}}]}
reasons = ["ops[0] row.update: field %r is not visible to this user in table 938" % SECRET[6],
           "ops[1]: table named %s already exists, see '%s' and %r" % (SECRET[1], SECRET[2], SECRET[2]),
           "ops[1]: $.views[0].Kowalski.x: %s / %s / %s is not a valid value 55123" % (SECRET[0], SECRET[4], SECRET[5])]
e = ai_refusals.entry(body, reasons, "mcp")
text = json.dumps(e, ensure_ascii=False).split('"kinds"')[1]
leaks = [w for s in SECRET for w in s.replace("'", " ").replace("-", " ").split()
         if len(w) > 3 and w not in ("order", "note", "secret") and w.casefold() in text.casefold()]
check("no value, name or id of the proposal in the entry", not leaks and not any(c.isdigit() for c in text.split('"reason"')[1])
      and "secret note" not in text, (leaks, text))
check("the sentence is still readable", "is not visible to this user in table" in e["reason"], e["reason"])
check("an unknown kind is not copied", e["kinds"] == ["row.update", "unknown"], e["kinds"])
check("a name in no quotes and not in the payload falls out too",
      "Przykładowski" not in ai_refusals.template("table Przykładowski does not exist in this tenant"))
tmp = tempfile.mkdtemp()
ai_refusals.log_path = lambda tenant: os.path.join(tmp, tenant + ".jsonl")
ai_refusals.MAX_BYTES = 2000
r._require = lambda current: None
try:
    asyncio.run(r.propose_core({"ops": [csec("a", "1"), csec("a", "Kowalski")]}, {"tenant_id": "t1"}, str))
    check("the refusal still reaches the caller", False)
except r.HTTPException as ex:
    check("the refusal still reaches the caller", ex.status_code == 422)
line = open(os.path.join(tmp, "t1.jsonl"), encoding="utf-8").read()
check("propose_core leaves one line in ITS tenant's log", line.count("\n") == 1 and os.listdir(tmp) == ["t1.jsonl"]
      and json.loads(line)["kinds"] == ["record_layout.section.save"] and "Kowalski" not in line, line)
for _ in range(60):
    ai_refusals.note("t1", body, reasons, "mcp")
check("the log rotates and stays small", sorted(os.listdir(tmp)) == ["t1.1.jsonl", "t1.jsonl"]
      and all(os.path.getsize(os.path.join(tmp, f)) <= 2100 for f in os.listdir(tmp)))

print("[6] a malformed page or card gets reasons, never a 500")
for name, whole, part in [
    ("views", {"kind": "page.save", "target": {"pageId": "p1"}, "payload": {"views": 5}}, psec("a", "A")),
    ("views as an object", {"kind": "page.save", "target": {"pageId": "p1"}, "payload": {"views": {"x": 1}}}, pwid("w9", "x")),
    ("sections", {"kind": "page.save", "target": {"pageId": "p1"}, "payload": {"views": [{"id": "v", "sections": True}]}}, psec("a", "A")),
    ("body.layout", {"kind": "page.save", "target": {"pageId": "p1"},
                     "payload": {"views": [{"id": "v", "sections": [{"id": "s1", "body": {"kind": "composer", "layout": 7}}]}]}}, pwid("w9", "x")),
    ("layouts", {"kind": "record_layout.save", "target": {"tableId": 10}, "payload": {"layouts": "x"}}, csec("a", "A"))]:
    try:
        said = refused(whole, part)
        check("%s is not a list: 422 that names it" % name, "must be a list" in said, said)
    except (TypeError, AttributeError) as ex:
        check("%s is not a list: 422 that names it" % name, False, repr(ex))
body_text = {"kind": "page.save", "target": {"pageId": "p1"},
             "payload": {"views": [{"id": "v", "sections": [{"id": "s1", "body": "text"}]}]}}
check("a section body that is text: 422", "not an object" in refused(body_text, pwid("w9", "x", sectionId="s1")))
for null in ({"views": [{"id": "v", "sections": None}]}, {"views": [{"id": "v"}]}):
    out = expand({"kind": "page.save", "target": {"pageId": "p1"}, "payload": null}, psec("a", "A"))
    check("CONTROL an empty or missing list still takes a section", len(out) == 1 and
          [x["id"] for x in out[0]["payload"]["views"][0]["sections"]] == ["a"], out)

print("[7] a huge refusal is cut before the slow part")
calls, real_template = [], ai_refusals.template
ai_refusals.template = lambda text, sent=(): calls.append(text) or real_template(text, sent)
try:
    e = ai_refusals.entry(body, ["ops[%d]: no such field" % i for i in range(5000)], "mcp")
finally:
    ai_refusals.template = real_template
check("5000 reasons: only the first few are compared with the body", len(calls) == ai_refusals.MAX_REASONS, len(calls))

print("\n%s: %d failure(s)" % ("FAIL" if FAILS else "OK", len(FAILS)))
sys.exit(1 if FAILS else 0)
