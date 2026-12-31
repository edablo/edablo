#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_automation_integration_t2438.py -- T2438 point 3.
#
# router_automations.update_node used to catch a failure of
# _wf_bot_integration(), print it and send the CLIENT's service on unchanged --
# so a client-supplied integration_id (another tenant's, or the default
# integration whose authorized user is the Baserow superuser) reached Baserow.
# And UpdateWorkflowReq.notification_recipient_ids took any global user id.
# Pure: Baserow, PG and the tenant resolver are stubbed.
#
#   A. bot integration OK -> the service goes out with the SERVER's id, never
#      the client's;
#   B. bot integration fails -> 503 and NOTHING is sent to Baserow;
#   C. the mail-node materialiser refuses the same way and gives the minted
#      automation key back;
#   D. notification recipients: members of the tenant workspace pass, anyone
#      else is 403, garbage is 422.
#
#   python3 backend/scripts/test_automation_integration_t2438.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import router_automations as ra  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


CUR = {"tenant_id": "sandbox", "session": {"login": "o@x"}}
SENT = []
RES = {"app_id": 500, "integration_id": 77, "workspace_id": 163}

ra._require_workspace = lambda current: None
ra._resolve = lambda tid: dict(RES)
ra._assert_wf_in_tenant = lambda wf_id, app_id: {"id": wf_id, "name": "WF"}
ra._wf_node_ids = lambda wf_id: {11}
ra._guard_service_table = lambda service, tenant: None
ra._afc.refuse_unknown_functions = lambda service: None
ra.audit.log_change = lambda *a, **k: None


def br(path, method="GET", body=None, **k):
    SENT.append((method, path, body))
    return {"id": 11}


ra._br_j = br
BOT = {"fail": False}


def bot(res, tenant_id, wf_id, wf_name):
    if BOT["fail"]:
        raise RuntimeError("PG down")
    return 999


ra._wf_bot_integration = bot


def call(fn):
    try:
        return 200, fn()
    except HTTPException as e:
        return e.status_code, None


# ── A ──
SENT.clear()
evil = {"type": "local_baserow_upsert_row", "integration_id": 1, "table_id": 5}
code, _ = call(lambda: ra.update_node(7, 11, ra.UpdateNodeReq(service=dict(evil)), current=CUR))
patch = [b for m, p, b in SENT if m == "PATCH"]
check("A. update passes", code == 200)
check("A. service sent with the SERVER's bot integration, not the client's 1",
      patch and patch[0]["service"]["integration_id"] == 999)

# ── B ──
BOT["fail"] = True
SENT.clear()
code, _ = call(lambda: ra.update_node(7, 11, ra.UpdateNodeReq(service=dict(evil)), current=CUR))
check("B. bot integration failure -> 503", code == 503)
check("B. nothing sent to Baserow", not [1 for m, p, b in SENT if m == "PATCH"])
code, _ = call(lambda: ra.update_node(7, 11, ra.UpdateNodeReq(label="x"), current=CUR))
check("B. a label-only update does not need the integration (200)", code == 200)

# ── C ──
REVOKED = []
import backend.router_automation_keys as rak  # noqa: E402
import backend.router_public_form as rpf  # noqa: E402
rak.mint_key = lambda *a, **k: ("autokey-not-printed", 1, True)
rpf._base_url_for = lambda tid: "https://dev.example.com"
rak.revoke_key_by_value = lambda key, tid: REVOKED.append(key)
SENT.clear()
code, _ = call(lambda: ra._materialize_email_node(RES, tenant_id="sandbox", wf_id=7,
                                                  node={"id": 11}, current=CUR, wf_name="WF"))
check("C. mail node: needs no bot, and Baserow 3 refuses one on a call to an address",
      code == 200 and "integration_id" not in [b for m, p, b in SENT if m == "PATCH"][0]["service"] and not REVOKED)
_ok_br = ra._br_j


def _down(path, method="GET", body=None, **k):
    raise HTTPException(status_code=422, detail="refused")


ra._br_j = _down
code, _ = call(lambda: ra._materialize_email_node(RES, tenant_id="sandbox", wf_id=7,
                                                  node={"id": 11}, current=CUR, wf_name="WF"))
ra._br_j = _ok_br
check("C. mail node: a refused save is reported", code == 422)
check("C. mail node: the minted key is given back", REVOKED == ["autokey-not-printed"])
BOT["fail"] = False

# ── D ──
ra._aig._workspace_member_ids = lambda ws: {201, 202}
SENT.clear()
code, _ = call(lambda: ra.update_automation(7, ra.UpdateWorkflowReq(notification_recipient_ids=[201]), current=CUR))
check("D. a workspace member -> 200", code == 200)
check("D. ids sent as given", [b for m, p, b in SENT if m == "PATCH"][0]["notification_recipient_ids"] == [201])
SENT.clear()
code, _ = call(lambda: ra.update_automation(7, ra.UpdateWorkflowReq(notification_recipient_ids=[201, 1]), current=CUR))
check("D. a user outside the workspace (e.g. superuser id 1) -> 403", code == 403 and not SENT)
code, _ = call(lambda: ra.update_automation(7, ra.UpdateWorkflowReq(notification_recipient_ids=["x"]), current=CUR))
check("D. a non-id -> 422", code == 422)
code, _ = call(lambda: ra.update_automation(7, ra.UpdateWorkflowReq(notification_recipient_ids=[]), current=CUR))
check("D. clearing the list -> 200", code == 200)

# E. T1760: the AI step runs on the application's own `ai` integration
AI = {"list": [], "fail": False}


def br_ai(path, method="GET", body=None, **k):
    if path.endswith("/integrations/"):
        if AI["fail"]:
            raise RuntimeError("Baserow down")
        if method == "GET":
            return list(AI["list"])
        AI["list"].append({"id": 555, **body})
        return AI["list"][-1]
    SENT.append((method, path, body))
    return {"id": 11}


ra._br_j = br_ai
BOT["fail"] = False


def ai_step(**extra):
    SENT.clear()
    svc = {"type": "ai_agent", "integration_id": 1, **extra}
    ra.update_node(5, 11, ra.UpdateNodeReq(service=svc), current=CUR)
    return SENT[-1][2]["service"]["integration_id"]


AI["list"] = [{"id": 1, "type": "ai", "name": "someone else's"}, {"id": 2, "type": "local_baserow", "name": "edablo-ai"}]
check("E1 AI step: own integration made, the client's id dropped", ai_step() == 555)
check("E2 made without settings, so key and models come from the server",
      AI["list"][-1]["type"] == "ai" and AI["list"][-1]["ai_settings"] == {})
check("E3 the second save reuses it", ai_step() == 555 and len(AI["list"]) == 3)
SENT.clear()
ra.update_node(5, 11, ra.UpdateNodeReq(service={"type": "local_baserow_get_row", "integration_id": 1}), current=CUR)
check("E4 every other step stays with the bot", SENT[-1][2]["service"]["integration_id"] == 999)
for _t in ("http_request", "router", "iterator", "csv_file_reader", "start_workflow", "smtp_email"):
    SENT.clear()
    BOT["fail"] = True      # and no bot is asked for
    ra.update_node(5, 11, ra.UpdateNodeReq(service={"type": _t, "integration_id": 1, "url": None}), current=CUR)
    check(f"E4b {_t}: no account goes along, not even the client's", "integration_id" not in SENT[-1][2]["service"])
BOT["fail"] = False
AI["fail"] = True
SENT.clear()
try:
    ai_step()
    code = 200
except HTTPException as e:
    code = e.status_code
check("E5 no AI integration -> 503, nothing sent", code == 503 and not SENT)

# F. T2494: an AI step without provider and model gets the server's first ones
AI["fail"] = False
_br = br_ai
ra._br_j = lambda path, *a, **k: ([{"id": 163, "generative_ai_models_enabled": {"openai": [], "anthropic": ["m1", "m2"]}}]
                                  if path == "/api/workspaces/" else _br(path, *a, **k))
filled = lambda: [SENT[-1][2]["service"].get("ai_generative_ai_" + k) for k in ("type", "model")]
ai_step(ai_generative_ai_type=None, ai_generative_ai_model=None)
check("F1 empty -> the first provider that has a model", filled() == ["anthropic", "m1"])
ai_step(ai_generative_ai_type="anthropic", ai_generative_ai_model="m2")
check("F2 a chosen model stays", filled() == ["anthropic", "m2"])
check("F3 the editor gets the same list", ra._aim.editor_flags(ra._br_j, RES) == {"aiAvailable": True, "aiModels": {"anthropic": ["m1", "m2"]}})
check("F4 not readable -> still offered", ra._aim.editor_flags(lambda p: 1 / 0, RES) == {"aiAvailable": True, "aiModels": {}})

print(f"\n{'OK' if not FAILS else 'FAILED'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
