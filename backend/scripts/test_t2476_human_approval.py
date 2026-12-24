#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2476 R2-43 (second Gemini audit, 2026-12-18): a HIGH-RISK proposal is applied from a
connector only after a PERSON approved it in the panel. Until now the connector read the
object's name from edablo and sent it back (confirm_name), so a model steered by text in a
record could confirm itself.

  1. a token with confirm + confirm_destructive + the right name, no approval -> 403
     `approval_required`, nothing moves;
  2. a token can never approve (403) -- only a signed-in person;
  3. the person types the name (rule c of T2113), an owner or the one who asked;
  4. an approval is used ONCE and expires;
  5. the name the PERSON typed is the one checked at apply; what the token sends is ignored.

Run: python3 backend/scripts/test_t2476_human_approval.py
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_backup, ai_proposals, router_ai_builder as rb  # noqa: E402
from backend import permissions as _perm  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ((" -- " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)


def call(fn):
    try:
        return 200, fn()
    except HTTPException as e:
        return e.status_code, e.detail


OP = {"kind": "field.delete", "method": "DELETE", "endpoint": "/api/raw/tables/{table_id}/fields/{field_id}",
      "target": {"tableId": 10, "fieldId": 500}, "payload": None}
PID, LOUD, PANEL = "prp_000000000001", "prp_000000000002", "prp_000000000003"
ROWS = {
    PID: {"id": PID, "tenant_id": "sb", "risk": "high", "status": "proposed", "token_id": "tok_1",
          "source": "mcp", "created_by": "owner@x", "proposal": {"id": PID, "ops": [OP]}},
    LOUD: {"id": LOUD, "tenant_id": "sb", "risk": "high", "status": "proposed", "token_id": "tok_1",
           "source": "mcp", "created_by": "owner@x",
           "proposal": {"ops": [dict(OP, kind="field.create", method="POST", payload={"name": "x", "type": "text"})]}},
    PANEL: {"id": PANEL, "tenant_id": "sb", "risk": "high", "status": "proposed", "token_id": None,
            "source": "assistant", "created_by": "owner@x", "proposal": {"id": PANEL, "ops": [OP]}},
}
CALLS = []
STATE = {"switch": True, "connector": True, "name": "Qty", "role": "owner", "now": datetime.datetime(2026, 12, 20, 12, 0)}

OWNER = {"tenant_id": "sb", "session": {"login": "owner@x"}, "role": "owner", "roles": ["owner"], "designer": True}
OTHER = {"tenant_id": "sb", "session": {"login": "des@x"}, "role": "designer", "roles": ["role1"], "designer": True}
TOKEN = {"tenant_id": "sb", "session": {"login": "owner@x", "pat": "tok_1"}, "role": "owner", "roles": ["owner"],
         "designer": True}

rb._require = lambda current: current
rb._count_usage = lambda current, what: None
rb._audit = lambda current, pid, to, row, **kw: CALLS.append(("audit", pid, to))
rb.proposal_freshness.safe_sweep = lambda *a, **k: None     # no database here
rb.sse_manager.push_tenant_event = lambda *a, **k: None
ai_proposals.get = lambda tid, pid: (dict(ROWS[pid]) if pid in ROWS and ROWS[pid]["tenant_id"] == tid else None)
ai_proposals.token_may_drive = lambda row, tok: True


def fake_transition(tid, pid, to, **kw):
    CALLS.append(("transition", pid, to))
    return dict(ROWS[pid], status=to)


def fake_approve(tid, pid, *, by, name, minutes):
    if ROWS[pid]["status"] not in ("proposed", "failed"):
        return None
    ROWS[pid]["approval"] = {"by": by, "name": name,
                             "expires_at": STATE["now"] + datetime.timedelta(minutes=minutes), "used_at": None}
    CALLS.append(("approve", pid, by, name, minutes))
    return dict(ROWS[pid])


def fake_consume(tid, pid):
    a = ROWS[pid].get("approval")
    if not a or a["used_at"] or a["expires_at"] <= STATE["now"]:
        return None
    a["used_at"] = STATE["now"]
    return dict(a)


ai_proposals.transition = fake_transition
ai_proposals.store_backup = lambda tid, pid, backup: dict(ROWS[pid], status="applying", backup=backup)
if hasattr(ai_proposals, "approve"):
    ai_proposals.approve = fake_approve
    ai_proposals.consume_approval = fake_consume


class FakeCtx:
    def __init__(self, current):
        pass

    def high_risk_enabled(self):
        return STATE["switch"]

    def high_risk_connector_enabled(self):
        return STATE["switch"] and STATE["connector"]


rb.LiveContext = FakeCtx
_perm.effective_role = lambda current: current.get("role") if current is not TOKEN else STATE["role"]
ai_backup.object_name = lambda proposal: STATE["name"]
ai_backup.make = lambda current, proposal, pid: {"kind": "field.delete", "exported": 4, "rowCount": 4,
                                                 "truncated": False, "snapshot": None}

FULL = {"confirm": True, "confirm_destructive": True, "confirm_name": "Qty"}


def apply(current=TOKEN, body=FULL, pid=PID):
    return call(lambda: rb.set_status(pid, dict({"to": "applying"}, **body), current))


def approve(current, body, pid=PID):
    if not hasattr(rb, "approve_proposal"):
        return 0, "no approve route"
    return call(lambda: rb.approve_proposal(pid, body, current))


def moved():
    return any(c[0] == "transition" for c in CALLS)


print("1. the echoed name alone")
st, d = apply()
check("token + confirm + confirm_destructive + the right name, nobody approved -> 403", st == 403, (st, d))
check("...the refusal is `approval_required` and carries the link to the panel",
      isinstance(d, dict) and d.get("code") == "approval_required" and PID in str(d.get("preview")), d)
check("...and nothing moved", not moved(), CALLS)
st, d = apply(pid=LOUD, body={"confirm": True, "confirm_destructive": True})
check("a loud review (risk high, no destructive kind) from a token needs the approval too", st == 403, (st, d))
CALLS.clear()

print("2. who approves")
st, d = approve(TOKEN, {"confirm_name": "Qty"})
check("a token cannot approve -> 403", st == 403, (st, d))
check("...and no approval was stored", not ROWS[PID].get("approval"))
st, d = approve(OTHER, {"confirm_name": "Qty"})
check("a designer who is neither an owner nor the one who asked -> 403", st == 403, (st, d))
st, d = approve(OWNER, {})
check("the owner without the typed name -> 400 confirm_name", st == 400 and isinstance(d, dict)
      and d.get("code") == "confirm_name", (st, d))
st, d = approve(OWNER, {"confirm_name": "qty"})
check("the owner with a wrong name -> 400", st == 400, (st, d))
STATE["connector"] = False
st, d = approve(OWNER, {"confirm_name": "Qty"})
check("connector switch off -> 403 naming Workspace > AI", st == 403 and "Workspace > AI" in str(d), (st, d))
STATE["connector"] = True
st, d = approve(OWNER, {"confirm_name": "Qty"}, pid=PANEL)
check("a proposal no connector made is not approved, it is applied on the page -> 400", st == 400, (st, d))
check("...nothing stored so far", not any(c[0] == "approve" for c in CALLS), CALLS)
st, d = approve(OWNER, {"confirm_name": " Qty "})
check("the owner with the exact name -> 200", st == 200, (st, d))
check("...stored with the typed name, for a short time", any(c[0] == "approve" and c[3] == "Qty" and 0 < c[4] <= 30
                                                              for c in CALLS), CALLS)
check("...and audited", ("audit", PID, "approved") in CALLS, CALLS)
CALLS.clear()

print("3. the approved apply")
st, d = apply(body={"confirm": True, "confirm_name": "Qty"})
check("still needs confirm_destructive from the connector -> 400", st == 400, (st, d))
st, d = apply(body={"confirm": True, "confirm_destructive": True, "confirm_name": "something else"})
check("approved: applies; the name the TOKEN sends is ignored", st == 200 and d["status"] == "applying", (st, d))
CALLS.clear()
st, d = apply()
check("the approval is used ONCE: a second apply -> 403", st == 403 and not moved(), (st, d))

print("4. it expires, and the object must still carry the approved name")
approve(OWNER, {"confirm_name": "Qty"})
STATE["now"] += datetime.timedelta(minutes=31)
st, d = apply()
check("an approval older than its window -> 403", st == 403 and not moved(), (st, d))
approve(OWNER, {"confirm_name": "Qty"})
STATE["name"] = "Quantity"
st, d = apply(body={"confirm": True, "confirm_destructive": True, "confirm_name": "Quantity"})
check("renamed after the approval -> refused, even when the token sends the new name", st == 400 and not moved(), (st, d))
STATE["name"] = "Qty"

print("5. the loud review and the panel")
st, d = approve(OWNER, {}, pid=LOUD)
check("a loud review is approved without a name", st == 200, (st, d))
st, d = apply(pid=LOUD, body={"confirm": True, "confirm_destructive": True})
check("...and then applies", st == 200, (st, d))
st, d = call(lambda: rb.set_status(PANEL, {"to": "applying", "confirm_name": "Qty"}, OWNER))
check("a person applying on the page is unchanged (typed name, no approval)", st == 200, (st, d))
ROWS[PID]["status"] = "applied"
st, d = call(lambda: rb.set_status(PID, {"to": "undone", "inverse_ops": []}, TOKEN))
check("the owner's connector still undoes without an approval", st == 200, (st, d))
st, d = approve(OWNER, {"confirm_name": "Qty"})
check("an applied proposal cannot be approved -> 409", st == 409, (st, d))

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
