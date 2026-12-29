#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2617: nobody but the owner and a designer gets a colleague's sign-in address from an answer.

Real person_keys + the real row builders of the routes; the user table is replaced.
Run: python3 backend/scripts/test_person_keys.py   (no database, no network)
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ["FILE_TOKEN_KEY"] = "test-key"

import backend.tenant_users as TU  # noqa: E402
from backend import router_comments as RC  # noqa: E402
from backend.comments import parse_mentions, sanitize_body  # noqa: E402
from backend.person_keys import People, ref_for  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


TU.list_tenant_users = lambda tid: [
    {"email": "ala@example.org", "name": "Ala Nowak", "active": True},
    {"email": "jan@example.org", "name": "Jan Kos", "active": True},
    {"email": "gone@example.org", "name": "Ewa Dawna", "active": False},
    {"email": "bare@example.org", "name": "bare@example.org", "active": True}] if tid == "acme" else []


def cur(login, roles, view_as=None, **caps):
    return {"tenant_id": "acme", "session": {"login": login, "view_as": view_as}, "user": dict({"roles": roles}, **caps)}


TECH, OWNER = People(cur("Ala@example.org", ["role1"])), People(cur("boss@example.org", ["owner"]))
DESIGNER = People(cur("jan@example.org", ["role1"], designer=True))
k = TECH.ref("jan@example.org")

check("a colleague is a key, without an address", k.startswith("p-") and "@" not in k and "jan" not in k, k)
check("the key does not depend on letter case", TECH.ref("Jan@EXAMPLE.org") == k)
check("another workspace has another key for the same person", ref_for("beta", "jan@example.org") != k)
check("own login stays, also in other letter case", TECH.ref("ala@example.org") == "ala@example.org")
check("the owner sees addresses", OWNER.ref("jan@example.org") == "jan@example.org" and OWNER.address("jan@example.org"))
check("a designer who is not the owner sees them too", DESIGNER.ref("ala@example.org") == "ala@example.org" and DESIGNER.address("ala@example.org"))


def opened(roles, view_as=None, **caps):
    return People(cur("jan@example.org", roles, view_as, **caps)).address("ala@example.org") != ""


check("a developer designs, so sees them", opened(["role1"], developer=True))
check("a designer who views as a role gets what the role gets",
      not opened(["role1"], ["role1"], designer=True) and not opened(["role1"], ["role2", "owner"], designer=True))
check("View-As widens nothing: a technician with any preview in the session gets keys",
      not any(opened(["role1"], v) for v in (["owner"], "owner", ["role2"], ["designer"])))
check("the design right counts only on the person, not on the session or the request",
      not People(dict(cur("jan@example.org", ["role1"]), designer=True, role="role1")).open
      and not People({"tenant_id": "acme", "session": {"login": "jan@example.org", "designer": True}, "user": {"roles": ["role1"]}}).open)
check("T2624: a value read to be STORED in the history keeps the address", People(dict(cur("jan@example.org", ["role1"]), for_storage=True)).open
      and not People(dict(cur("jan@example.org", ["role1"]), for_storage="1")).open)
check("no person, no addresses", not People({"tenant_id": "acme"}).open and not People(None).open)
check("technical authors stay", [TECH.ref(x) for x in ("system", "n8n", None, "")] == ["system", "n8n", None, ""])

got = [TECH.entry({"id": 1, "actor": a}) for a in ("jan@example.org", "gone@example.org", "old@example.org", "bare@example.org", "n8n")]
check("history: names, also of a deactivated person", [g["actor_name"] for g in got] == ["Jan Kos", "Ewa Dawna", "old", "bare", "n8n"], got)
check("history: no address", "@" not in json.dumps(got), got)
check("history and users-map use one key", got[0]["actor"] == k)
check("the person filter takes a key, a name and one's own login",
      TECH.logins_for(k) == ["jan@example.org"] and "jan@example.org" in TECH.logins_for("jan kos") and TECH.logins_for("Ala@example.org") == ["ala@example.org"])
check("T2719: without the right to see addresses, another login matches nobody",
      TECH.logins_for("jan@example.org") == [] and OWNER.logins_for("jan@example.org") == ["jan@example.org"])

RAW = '<span class="edablo-mention" data-mention="jan@example.org">@Jan Kos</span> and ' \
      '<span class="edablo-mention" data-mention="gone@example.org">@gone@example.org</span> look'
row = (7, "jan@example.org", RAW, None, 1, None, False)
c = RC._row_dict(row, TECH)
check("comment: no address in author, name or body", "@acme" not in json.dumps(c) and c["author"] == k and c["author_name"] == "Jan Kos", c)
check("comment: the owner gets it as stored", RC._row_dict(row, OWNER)["body"] == RAW and RC._row_dict(row, OWNER)["author"] == "jan@example.org")
back = TECH.restore_mentions(sanitize_body(c["body"]))
check("a key in a mention becomes the login before it is stored", parse_mentions(back) == {"jan@example.org", "gone@example.org"}, back)
one = '<span class="edablo-mention" data-mention="jan@example.org">@Jan Kos</span> ok'
check("out and in again is the same text", TECH.restore_mentions(TECH.body(one)) == one)
left = '<span data-mention="left@example.org">@Left</span>'
check("an edit keeps a mention of somebody who left",
      parse_mentions(TECH.restore_mentions(TECH.body(left), also={"left@example.org"})) == {"left@example.org"})
check("a made-up key mentions nobody", parse_mentions(TECH.restore_mentions('<span data-mention="p-%s">x</span>' % ("0" * 20))) == {"p-" + "0" * 20})

told = []
RC.notify = lambda rec, kind, title, **kw: told.append((rec, title))
RC._reachable_recipients = lambda logins, *a: sorted(logins)
RC._notify_mentions({"ala@example.org"}, "jan@example.org", "acme", 1, 1, one)
check("a notification names the sender without the address", told == [("ala@example.org", "Jan Kos mentioned you in a comment")], told)

prop = {"id": "p", "created_by": "jan@example.org", "status_by": "ala@example.org", "proposal": {"ops": [
    {"kind": "comment.create", "target": {"notify": [{"login": "jan@example.org", "name": "Jan Kos"}]}, "payload": {"body": one}}]}}
before = json.dumps(prop)
out = TECH.proposal(prop)
check("a proposal: no address of a colleague", "jan@example.org" not in json.dumps(out) and out["created_by"] == "Jan Kos", out)
check("a proposal: own login stays, the stored row is untouched", out["status_by"] == "ala@example.org" and json.dumps(prop) == before)

TU.list_tenant_users = lambda tid: []
blind = People(cur("ala@example.org", ["role1"]))
cell = {"field_7": {"old": [{"id": 3, "name": "jan@example.org", "email": "jan@example.org"}], "new": [{"id": 3}]}, "row": {"Email": "client@example.org"}}
seen = TECH.entry({"actor": "n8n", "changes": cell})["changes"]
check("a person in a changed cell: no address, the rest as it was", "acme" not in json.dumps(seen) and seen["row"] == cell["row"] and seen["field_7"]["new"] == [{"id": 3}], seen)
check("the stored entry itself is not changed", cell["field_7"]["old"][0]["email"] == "jan@example.org")
check("a sentence that names a colleague", "@" not in TECH.sentence("applied at 10:00 by jan@example.org.") and TECH.sentence("by nobody") == "by nobody", TECH.sentence("applied at 10:00 by jan@example.org."))
check("an unreadable user table shows no address either", "@" not in json.dumps(blind.entry({"actor": "jan@example.org"})))

# T2693: the resolve route gives the steps like every other read of a proposal
from backend import router_ai_package as RP  # noqa: E402

STEP = {"kind": "comment.create", "target": {"notify": [{"login": "jan@example.org", "name": "jan@example.org"}]},
        "payload": {"body": '<p><span data-mention="jan@example.org">@jan@example.org</span></p>'}}
RP._require_row = lambda current, pid: None
RP.ai_proposals._stored = lambda tid, pid: ("applying", {"ops": [STEP]}, {})
got = RP.resolve_proposal("prp_1", {}, cur("ala@example.org", ["role1"]))
check("resolve: no address of a colleague", "jan@example.org" not in json.dumps(got) and got["ops"][0]["kind"] == "comment.create", got)
got = RP.resolve_proposal("prp_1", {}, cur("boss@example.org", ["owner"]))
check("resolve: the owner gets the step as stored", got["ops"] == [STEP], got)

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "all passed"))
sys.exit(1 if FAILS else 0)
