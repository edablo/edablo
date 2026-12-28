#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2684: a refused status change of an AI proposal answers 409 with its sentence.

The owner and a designer got the exception object itself as the detail, which is not JSON,
so the answer was a 500. Real route over HTTP + real person_keys; the store is replaced.
Run: python3 backend/scripts/test_t2684_transition_sentence.py   (no database, no network)
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["FILE_TOKEN_KEY"] = "test-key"

from skip_policy import skip_import  # noqa: E402

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend import ai_proposals, router_ai_builder as rb, tenant_users
    from backend.deps import get_current_user
    from backend.person_keys import People
except ImportError as e:
    skip_import("test_t2684_transition_sentence", e)

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


def cur(roles, **caps):
    return {"tenant_id": "acme", "session": {"login": "ala@example.org"}, "user": dict({"roles": roles}, **caps)}


VIEWERS = {"owner": cur(["owner"]), "designer": cur(["role1"], designer=True), "technician": cur(["role1"])}
SAID = "proposal prp_000000000001 was taken by jan@example.org a moment ago"


def refuse(*a, **kw):
    raise ai_proposals.TransitionError(SAID)


tenant_users.list_tenant_users = lambda tid: [{"email": "jan@example.org", "name": "Jan Kos", "active": True}]
rb._require_row = lambda current, pid: current
ai_proposals.transition = refuse

app = FastAPI()
app.include_router(rb.router)
client = TestClient(app, raise_server_exceptions=False)

for who, current in VIEWERS.items():
    said = People(current).sentence(ai_proposals.TransitionError(SAID))
    check(who + ": sentence() of an exception is a string", isinstance(said, str), said)

    app.dependency_overrides[get_current_user] = lambda current=current: current
    r = client.post("/api/ai-builder/proposals/prp_000000000001/status", json={"to": "rejected"})
    check(who + ": a refused change answers 409", r.status_code == 409, (r.status_code, r.text[:200]))
    detail = r.json().get("detail") if r.status_code == 409 else None
    seen = SAID if who != "technician" else SAID.replace("jan@example.org", "Jan Kos")
    check(who + ": with the sentence that says why", detail == seen, detail)

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "all passed"))
sys.exit(1 if FAILS else 0)
