#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Regression guard for the T21 S9 alert producer (backend/scripts/automation_alert_scan.py).
Run: cd /path/to/edablo && python3 backend/scripts/test_automation_alerts.py

Pins the PURE decision logic -- the part that decides WHETHER a failure becomes a
mail and WHAT the mail says. The Baserow/PG/webhook I/O around it is covered by the
live --dry-run pass, not here (no network, no DB in this test).

Covered:
  is_error        -- status bucketing (only real errors alert)
  new_error_runs  -- the dedup rule: strictly newer than the watermark, errors only,
                     oldest first (replay order matters: the watermark advances per
                     delivered alert, so an out-of-order send would strand older runs)
  failed_node     -- which step blew up + truncation of message/result
  classify_response / looks_like_email (backend.mailer) -- the T1059 rule that
                     decides whether a rejection settles the run (watermark moves,
                     queue drains) or is worth retrying next cycle
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from automation_alert_scan import (  # noqa: E402
    is_error, new_error_runs, failed_node, resolve_recipient,
)
from backend.mailer import (  # noqa: E402
    DELIVERED, PERMANENT, TRANSIENT, classify_response, looks_like_email,
)

failed = 0


def ok(name, cond):
    global failed
    if cond:
        print("  ok  " + name)
    else:
        failed += 1
        print("FAIL  " + name)


# --- is_error ---------------------------------------------------------------
ok("error status is an error", is_error({"status": "error"}))
ok("ERROR is case-insensitive", is_error({"status": "ERROR"}))
ok("success is not an error", not is_error({"status": "success"}))
ok("started is not an error", not is_error({"status": "started"}))
ok("disabled is not an error", not is_error({"status": "disabled"}))
ok("missing status is not an error", not is_error({}))

# --- new_error_runs ---------------------------------------------------------
RUNS = [
    {"id": 5, "status": "success"},
    {"id": 7, "status": "error"},
    {"id": 9, "status": "success"},
    {"id": 11, "status": "error"},
    {"id": 12, "status": "started"},
]
ok("watermark 0 -> both failures", [r["id"] for r in new_error_runs(RUNS, 0)] == [7, 11])
ok("watermark 7 -> only the newer failure (strictly greater)",
   [r["id"] for r in new_error_runs(RUNS, 7)] == [11])
ok("watermark at newest -> nothing", new_error_runs(RUNS, 12) == [])
ok("successes never alert", all(is_error(r) for r in new_error_runs(RUNS, 0)))
ok("replayed oldest-first", [r["id"] for r in new_error_runs(
    [{"id": 11, "status": "error"}, {"id": 7, "status": "error"}], 0)] == [7, 11])
ok("empty history -> nothing", new_error_runs([], 0) == [])
ok("junk entries are ignored", new_error_runs([None, "x", {"id": 3, "status": "error"}], 0)
   == [{"id": 3, "status": "error"}])

# --- failed_node ------------------------------------------------------------
RUN = {"id": 20, "status": "error", "node_histories": [
    {"node": 1, "status": "success", "node_label": "Trigger"},
    {"node": 2, "status": "error", "node_label": "Send to n8n",
     "node_type": "http_request", "message": "502 Bad Gateway", "result": "boom"},
    {"node": 3, "status": "error", "node_label": "Later step"},
]}
n = failed_node(RUN)
ok("picks the first failing node", n["id"] == 2 and n["label"] == "Send to n8n")
ok("carries type + message, never the raw result (T2407)",
   n["type"] == "http_request" and n["message"] == "502 Bad Gateway" and "result" not in n)
ok("no failing node -> None",
   failed_node({"node_histories": [{"node": 1, "status": "success"}]}) is None)
ok("no node_histories -> None", failed_node({}) is None)
long_run = {"node_histories": [{"node": 9, "status": "error",
                                "message": "m " * 450, "result": "r" * 3000}]}
ln = failed_node(long_run)
ok("message truncated to 500", len(ln["message"]) == 500)
ok("result left out (T2407)", "result" not in ln)
sec = failed_node({"node_histories": [{"node": 9, "status": "error",
    "message": "401 for https://x.io/h?api_key=abc123&x=1 header Authorization: Bearer "
               + "A" * 40}]})["message"]
ok("message masks key=value and key-shaped strings (T2407)",
   "abc123" not in sec and "A" * 24 not in sec and "api_key=***" in sec)
ok("missing label degrades to empty string", ln["label"] == "")

# --- resolve_recipient (T1062) ----------------------------------------------
# Precedence must be a decision, not the ledger's mood: workflow > tenant > owner.
WP = {62: "wf@example.com"}
TP = {"sandbox": "tenant@example.com"}
ok("workflow override beats everything",
   resolve_recipient(62, "sandbox", WP, TP, "owner@example.com") == "wf@example.com")
ok("tenant override beats the owner",
   resolve_recipient(99, "sandbox", WP, TP, "owner@example.com") == "tenant@example.com")
ok("owner is the last resort",
   resolve_recipient(99, "northwind", WP, TP, "owner@example.com") == "owner@example.com")
ok("nothing configured -> empty, and the caller skips",
   resolve_recipient(99, "northwind", {}, {}, "") == "")
ok("tenant lookup is case- and space-insensitive",
   resolve_recipient(99, "  SandBox ", {}, TP, "owner@example.com") == "tenant@example.com")
ok("blank override does not shadow the owner",
   resolve_recipient(99, "sandbox", {99: "   "}, {}, "owner@example.com") == "owner@example.com")

# --- delivery classification (T1059) ----------------------------------------
# The asymmetry is the whole point: a PERMANENT verdict settles the run and lets the
# watermark advance, so getting it wrong either drops a real alert (too eager) or
# pins the queue forever behind one dead address (too shy). Unknown => TRANSIENT.
ok("200 delivered -> DELIVERED", classify_response(200, '{"delivered":true}')[0] == DELIVERED)
ok("empty 200 body still counts as delivered (pre-T1059 workflow shape)",
   classify_response(200, "")[0] == DELIVERED)
ok("permanent flag settles the run",
   classify_response(200, '{"delivered":false,"permanent":true,"reason":"554 5.1.2"}')[0]
   == PERMANENT)
ok("permanent carries the reason through",
   classify_response(200, '{"permanent":true,"reason":"Domain not found"}')[1]
   == "Domain not found")
ok("500 from the workflow is transient",
   classify_response(500, '{"message":"Error in workflow"}')[0] == TRANSIENT)
ok("delivered:false without the permanent flag is transient",
   classify_response(200, '{"delivered":false}')[0] == TRANSIENT)
ok("unparseable body is transient, never a silent drop",
   classify_response(503, "<html>bad gateway</html>")[0] == TRANSIENT)

# --- recipient syntax gate --------------------------------------------------
ok("plain address passes", looks_like_email("owner@example.com"))
ok("tag + multi-label domain passes", looks_like_email("a.b+c@example.org"))
ok("dotless domain never costs an SMTP round trip", not looks_like_email("claude@edablo"))
ok("empty is not an address", not looks_like_email(""))
ok("None is not an address", not looks_like_email(None))
ok("spaces are not an address", not looks_like_email("two words@example.com"))

print()
print("test_automation_alerts: " + (f"{failed} FAILED" if failed else "all assertions passed"))
sys.exit(1 if failed else 0)
