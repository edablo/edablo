#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_buttons.py -- T2579: the data assistant SHOWS a button of a record
# and never presses one. A real card file through the real reader; the records are fakes.
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_buttons as ab  # noqa: E402
from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_file_ops, permissions, tenant_paths, widget_context  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


SECRET = "https://hooks.example/secret-path"


def b(bid, label, kind="n8n", **k):
    return dict({"buttonId": bid, "label": label, "icon": "Send", "color": "blue", "action": {"kind": kind, "webhookPath": SECRET, "url": SECRET}}, **k)


CARD = {"layouts": [{"layoutId": "l1", "name": "Card", "default": True, "sections": [
    {"id": "s1", "header": {"title": "Head", "buttons": [
        b("send", "Send offer", confirm={"required": True, "message": "Really?"}), b("del", "Delete it", "delete"), b("old", "Old", "pdf"),
        b("hid", "Hidden", visibility="hidden"), b("boss", "For role2", roles=["role2"]), b("own", "Owner only", ownerOnly=True),
        b("cond", "Conditional"), b("noname", "")]}, "body": {"widgets": {"w1": {"id": "w1", "type": "buttons", "config": {"buttons": [b("form", "New visit", "form")]}}}, "grid": []}},
    {"id": "s2", "header": {"title": "Closed to role1", "buttons": [b("x2", "Secret section")]}, "body": {"widgets": {}, "grid": []}},
    {"id": "s3", "header": {"title": "Not for this record", "buttons": [b("x3", "Other stage")]}, "body": {"widgets": {}, "grid": []}}]}]}
tmp = tempfile.mkdtemp()
with open(os.path.join(tmp, "10.json"), "w", encoding="utf-8") as f:
    json.dump(CARD, f)
ASKED_NS = []


def layouts_dir(tenant, ns=None):
    ASKED_NS.append(ns)
    return tmp


tenant_paths.record_layouts_dir = layouts_dir
RULES = {"s3": False, "btn:cond": False}


def table(current, t):
    if str(t) not in ("10", "Orders"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Orders"


def record(current, ref, where, reasons):
    if ref["id"] != 1:
        reasons.append("record: Orders record %s does not exist or is outside what you may see" % ref["id"])
        return None
    return 10, "Orders", [], {"id": 1, "_sectionRules": dict(RULES)}, 1, "O-1"


def block_open(current, tid, wid, ns=None, detail=""):
    if current["role"] != "owner" and wid == "s2":
        raise HTTPException(403, "no")


dt._table, dt._widget_gate, dt.record_link = table, lambda *a: None, lambda c, t, r: "/r/%d/%d" % (t, r)
ai_file_ops._record = record
widget_context.require_record_block_open = block_open
permissions.gate_roles = lambda current: {current["role"]}
USER, OWNER = {"tenant_id": "t", "role": "role1"}, {"tenant_id": "t", "role": "owner"}


def refused(fn):
    try:
        fn()
        return ""
    except dt.ToolError as e:
        return str(e)


def names(user):
    return [x["button"] for x in ab.read(user, "Orders", 1)["buttons"]]


print("[1] what is offered")
check("role1: only what this role could press on the card", names(USER) == ["Send offer", "New visit"], names(USER))
check("not offered: delete, unknown, hidden, another role, owner only, closed section, a condition that does not hold", len(names(USER)) == 2)
RULES.pop("btn:cond")
check("CONTROL the condition holds: offered", "Conditional" in names(USER))
RULES["btn:cond"] = False
check("read from the live cards", set(ASKED_NS) == {tenant_paths.NS_LIVE}, ASKED_NS)
check("a record outside what you see: refused", "outside what you may see" in refused(lambda: ab.read(USER, "Orders", 2)))
check("another table: refused", "No such table" in refused(lambda: ab.read(USER, "Secret", 1)))

print("[2] showing one")
got = ab.read(USER, "Orders", 1, "send OFFER")
evs = ab.events(got)
ev = evs[0] if len(evs) == 1 else None
check("the event names the place and carries the public button", ev and ev["ref"] == {"tableId": 10, "rowId": 1, "layoutId": "l1", "widgetId": "s1", "buttonId": "send"}
      and ev["button"]["label"] == "Send offer" and ev["button"]["confirm"]["required"] is True and ev["button"]["color"] == "blue", ev)
check("never the address behind it", SECRET not in json.dumps([got, ev, ab.read(USER, "Orders", 1)]))
check("a list shows no button", ab.events(ab.read(USER, "Orders", 1)) == [] and ab.events("text") == [] and ab.events(None) == [])
why = refused(lambda: ab.read(USER, "Orders", 1, "Secret section"))
check("a button of a closed section reads like one that does not exist", why and why.replace("Secret section", "Nope") == refused(lambda: ab.read(USER, "Orders", 1, "Nope")), why)

print("[2b] two buttons with one name")
SECOND = "https://hooks.example/other-path"
twin = b("send2", "Send Offer")
twin["action"] = dict(twin["action"], webhookPath=SECOND)
copy1 = b("send3", "Send offer", confirm={"required": True, "message": "Really?"})


def card(*layouts):
    with open(os.path.join(tmp, "10.json"), "w", encoding="utf-8") as fh:
        json.dump({"layouts": list(layouts)}, fh)


def sec(sid, title, *buttons):
    return {"id": sid, "header": {"title": title, "buttons": list(buttons)}, "body": {"widgets": {}, "grid": []}}


L1 = CARD["layouts"][0]
card(dict(L1, sections=L1["sections"] + [sec("s4", "Reminders", twin)]))
lst = ab.read(USER, "Orders", 1)["buttons"]
check("both are listed, each with its section; a name used once needs none", [(x["button"], x.get("place")) for x in lst]
      == [("Send offer", "Head"), ("New visit", None), ("Send Offer", "Reminders")], lst)
got = ab.read(USER, "Orders", 1, "send offer")
two = ab.events(got)
check("asked for by that name: both are shown, with their sections, and the model is told", [(e["ref"]["buttonId"], e["place"]) for e in two] == [("send", "Head"), ("send2", "Reminders")]
      and len({e["id"] for e in two}) == 2 and "2 DIFFERENT" in got["next"], got)
check("neither the address nor the mark that tells them apart leaves", not any(x in json.dumps([got, two, lst]) for x in (SECRET, SECOND, "same")))
check("both come back with the conversation", ab.again(USER, [e["ref"] for e in two]) == two)
card(dict(L1, sections=L1["sections"] + [sec("s2", "Closed to role1", twin)]))
check("a twin in a section closed to the role is not hinted at", [x.get("place") for x in ab.read(USER, "Orders", 1)["buttons"]] == [None, None])
card(L1, {"layoutId": "l2", "name": "Phone", "sections": [sec("s5", "Head", copy1)]})
check("the SAME button copied onto a second layout stays one", names(USER) == ["Send offer", "New visit"], names(USER))
card(L1, {"layoutId": "l2", "name": "Phone", "sections": [sec("s5", "Head", twin)]})
check("on two layouts the place names the layout too", [x.get("place") for x in ab.read(USER, "Orders", 1)["buttons"]] == ["Card · Head", None, "Phone · Head"], ab.read(USER, "Orders", 1)["buttons"])
card(L1)

print("[3] a conversation opened again")
refs = [ev["ref"]]
check("the same button, looked up again", ab.again(USER, refs) == [ev], ab.again(USER, refs))
check("for a role it is not for / a record that is gone / rubbish: not shown", ab.again(USER, [dict(refs[0], widgetId="s2", buttonId="x2"), dict(refs[0], rowId=2), dict(refs[0], buttonId="boss"), 5, {}]) == []
      and ab.again(USER, None) == [])

READS = []
ai_file_ops._record = lambda *a: READS.append(1) or record(*a)
seen = {}
check("one record in many answers of one conversation is asked once", [ab.again(USER, refs + refs, seen), ab.again(USER, refs, seen)] == [[ev, ev], [ev]]
      and len(READS) == 1, READS)
gone = dict(refs[0], rowId=2)
check("a record that is gone too", ab.again(USER, [gone, gone], seen) == [] and len(READS) == 2, READS)
check("CONTROL the next request asks again", ab.again(USER, refs, {}) == [ev] and len(READS) == 3, READS)
ai_file_ops._record = record

print("[4] nothing here presses a button")
with open(ab.__file__, encoding="utf-8") as f:
    src = f.read()
code = "\n".join(ln.split("#")[0] for ln in src.split('"""')[-1].splitlines())
check("no call of the action route", "run_action" not in src and "_post_webhook" not in src and "requests" not in code)
with open(os.path.join(os.path.dirname(ab.__file__), "router_ai_chat.py"), encoding="utf-8") as f:
    check("nor in the chat", "run_action" not in f.read())

print("\nFAILED %d: %s" % (len(FAILS), FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
