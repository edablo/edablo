#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_automation_history.py -- T2497.

A refused mail is a failed step and a failed run, with the reason; other HTTP answers are
not; steps of the published copy carry the ids of the editor. No DB, no network.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from backend import automation_history as ah  # noqa: E402
from backend.pg import PgError  # noqa: E402

fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}\n    got  {got!r}\n    want {want!r}")


# editor: 1 trigger -> 2 router -> (else 4 mail) / (branch 3 mail); copy: 11..14
GRAPH = {"0": 1, "1": {"next": {"": [2]}}, "2": {"next": {"": [4], "aa": [3]}}, "3": {}, "4": {}}
COPY = {"0": 11, "11": {"next": {"": [12]}}, "12": {"next": {"": [14], "zz": [13]}}, "13": {}, "14": {}}
MODELS = ["triggernode", "corerouteractionnode", "corehttprequestactionnode", "corehttprequestactionnode"]
check("parents, loop body too", ah.parents({"0": 1, "1": {"next": {"": [2]}}, "2": {"children": [5], "next": {"": [3]}}}), {2: 1, 5: 2, 3: 2})
a, b = [(11 + i, m) for i, m in enumerate(MODELS)], [(1 + i, m) for i, m in enumerate(MODELS)]
check("copy ids -> editor ids", ah.to_editor_ids(a, COPY, b, GRAPH), {11: 1, 12: 2, 13: 3, 14: 4})
check("another type -> no translation", ah.to_editor_ids(a[:3] + [(14, "x")], COPY, b, GRAPH), {})
check("reconnected -> no translation", ah.to_editor_ids(a, {**COPY, "12": {"next": {"": [13], "zz": [14]}}}, b,
                                                         {**GRAPH, "2": {"next": {"": [3]}}, "3": {"next": {"": [4]}}}), {})
check("a step added since", ah.to_editor_ids(a, COPY, b + [(5, "x")], GRAPH), {})

check("reason, text", ah.reason_of("Not a valid email address: x", "422"), "Not a valid email address: x")
check("reason, FastAPI list", ah.reason_of([{"msg": "field required"}], "422"), "field required")
check("reason, none", ah.reason_of(None, "503"), "HTTP 503")

PAGE = {"count": 3, "success_count": 5, "fail_count": 1, "results": [
    {"id": 100, "status": "success", "message": ""}, {"id": 101, "status": "success", "message": ""}, {"id": 102, "status": "error", "message": "boom"}]}


def step(hid, run, node, path="", text='{"a": 1}', http=None, status="success", message=""):
    return (hid, run, node, status, message, None, None, path, text, http)


DATA = (
    [(903, 100, "Not a valid email address: no-mail", "422"), (904, 100, "Not a valid email address: no-mail 2", "422"),
     (950, 77, "older page", "422")],
    [(100, 10, {"results": []}), (101, 10, None), (102, 10, None)],
    [step(901, 100, 11), step(902, 100, 12, text='{"edge": {"label": "x"}}'), step(903, 100, 13, "0", http="422"), step(904, 100, 13, "1", http="422"),
     step(905, 101, 14, http="404"), step(906, 102, 14, text=None, status="error", message="boom"), step(907, 101, 99, text="x" * 4001)],
    [(10, i, m, "Mail" if i == 13 else "") for i, m in a] + [(1, i, m, "") for i, m in b], {1: GRAPH, 10: COPY}, [])
out = ah.overlay(PAGE, 1, {1: "local_baserow_rows_created", 3: "http_request"}, DATA)
r100, r101, r102 = out["results"]
check("run failed, with the reason", (r100["status"], r100["message"]), ("error", "An email was not sent: Not a valid email address: no-mail (and 1 more)"))
check("step failed, with the reason", [(s["status"], s["message"], s["result"], s["iteration"]) for s in r100["node_histories"][2:]],
      [("error", "Not a valid email address: no-mail", None, 0), ("error", "Not a valid email address: no-mail 2", None, 1)])
check("the steps before stay", [s["status"] for s in r100["node_histories"][:2]], ["success", "success"])
check("ids, types and parents of the editor", [(s["node"], s["node_type"], s["parent_node_id"], s["node_label"]) for s in r100["node_histories"][:3]],
      [(1, "local_baserow_rows_created", None, ""), (2, "corerouter", 1, ""), (3, "http_request", 2, "Mail")])
check("an ordinary HTTP 404: said, the run stays", (r101["status"], r101["node_histories"][0]["status"], r101["node_histories"][0]["message"]), ("success", "success", "HTTP 404"))
check("long data is cut", len(r101["node_histories"][1]["result"]), 4002)
check("a real error stays as it was", (r102["status"], r102["message"], r102["node_histories"][0]["message"]), ("error", "boom", "boom"))
check("what started the run", (r100["event_payload"], r101["event_payload"]), ({"results": []}, None))
check("counters, older pages too", (out["success_count"], out["fail_count"]), (3, 3))
check("Baserow's answer is not changed", PAGE["results"][0]["status"], "success")


def down(*_a):
    raise PgError("down")


ask = {"/api/automation/workflows/1/history/": PAGE, "/api/automation/workflow/1/nodes/": []}
check("database down -> the plain list", ah.history(ask.get, 1, down), PAGE)


class _Cur:
    """Answers every query with nothing; the one for left-out rows does not exist here."""
    def execute(self, sql, _p=None):
        if sql == ah._LEFT_OUT:
            raise PgError("no such table")
    def fetchall(self): return []
    def close(self): pass


from backend import pg as _pgmod  # noqa: E402
_was, _pgmod.pg_connect = _pgmod.pg_connect, lambda **_k: type("C", (), {"cursor": lambda s: _Cur(), "close": lambda s: None})()
check("T2624: only the note on left-out rows fails, the details stay", ah._read(1, [100]), ([], [], [], [], {}, []))
_pgmod.pg_connect = _was
check("no runs -> no question", ah.history(lambda _u: {"results": []}, 1, None), {"results": []})
check("whole way", ah.history(ask.get, 1, lambda wf, ids: DATA if (wf, ids) == (1, [100, 101, 102]) else None)["fail_count"], 3)

# T2623: rows left out are said. 101 = list read 200 of 1000 asked; the same with 3 of 3
def lists(run, read, asked, loop):
    return ah.overlay(PAGE, 1, {}, DATA[:5] + ([(905 if run == 101 else 901, run, read, asked, loop)],))["results"]


r = lists(101, 200, 1000, False)[1]
check("the server gave less than asked", (r["status"], r.get("incomplete"), r["message"]),
      ("success", True, "Read 200 rows. More rows match and were left out: this server gives at most 200 rows to one step."))
r = lists(101, 200, 200, True)[1]
check("a loop over a list that was cut", (r.get("incomplete"), r["message"]), (True, 'Read 200 rows. More rows match and were left out: "Rows at most" is 200.'))
r = ah.overlay({"results": [{"id": 101, "status": "success", "message": ""}]}, 1, {}, DATA[:2] + ([step(905, 101, 14)],) + DATA[3:5] + ([(905, 101, 3, 3, False)],))["results"][0]
check("the first rows on purpose: only the step says it", (r.get("incomplete"), r["message"], r["node_histories"][0]["message"]),
      (None, "", 'Read 3 rows. More rows match and were left out: "Rows at most" is 3.'))
check("a refused mail comes first", lists(100, 200, 200, True)[0]["message"][:12], "An email was")
check("too many steps, in plain words", ah.plain_error("Workflow exceeded the maximum of 1000 node dispatches.")[:46], "Stopped: one run may do at most 1000 steps, an")
check("other errors stay", ah.plain_error("boom"), "boom")

if fails:
    print("FAIL automation history")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("PASS automation history -- refused mail, other HTTP answers, step ids, counters")
