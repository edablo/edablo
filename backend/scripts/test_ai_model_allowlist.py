#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_ai_model_allowlist.py -- T2147 (audit 2026-11-04, S-3): an
owner cannot put the assistant on a model the operator did not allow, and a
workspace with no monthly credit limit cannot be moved above the default's price.

The hole this closes. PUT /api/ai/settings took any `features.<x>.model` matching
`^claude-`, so an owner could select the most expensive model there is; a tenant
with no `ai_credits` on its plan has no ceiling behind that choice
(ai_budget.credits_limit -> None, check() passes).

What this pins:
  1. the allowlist: the default list, the operator's AI_ALLOWED_MODELS, garbage
     in the variable ignored (never an empty list = "nothing allowed");
  2. model_problem: off the list -> refused, naming what IS allowed; priced above
     the default with no credit limit -> refused; the same model WITH a limit ->
     allowed (control); a limit that cannot be read counts as no limit;
  3. model_for re-judges the STORED value on every read (a value written before
     the rule, or hand-edited into ai.json, never runs);
  4. the route answers 422 and stores nothing.

    python3 backend/scripts/test_ai_model_allowlist.py
"""
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

os.environ.setdefault("PANEL_DATA_DIR", tempfile.mkdtemp(prefix="aimodel_"))
os.environ.pop("AI_ALLOWED_MODELS", None)
try:
    from fastapi import HTTPException
    from backend import ai_budget, ai_settings
    from backend import router_ai as RA
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_ai_model_allowlist", e)

FAILS = []


def check(name, got, want=True):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


DEFAULT = "claude-sonnet-5-6"
CHEAP, PRICEY, TOP = "claude-haiku-5-5", "claude-opus-5-6", "claude-fable-5-1"
PREV, PREV_PRICEY = "claude-sonnet-5-5", "claude-opus-5-5"    # T2490: saved ids keep working
BUILT_IN = (CHEAP, DEFAULT, PRICEY, PREV, PREV_PRICEY)
LIMIT = {"value": None, "raises": False}


def fake_limit(tenant_id):
    if LIMIT["raises"]:
        raise OSError("plan registry unreachable")
    return LIMIT["value"]


ai_budget.credits_limit = fake_limit

print("[1] the allowlist")
check("default list", ai_settings.allowed_models(), BUILT_IN)
os.environ["AI_ALLOWED_MODELS"] = " claude-sonnet-5-6 , claude-fable-5-1,claude-sonnet-5-6"
check("the operator's list, in order, each once", ai_settings.allowed_models(), (DEFAULT, TOP))
os.environ["AI_ALLOWED_MODELS"] = "gpt-4, ; rm -rf, "
check("NEG garbage in the variable -> the default list, never an empty one",
      ai_settings.allowed_models(), BUILT_IN)
os.environ.pop("AI_ALLOWED_MODELS")

print("[2] model_problem")
why = ai_settings.model_problem("t", TOP, DEFAULT)
check("NEG a model off the list is refused", why is not None)
check("...and the refusal names what IS allowed",
      all(m in (why or "") for m in (CHEAP, DEFAULT, PRICEY)))
check("NEG any string shaped like a model id is no longer enough",
      ai_settings.model_problem("t", "claude-anything-9", DEFAULT) is not None)
check("the default itself is allowed", ai_settings.model_problem("t", DEFAULT, DEFAULT), None)
check("a cheaper model is allowed with no credit limit", ai_settings.model_problem("t", CHEAP, DEFAULT), None)
why = ai_settings.model_problem("t", PRICEY, DEFAULT)
check("NEG no credit limit: a model priced above the default is refused, and says why",
      why is not None and "credit limit" in why)
LIMIT["value"] = 5000
check("CONTROL the same model WITH a monthly credit limit is allowed",
      ai_settings.model_problem("t", PRICEY, DEFAULT), None)
LIMIT["raises"] = True
check("NEG fail-closed: a limit that cannot be read counts as no limit",
      ai_settings.model_problem("t", PRICEY, DEFAULT) is not None)
LIMIT.update(value=None, raises=False)
os.environ["AI_ALLOWED_MODELS"] = "claude-sonnet-5-6,claude-fable-5-1"
check("NEG on the operator's list but pricier, no limit -> still refused (rule 2 stands alone)",
      ai_settings.model_problem("t", TOP, DEFAULT) is not None)
LIMIT["value"] = 5000
check("CONTROL on the list, with a limit -> allowed", ai_settings.model_problem("t", TOP, DEFAULT), None)
LIMIT["value"] = None
os.environ.pop("AI_ALLOWED_MODELS")

print("[3] model_for re-judges the stored value")
cfg = lambda m: {"features": {"builder_chat": {"model": m}}}   # noqa: E731
check("nothing stored -> the default", ai_settings.model_for({"features": {}}, "builder_chat", DEFAULT, "t"), DEFAULT)
check("an allowed, cheaper model is used", ai_settings.model_for(cfg(CHEAP), "builder_chat", DEFAULT, "t"), CHEAP)
check("T2490: a stored 5.5 id keeps running, also with no credit limit",
      ai_settings.model_for(cfg(PREV), "builder_chat", DEFAULT, "t"), PREV)
check("NEG a stored model off the list never runs", ai_settings.model_for(cfg(TOP), "builder_chat", DEFAULT, "t"), DEFAULT)
check("NEG a stored pricier model, no credit limit -> the default runs",
      ai_settings.model_for(cfg(PRICEY), "builder_chat", DEFAULT, "t"), DEFAULT)
LIMIT["value"] = 5000
check("CONTROL the same stored model with a credit limit is used",
      ai_settings.model_for(cfg(PRICEY), "builder_chat", DEFAULT, "t"), PRICEY)
LIMIT["value"] = None
check("NEG the limit was removed later -> back to the default on the next call",
      ai_settings.model_for(cfg(PRICEY), "builder_chat", DEFAULT, "t"), DEFAULT)

print("[4] PUT /api/ai/settings")
SAVED = []
RA.require_owner = lambda current: None
_real_save = ai_settings.save
ai_settings.save = lambda tid, cfg: SAVED.append((tid, cfg)) or _real_save(tid, cfg)
OWNER = {"tenant_id": "t_model", "user": {"roles": ["owner"]}, "session": {"login": "o@x"}}


def put(features):
    del SAVED[:]
    try:
        out = RA.ai_settings_write(RA.AiSettingsIn(features=features), current=OWNER)
        return 200, out["features"], len(SAVED)
    except HTTPException as e:
        return e.status_code, str(e.detail), len(SAVED)


RA_audit = __import__("backend.audit", fromlist=["x"])
RA_audit.log_change = lambda *a, **k: None
code, detail, saved = put({"builder_chat": {"model": TOP}})
check("NEG a model off the list -> 422, nothing stored", (code, saved), (422, 0))
check("...the 422 names the feature and the allowed models",
      "features.builder_chat.model" in detail and DEFAULT in detail and CHEAP in detail, True)
code, detail, saved = put({"builder_chat": {"model": PRICEY}})
check("NEG pricier than the default, no credit limit -> 422, nothing stored", (code, saved), (422, 0))
check("...and says why", "credit limit" in detail, True)
code, feats, saved = put({"builder_chat": {"model": CHEAP, "user_daily_calls": 5}})
check("CONTROL an allowed model is stored", (code, feats.get("builder_chat"), saved),
      (200, {"model": CHEAP, "user_daily_calls": 5}, 1))
LIMIT["value"] = 5000
code, feats, saved = put({"builder_chat": {"model": PRICEY}})
check("CONTROL the pricier model is stored once the plan has a credit limit",
      (code, feats.get("builder_chat"), saved), (200, {"model": PRICEY}, 1))
LIMIT["value"] = None
code, feats, saved = put({"builder_chat": {"user_daily_calls": 9}})
check("a body with no model is untouched by the rule", (code, saved), (200, 1))

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
