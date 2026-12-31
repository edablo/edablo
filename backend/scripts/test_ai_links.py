#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_links.py -- T2580: the data assistant prepares a public link; only the
# press of the person makes one. The gates and the check of the panel's dialog are the REAL ones
# (router_public_links.gate_link, public_form_mint.check_link); fields, rows and the database are fakes.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_data_tools as dt, ai_file_ops, ai_links as al, baserow_rows_common, permissions, public_form_mint as pm  # noqa: E402
from backend import router_public_form as pf, router_public_links as pl, table_reach  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
REST = [{"id": 1, "name": "Name", "type": "text", "primary": True}, {"id": 2, "name": "Address", "type": "long_text"},
        {"id": 3, "name": "Total", "type": "formula", "read_only": True}, {"id": 4, "name": "Margin", "type": "number"}, {"id": 5, "name": "Date", "type": "date"}]
FORMS = [{"formId": "f1", "name": "Delivery"}, {"formId": "f2", "name": "Twice"}, {"formId": "f3", "name": "twice"}]
PROJ = {"name": "Delivery", "editable": ["Address"], "locked": [("Name", {})], "unsupported_free": [], "has_current_user": False}
HIDDEN, RO, MADE, STATE, VERR = set(), set(), [], {}, {}


class Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, q, args=()): MADE.append(args)
    def fetchone(self): return (77, None)


class Conn(Cur):
    def cursor(self): return Cur()
    def close(self): pass


def reset(**k):
    for x in (HIDDEN, RO, STATE, VERR):
        x.clear()
    del MADE[:]
    STATE.update(dict({"offers": True, "open": False, "proj": dict(PROJ)}, **k))


def record(current, ref, where, reasons):
    if ref["id"] != 7:
        reasons.append("%s: Orders record %s does not exist or is outside what you may see" % (where, ref["id"]))
        return None
    return 10, "Orders", [], {}, 7, "Order 7"


def table(current, t):
    if str(t) not in ("10", "Orders"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Orders"


dt._table, dt._widget_gate, dt.record_link = table, lambda c, t, n: None, lambda c, t, r: "/r"
dt._fields = lambda c, t: [{"id": "field_%d" % f["id"], "title": f["name"], "uidt": "x"} for f in REST if "field_%d" % f["id"] not in HIDDEN]
ai_file_ops._record = record
pf._ensure_table = pl._ensure_table = lambda: None
pf._fields_for = pl._fields_for = lambda t: REST
pf._row_for, al.published_forms = lambda t, r: {"id": r}, lambda ten, t: FORMS
pf._load_form, pf._project_form = lambda *a: None, lambda ten, t, fid, *a: dict(STATE["proj"]) if fid == "f1" else None
pf._base_url_for = lambda t: "https://x"
pm.require_table_in_tenant = pl.require_table_in_tenant = lambda t, ten: None
pm.pg_connect = lambda **k: Conn()
pm.validate_write = lambda t, v, ten, roles=None: {k: {"code": VERR[k]} for k in v if k in VERR}
pl._panel_offers_link = lambda c, t, m: STATE["offers"] is True or STATE["offers"] == m
table_reach.require_table_reachable, table_reach.unrestricted = lambda c, t: None, lambda c: STATE["open"]
baserow_rows_common._require_rows_in_scope = lambda c, t, ids: None
permissions.blocked_cols_for_request, permissions.edit_blocked_cols_for_request = lambda c, t: set(HIDDEN), lambda c, t: set(RO)


al.pg_connect = lambda **k: Conn()
al.living, real_living = lambda c, card: None, al.living


def go(**k):
    try:
        return al.read(USER, dict({"table": "Orders", "id": 7, "editable": ["Address"]}, **k)), ""
    except dt.ToolError as e:
        return None, str(e)


reset()
got, why = go(context=["name", "Address"], label="Where to?", days=3)
check("the settings of a link to one record", got and (got["mode"], got["record"], got["editable"], got["context"], got["days"], got["single_use"], got["label"]) == ("update", "Order 7", ["Address"], ["Name"], 3, True, "Where to?"), (got, why))
check("nothing is made, and the model is told so", not MADE and "NOT exist" in got["next"])
ev = al.events(got)
check("one card in the chat, without the words for the model", len(ev) == 1 and "next" not in ev[0] and ev[0]["ref"]["table"] == 10 and al.events({"error": "x"}) == [], ev)
made = al.make(USER, ev[0]["ref"], ev[0]["editable"], ev[0]["context"])
args = MADE[0]
check("the press makes exactly that link, in the person's name", made["url"].startswith("https://x/f/") and made["id"] == 77 and args[1:7] == ("sandbox", 10, "update", 7, '["Address"]', '["Name"]') and args[8:11] == (72, True, "w@x") and args[-3:] == (ev[0]["ref"]["card"], None, None), args)
got, _ = go(id=None, prefill={"Date": "2026-01-02"}, max_uses=5, require_login=True)
check("a link that adds records", (got["mode"], got["prefill"], got["max_uses"], got["require_login"], got["single_use"], got["record"]) == ("create", [{"field": "Date", "value": "2026-01-02"}], 5, True, False, None), got)
got, _ = go(form="delivery", editable=None)
check("a form brings its own fields", got["editable"] == ["Address"] and got["context"] == ["Name"] and got["form"] == "Delivery" and got["label"] == "Delivery", got)

print("-- the press asks again")


def pressed(name, status, change, **k):
    reset()
    card = al.events(go(**k)[0])[0]
    change()
    try:
        al.make(USER, card["ref"], card["editable"], card["context"])
        check(name, False)
    except HTTPException as e:
        check(name, e.status_code == status and not MADE, (e.status_code, e.detail))


pressed("the form got another field: nothing is made", 409, lambda: STATE["proj"].update(editable=["Address", "Margin"]), form="Delivery", editable=None)
pressed("the right is gone", 409, lambda: STATE.update(offers=False))
pressed("a field was hidden meanwhile", 409, lambda: HIDDEN.add("field_2"))
reset()
check("a reopened conversation: the card, or none when the right is gone", len(al.again(USER, [ev[0]["ref"]] * 2, {})) == 2)
SAID = []
al.living = real_living
al.pg_connect = lambda **k: Conn()
Cur.fetchone, keep_one = lambda self: (77, "tok", None), Cur.fetchone
Cur.execute, keep_ex = lambda self, q, args=(): SAID.append((q, args)), Cur.execute
REF = ev[0]["ref"]
card = al.again(USER, [REF], {})[0]
check("the link made from it still works: the card has it, with the id Switch off needs", card["made"] == {"id": 77, "url": "https://x/f/tok", "expiresAt": None}, card)
q, args = SAID[0]
check("asked: made by this person, in this workspace, from THIS card", args == ("sandbox", "w@x", REF["card"]), args)
check("asked: not switched off, not over, not used up", all(x in q for x in ("revoked_at IS NULL", "expires_at > now()", "used_at IS NOT NULL", "use_count < max_uses")) and q.count("%s") == len(args))
check("the same settings asked for twice are two cards", go()[0]["ref"]["card"] != go()[0]["ref"]["card"])
del SAID[:]
old = {k: v for k, v in REF.items() if k != "card"}
check("a card from before: shown, no link of another place on it", "made" not in al.again(USER, [old], {})[0] and not SAID, SAID)
check("a card number that is none: refused", al.again(USER, [dict(REF, card="x' OR 1=1")], {}) == [])
Cur.fetchone = lambda self: None
check("switched off or over: the card offers Create again", "made" not in al.again(USER, [REF], {})[0])


def gone(e):
    def f(**k):
        raise e
    return f


for name, e in (("the database refuses", al.PgError("away")), ("no free connection (503)", HTTPException(503, "busy"))):
    al.pg_connect = gone(e)
    got = al.again(USER, [REF], {})
    check(name + ": the card is there, without its link", len(got) == 1 and "made" not in got[0], got)
al.pg_connect, Cur.fetchone, Cur.execute = lambda **k: Conn(), keep_one, keep_ex
STATE["offers"] = False
check("...none", al.again(USER, [ev[0]["ref"], {"bad": 1}], {}) == [] and al.again(USER, None, {}) == [])

print("-- refusals")
for name, text, state, k in (
        ("no Public link action for this role", "cannot create public links", {"offers": False}, {}),
        ("update links only", "add records", {"offers": "update"}, {"id": None}), ("a record out of reach", "outside what you may see", {}, {"id": 8}),
        ("another table", "No such table", {}, {"table": "Secret"}), ("no fields", "at least one", {}, {"editable": []}),
        ("a computed field", "not supported", {}, {"editable": ["Total"]}), ("a field that is not there", "", {}, {"editable": ["Nope"]}),
        ("a form that is not published", "Published forms of this table: Delivery", {}, {"form": "Old", "editable": None}), ("two forms of one name", "More than one", {}, {"form": "TWICE", "editable": None}),
        ("form and fields", "either form", {}, {"form": "Delivery"}), ("single_use for new records", "max_uses", {}, {"id": None, "single_use": True}),
        ("prefill for one record", "adds new records", {}, {"prefill": {"Date": "x"}}), ("a field both ways", "both editable and prefilled", {}, {"id": None, "prefill": {"Address": "x"}})):
    reset(**state)
    got, why = go(**k)
    check("refused: " + name, got is None and text in why and not MADE, (got, why))
reset()
HIDDEN.add("field_4")
a, b = go(editable=["Margin"])[1], go(editable=["Nope"])[1]
check("a hidden field reads like one that is not there", a.replace("Margin", "Nope") == b, (a, b))
reset()
RO.add("field_2")
check("a field read-only for the role cannot be shared", "cannot share" in go()[1])
reset()
VERR["Date"] = "date_format"
check("a prefilled value is judged by the table's rules", "prefill 'Date': date_format" in go(id=None, prefill={"Date": "x"})[1], go(id=None, prefill={"Date": "x"})[1])
bad = 0
for ref in (None, 5, [], {}, {"table": True}, {"table": [1]}, {"table": "10", "x": 1}, {"table": "10", "id": "7"}, {"table": "10", "id": True}, {"table": "10", "days": 0}, {"table": "10", "days": 9999},
            {"table": "10", "days": 1.5}, {"table": "10", "max_uses": -1}, {"table": "10", "id": 2 ** 40}, {"table": "10", "editable": "Name"}, {"table": "10", "editable": [1]}, {"table": "10", "form": 3},
            {"table": "10", "single_use": "yes"}, {"table": "10", "prefill": []}, {"table": "10", "label": {}}, {"table": "10", "label": "x" * 30000}):
    try:
        al.make(USER, ref, [], [])
        bad += 1
        print("   taken:", ref)
    except HTTPException as e:
        if e.status_code != 422:
            bad += 1
            print("   not 422:", ref, e.status_code, e.detail)
check("malformed: always 422", bad == 0 and not MADE)

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
