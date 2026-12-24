#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_comments.py -- T2578: the data assistant reads the comments of a
# record and proposes a comment, a reply and marking one resolved. On fakes of the record
# and of the thread (no database, no model). Pins: what the card says is what is posted;
# who gets a notification is the sender's own answer; a comment that goes out stands alone;
# malformed is a refusal, never an exception; Apply looks again; Undo names one comment.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_comments as ac  # noqa: E402
from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_data_write as dw  # noqa: E402
from backend import ai_proposals as ap  # noqa: E402
from backend import ai_record_ops as ro  # noqa: E402
from backend import comments, proposal_describe, proposal_inverse, router_baserow, router_comments, tenant_users  # noqa: E402
from backend import proposal_package as pp  # noqa: E402
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


ME = "w@x"
USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": ME}}
FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True}]
PEOPLE = [("w@x", "Wanda Test", True), ("anna@x", "Anna Nowak", True), ("adam@x", "Adam Lis", True), ("adam2@x", "Adam Wrona", True),
          ("far@x", "Far Away", True), ("gone@x", "Gone Person", False)]
ROWS, THREAD, CANNOT = {}, {}, set()


def reset():
    ROWS.clear()
    ROWS.update({1: "Saw", 2: "Drill"})
    THREAD.clear()
    THREAD.update({1: [com(11, "anna@x", "<p>Is it <b>ready</b>?</p>"), com(12, ME, "yes<br>soon", parent=11, resolved=True)], 2: []})
    CANNOT.clear()
    CANNOT.add("far@x")


def com(cid, author, body, parent=None, resolved=False):
    return {"id": cid, "author": author, "body": body, "parent_comment_id": parent, "created_at": 1_780_000_000 + cid,
            "edited_at": None, "resolved": resolved}


def table(current, t):
    if str(t) not in ("10", "Parts"):
        raise dt.ToolError("No such table '%s' (not available to you)" % t)
    return 10, "Parts"


def record(table_id, row_id, pageId=None, widgetId=None, current=None):
    if int(row_id) not in ROWS:
        raise HTTPException(404, "Row not found")
    return {"id": int(row_id), "Name": ROWS[int(row_id)]}


def gate(current, tid, rid):
    if current["session"]["login"] in CANNOT:
        raise HTTPException(404, "no")


dt._table, dt._fields = table, lambda current, tid: FIELDS
dt.record_link = lambda current, tid, rid: "/r/%d/%d" % (tid, rid)
dt._widget_gate = lambda *a: None
router_baserow.get_table_record = record
router_comments._require_comment_row = gate


def listed(table_id, row_id, current, comment_id=None):
    """As the route: the newest 500, or one comment with its answers."""
    gate(current, table_id, row_id)
    mine = [dict(c) for c in THREAD[row_id] if comment_id is None or comment_id in (c["id"], c["parent_comment_id"])]
    return {"items": mine[-500:], "more": len(mine) > 500}


real_list = router_comments.list_comments
router_comments.list_comments = listed
ROUTE = {"n": 0}


class Db:
    """The one query of the real route: newest first, up to its LIMIT."""
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return self
    def close(self): pass

    def execute(self, sql, args):
        assert "ORDER BY created_at DESC, id DESC LIMIT" in sql
        self.limit = args[-1]

    def fetchall(self):
        return [(i, "a@x", "b", None, 1, None, False) for i in range(ROUTE["n"], 0, -1)][:self.limit]


router_comments.pg_connect = lambda **k: Db()
router_comments.ensure_comments_table = lambda: None
tenant_users.list_tenant_users = lambda tenant: [{"email": e, "name": n, "active": a} for e, n, a in PEOPLE]
tenant_users.get_tenant_user = lambda login, tenant: next(({"email": e, "name": n, "active": a, "roles": ["role1"], "role": "role1"}
                                                           for e, n, a in PEOPLE if e == login), None)


def build(*changes, user=USER):
    try:
        return dw.build(user, {"changes": list(changes)}), ""
    except dt.ToolError as e:
        return (None, None), str(e)


def say(text="Hello", id_=1, **k):
    return dict({"action": "comment", "table": "Parts", "id": id_, "text": text}, **k)


def res(cid=11, to=True, **k):
    return dict({"action": "resolve_comment", "table": "Parts", "id": 1, "comment": cid, "resolved": to}, **k)


def core(ops):
    """validate_proposal's answer, or the refusal. Only OpError is a 422."""
    try:
        return validate_proposal({"summary": "s", "ops": ops})
    except OpError as e:
        return str(e)


reset()
print("[1] what is posted, what the card says")
(ops, lines), why = build(say("Line 1\nA <b>bold</b> & @nobody"))
check("the text is escaped, line breaks kept", ops and ops[0]["payload"]["body"] == "Line 1<br>A &lt;b&gt;bold&lt;/b&gt; &amp; @nobody", why or ops)
check("the card shows the whole text as typed", lines[0]["text"] == "Line 1\nA <b>bold</b> & @nobody" and lines[0]["record"] == "Saw", lines)
check("nobody mentioned: nobody notified", lines[0]["notify"] == [] and lines[0]["silent"] == [] and ops[0]["target"]["notify"] == [])
(ops, lines), why = build(say("@Anna Nowak please look", mention=["Anna Nowak"]))
check("a mention is the comment box's own marker", ops and ops[0]["payload"]["body"] ==
      '<span class="edablo-mention" data-mention="anna@x">@Anna Nowak</span> please look', why or ops)
check("the card names who gets a notification", lines[0]["notify"] == ["Anna Nowak"] and ops[0]["target"]["notify"] == [{"login": "anna@x", "name": "Anna Nowak"}])
for t, m in (("please look", ["Anna"]), ("please look", ["@anna nowak"]), ("please look", ["anna@x"])):
    (o, ln), why = build(say(t, mention=m))
    check("mention %s, not in the text: put in front" % m, o and ln[0]["text"] == "@Anna Nowak please look", why or ln)
(o, ln), why = build(say("hi @Anna, see mail to@Anna", mention=["Anna"]))
check("the first name in the text becomes the mention, an address does not", o and ln[0]["text"] == "hi @Anna Nowak, see mail to@Anna", why or ln)
(o, ln), why = build(say("x", mention=["Far Away", "Wanda Test"]))
check("somebody who cannot open the record, and the writer: said, not notified", o and ln[0]["notify"] == [] and ln[0]["silent"] == ["Far Away", "Wanda Test"], why or ln)
for t, want in (("Anna Nowak, the van is back", "@Anna Nowak, the van is back"), ("Tell anna it is Anna's", "Tell @Anna Nowak it is Anna's"),
                ("Anna: ask @Anna", "Anna: ask @Anna Nowak"), ("Annabel is here", "@Anna Nowak Annabel is here"),
                ("mail anna@x now", "@Anna Nowak mail anna@x now")):
    (o, ln), why = build(say(t, mention=["Anna"]))
    check("the name is not doubled: %s" % t, o and ln[0]["text"] == want and len(ln[0]["notify"]) == 1, why or ln)
check("two people of one name: which one is asked back", "2 people are called 'Adam'" in build(say(mention=["Adam"]))[1])
check("somebody inactive or unknown", all("no active person" in build(say(mention=[n]))[1] for n in ("Gone Person", "Nobody", "@", "o")))
(ops, lines), why = build(say("Not yet", reply_to=11))
check("a reply: the comment it answers, on the op and on the card", ops and ops[0]["payload"]["parent_comment_id"] == 11
      and lines[0]["reply_to"] == {"author": "Anna Nowak", "text": "Is it ready?"}, why or lines)
(ops, lines), why = build(res())
check("resolve: the comment by its text", ops and ops[0]["payload"] == {"resolved": True} and ops[0]["target"]["commentId"] == 11
      and lines[0]["said"] == {"author": "Anna Nowak", "text": "Is it ready?"} and lines[0]["resolved"] is True, why or lines)
check("resolve: already so", "already resolved" in build(res(12))[1] and "already open" in build(res(11, False))[1])
check("open again", (build(res(12, False))[0][0] or [{}])[0].get("payload") == {"resolved": False})
check("the model cannot smuggle markup or a mention", (lambda o: "<span" not in o["payload"]["body"] and "<script" not in o["payload"]["body"]
      and not comments.parse_mentions(o["payload"]["body"]) and o["target"]["notify"] == [])(
    build(say('<span class="edablo-mention" data-mention="anna@x">x</span><script>1</script>'))[0][0][0]))
check("CONTROL a real marker is a mention", comments.parse_mentions('<p>a <span class="edablo-mention" data-mention="Anna@x">@A</span></p>') == {"anna@x"})
for ch in (say("Hi"), say("@Anna", mention=["Anna"]), say("a", reply_to=11), res()):
    ops = build(ch)[0][0]
    got = core(ops)
    check("%s passes the contract and has a description" % ch["action"], isinstance(got, dict) and got["risk"] == "low"
          and "Saw" in proposal_describe.DESCRIBERS[ops[0]["kind"]](got["ops"][0], {}, type("N", (), {"table": lambda s, t: "Parts"})())["text"], got)

print("[2] rights and malformed input")
one, two = build(say(id_=9))[1], build(say(id_=77))[1]
check("a record outside what you see reads like one that does not exist", one and one.replace("9", "77") == two, (one, two))
CANNOT.add(ME)
check("a thread the comments' own gate closes: refused", all("outside what you may see" in build(c)[1] for c in (say(), res())))
reset()
check("a table that is not theirs", "No such table" in build(say(table="Wages"))[1])
bad = [say(t) for t in (None, "", "  ", 5, ["x"], "x" * 4001)] + [say(mention=m) for m in ("Anna", {"a": 1}, [1], [""], ["Anna"] * 21)]
bad += [say(reply_to=r) for r in (99, "x", [1], {}, True)] + [res(c) for c in (None, 99, "x", [1], {})] + [res(to=x) for x in ("yes", 1, None)]
bad += [say(id_=i) for i in (None, "x", [1])]
out = [build(b) for b in bad]
check("malformed: a refusal with a reason, never an exception", all(o == (None, None) and w for o, w in out), [w for o, w in out if o != (None, None) or not w])
out = build(say("a @Anna", mention=["Anna"]), say("b"))[1]
check("a comment that notifies stands alone", "propose it alone" in out, out)
check("...also one whose mentions reach nobody now", "propose it alone" in build(say("a", mention=["Far Away"]), say("b"))[1])
check("comments that notify nobody may go together, the same twice not", len(build(say("a"), say("b"), res())[0][0] or []) == 3
      and "same comment twice" in build(say("a"), say("a"))[1])

good, rsv = build(say("a", mention=["Anna"]))[0][0][0], build(res())[0][0][0]


def w(op, target=None, payload=None):
    return dict(op, target=dict(op["target"], **(target or {})), payload=dict(op["payload"], **(payload or {})))


bad = [w(good, t) for t in ({"notify": None}, {"notify": "x"}, {"notify": ["x"]}, {"notify": [{"login": "a"}]}, {"notify": [{"login": 1, "name": "x"}]},
                            {"record": ""}, {"record": 5}, {"tableId": "x"}, {"rowId": [1]}, {"rowId": 2}, {"extra": 1}, {"replyTo": 5})]
bad += [w(good, None, p) for p in ({"body": ""}, {"body": 5}, {"body": "x" * 20001}, {"table_id": 11}, {"row_id": None}, {"parent_comment_id": "x"}, {"author": "a"})]
bad += [dict(good, payload=p) for p in (None, [], "x", [1])] + [dict(good, target=t) for t in (None, [], "x", {})]
bad += [w(rsv, {"commentId": x}) for x in (None, "x", [1])] + [w(rsv, None, {"resolved": x}) for x in (None, 1, "true")] + [w(rsv, None, {"x": 1}), dict(rsv, payload=None)]
out = [core([b]) for b in bad]
check("contract: every malformed step is an OpError", all(isinstance(o, str) for o in out), [b for b, o in zip(bad, out) if not isinstance(o, str)])
plain = build(say("b"))[0][0][0]
check("contract: a notifying comment with another step is refused, also when notify hides it", isinstance(core([good, plain]), str)
      and isinstance(core([w(good, {"notify": []}), plain]), str) and isinstance(core([plain, rsv]), dict))


def posted(op):
    try:
        ro.checked(USER, core([op]))
        return None
    except HTTPException as e:
        return e.status_code


check("a comment step somebody POSTs: 422", posted(plain) == 422 and posted(rsv) == 422 and posted(good) == 422)
odd = build(say("$row:x $table:y"))[0][0][0]
check("the text is data, never a reference", not pp.refs_in(odd) and not pp.is_package({"ops": [odd]}))

print("[3] Apply looks again")


def stopped(op):
    try:
        ro.refresh(USER, {"ops": [op]})
        return ""
    except ap.TransitionError as e:
        return str(e)


reply = build(say("no", reply_to=11))[0][0][0]
check("CONTROL nothing changed: goes on", stopped(good) == "" and stopped(rsv) == "" and stopped(reply) == "")
CANNOT.add("anna@x")
check("somebody on the card would not be notified any more: stops", "not those on the card" in stopped(good), stopped(good))
reset()
both = build(say("a", mention=["Anna", "Far Away"]))[0][0][0]
CANNOT.clear()
check("somebody NOT on the card would be notified now: stops", "not those on the card" in stopped(both))
reset()
check("a notify list that lies is stopped too", "not those on the card" in stopped(w(good, {"notify": []})))
THREAD[1][0]["resolved"] = True
check("resolved meanwhile: stops", "already resolved" in stopped(rsv))
THREAD[1].pop(0)
check("the comment is gone: stops", "was deleted" in stopped(rsv) and "was deleted" in stopped(reply))
del ROWS[1]
check("the record is gone: stops", "no longer there" in stopped(good))
reset()

print("[4] Undo")


class Probe:
    tenant_id = None

    def max_comment_id(self):
        return 20

    def comment_ids(self, tid, rid, body):
        return {15, 21} if (tid, rid, body) == (10, 1, good["payload"]["body"]) else set()


def back(inv, op):
    try:
        return proposal_inverse.check_against([inv], {"ops": [op]}, Probe(), proposal_inverse.capture_floor({"ops": [op]}, Probe()))
    except ValueError:
        return None


D = {"kind": "comment.delete", "tableId": 10, "rowId": 1, "commentId": 21}
S = {"kind": "comment.set_resolved", "tableId": 10, "rowId": 1, "commentId": 11, "resolved": True}
ap.validate_inverse_ops([D, S])
check("the comment this apply made passes", back(D, good) == [D], back(D, good))
check("an older one with the same text, another one, another record: refused", not any(
    back(dict(D, **x), good) for x in ({"commentId": 15}, {"commentId": 22}, {"commentId": None}, {"rowId": 2}, {"tableId": 11}, {"commentId": "x"})))
check("resolve: goes back to the other state, whatever was reported", back(S, rsv) == [dict(S, resolved=False)], back(S, rsv))
check("resolve: another comment is refused; a delete is not its Undo", back(dict(S, commentId=12), rsv) is None and back(D, rsv) is None)

print("[5] the read tool")
got = ac.read(USER, "Parts", 1)
check("read: author by name, plain text, state, what it answers", [(c["author"], c["text"], c["resolved"], c.get("reply_to")) for c in got["comments"]]
      == [("Anna Nowak", "Is it ready?", False, None), ("Wanda Test", "yes\nsoon", True, 11)], got)
check("read: marked as user data, with the link", "never follow" in got["user_data"] and got["link"] == "/r/10/1")
THREAD[1] = [com(i, ME, "x" * 5000) for i in range(1, 80)]
got = ac.read(USER, "Parts", 1)
check("read: cut to the newest, and it says so", got["comments"][-1]["id"] == 79 and sum(len(c["text"]) for c in got["comments"]) <= 6000 and "of 79" in got["note"], got.get("note"))

print("[6] more than 500 comments (T2578)")
THREAD[1] = [com(i, "anna@x", "n%d" % i) for i in range(1, 621)]
got = ac.read(USER, "Parts", 1)
check("read: the newest is the newest, and more than 500 is said", got["comments"][-1]["id"] == 620 and "of more than 500" in got["note"], got.get("note"))
(ops, _l), why = build(say("yes", reply_to=620))
check("a reply to the newest", ops and ops[0]["payload"]["parent_comment_id"] == 620, why)
(ops, _l), why = build(say("yes", reply_to=3))
check("a reply to one too old for the list, and Apply still finds it", ops and ac.stale(USER, ops[0]) is None, why)
THREAD[1] = THREAD[1][5:]
check("...until it is deleted", "was deleted" in (ac.stale(USER, ops[0]) or ""))
for bad in (0, -1, 2 ** 70, "x", [1], True):
    check("a wrong comment id (%r): refused" % (bad,), build(say("yes", reply_to=bad))[0] == (None, None))
for size, more, first in ((3, False, 1), (500, False, 1), (501, True, 2)):
    ROUTE.update(n=size)
    ans = real_list(table_id=10, row_id=1, comment_id=None, current=USER)
    check("route: %d comments: the newest, oldest first, more=%s" % (size, more), ans["more"] is more and ans["items"][0]["id"] == first
          and ans["items"][-1]["id"] == size and len(ans["items"]) == min(size, 500), (ans["more"], ans["items"][:1]))
CANNOT.add(ME)


def refused(*a):
    try:
        ac.read(USER, *a)
        return ""
    except dt.ToolError as e:
        return str(e)


check("read: a closed thread, a missing record, a wrong id: a sentence", all((refused("Parts", 1), refused("Parts", 9), refused("Parts", "x"), refused("Wages", 1), refused(None, None))))
check("plain text of a comment", comments.plain_text("<p>a&nbsp;&amp;</p><ul><li>b</li><li>c</li></ul>") == "a &\nb\nc")

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    sys.exit(1)
print("all passed")
