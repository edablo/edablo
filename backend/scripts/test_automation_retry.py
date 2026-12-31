#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- "If this step fails": what the panel reads from Baserow, what it writes, and
that the setting travels with a copy. Baserow is replaced.

    python3 backend/scripts/test_automation_retry.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")

from backend.scripts.skip_policy import skip_import     # noqa: E402

try:
    from fastapi import HTTPException
    from pydantic import ValidationError
    from backend import automation_retry as R, copy_automations as C, copy_import_ops as O
    from backend import router_automations as ra
except Exception as exc:                                 # pragma: no cover
    skip_import("test_automation_retry", exc)

PASS, FAIL = [], []


def check(name, got, want=True):
    (PASS if got == want else FAIL).append(name)
    print(("PASS  " if got == want else "FAIL  ") + name + ("" if got == want else "  got %r want %r" % (got, want)))


def ask(fn, *a, **kw):
    try:
        return 200, fn(*a, **kw)
    except HTTPException as e:
        return e.status_code, e.detail


def node(kind="http_request", on="stop", times=2, formula="", **more):
    return {"id": 5, "type": kind, "label": "", "service": {"type": kind}, "on_failure": on, "max_retries": times,
            "retry_condition": {"formula": formula, "mode": "simple", "version": "0.1"}, **more}


OLD = {"id": 5, "type": "http_request", "label": "", "service": {}}       # Baserow 2.4
BUSY = "or(get('current_node.status_code') = 429, get('current_node.status_code') >= 500)"
NONE = "get('current_node.status_code') = 504"

check("Baserow 2: no setting", R.shown(OLD), None)
check("stop", R.shown(node()), {"times": 0, "answers": "none"})
check("on without a condition, set in Baserow: a timeout would pass, so it is not our \"none\"", R.shown(node(on="retry", times=3)), {"times": 3, "answers": "custom"})
check("... and the same on a step that has no answer", R.shown(node("local_baserow_create_row", on="retry", times=3)), {"times": 3, "answers": "none"})
check("our condition is recognised, whatever the spaces", R.shown(node(on="retry", formula=BUSY.replace(" ", "")))["answers"], "busy")
check("any other is custom", R.shown(node(on="retry", formula="get('current_node.status_code') = 418"))["answers"], "custom")
check("no setting on a trigger, a router, a loop, a wait, an unknown step",
      [R.shown(node(k)) for k in ("manual", "router", "iterator", "wait", "goto", "new_thing")], [None] * 6)
check("the list of steps: added where it is, left out where not", [("retry" in n) for n in R.with_retry([OLD, node(), node("router")])], [False, True, False])

for bad in ({"times": 6}, {"times": -1}, {"times": 1, "answers": "x"}, {}):
    try:
        R.Retry.model_validate(bad)
        check("refused: %r" % bad, False)
    except ValidationError:
        check("refused: %r" % bad, True)

CALLS, NODES = [], [node(), {**node("local_baserow_create_row"), "id": 6}, {**node("router"), "id": 7}, {**OLD, "id": 8}]


def br(path, method="GET", body=None, **kw):
    if method == "GET":
        return NODES
    CALLS.append((path, body))
    return {"id": 5}


ra._br_j = br
ra._require_workspace = lambda c: None
ra._resolve = lambda t: {"app_id": 1}
ra._assert_wf_in_tenant = lambda w, a: {"name": "x"}
ra._wf_node_ids = lambda w: {5, 6, 7, 8}
ra.audit.log_change = lambda *a, **k: None
ME = {"tenant_id": "t"}


def save(node_id, **retry):
    CALLS.clear()
    code, _ = ask(ra.update_node, 1, node_id, ra.UpdateNodeReq(retry=retry), current=ME)
    return code, (CALLS[0][1] if CALLS else None)


check("saved: tries and condition", save(5, times=3, answers="busy"),
      (200, {"on_failure": "retry", "max_retries": 3, "retry_condition": {"formula": BUSY, "mode": "advanced", "version": "0.1"}}))
check("saved: tries only, the condition stays as it is", save(5, times=1), (200, {"on_failure": "retry", "max_retries": 1}))
check("saved: stop", save(5, times=0, answers="busy"), (200, {"on_failure": "stop"}))
check("only no answer: a timeout is noted as 504", save(5, times=2, answers="none")[1]["retry_condition"]["formula"], NONE)
check("... it is read back as such", R.shown(node(on="retry", formula=NONE))["answers"], "none")
check("... and a step without an answer gets no condition", save(6, times=2, answers="none")[1]["retry_condition"]["formula"], "")
check("a step without an answer: tries yes, condition no", [save(6, times=2)[0], save(6, times=2, answers="busy")], [200, (422, None)])
check("a router: refused, nothing sent", save(7, times=2), (422, None))
check("Baserow 2: refused with a reason, nothing sent", save(8, times=2), (409, None))
CALLS.clear()
check("a rename alone writes no retry", (ask(ra.update_node, 1, 5, ra.UpdateNodeReq(label="A"), current=ME)[0], CALLS[0][1]), (200, {"label": "A"}))

# ── a copy ───────────────────────────────────────────────────────────────
GRAPH = {"0": 5, "5": {}}
doc, left = C.clean_version([node(on="retry", times=4, formula=BUSY)], GRAPH)
check("copy: the setting is in the file", doc["steps"][0].get("retry"), {"times": 4, "answers": "busy"})
check("copy: a step that stops has none", "retry" in C.clean_version([node()], GRAPH)[0]["steps"][0], False)
doc, left = C.clean_version([node(on="retry", formula="get('current_node.status_code') = 418")], GRAPH)
check("copy: an own condition is said to be left out", (doc["steps"][0]["retry"]["answers"], [x["setting"] for x in left]), ("none", ["retry"]))

O._br_j = br
ops = O.ImportOps.__new__(O.ImportOps)


def put(node_id, retry):
    CALLS.clear()
    try:
        ops.save_retry(1, node_id, retry)
        return CALLS[0][1]
    except O.Refused:
        return "refused"


check("import: put back", put(5, {"times": 4, "answers": "busy"})["max_retries"], 4)
check("import: a step without an answer", put(6, {"times": 2, "answers": "none"}), {"on_failure": "retry", "max_retries": 2})
check("import on Baserow 2, or nonsense in the file: refused, not broken", [put(8, {"times": 2}), put(5, {"times": 99}), put(5, "x")], ["refused"] * 3)

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
