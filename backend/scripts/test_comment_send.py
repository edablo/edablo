#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_comment_send.py -- T2585: prepare and send a record comment, through
# the real app routes (request models, 422s) on fakes of the rows, the people and the store.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import comments_stream, router_baserow, router_comment_send as cs, router_comments as rc, tenant_users  # noqa: E402
from backend.deps import get_current_user  # noqa: E402
from backend.error_answers import malformed  # noqa: E402
from backend.person_keys import ref_for  # noqa: E402

FAILS = []
KEY = lambda login: ref_for("sandbox", login)   # noqa: E731 -- T2617: this caller is no owner, so people are keys


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


PEOPLE = [("w@x", "Wanda Test", True), ("anna@x", "Anna Nowak", True), ("adam@x", "Adam Lis", True), ("adam2@x", "Adam Wrona", True),
          ("far@x", "Far Away", True), ("gone@x", "Gone Person", False)] + [("p%d@x" % i, "Person%d" % i, True) for i in range(25)]
WHO, FAR, SAVED, TOLD = {}, set(), [], []


def reset():
    WHO.clear()
    WHO.update(tenant_id="sandbox", role="role1", session={"login": "w@x", "pat": "tok1"})
    FAR.clear()
    FAR.add("far@x")
    del SAVED[:], TOLD[:]
    cs._sent.clear()


def in_tenant(tid, tenant):
    if int(tid) not in (10, 11):
        raise HTTPException(404, "Table not found")


def reach(current, tid, *a):
    if int(tid) == 11:
        raise HTTPException(403, "No access to this table")


def in_scope(current, tid, rows):
    if current["session"]["login"] in FAR or 2 in rows:
        raise HTTPException(404, "Row not found")


rc.require_table_in_tenant, rc.require_table_reachable = in_tenant, reach
import backend.baserow_rows_common as brc  # noqa: E402
brc._require_rows_in_scope = in_scope


def record(table_id, row_id, pageId=None, widgetId=None, exact=0, current=None):
    if int(row_id) not in (1, 3):
        raise HTTPException(404, "Row not found")
    return {"id": int(row_id)}


router_baserow.get_table_record = record
rc.ensure_comments_table = lambda: None
comments_stream.push = lambda *a: None
rc.notify = lambda who, kind, title, **k: TOLD.append(who)
tenant_users.list_tenant_users = lambda tenant: [{"email": e, "name": n, "active": a} for e, n, a in PEOPLE]
tenant_users.get_tenant_user = lambda login, tenant: next(({"email": e, "name": n, "active": a, "roles": ["role1"], "role": "role1"}
                                                           for e, n, a in PEOPLE if e == login), None)
STORE = {77: (77, "anna@x", "<p>Is it <b>ready</b>?</p>", None, 1_780_000_000, None, False)}


class Db:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return self
    def close(self): pass

    def execute(self, sql, args):
        self.rows = []
        if sql.startswith("INSERT"):
            SAVED.append(args)
            self.rows = [(501, args[3], args[4], args[5], 1_780_000_100, None, False)]
        elif sql.startswith("SELECT 1 FROM panel.comments"):
            self.rows = [(1,)] if args[0] in STORE and args[3] == 1 else []
        elif "FROM panel.comments" in sql:
            self.rows = [STORE[args[3]]] if args[2] == 1 and args[3] in STORE else []

    def fetchall(self): return self.rows
    def fetchone(self): return self.rows[0] if self.rows else None


rc.pg_connect = lambda **k: Db()
app = FastAPI()
app.add_exception_handler(RequestValidationError, malformed)
app.include_router(rc.router)
app.include_router(cs.router)
app.dependency_overrides[get_current_user] = lambda: dict(WHO)
web = TestClient(app, raise_server_exceptions=False)
HI = {"table_id": 10, "row_id": 1, "text": "Hello @Anna, 3 < 5 & <b>ok</b>\nsecond line", "mention": ["Anna", "Far Away"]}


def call(what, **k):
    r = web.post("/api/comments/" + what, json=dict(HI, **k))
    return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)


def raw(what, data):
    return web.post("/api/comments/" + what, content=data, headers={"content-type": "application/json"}).status_code


print("[1] the preview")
reset()
code, got = call("preview")
check("the comment as it would be posted, text escaped", code == 200 and 'data-mention="%s"' % KEY("anna@x") in got["body"] and "@x" not in got["body"] and "3 &lt; 5 &amp; &lt;b&gt;ok&lt;/b&gt;<br>second line" in got["body"], got)
check("its plain text", got["text"] == "@Far Away Hello @Anna Nowak, 3 < 5 & <b>ok</b>\nsecond line", got["text"])
check("who is notified, and who is mentioned but not", got["notify"] == [{"login": KEY("anna@x"), "name": "Anna Nowak"}] and got["silent"] == [{"login": KEY("far@x"), "name": "Far Away"}], got)
check("no answer to anything", got["reply_to"] is None)
check("nothing saved, nobody told", not SAVED and not TOLD)
code, got = call("preview", parent_comment_id=77)
check("a reply names the comment it answers", got["reply_to"] == {"id": 77, "author": {"login": KEY("anna@x"), "name": "Anna Nowak"}, "text": "Is it ready?", "resolved": False}, got)
code, got = call("preview", text="note to myself", mention=["w@x"])
check("a mention of oneself notifies nobody", got["notify"] == [] and got["silent"] == [{"login": "w@x", "name": "Wanda Test"}], got)

print("[2] send")
reset()
seen = call("preview")[1]
code, got = call("send", notify=[x["login"] for x in seen["notify"]])
check("saved exactly as shown, as the person of the token", code == 200 and len(SAVED) == 1 and SAVED[0] == ("sandbox", 10, 1, "w@x", seen["body"].replace(KEY("anna@x"), "anna@x").replace(KEY("far@x"), "far@x"), None), (code, got, SAVED))
check("the answer has the comment and who was told", got["comment"]["id"] == 501 and got["notify"] == seen["notify"] and got["ok"] is True, got)
check("exactly those got a notification", TOLD == ["anna@x"], TOLD)
code, got = call("send", notify=["ANNA@X "], parent_comment_id=77)
check("a reply; the case of a login does not matter", code == 200 and SAVED[1][5] == 77, (code, got))
for name, change, notify in (("she can no longer open the record", lambda: FAR.add("anna@x"), ["anna@x"]), ("he can open it now", FAR.clear, ["anna@x"]),
                             ("nobody was named", lambda: None, []), ("another person was named", lambda: None, ["adam@x"])):
    reset()
    change()
    code, got = call("send", notify=notify)
    check("409, nothing saved, nobody told: " + name, code == 409 and got["detail"]["code"] == "notify_changed" and not SAVED and not TOLD, (code, got))

print("[3] rights")
for what, more in (("preview", {}), ("send", {"notify": ["anna@x"]})):
    for name, want, change in (("a row the role does not see", 404, {"row_id": 2}), ("a table no page shows", 403, {"table_id": 11}),
                               ("a table of another company", 404, {"table_id": 99}), ("no such record", 404, {"row_id": 9})):
        reset()
        code, got = call(what, **dict(more, **change))
        check("%s, %s: %d" % (what, name, want), code == want and not SAVED, (code, got))
    reset()
    WHO["session"] = {"login": ""}
    check(what + ", nobody signed in: 401", call(what, **more)[0] == 401)

print("[4] malformed is 422")
reset()
bad = [{"table_id": x} for x in (0, -1, "10", 1.5, True, None, 2 ** 31, 10 ** 40, [], {})] + [{"row_id": x} for x in (0, "1", True, 2 ** 31, None)] + \
      [{"text": x} for x in ("", "  \n ", "\x00", None, 5, [], "x" * 4001, "&" * 4000)] + \
      [{"mention": x} for x in ("Anna", [1], [None], [""], ["@"], ["Nobody"], ["Adam"], ["Gone Person"], ["p%d@x" % i for i in range(21)], {})] + \
      [{"parent_comment_id": x} for x in (0, -1, "77", True, 2 ** 63, 78, 1.5)] + [{"body": "<b>x</b>"}, {"resolved": True}]
for what, more in (("preview", {}), ("send", {"notify": ["anna@x"]})):
    codes = [(b, call(what, **dict(more, **b))[0]) for b in bad]
    check("%s: %d bodies" % (what, len(bad)), all(c == 422 for _b, c in codes), [(str(b)[:60], c) for b, c in codes if c != 422])
    codes = [raw(what, x) for x in ("", "{", "[]", "null", '"x"', '{"table_id":10,"row_id":1,"text":"a \\ud800 b","notify":[]}',
                                    '{"table_id":10,"row_id":1,"text":"a","mention":["\\ud800"],"notify":[]}', '{"table_id":NaN,"row_id":1,"text":"a"}')]
    check(what + ": broken JSON and broken characters", all(c == 422 for c in codes), codes)
codes = [call("send", notify=x)[0] for x in (None, "anna@x", [1], {}, [None])] + [call("send")[0]]
check("send without a readable notify", all(c == 422 for c in codes), codes)
check("nothing was saved by any of them", not SAVED and not TOLD)
code, got = call("preview", mention=["Adam"])
check("two people of one name: both are named, so the program can ask", KEY("adam@x") in got["detail"] and KEY("adam2@x") in got["detail"] and "@x" not in got["detail"], got)
code, got = call("preview", text='<span class="edablo-mention" data-mention="adam@x">@Adam</span> hi', mention=None)
check("a mention typed as HTML is text and notifies nobody", code == 200 and got["notify"] == [] and got["silent"] == [], got)

ans = web.post("/api/comments/preview", json=dict(HI, table_id="10")).json()
check("an ordinary refusal answers as before, with the input", ans["detail"][0]["input"] == "10" and ans["detail"][0]["loc"] == ["body", "table_id"], ans)
import backend.main as main_app  # noqa: E402
check("the panel itself uses this answer", main_app.app.exception_handlers.get(RequestValidationError) is malformed)

print("[5] at most so many an hour")
reset()
one = dict(text="x", mention=None, notify=[])
codes = [call("send", **one)[0] for _ in range(cs.MAX_PER_HOUR + 2)]
check("the first %d are saved, then 429" % cs.MAX_PER_HOUR, codes == [200] * cs.MAX_PER_HOUR + [429] * 2 and len(SAVED) == cs.MAX_PER_HOUR, codes[-4:])
check("the preview still answers", call("preview", text="x", mention=None)[0] == 200)
WHO["session"] = {"login": "w@x", "pat": "tok2"}
check("another token has its own count", call("send", **one)[0] == 200)
reset()
[call("send", notify=["adam@x"]) for _ in range(cs.MAX_PER_HOUR + 5)]
check("refused ones are not counted", call("send", notify=["anna@x"])[0] == 200)

print("\n%s" % ("ALL PASS" if not FAILS else "FAILED: " + "; ".join(FAILS)))
sys.exit(1 if FAILS else 0)
