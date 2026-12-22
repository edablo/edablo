#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2469: take the platform account and the bots off the failure recipients of existing
automations; a company whose list would end up empty gets its owner.

Writes go through router_automations.update_automation, i.e. the PATCH
/api/automations/{id} code with its checks and its audit row. Prints ids and counts,
never an address.

Run in a serving tree with its .env loaded:
  python3 backend/scripts/t2469_failure_recipients.py                      dry run
  python3 backend/scripts/t2469_failure_recipients.py --apply --backup F   write
  python3 backend/scripts/t2469_failure_recipients.py --rollback F         put the old lists back
Options: --tenant T (repeatable) limits a run to those companies.

An automation whose company has no owner with a Baserow account is left as it is and
reported as "blocked". Automations in Baserow's trash cannot be edited through the
product (404); they never run and are counted only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ACTOR = "system:t2469"


def plan_one(current_ids, members, owner_ids):
    """(new list, status). status: ok (nothing to do) / change / blocked. Pure."""
    cur = sorted({int(x) for x in current_ids})
    keep = [i for i in cur if i in members]
    if keep and keep == cur:
        return cur, "ok"
    new = keep or list(owner_ids)
    return (new, "change") if new else (cur, "blocked")


def build_plan(only=()):
    from automation_alert_scan import automation_app_id, all_applications, workflows_of
    from backend.automation_integration_guard import _workspace_member_ids, owner_recipient_ids
    from backend.baserow_admin import _br_j
    from backend.baserow_identity import tenant_workspace_id
    from backend.tenant_manager import list_all_tenants
    apps = all_applications()
    if not apps:
        raise SystemExit("Baserow did not answer; nothing was read or written")
    rows = []
    for t in list_all_tenants():
        tid = t["tenant_id"]
        if only and tid not in only:
            continue
        app_id = automation_app_id(tid, apps)
        wfs = workflows_of(app_id) if app_id else []
        if not wfs:
            continue
        ws = tenant_workspace_id(tid)
        members, owner = _workspace_member_ids(ws), owner_recipient_ids(tid, ws)
        for w in wfs:
            wf = _br_j(f"/api/automation/workflows/{w['id']}/")
            old = sorted(wf["notification_recipient_ids"])
            new, status = plan_one(old, members, owner)
            rows.append({"tenant": tid, "workflow_id": int(w["id"]), "name": wf.get("name"),
                         "old": old, "new": new, "status": status})
    return rows


def show(rows):
    for r in rows:
        print(f"{r['status']:8} {r['tenant']} wf {r['workflow_id']} {r['name']!r} {r['old']} -> {r['new']}")
    n = {s: sum(r["status"] == s for r in rows) for s in ("ok", "change", "blocked")}
    print(f"total {len(rows)}: {n['ok']} ok, {n['change']} to change, {n['blocked']} blocked, "
          f"{sum(not r['old'] for r in rows)} with an empty list")


def apply(rows, backup):
    from backend.router_automations import UpdateWorkflowReq, update_automation
    todo = [r for r in rows if r["status"] == "change"]
    with open(backup, "x", encoding="utf-8") as f:      # "x": never overwrite an earlier backup
        json.dump(todo, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    print(f"backup of {len(todo)} automation(s): {backup}")
    for r in todo:
        update_automation(r["workflow_id"], UpdateWorkflowReq(notification_recipient_ids=r["new"]),
                          current={"tenant_id": r["tenant"], "role": "owner", "roles": ["owner"],
                                   "session": {"login": ACTOR, "tenant_id": r["tenant"], "role": "owner"}})
        print(f"changed  {r['tenant']} wf {r['workflow_id']}")


def rollback(path):
    """Straight to Baserow: the panel's own check now refuses the platform account."""
    from backend.baserow_admin import _br_j
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    for r in rows:
        _br_j(f"/api/automation/workflows/{r['workflow_id']}/", "PATCH",
              {"notification_recipient_ids": r["old"]})
        print(f"restored {r['tenant']} wf {r['workflow_id']} -> {r['old']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backup")
    ap.add_argument("--rollback")
    ap.add_argument("--tenant", action="append", default=[])
    a = ap.parse_args(argv)
    if a.rollback:
        rollback(a.rollback)
        return 0
    if a.apply and not a.backup:
        ap.error("--apply needs --backup FILE")
    rows = build_plan(a.tenant)
    show(rows)
    if a.apply:
        apply(rows, a.backup)
        print("-- after --")
        show(build_plan(a.tenant))
    return 0


if __name__ == "__main__":
    sys.exit(main())
