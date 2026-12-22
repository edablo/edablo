#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2469: an automation's failure mail goes to the company's owner, never to the platform.

  A. a new automation is handed to the owner (Baserow itself lists the creating account,
     which is the platform's);
  B. which owner: the first active one who has an account in the workspace;
  C. runtime: a failed run of an automation with an EMPTY recipient list is mailed to the
     owner by automation_alert_scan, also when it is the automation's very first run;
  D. the one-off clean-up script: plan, backup, rollback.
No network, no database.

Run: python3 backend/scripts/test_t2469_owner_gets_failures.py
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
sys.path.insert(0, HERE)

from backend import automation_integration_guard as G  # noqa: E402
from backend import alert_recipients as AR  # noqa: E402
from backend import baserow_admin as BA  # noqa: E402
from backend import baserow_identity as BI  # noqa: E402
from backend import router_automations as ra  # noqa: E402
from backend import tenant_users as TU  # noqa: E402
import automation_alert_scan as S  # noqa: E402
import t2469_failure_recipients as T  # noqa: E402

FAILED = []


def check(name, got, want):
    print(("  ok  " if got == want else "  FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
    if got != want:
        FAILED.append(name)


PLATFORM, OWNER, OWNER2 = 1, 16, 17
USERS = []
UIDS = {"b@example.org": OWNER, "c@example.org": OWNER2}
TU.list_tenant_users = lambda tid: USERS
BI.baserow_user_id = lambda tid, login: UIDS.get(login)
G._workspace_member_ids = lambda ws: {OWNER, OWNER2, 30}
OWN = lambda email, active=True: {"email": email, "active": active, "roles": ["biuro", "owner"], "role": "biuro"}  # noqa: E731

print("A. a new automation")
SENT = []


def br(path, method="GET", body=None, **k):
    SENT.append((method, path, body))
    ids = (body or {}).get("notification_recipient_ids", [PLATFORM])   # Baserow's default: the creator
    return {"id": 7, "name": "WF", "notification_recipient_ids": ids}


ra._require_workspace = lambda current: None
ra._resolve = lambda tid: {"app_id": 500, "integration_id": 77, "workspace_id": 163}
ra._wf_bot_integration = lambda *a: 900
ra.audit.log_change = lambda *a, **k: None
ra._br_j = br
CUR = {"tenant_id": "acme", "session": {"login": "b@example.org"}}
USERS[:] = [OWN("b@example.org")]
wf = ra.create_automation(ra.CreateWorkflowReq(name="WF"), current=CUR)
check("the owner is the recipient, not the platform", wf["notification_recipient_ids"], [OWNER])
USERS[:] = [OWN("nobody@example.org")]
wf = ra.create_automation(ra.CreateWorkflowReq(name="WF"), current=CUR)
check("owner without a Baserow account: empty, still not the platform", wf["notification_recipient_ids"], [])


def br_patch_fails(path, method="GET", body=None, **k):
    if method == "PATCH":
        raise RuntimeError("down")
    return {"id": 8, "name": "WF"}


ra._br_j = br_patch_fails
check("a failed hand-over does not fail the creation",
      ra.create_automation(ra.CreateWorkflowReq(name="WF"), current=CUR)["id"], 8)

print("B. which owner")
USERS[:] = [OWN("c@example.org"), OWN("a@example.org", active=False), OWN("b@example.org"), {"email": "0@example.org", "active": True, "roles": ["biuro"]}]
check("first active owner by address", G.owner_recipient_ids("acme", 163), [OWNER])
USERS[:] = [OWN("a@example.org"), OWN("c@example.org")]
check("an owner without an account is skipped", G.owner_recipient_ids("acme", 163), [OWNER2])
UIDS["a@example.org"] = PLATFORM
check("an owner login on the platform account is skipped", G.owner_recipient_ids("acme", 163), [OWNER2])
check("the mail fallback keeps its rule", AR.owner_fallback("acme"), ("a@example.org", 2))

print("C. runtime: a failed run with an empty recipient list")
USERS[:] = [OWN("b@example.org")]
MAILED = []
REAL_HISTORY = S.history_of
S.load_state = lambda: ({7: 10}, {}, {})
S.all_applications = lambda: []
S.list_all_tenants = lambda: [{"tenant_id": "acme", "name": "Acme"}]
S.automation_app_id = lambda tid, apps=None: 500
S.history_of = lambda wf_id: ([{"id": 11, "status": "error", "message": "x"}], 1)
S.save_watermark = lambda *a, **k: None
S.deliver_payload = lambda payload, **k: (MAILED.append(payload["recipient"]), (S.DELIVERED, ""))[1]
for label, ids in (("empty list", []), ("platform account still listed", [PLATFORM])):
    MAILED.clear()
    S.workflows_of = lambda app_id, ids=ids: [{"id": 7, "name": "WF", "notification_recipient_ids": ids}]
    S.scan()
    check(f"{label}: the owner gets the mail", MAILED, ["b@example.org"])

print("C2. the very first failed run of a new automation")
NOW = datetime.now(timezone.utc)
RUN = lambda i, minutes, status="error": {"id": i, "status": status, "started_on": (NOW - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")}  # noqa: E731
S.history_of, SAVED = REAL_HISTORY, []
S.save_watermark = lambda wf, tid, run, status="delivered", reason="": SAVED.append((run, status))


def first_pass(answer, seen=None):
    MAILED.clear()
    SAVED.clear()
    state = {} if seen is None else seen

    def br_hist(path, *a, **k):
        if answer is None:
            raise RuntimeError("down")
        return answer

    S._br_j = br_hist
    S.load_state = lambda: (state, {}, {})
    S.scan()
    return len(MAILED), list(SAVED)


check("it failed before the scan ever saw it: mailed",
      first_pass({"count": 1, "results": [RUN(5, 3)]}), (1, [(0, "seeded"), (5, "delivered")]))
check("no runs yet: watched from now on", first_pass({"count": 0, "results": []}), (0, [(0, "seeded")]))
check("... and its first failure is then mailed",
      first_pass({"count": 1, "results": [RUN(5, 1)]}, {7: 0}), (1, [(5, "delivered")]))
check("an old automation: its history is not mailed",
      first_pass({"count": 2, "results": [RUN(5, 3), RUN(4, 600)]}), (0, [(5, "seeded")]))
check("more runs than the page shows: history",
      first_pass({"count": 300, "results": [RUN(5, 3)]}), (0, [(5, "seeded")]))
check("a start time that cannot be read: history",
      first_pass({"count": 1, "results": [{"id": 5, "status": "error", "started_on": None}]}), (0, [(5, "seeded")]))
check("Baserow did not answer: nothing is seeded", first_pass(None), (0, []))

print("D. the clean-up script")
M = {OWNER, 30}
check("platform alone -> owner", T.plan_one([PLATFORM], M, [OWNER]), ([OWNER], "change"))
check("platform and a person -> the person", T.plan_one([PLATFORM, 30], M, [OWNER]), ([30], "change"))
check("empty -> owner", T.plan_one([], M, [OWNER]), ([OWNER], "change"))
check("a clean list is not touched", T.plan_one([30], M, [OWNER]), ([30], "ok"))
check("no owner account -> left alone", T.plan_one([PLATFORM], M, []), ([PLATFORM], "blocked"))

ROWS = [{"tenant": "acme", "workflow_id": 7, "name": "WF", "old": [PLATFORM], "new": [OWNER], "status": "change"},
        {"tenant": "acme", "workflow_id": 9, "name": "OK", "old": [30], "new": [30], "status": "ok"}]
with tempfile.TemporaryDirectory() as d:
    bak = os.path.join(d, "b.json")
    SEEN = []

    def upd(wf_id, req, current=None):
        with open(bak, encoding="utf-8") as fh:
            SEEN.append((wf_id, req.notification_recipient_ids, len(json.load(fh))))

    real_upd, ra.update_automation = ra.update_automation, upd
    T.apply(ROWS, bak)
    ra.update_automation = real_upd
    check("only the changed one is written, with the backup already on disk", SEEN, [(7, [OWNER], 1)])
    SENT.clear()
    BA._br_j = br
    T.rollback(bak)
    check("rollback puts the old list back", SENT,
          [("PATCH", "/api/automation/workflows/7/", {"notification_recipient_ids": [PLATFORM]})])
    try:
        T.apply(ROWS, bak)
        check("an existing backup is never overwritten", "overwritten", "refused")
    except FileExistsError:
        check("an existing backup is never overwritten", "refused", "refused")

print(f"FAILED: {len(FAILED)}" if FAILED else "all ok")
sys.exit(1 if FAILED else 0)
