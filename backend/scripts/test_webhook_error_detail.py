#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_webhook_error_detail.py -- T1193.
#
# One question: when n8n refuses a webhook call, does the designer get the
# sentence n8n actually said, or a number?
#
# Before T1193 all three panel surfaces answered "Webhook returned 404". n8n had
# been replying, every time, with the diagnosis AND the fix -- "This webhook is
# not registered for POST requests. Did you mean to make a GET request?" -- and
# the code parsed that body only on the SUCCESS path, so the one string that
# solved the bug was the one string thrown away. Worse, the test path mapped
# EVERY 404 to "click Listen for test event", which for a method mismatch sends
# the designer to press a button in n8n that cannot possibly fix it.
#
# The payloads below are not invented: they were captured from the live n8n at
# n8n.example.com on 2026-08-27, one probe per failure mode, each aimed
# at a path that could not execute anything.
#
#   python3 backend/scripts/test_webhook_error_detail.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}{}".format(name, ("\n      " + detail) if detail else ""))


from backend.router_actions import (            # noqa: E402
    _webhook_error_detail, _upstream_message, _N8N_METHOD_MISMATCH,
)


class Resp:
    """Minimal stand-in for a requests.Response: only what the helpers touch."""

    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text if payload is None else ""

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


# -- Measured live, 2026-08-27 -------------------------------------------------
# GET https://n8n.example.com/webhook/example   (node registered POST)
MISMATCH_GET = {"code": 404,
                "message": "This webhook is not registered for GET requests. "
                           "Did you mean to make a POST request?"}
# POST https://n8n.example.com/webhook/AktualizujZalacznikiBaserow
# (node registered GET) -- this is the maintainer's actual broken button.
MISMATCH_POST = {"code": 404,
                 "message": "This webhook is not registered for POST requests. "
                            "Did you mean to make a GET request?"}
# POST .../webhook/<path that does not exist>
NO_PATH = {"code": 404,
           "message": 'The requested webhook "POST t1193-no-such-path" is not registered.',
           "hint": "The workflow must be active for a production URL to run successfully. "
                   "You can activate the workflow using the toggle in the top-right of the editor."}
# POST .../webhook-test/<anything> while no listener is armed
TEST_NOT_ARMED = {"code": 404,
                  "message": 'The requested webhook "AktualizujZalacznikiBaserow" is not registered.',
                  "hint": "Click the 'Execute workflow' button on the canvas, then try again. "
                          "(In test mode, the webhook only works for one call after you click this button)"}

# -- The method mismatch is recognised and NAMES the method that works ---------
d = _webhook_error_detail(Resp(404, MISMATCH_POST))
check("method mismatch: names the method n8n wants", "registered for GET" in d, d)
check("method mismatch: names the method we sent", "sent as POST" in d, d)
check("method mismatch: points at the button's own Method field",
      "Method to GET" in d, d)
check("method mismatch: still quotes n8n verbatim", "Did you mean" in d, d)

d = _webhook_error_detail(Resp(404, MISMATCH_GET))
check("mirror case (GET sent, POST registered) reads the other way",
      "sent as GET" in d and "registered for POST" in d, d)

# -- A missing path is NOT reported as a method problem ------------------------
d = _webhook_error_detail(Resp(404, NO_PATH))
check("missing path: not mislabelled as a method mismatch",
      "Method to" not in d, d)
check("missing path: carries n8n's message", "is not registered" in d, d)
check("missing path: carries n8n's hint too", "must be active" in d, d)
check("missing path: keeps the status code visible", "404" in d, d)

# -- The 'not armed' case must stay distinguishable from a method mismatch -----
check("not-armed 404 is not a method mismatch",
      not _N8N_METHOD_MISMATCH.search(_upstream_message(Resp(404, TEST_NOT_ARMED))),
      "the test path would wrongly suppress its Listen hint")
check("method-mismatch 404 IS detected, so the Listen hint is suppressed",
      bool(_N8N_METHOD_MISMATCH.search(_upstream_message(Resp(404, MISMATCH_POST)))))

# -- Degenerate upstreams must not crash or invent ------------------------------
check("non-json body is passed through as text",
      "upstream exploded" in _webhook_error_detail(Resp(500, None, "upstream exploded")))
check("empty body falls back to the bare status",
      _webhook_error_detail(Resp(502, None, "")) == "Webhook returned 502")
check("json that is not an object does not crash",
      _webhook_error_detail(Resp(500, ["a", "b"])).startswith("Webhook returned 500"))
check("body is bounded",
      len(_upstream_message(Resp(500, {"message": "x" * 5000}))) <= 400)
check("label is used in the message",
      _webhook_error_detail(Resp(500, None, "boom"), "Test webhook").startswith("Test webhook"))

# -- The suggestion clause is optional: the case is still recognised without it --
NO_SUGGESTION = {"code": 404,
                 "message": "This webhook is not registered for POST requests."}
d = _webhook_error_detail(Resp(404, NO_SUGGESTION))
check("mismatch without a suggestion is still recognised as a method problem",
      "sent as POST" in d and "Method" in d, d)
check("...and does not print an empty method name",
      "to .." not in d and "for ." not in d and "None" not in d, d)

# -- Transport failures name the class, which is what separates them -----------
from backend.router_actions import _webhook_transport_detail   # noqa: E402


class ConnectTimeout(Exception):
    pass


d = _webhook_transport_detail(ConnectTimeout("timed out after 25s"))
check("transport failure names the exception class", "ConnectTimeout" in d, d)
check("transport failure keeps the exception text", "timed out after 25s" in d, d)
check("a silent exception still yields a usable line",
      _webhook_transport_detail(ConnectTimeout("")) == "Webhook could not be delivered (ConnectTimeout)",
      _webhook_transport_detail(ConnectTimeout("")))
check("transport failure honours the label",
      _webhook_transport_detail(ConnectTimeout("x"), "Test webhook").startswith("Test webhook"))
# T2494: no answer in time is not "could not be delivered": the workflow may still finish.
from requests.exceptions import ReadTimeout   # noqa: E402
d = _webhook_transport_detail(ReadTimeout("read timeout=25"))
check("a read timeout says the call was sent and warns before a second press",
      d.startswith("Webhook was sent") and "before you press again" in d and "could not be delivered" not in d, d)

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
