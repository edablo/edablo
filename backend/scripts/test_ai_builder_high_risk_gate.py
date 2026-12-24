#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_builder_high_risk_gate.py -- T2113: the four rules of a
# HIGH-RISK proposal on POST /api/ai-builder/proposals/{id}/status, exercised on
# the REAL route function with the store, the tenant switch and the backup faked.
# No database, no token minted: `current` is built by hand, once as a cookie
# session and once as a PAT principal (session.pat set) -- exactly the two shapes
# deps.get_current_user hands the route.
#
#   a. a token never applies (403) and never UNDOES (403) a high-risk proposal;
#   b. the tenant switch off -> 403 naming Workspace > AI, no lock, no backup;
#   c. confirm_name missing / wrong -> 400 with the expected name; nothing moves;
#   d. T2146: the lock is taken FIRST and the backup is made under it (two
#      clicks used to make two exports before the second met its 409); a backup
#      that cannot be made (409) hands the lock back to `proposed`.
#   + risk `high` WITHOUT a high-risk kind (a loud review) needs none of it.
#
#   python3 backend/scripts/test_ai_builder_high_risk_gate.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_backup, ai_proposals, router_ai_builder as rb  # noqa: E402
from backend import proposal as pr  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)


def status_of(fn):
    try:
        fn()
        return 200
    except HTTPException as e:
        return e.status_code


def detail_of(fn):
    try:
        fn()
        return None
    except HTTPException as e:
        return e.detail


OP = {"kind": "field.delete", "method": "DELETE", "endpoint": "/api/raw/tables/{table_id}/fields/{field_id}",
      "target": {"tableId": 10, "fieldId": 500}, "payload": None}
HIGH = {"id": "prp_000000000001", "tenant_id": "sb", "risk": "high", "status": "proposed", "token_id": None,
        "source": "assistant", "proposal": {"id": "prp_000000000001", "ops": [OP]}}
LOUD = dict(HIGH, id="prp_000000000002", proposal={"ops": [dict(OP, kind="field.create", method="POST",
                                                                  endpoint="/api/raw/tables/{table_id}/fields",
                                                                  payload={"name": "x", "type": "text"})]})
ROWS = {HIGH["id"]: dict(HIGH), LOUD["id"]: dict(LOUD)}
CALLS = []
STATE = {"switch": True, "name": "Qty", "backup_fails": False}

COOKIE = {"tenant_id": "sb", "session": {"login": "owner@x"}, "role": "owner", "roles": ["owner"], "designer": True}
TOKEN = {"tenant_id": "sb", "session": {"login": "owner@x", "pat": "tok_1"}, "role": "owner", "roles": ["owner"],
         "designer": True}


# ── fakes ─────────────────────────────────────────────────────────────────────
rb._require = lambda current: current
rb._count_usage = lambda current, what: None
rb._audit = lambda current, pid, to, row, **kw: CALLS.append(("audit", pid, to))
ai_proposals.get = lambda tid, pid: (dict(ROWS[pid]) if pid in ROWS and ROWS[pid]["tenant_id"] == tid else None)
ai_proposals.token_may_drive = lambda row, tok: True   # T2098 is not under test here


def fake_transition(tid, pid, to, **kw):
    CALLS.append(("transition", pid, to, kw.get("error")))
    if STATE.get("lock_held"):
        raise ai_proposals.TransitionError("proposal %s is already being applied" % pid)
    return dict(ROWS[pid], status=to)


def fake_store_backup(tid, pid, backup):
    CALLS.append(("store_backup", pid, backup))
    return dict(ROWS[pid], status="applying", backup=backup)


ai_proposals.transition = fake_transition
ai_proposals.store_backup = fake_store_backup
# T2476 (R2-43): a token applies only what a person approved in the panel; the name the
# person typed travels in the approval. Its own rules: test_t2476_human_approval.py.
STATE["approved"] = "Qty"
ai_proposals.consume_approval = lambda tid, pid: ({"by": "owner@x", "name": STATE["approved"]}
                                                  if STATE["approved"] is not None else None)


class FakeCtx:
    def __init__(self, current):
        pass

    def high_risk_enabled(self):
        return STATE["switch"]

    def high_risk_connector_enabled(self):   # T2227: both switches
        return STATE["switch"] and STATE["connector"]


rb.LiveContext = FakeCtx
STATE.update(connector=False, role="owner")
from backend import permissions as _perm  # noqa: E402
_perm.effective_role = lambda current: STATE["role"]   # T2227: the live owner check
ai_backup.object_name = lambda proposal: STATE["name"]


def fake_make(current, proposal, pid):
    CALLS.append(("backup", pid))
    if STATE["backup_fails"]:
        raise HTTPException(409, "A data snapshot is required before this change and could not be made")
    return {"kind": "field.delete", "exported": 4, "rowCount": 4, "truncated": False, "snapshot": None}


ai_backup.make = fake_make

PID = HIGH["id"]


def go(current, to, body=None, pid=PID):
    return rb.set_status(pid, dict({"to": to}, **(body or {})), current)


# ── a. token ──────────────────────────────────────────────────────────────────
print("[a] token")
check("token applying a high-risk proposal -> 403 (even with confirm and name)",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_name": "Qty"})) == 403)
ROWS[PID]["status"] = "applied"
check("token undoing a high-risk proposal -> 403",
      status_of(lambda: go(TOKEN, "undone")) == 403)
ROWS[PID]["status"] = "proposed"
check("...and no transition and no backup ran", not any(c[0] in ("transition", "backup") for c in CALLS))
d = detail_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True, "confirm_name": "Qty"}))
check("T2227: with high_risk_connector off the refusal names Workspace > AI", "Workspace > AI" in str(d), d)
CALLS.clear()

# ── T2227: the owner's connector under both switches ─────────────────────────
print("[T2227] owner connector")
STATE["connector"] = True
d = detail_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_name": "Qty"}))
check("no confirm_destructive -> 400 code confirm_destructive",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_name": "Qty"})) == 400
      and isinstance(d, dict) and d.get("code") == "confirm_destructive", d)
check("confirm_destructive must be the boolean true",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_destructive": "yes",
                                               "confirm_name": "Qty"})) == 400)
check("no confirm at all -> 400 (rule 1 of T2072 still first)",
      status_of(lambda: go(TOKEN, "applying", {"confirm_destructive": True, "confirm_name": "Qty"})) == 400)
STATE["role"] = "designer"
check("a DESIGNER's token (not the owner) -> 403 even with everything",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True,
                                               "confirm_name": "Qty"})) == 403)
STATE["role"] = "owner"
STATE["switch"] = False
check("high_risk_ops off (connector switch on) -> 403",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True,
                                               "confirm_name": "Qty"})) == 403)
STATE["switch"] = True
STATE["approved"] = None
d = detail_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True, "confirm_name": "Qty"}))
check("T2476: the right name from the token, no person approved -> 403 approval_required",
      isinstance(d, dict) and d.get("code") == "approval_required", d)
STATE["approved"] = "qty"
d = detail_of(lambda: go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True, "confirm_name": "Qty"}))
check("T2476: approved under a name the object no longer has -> 400 approval_stale",
      isinstance(d, dict) and d.get("code") == "approval_stale", d)
STATE["approved"] = "Qty"
check("...nothing moved so far", not any(c[0] in ("transition", "backup") for c in CALLS), CALLS)
row = go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True})
check("approved by a person -> applying, lock FIRST, then the backup, stored on the row",
      row["status"] == "applying" and [c[0] for c in CALLS[:3]] == ["transition", "backup", "store_backup"]
      and row["backup"]["exported"] == 4, CALLS)
check("...and the change is audited (history)", ("audit", PID, "applying") in CALLS, CALLS)
CALLS.clear()
ROWS[PID]["status"] = "applied"
row = go(TOKEN, "undone", {"inverse_ops": []})
check("the owner connector may UNDO it (trash restore runs in the connector)", row["status"] == "undone")
STATE["role"] = "designer"
check("...a designer token may not", status_of(lambda: go(TOKEN, "undone")) == 403)
STATE["role"] = "owner"
ROWS[PID]["status"] = "proposed"
STATE["connector"] = False
CALLS.clear()

# ── b. tenant switch ──────────────────────────────────────────────────────────
print("[b] tenant switch")
STATE["switch"] = False
d = detail_of(lambda: go(COOKIE, "applying", {"confirm_name": "Qty"}))
check("switch off -> 403 naming Workspace > AI",
      status_of(lambda: go(COOKIE, "applying", {"confirm_name": "Qty"})) == 403 and "Workspace > AI" in str(d), d)
check("...no lock, no backup", not CALLS, CALLS)
STATE["switch"] = True

# ── c. confirm_name ───────────────────────────────────────────────────────────
print("[c] typed name")
d = detail_of(lambda: go(COOKIE, "applying"))
check("no confirm_name -> 400 with the expected name",
      status_of(lambda: go(COOKIE, "applying")) == 400 and isinstance(d, dict) and d.get("expected") == "Qty"
      and d.get("code") == "confirm_name", d)
check("wrong name -> 400", status_of(lambda: go(COOKIE, "applying", {"confirm_name": "qty"})) == 400)
check("...nothing moved", not CALLS, CALLS)
STATE["name"] = None
check("object gone (renamed/deleted meanwhile) -> 409",
      status_of(lambda: go(COOKIE, "applying", {"confirm_name": "Qty"})) == 409)
STATE["name"] = "Qty"
CALLS.clear()

# ── d. the lock first, the backup under it (T2146) ────────────────────────────
print("[d] backup")
row = go(COOKIE, "applying", {"confirm_name": " Qty "})
check("exact name (trimmed) -> 200, status applying", row["status"] == "applying")
check("T2146: lock taken FIRST, then the backup, then stored on the locked row",
      [c[0] for c in CALLS[:3]] == ["transition", "backup", "store_backup"] and CALLS[0][2] == "applying"
      and CALLS[2][2]["exported"] == 4 and row["backup"]["exported"] == 4, CALLS)
CALLS.clear()
STATE["lock_held"] = True
check("T2146: a second click while the first holds the lock -> 409",
      status_of(lambda: go(COOKIE, "applying", {"confirm_name": "Qty"})) == 409)
check("T2146: ...and it made NO export (exactly one backup per apply)",
      not any(c[0] in ("backup", "store_backup") for c in CALLS), CALLS)
STATE["lock_held"] = False
CALLS.clear()
STATE["backup_fails"] = True
check("backup impossible -> 409", status_of(lambda: go(COOKIE, "applying", {"confirm_name": "Qty"})) == 409)
check("T2146: ...and the lock is handed BACK to proposed, with the reason",
      [c[0] for c in CALLS] == ["transition", "backup", "transition"] and CALLS[0][2] == "applying"
      and CALLS[2][2] == "proposed" and "snapshot" in str(CALLS[2][3]), CALLS)
check("...and nothing was stored as a backup", not any(c[0] == "store_backup" for c in CALLS), CALLS)
STATE["backup_fails"] = False
CALLS.clear()

# a FAILED high-risk proposal with nothing recorded goes through the same gate again
ROWS[PID]["status"] = "failed"
check("T2146: applying a failed high-risk proposal again still needs the typed name",
      status_of(lambda: go(COOKIE, "applying")) == 400)
row = go(COOKIE, "applying", {"confirm_name": "Qty"})
check("T2146: ...and with it, the lock and a fresh backup",
      [c[0] for c in CALLS if c[0] != "audit"] == ["transition", "backup", "store_backup"], CALLS)
ROWS[PID]["status"] = "proposed"
CALLS.clear()

# release: the flag travels to transition(); only with to=failed
RELEASED = {}
_ft = ai_proposals.transition
ai_proposals.transition = lambda tid, pid, to, **kw: (RELEASED.update(to=to, release=kw.get("release")) or dict(ROWS[pid], status=to))
go(COOKIE, "failed", {"release": True})
check("T2146: {to: failed, release: true} reaches transition as release=True", RELEASED == {"to": "failed", "release": True})
go(COOKIE, "failed", {"release": "yes"})
check("T2146: release must be the boolean true", RELEASED["release"] is False)
go(COOKIE, "failed", {"error": "x"})
check("T2146: a plain failed report is not a release", RELEASED["release"] is False)
ai_proposals.transition = _ft
CALLS.clear()

# cookie undo of a high-risk proposal: allowed, no name, no backup
ROWS[PID]["status"] = "applied"
row = go(COOKIE, "undone", {"inverse_ops": []})
check("cookie undo passes without a name and without a new backup",
      row["status"] == "undone" and not any(c[0] == "backup" for c in CALLS), CALLS)
ROWS[PID]["status"] = "proposed"
CALLS.clear()

# ── loud review: risk high, no high-risk kind ────────────────────────────────
print("[+] risk high without a high-risk kind")
row = go(COOKIE, "applying", pid=LOUD["id"])
check("applies with no name and no backup (a loud review, nothing more)",
      row["status"] == "applying" and not any(c[0] in ("backup", "store_backup") for c in CALLS), CALLS)
check("...and the token rule of T2072 still refuses it from a token",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True}, pid=LOUD["id"])) == 403)
STATE["connector"] = True
check("T2227: the owner connector needs confirm_destructive for a loud review too",
      status_of(lambda: go(TOKEN, "applying", {"confirm": True}, pid=LOUD["id"])) == 400)
row = go(TOKEN, "applying", {"confirm": True, "confirm_destructive": True}, pid=LOUD["id"])
check("T2227: ...and with it applies, no name, no backup", row["status"] == "applying"
      and not any(c[0] in ("backup", "store_backup") for c in CALLS), CALLS)
STATE["connector"] = False

# ── the gate is wired to the real kinds ──────────────────────────────────────
check("HIGH_RISK_KINDS are the three of C2",
      set(pr.HIGH_RISK_KINDS) == {"field.type_change", "field.delete", "table.delete"})

print()
if FAILS:
    print("FAILED %d: %s" % (len(FAILS), FAILS))
    sys.exit(1)
print("ai builder high-risk gate OK")
