# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_test_run.py -- "Test run" / "Run now" of the saved draft.
#
# Two mechanisms, because Baserow has two:
#   * a trigger that waits for an event (a row change, a web call): PATCH
#     allow_test_run arms the DRAFT for a few minutes and the next event runs it
#     (T144 S6);
#   * a trigger that can start on demand (Manual, Periodic -- Baserow says which
#     through `immediate_dispatch`): arming starts nothing and, for a manual
#     trigger, nothing ever would. POST .../test/ runs the draft right away (T1057).
#     That endpoint is a TOGGLE: on an armed workflow it cancels. So disarm first.


def start(br_j, wf_id, wf) -> dict:
    """The workflow after the call, plus `started`: True = it is running already."""
    path = f"/api/automation/workflows/{int(wf_id)}/"
    if not (wf or {}).get("immediate_dispatch"):
        out = br_j(path, "PATCH", {"allow_test_run": True}, raise_400_as_422=True)
        return {**(out if isinstance(out, dict) else {"ok": True}), "started": False}
    if wf.get("allow_test_run_until") or wf.get("simulate_until_node_id"):
        br_j(path, "PATCH", {"allow_test_run": False}, raise_400_as_422=True)
    br_j(path + "test/", "POST", raise_400_as_422=True)
    out = br_j(path)
    return {**(out if isinstance(out, dict) else {}), "started": True}
