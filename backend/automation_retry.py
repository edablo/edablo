# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- what a step of an automation does when it fails: stop the run, or try again.

Baserow 3 keeps this on the NODE (on_failure, max_retries, retry_condition), Baserow 2 has
none of the three. Whether the server can do it is read from the node itself, so the panel
offers it only where it works. How long Baserow waits between two attempts is fixed there
(1, 1, 2, 3 and 6 seconds) and is not a setting.

An HTTP answer such as 503 is a success for Baserow, and so is no answer in time, which it
notes as 504 (measured on 3.0.3). The condition makes it a failed attempt; the panel writes
three of them and shows any other as "custom", which it never
touches."""
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field

MAX_TIMES = 5
_CODE = "get('current_node.status_code')"
CONDITIONS = {"none": f"{_CODE} = 504", "busy": f"or({_CODE} = 429, {_CODE} >= 500)", "error": f"{_CODE} >= 400"}
# The steps that Baserow tries again. A trigger, a loop or a router carries the three fields
# in its answer as well, but Baserow does not use them there.
STEPS = frozenset(("http_request", "ai_agent", "csv_file_reader", "smtp_email", "start_workflow", "slack_write_message",
                   *("local_baserow_" + k for k in ("create_row", "create_rows", "update_row", "update_rows", "delete_row",
                                                   "upsert_row", "get_row", "list_rows", "aggregate_rows"))))


class Retry(BaseModel):
    times: int = Field(ge=0, le=MAX_TIMES)                     # 0 = stop at the first failure
    answers: Optional[Literal["none", "busy", "error"]] = None    # None = leave the condition as it is


def _formula(value):
    return str((value.get("formula") if isinstance(value, dict) else value) or "").strip()


def shown(node):
    """{"times", "answers"} of a node; None when it has no such setting."""
    if not isinstance(node, dict) or "on_failure" not in node or node.get("type") not in STEPS:
        return None
    text = _formula(node.get("retry_condition")).replace(" ", "")
    answers = next((k for k, f in CONDITIONS.items() if f.replace(" ", "") == text), "custom")
    on = node.get("on_failure") == "retry"
    if not text and not (on and node["type"] == "http_request"):
        answers = "none"       # nothing chosen yet, or a step that has no answer
    return {"times": int(node.get("max_retries") or 0) if on else 0, "answers": answers}


def with_retry(nodes):
    """The nodes of an automation with `retry` where the step has one."""
    out = []
    for n in nodes:
        r = shown(n)
        out.append({**n, "retry": r} if r else n)
    return out


def node_fields(retry, kind="http_request"):
    """What goes to Baserow. The answers count only for a step that is tried again."""
    if not retry.times:
        return {"on_failure": "stop"}
    out = {"on_failure": "retry", "max_retries": retry.times}
    if retry.answers is not None:
        out["retry_condition"] = {"formula": CONDITIONS[retry.answers] if kind == "http_request" else "", "mode": "advanced", "version": "0.1"}
    return out


def checked(retry, node):
    """The fields for this node, or 409 / 422 when it cannot have them."""
    if "on_failure" not in (node or {}):
        raise HTTPException(409, "Trying a step again needs Baserow 3 on this server.")
    if shown(node) is None:
        raise HTTPException(422, "This step cannot be tried again.")
    if retry.answers in ("busy", "error") and node.get("type") != "http_request":
        raise HTTPException(422, "Only a step that calls an address has an answer to look at.")
    return node_fields(retry, node.get("type"))
