#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_kernel.py
# T1753 S1/S3/S4/S5 -- the AI kernel, with no model and no database.
# Run from repo root:  python3 backend/scripts/test_ai_kernel.py
#
# What it locks down, and why each one is here rather than left to a live call:
#   retry      a 529 that succeeds on the second try must be INVISIBLE to the
#              user and VISIBLE in panel.ai_usage as attempts=2 (the ticket's
#              Verify 5). A live 529 cannot be summoned on demand; a fake can.
#   budget     the retry loop must not turn a 45 s contract into 135 s.
#   4xx vs 5xx the ticket's "distinguish them for the front" is a claim about
#              status codes, so it is asserted as status codes.
#   matrix     which PREDICATE each feature is gated on -- asserted by identity,
#              so a future edit that quietly re-narrows Help to owner-only fails
#              here instead of in a user's face (that is the bug T1747 found).
#   limits     kill-switch, tenant limit, per-user limit, and the fail-CLOSED
#              behaviour when the counter itself cannot be read.
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-not-used-for-a-real-call")

import anthropic                                        # noqa: E402
from fastapi import HTTPException                       # noqa: E402

from backend import ai_budget, ai_settings, ai_usage    # noqa: E402
import backend.anthropic_client as ac                   # noqa: E402

# T2148: "no database" (line 3) was not true: every model call reached ai_budget.check,
# which queries the registry. CI refuses at once; on a host where the database does not
# route, each try waits out connect_timeout, 12 x 6 s = 77 s for a test of pure logic.
ai_budget._plan_limits_by_tenant = lambda: {}

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


# ════════════════════════════════════════════════════════════════
# Fakes. The SDK's own exception classes are used on purpose -- a fake that
# raised its own error types would prove the test's taxonomy, not the client's.
# ════════════════════════════════════════════════════════════════
class _Resp:
    def __init__(self, text="ok", usage=None, stop_reason="end_turn", content=None):
        self.content = content if content is not None else [_Block("text", text=text)]
        self.usage = usage or {"input_tokens": 10, "output_tokens": 5,
                               "cache_read_input_tokens": 0,
                               "cache_creation_input_tokens": 0}
        self.stop_reason = stop_reason


class _Block:
    def __init__(self, type_, **kw):
        self.type = type_
        for k, v in kw.items():
            setattr(self, k, v)


class _HttpResponse:
    """Just enough of an httpx response for the SDK's error constructors and
    for _retry_after's header read."""
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.request = None


def _err(cls, status, headers=None):
    return cls("boom", response=_HttpResponse(status, headers), body=None)


class _FakeMessages:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        step = self.script.pop(0) if self.script else _Resp()
        if isinstance(step, Exception):
            raise step
        return step


class _FakeClient:
    def __init__(self, script):
        self.messages = _FakeMessages(script)


RECORDED = []


def _install(script):
    """Point the client at a scripted fake and capture the usage rows instead of
    writing them to panel.ai_usage."""
    fake = _FakeClient(script)
    ac._get_client = lambda _key: fake
    RECORDED.clear()

    def _record(current, feature, model, **kw):
        RECORDED.append(dict(feature=feature, model=model, **kw))
        return len(RECORDED)

    ai_usage.record = _record
    return fake


_ORIG_SLEEP = time.sleep
SLEPT = []
time.sleep = lambda s: SLEPT.append(s)      # keep the suite instant; assert the waits


# ---- happy path -------------------------------------------------------------
_install([_Resp("hello")])
check('call_messages returns joined text',
      ac.call_messages("m", "sys", [{"role": "user", "content": "hi"}],
                       feature="nl-filter") == "hello")
check('usage row written on success', len(RECORDED) == 1 and RECORDED[0]["status"] == "ok")
check('usage row carries the feature name', RECORDED[0]["feature"] == "nl-filter")
check('usage row carries token counts',
      RECORDED[0]["tokens_in"] == 10 and RECORDED[0]["tokens_out"] == 5)
check('one attempt when nothing failed', RECORDED[0]["attempts"] == 1)

fake = _install([_Resp("x")])
ac.call_messages("m", "sys", [{"role": "user", "content": "hi"}], max_tokens=777)
check('max_tokens reaches the API', fake.messages.calls[0]["max_tokens"] == 777)
check('per-attempt timeout is passed, not the default',
      isinstance(fake.messages.calls[0].get("timeout"), float))

# ---- retry: the ticket's Verify 5 -------------------------------------------
SLEPT.clear()
_install([_err(anthropic.OverloadedError, 529), _Resp("second time lucky")])
check('529 then success: the user sees the answer',
      ac.call_messages("m", "sys", [], feature="help-ask") == "second time lucky")
check('529 then success: recorded as ONE call',  len(RECORDED) == 1)
check('529 then success: attempts=2 in the log', RECORDED[0]["attempts"] == 2)
check('529 then success: status ok',             RECORDED[0]["status"] == "ok")
check('529 backed off before retrying',          len(SLEPT) == 1 and SLEPT[0] > 0)

SLEPT.clear()
_install([_err(anthropic.RateLimitError, 429, {"retry-after": "3"}), _Resp("ok")])
ac.call_messages("m", "sys", [], feature="nl-filter")
check('429 honours the upstream retry-after header', SLEPT and abs(SLEPT[0] - 3.0) < 0.01)

_install([_err(anthropic.OverloadedError, 529)] * 5)
try:
    ac.call_messages("m", "sys", [], feature="nl-filter")
    status = None
except HTTPException as e:
    status = e.status_code
    detail = e.detail
check('529 forever -> 503 (retryable, says try again)', status == 503)
check('503 detail is a sentence for a user, not a code dump',
      'try again' in detail.lower())
check('exhausted retries stop at AI_MAX_ATTEMPTS',
      RECORDED and RECORDED[0]["attempts"] == ac._MAX_ATTEMPTS)
check('failed call still lands in the usage log', RECORDED[0]["status"] == "error")

# ---- no retry where retrying cannot help ------------------------------------
SLEPT.clear()
_install([_err(anthropic.BadRequestError, 400), _Resp("never reached")])
try:
    ac.call_messages("m", "sys", [], feature="nl-filter")
    status = None
except HTTPException as e:
    status = e.status_code
check('400 -> 502 (our bug, not the service being busy)', status == 502)
check('400 is not retried', not SLEPT and RECORDED[0]["attempts"] == 1)

_install([_err(anthropic.AuthenticationError, 401)])
try:
    ac.call_messages("m", "sys", [], feature="nl-filter")
    status = None
except HTTPException as e:
    status, detail = e.status_code, e.detail
check('401 -> 501 (an operator has to fix the key)', status == 501)
check('501 says the key was rejected', 'key' in detail.lower())

# ---- the retry budget is the CALLER's timeout, not a multiple of it ----------
time.sleep = _ORIG_SLEEP        # this one needs real elapsed time


class _SlowMessages(_FakeMessages):
    def create(self, **kwargs):
        self.calls.append(kwargs)
        _ORIG_SLEEP(0.35)
        raise _err(anthropic.OverloadedError, 529)


slow = _FakeClient([])
slow.messages = _SlowMessages([])
ac._get_client = lambda _key: slow
RECORDED.clear()
ai_usage.record = lambda current, feature, model, **kw: RECORDED.append(kw)
t0 = time.monotonic()
try:
    ac.call_messages("m", "sys", [], timeout=1.0, feature="nl-filter")
except HTTPException:
    pass
elapsed = time.monotonic() - t0
check('total wall clock stays inside the caller timeout (%.2fs <= 1.6s)' % elapsed,
      elapsed <= 1.6)
check('a 1s budget does not fit three 0.35s attempts plus backoff',
      len(slow.messages.calls) < ac._MAX_ATTEMPTS)
time.sleep = lambda s: SLEPT.append(s)

# ---- text extraction --------------------------------------------------------
_install([_Resp(content=[_Block("thinking", thinking="hmm"),
                         _Block("text", text="answer"),
                         _Block("tool_use", name="t", id="1", input={})])])
check('only text blocks are joined',
      ac.call_messages("m", "sys", [], feature="nl-filter") == "answer")

# ---- structured output ------------------------------------------------------
SCHEMA = {"type": "object", "required": ["formula"],
          "properties": {"formula": {"type": "string"}}}
fake = _install([_Resp('{"formula": "field(\'A\')"}')])
out = ac.call_structured("m", "sys", [], SCHEMA, feature="formula-assist")
check('call_structured returns the parsed dict', out == {"formula": "field('A')"})
check('call_structured asks the API to constrain the format',
      fake.messages.calls[0]["output_config"]["format"]["type"] == "json_schema")
check('call_structured passes OUR schema through',
      fake.messages.calls[0]["output_config"]["format"]["schema"] is SCHEMA)

_install([_Resp('{"explanation": "no formula key here"}')])
try:
    ac.call_structured("m", "sys", [], SCHEMA, feature="formula-assist")
    status = None
except HTTPException as e:
    status = e.status_code
check('call_structured refuses an answer the schema rejects', status == 502)

_install([_Resp('{"explanation": "still wrong"}')])
value, errors = ac.call_structured("m", "sys", [], SCHEMA, strict=False,
                                   feature="formula-assist")
check('strict=False hands back the errors instead of raising',
      errors and value == {"explanation": "still wrong"})

# ---- tool loop --------------------------------------------------------------
tool_call = _Resp(text="", stop_reason="tool_use",
                  content=[_Block("tool_use", id="tu1", name="add", input={"a": 2, "b": 3})])
_install([tool_call, _Resp("the answer is 5")])
seen = {}


def _add(inp):
    seen.update(inp)
    return str(inp["a"] + inp["b"])


res = ac.call_tools("m", "sys", [{"role": "user", "content": "2+3"}],
                    tools=[{"name": "add"}], handlers={"add": _add}, feature="nl-filter")
check('call_tools runs the handler', seen == {"a": 2, "b": 3})
check('call_tools returns the final text', res["text"] == "the answer is 5")
check('call_tools took two rounds', res["rounds"] == 2)
check('each round is its own usage row', len(RECORDED) == 2)
check('all tool results go back in ONE user message',
      sum(1 for m in res["messages"] if m["role"] == "user") == 2)

_install([tool_call, _Resp("recovered")])


def _boom(_inp):
    raise RuntimeError("handler exploded")


res = ac.call_tools("m", "sys", [], tools=[{"name": "add"}], handlers={"add": _boom},
                    feature="nl-filter")
check('a handler that raises becomes an is_error tool_result, not a 500',
      res["text"] == "recovered")
results = [b for m in res["messages"] if isinstance(m.get("content"), list)
           for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_result"]
check('the error travels back to the model as a tool_result',
      len(results) == 1 and results[0].get("is_error") is True
      and "handler exploded" in results[0]["content"])

_install([tool_call] * 12)
res = ac.call_tools("m", "sys", [], tools=[{"name": "add"}], handlers={"add": _add},
                    max_rounds=3, feature="nl-filter")
check('max_rounds stops a looping model', res["rounds"] == 3 and res.get("truncated"))

# ---- prompt caching ---------------------------------------------------------
blocks = ac.cached_system("stable catalogue", volatile="Today is 2026-09-19.")
check('cached_system marks the stable block', blocks[0]["cache_control"]["type"] == "ephemeral")
check('cached_system puts the volatile part AFTER the breakpoint',
      blocks[1]["text"] == "Today is 2026-09-19." and "cache_control" not in blocks[1])
check('cached_system default TTL is the API default (no ttl key)',
      "ttl" not in blocks[0]["cache_control"])
check('cached_system ttl=1h is requested explicitly',
      ac.cached_system("x", ttl="1h")[0]["cache_control"]["ttl"] == "1h")
check('_cache_ttl_of reads 1h back off the blocks',
      ac._cache_ttl_of(ac.cached_system("x", ttl="1h")) == "1h")
check('_cache_ttl_of defaults to 5m for a plain string system',
      ac._cache_ttl_of("just a string") == "5m")

# ---- cost -------------------------------------------------------------------
check('price: dated haiku id matches its family',
      ai_usage.price_of("claude-haiku-4-5-20251001") == (1.0, 5.0))
check('price: sonnet 4.6', ai_usage.price_of("claude-sonnet-4-6") == (3.0, 15.0))
check('price: opus 4.8', ai_usage.price_of("claude-opus-4-8") == (5.0, 25.0))
check('price: unknown model is ZERO, never a guess',
      ai_usage.price_of("some-other-model") == (0.0, 0.0))
check('cost: 1M in + 1M out on sonnet-4-6 = 3 + 15',
      abs(ai_usage.estimate_cost("claude-sonnet-4-6", 1_000_000, 1_000_000) - 18.0) < 1e-6)
check('cost: a cache READ is a tenth of input',
      abs(ai_usage.estimate_cost("claude-sonnet-4-6", 0, 0, cache_read=1_000_000) - 0.3) < 1e-6)
check('cost: a 1h cache WRITE costs more than a 5m one',
      ai_usage.estimate_cost("claude-sonnet-4-6", 0, 0, cache_write=1_000_000, cache_ttl="1h")
      > ai_usage.estimate_cost("claude-sonnet-4-6", 0, 0, cache_write=1_000_000, cache_ttl="5m"))
check('cost: unknown model costs 0, not a fabricated number',
      ai_usage.estimate_cost("mystery", 1_000_000, 1_000_000) == 0.0)

# ---- T2120: the 5 family (thinking always on, effort is the control) --------
fake = _install([_Resp("ok")])
ac.call_messages("claude-sonnet-5-5", "sys", [{"role": "user", "content": "q"}],
                 max_tokens=300, feature="formula-explain")
kw = fake.messages.calls[0]
check('T2120: a one-shot call on Sonnet 5.5 runs at effort low unless told otherwise',
      kw.get("output_config") == {"effort": "low"})
check('T2120: ... with max_tokens raised to the thinking floor (the cap counts thinking)',
      kw["max_tokens"] == ac._THINKING_MIN_TOKENS)
check('T2120: no thinking/tool_choice/temperature is ever sent (all 400 on 5.5)',
      not ({"thinking", "tool_choice", "temperature"} & set(kw)))
fake = _install([_Resp("ok")])
ac.call_messages("claude-sonnet-4-6", "sys", [], max_tokens=300, feature="x")
kw = fake.messages.calls[0]
check('T2120: an older model keeps its old request shape (no effort, own cap)',
      "output_config" not in kw and kw["max_tokens"] == 300)
fake = _install([_Resp("ok")])
ac.call_messages("claude-haiku-5-5", "sys", [], feature="x", **ac.effort_kwargs("claude-haiku-5-5", "high"))
check('T2120: a caller-chosen effort wins over the default',
      fake.messages.calls[0]["output_config"] == {"effort": "high"})
fake = _install([_Resp('{"formula": "1"}')])
ac.call_structured("claude-sonnet-5-5", "sys", [], {"type": "object", "properties": {"formula": {"type": "string"}}},
                   feature="operator")
oc = fake.messages.calls[0]["output_config"]
check('T2120: structured output keeps its schema AND gets an effort (merged, not overwritten)',
      oc.get("effort") == "low" and oc.get("format", {}).get("type") == "json_schema")
check('T2120: effort_kwargs is empty for a model without effort',
      ac.effort_kwargs("claude-haiku-4-5", "low") == {})
check('price: opus 5.5 is its own row, not opus 5', ai_usage.price_of("claude-opus-5-5") == (4.0, 20.0))
check('price: sonnet 5.5', ai_usage.price_of("claude-sonnet-5-5") == (2.0, 10.0))
check('price: haiku 5.5 short prompt', ai_usage.price_of("claude-haiku-5-5", 100_000) == (0.10, 0.50))
check('price: haiku 5.5 past 100K prompt tokens bills the second card',
      ai_usage.price_of("claude-haiku-5-5", 100_001) == (0.50, 2.50))
check('cost: haiku 5.5 tier is decided by the WHOLE prompt (input + cache read + write)',
      abs(ai_usage.estimate_cost("claude-haiku-5-5", 60_000, 0, cache_read=60_000)
          - (60_000 * 0.5 + 60_000 * 0.5 * 0.1) / 1e6) < 1e-9)
check('cost: a part priced alone uses the request prompt_tokens it is given',
      abs(ai_usage.estimate_cost("claude-haiku-5-5", 0, 1_000_000, prompt_tokens=200_000) - 2.5) < 1e-9)


# ---- T2490: the 5.6 generation ----------------------------------------------
# (input, output, cache read) USD per MTok, from the official price list 2026-12-21.
for _m, _in, _out, _read in (
        ("claude-opus-5-6", 4.0, 20.0, 0.20), ("claude-sonnet-5-6", 2.0, 10.0, 0.10),
        ("claude-opus-5-5", 4.0, 20.0, 0.20), ("claude-sonnet-5-5", 2.0, 10.0, 0.10),
        ("claude-fable-5-2", 8.0, 40.0, 0.20), ("claude-mythos-5-2", 8.0, 40.0, 0.20),
        ("claude-fable-5-1", 10.0, 50.0, 0.25), ("claude-fable-5", 10.0, 50.0, 1.00),
        ("claude-opus-5", 5.0, 25.0, 0.50), ("claude-sonnet-5", 2.0, 10.0, 0.20),
        ("claude-haiku-5-5", 0.10, 0.50, 0.01), ("claude-haiku-4-5", 1.0, 5.0, 0.10)):
    check('T2490 price: %s = %s/%s' % (_m, _in, _out), ai_usage.price_of(_m) == (_in, _out))
    check('T2490 cache read: %s = %s' % (_m, _read),
          abs(ai_usage.estimate_cost(_m, 0, 0, cache_read=1_000_000, prompt_tokens=1) - _read) < 1e-9)
check('T2490: every built-in model has a price of its own, never the family card',
      all(m in ai_usage._PRICES or m.startswith("claude-haiku-5") for m in ai_settings.DEFAULT_ALLOWED_MODELS))


def _bad_request(message):
    return anthropic.BadRequestError(message, response=_HttpResponse(400), body=None)


def _status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return 200


_RETENTION = "In order to access this model, your organization or workspace must have data retention enabled."
_MSG = [{"role": "user", "content": "q"}]
for _name, _exc, _new, _old in (
        ("404", _err(anthropic.NotFoundError, 404), "claude-sonnet-5-6", "claude-sonnet-5-5"),
        ("400 data retention", _bad_request(_RETENTION), "claude-opus-5-6", "claude-opus-5-5")):
    ac._unavailable.clear()
    fake = _install([_exc, _Resp("answer"), _Resp("again")])
    out = ac.call_messages(_new, "s", _MSG, feature="text")
    check('T2490: %s on %s -> %s answers' % (_name, _new, _old),
          out == "answer" and [c["model"] for c in fake.messages.calls] == [_new, _old])
    check('T2490: ... one usage row, on the model that answered',
          len(RECORDED) == 1 and RECORDED[0]["model"] == _old and RECORDED[0]["status"] == "ok")
    ac.call_messages(_new, "s", _MSG, feature="text")
    check('T2490: ... and the next call goes straight there', fake.messages.calls[2]["model"] == _old)
ac._unavailable.clear()
fake = _install([_err(anthropic.NotFoundError, 404), _err(anthropic.NotFoundError, 404)])
check('T2490: neither model available -> a clear 501, two calls, no loop',
      _status(lambda: ac.call_messages("claude-sonnet-5-6", "s", _MSG, feature="text")) == 501
      and len(fake.messages.calls) == 2)
ac._unavailable.clear()
fake = _install([_bad_request("messages: something else is wrong")])
check('T2490 NEG: any other 400 never changes the model',
      _status(lambda: ac.call_messages("claude-sonnet-5-6", "s", _MSG, feature="text")) == 502
      and len(fake.messages.calls) == 1 and not ac._unavailable)

_SCH = {"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}}
_bad = _Resp('{"a": "half', stop_reason="schema_enforcement_failed")
fake = _install([_bad, _Resp('{"a": "x"}')])
check('T2490: schema_enforcement_failed is asked once more',
      ac.call_structured("claude-sonnet-5-6", "s", _MSG, _SCH, feature="operator") == {"a": "x"}
      and len(fake.messages.calls) == 2)
_complete_but_failed = _Resp('{"a": "x"}', stop_reason="schema_enforcement_failed")
fake = _install([_complete_but_failed, _complete_but_failed])
check('T2490: ... twice in a row is a 502, and its text is never used',
      _status(lambda: ac.call_structured("claude-sonnet-5-6", "s", _MSG, _SCH, feature="operator")) == 502
      and len(fake.messages.calls) == 2)
_install([_Resp(content=[_Block("text", text='{"a": '), _Block("text", text='{"a": "last"}')])])
check('T2490: structured JSON is read from the LAST text block',
      ac.call_structured("claude-sonnet-5-6", "s", _MSG, _SCH, feature="operator") == {"a": "last"})

check('usage_from_response reads the SDK object shape',
      ai_usage.usage_from_response(_Resp().usage)["tokens_in"] == 10)
check('usage_from_response survives a None usage',
      ai_usage.usage_from_response(None) == {"tokens_in": 0, "tokens_out": 0,
                                             "cache_read": 0, "cache_write": 0})

# ════════════════════════════════════════════════════════════════
# S4 -- the gate matrix. Asserted by PREDICATE IDENTITY, not by calling it with
# a fabricated user: what broke in T1746/T1747 was not the predicate's logic,
# it was which predicate a feature was wired to. That is what this locks.
# ════════════════════════════════════════════════════════════════
from backend import ai_gate                                   # noqa: E402
from backend.permissions import can_admin_workspace           # noqa: E402
from backend.tenant_settings import can_edit_schema           # noqa: E402

check('every one of the FIFTEEN AI features is in the matrix',
      set(ai_gate.FEATURES) == {
          "nl-filter", "text-assist", "fill-fields", "article-suggest",
          "formula-assist", "formula-explain", "automation-formula-assist",
          "record-text-assist", "record-text-explain",          # T2651
          "automations-generate", "help-ask", "operator", "builder_mcp", "builder_chat",
          "data_chat"})
check('builder_chat (T2107) is on the same bar as builder_mcp -- same tools, same proposals',
      ai_gate.FEATURES["builder_chat"] is can_edit_schema)
check('builder_mcp (T2072) is on the schema-edit bar -- it proposes STRUCTURE',
      ai_gate.FEATURES["builder_mcp"] is can_edit_schema)
check('help-ask is owner-OR-DESIGNER, not owner-only (T1747)',
      ai_gate.FEATURES["help-ask"] is can_admin_workspace)
check('automation-formula-assist matches editing the automation (T1746)',
      ai_gate.FEATURES["automation-formula-assist"] is can_admin_workspace)
check('automations-generate keeps the workspace bar',
      ai_gate.FEATURES["automations-generate"] is can_admin_workspace)
check('formula-assist stays on the schema-edit bar',
      ai_gate.FEATURES["formula-assist"] is can_edit_schema)
check('formula-explain stays on the schema-edit bar',
      ai_gate.FEATURES["formula-explain"] is can_edit_schema)
from backend.router_ai import _no_bold      # noqa: E402
check('an explanation loses its bold marks (T2494)',
      _no_bold('Shows **"Ask"** when rate is **150** or more') == 'Shows "Ask" when rate is 150 or more')
check('a multiplication sign in an explanation stays',
      _no_bold('days * rate, 2 ** 3 and 4 ** 5') == 'days * rate, 2 ** 3 and 4 ** 5')
# T1755: `operator` is open to every signed-in user ON PURPOSE -- it is the
# first AI feature for end users, and it proposes a view of rows the caller can
# already see. Pinned here so narrowing it to a builder role fails loudly.
# T2134: data_chat (the assistant's Ask mode) is open to every signed-in user too --
# its real gates are the tenant switch (router_ai_chat) and the read tools' own
# permission checks (T2133), not a builder role.
for _f in ("nl-filter", "text-assist", "fill-fields", "article-suggest", "operator", "data_chat"):
    check('%s is open to any signed-in user' % _f,
          ai_gate.FEATURES[_f] is ai_gate._any_signed_in)

import datetime as _dtk                                         # noqa: E402
from backend import ai_usage as _au                            # noqa: E402
_m = _au._local_midnight(_dtk.date(2026, 10, 30))
check('day window starts at LOCAL midnight as an AWARE value (T2072: a bare date '
      'was compared in the DB session zone, UTC)',
      _m.tzinfo is not None and _m.astimezone().date() == _dtk.date(2026, 10, 30)
      and _m.astimezone().hour == 0)
check('an unknown feature name fails CLOSED', ai_gate.ai_allowed({}, "no-such-feature") is False)
check('a typo fails closed too', ai_gate.ai_allowed({}, "help_ask") is False)
check('every feature has a refusal message or is open to everyone',
      all(f in ai_gate._DENIED or ai_gate.FEATURES[f] is ai_gate._any_signed_in
          for f in ai_gate.FEATURES))
check('no refusal message mentions ownership at the user',
      not any('owner only' in m.lower() for m in ai_gate._DENIED.values()))

# ---- S5: kill-switch and budgets -------------------------------------------
CURRENT = {"tenant_id": "t1", "session": {"login": "ada", "tenant_id": "t1"}}
_ORIG_LOAD, _ORIG_TOTALS = ai_settings.load, ai_usage.day_totals


def _with(cfg, totals=(0, 0), user_totals=(0, 0), per_feature=None, per_feature_user=None):
    """Stub the config and the counter. `totals`/`user_totals` answer an
    UNSCOPED count (all features); `per_feature`/`per_feature_user` answer a
    count scoped to one feature. Two separate knobs on purpose: the T1753
    Verify bug was precisely that a per-feature limit read the unscoped number,
    and a stub that cannot tell them apart cannot catch it."""
    # ⚠ "enabled": True STOI PRZED **cfg I JEST KONIECZNE OD T1793. Te testy
    # mierza BUDZETY; od chwili, gdy DEFAULT_ENABLED to False, sam DEFAULTS
    # wnosi wylaczony kill-switch, ktory odmawia PIERWSZY -- i odmawia kodem
    # 503, czyli tym samym, ktorego szuka asercja "licznik nieczytelny fails
    # closed" (do T1889; dzis kill-switch daje 403, ale linia zostaje, bo
    # budzety nadal musza byc mierzone przy WLACZONYM AI). Bez tej linii
    # polowa testow przechodzilaby z niewlasciwego powodu, nie zapalajac sie. Test kill-switcha podaje "enabled": False
    # jawnie w cfg i nadal wygrywa, bo **cfg rozpakowuje sie pozniej.
    ai_settings.load = lambda _t: {**ai_settings.DEFAULTS, "enabled": True, **cfg}

    def _totals(t, feature=None, actor=None, day=None):
        if feature is not None:
            return (per_feature_user if actor else per_feature) or (0, 0)
        return user_totals if actor else totals

    ai_usage.day_totals = _totals


def _refusal(feature="nl-filter"):
    try:
        ai_usage.check_limits(CURRENT, feature)
        return None
    except HTTPException as e:
        return e


_with({})
check('no limits configured -> no refusal', _refusal() is None)

_with({"enabled": False})
e = _refusal()
check('kill-switch refuses with 403', e is not None and e.status_code == 403)
# T1889: a 5xx here mailed a GlitchTip error for every click in a workspace
# with AI off, and the frontend read it as a database outage.
check('kill-switch is a 4xx, so error tracking does not report it',
      e is not None and 400 <= e.status_code < 500)
check('kill-switch says it is a SETTING, not a fault',
      'turned off' in e.detail.lower())

_with({"daily_calls": 5}, totals=(5, 0))
e = _refusal()
check('tenant daily call limit refuses with 429', e is not None and e.status_code == 429)
check('429 tells the user when it comes back', 'midnight' in e.detail.lower())
check('429 does not say "Owner only"', 'owner' not in e.detail.lower())

_with({"daily_calls": 5}, totals=(4, 0))
check('one call below the limit still passes', _refusal() is None)

_with({"daily_tokens": 1000}, totals=(1, 1000))
e = _refusal()
check('token limit refuses with 429', e is not None and e.status_code == 429)

_with({"features": {"help": {"user_daily_calls": 2}}}, totals=(99, 0), user_totals=(2, 0),
      per_feature=(2, 0), per_feature_user=(2, 0))
check('a per-feature limit does not fire for another feature', _refusal("nl-filter") is None)
e = _refusal("help")
check('per-user limit fires for its own feature', e is not None and e.status_code == 429)
check('per-user 429 is addressed to YOU', e.detail.lower().startswith('you have'))
check('a per-feature refusal NAMES the feature', 'for help' in e.detail)

# The T1753 Verify bug, as a regression: the user has spent their whole day
# elsewhere (5 calls across all features) but has used the CAPPED feature only
# once. A per-feature budget of 2 must let them through -- counting the
# unscoped 5 is what refused a designer their first Help question.
_with({"features": {"help": {"user_daily_calls": 2}}},
      totals=(99, 0), user_totals=(5, 0), per_feature=(1, 0), per_feature_user=(1, 0))
check('per-feature user limit counts THAT feature, not the whole day',
      _refusal("help") is None)

# ... and the two scopes stack rather than override.
_with({"user_daily_calls": 4, "features": {"help": {"user_daily_calls": 2}}},
      totals=(99, 0), user_totals=(4, 0), per_feature=(0, 0), per_feature_user=(0, 0))
e = _refusal("help")
check('the tenant-wide user budget still applies to a capped feature',
      e is not None and e.status_code == 429 and 'for help' not in e.detail)
_with({"daily_calls": 100, "features": {"help": {"daily_calls": 3}}},
      totals=(10, 0), per_feature=(3, 0))
e = _refusal("help")
check('a per-feature tenant budget refuses on its own count',
      e is not None and e.status_code == 429 and 'for help' in e.detail)
check('the tighter budget is the one in the message', '3 requests' in e.detail)

# Plural agreement -- the first version said "(1 requests)" to every user who
# hit a limit of one, which is the most-read string in the whole feature.
_with({"daily_calls": 1}, totals=(1, 0))
check('a limit of one reads "1 request", not "1 requests"',
      '1 request.' in _refusal().detail or '1 request)' in _refusal().detail)


def _explode(*a, **kw):
    raise RuntimeError("database is down")


# "enabled": True z tego samego powodu co w _with -- inaczej odmowa przychodzi
# z kill-switcha i test "fail CLOSED" nigdy nie dotyka licznika.
ai_settings.load = lambda _t: {**ai_settings.DEFAULTS, "enabled": True, "daily_calls": 5}
ai_usage.day_totals = _explode
e = _refusal()
check('a counter that cannot be read fails CLOSED, not open',
      e is not None and e.status_code == 503)

ai_settings.load, ai_usage.day_totals = _ORIG_LOAD, _ORIG_TOTALS

# ---- ai_settings normalisation ---------------------------------------------
check('a negative limit is not a kill-switch in disguise', ai_settings._int0(-5) == 0)
check('a string limit is accepted', ai_settings._int0("20") == 20)
check('garbage is "not set"', ai_settings._int0("soon") == 0)
_cfg = {"daily_calls": 10, "features": {"help": {"user_daily_calls": 3}}}
_lim = ai_settings.limits_for(_cfg, "help")
check('limits_for separates the two scopes',
      _lim["tenant"]["daily_calls"] == 10 and _lim["feature"]["user_daily_calls"] == 3)
check('a tenant budget is NOT copied into the feature scope',
      _lim["feature"]["daily_calls"] == 0)
check('a feature budget is NOT copied into the tenant scope',
      _lim["tenant"]["user_daily_calls"] == 0)
check('a feature with no entry has an empty feature scope',
      not any(ai_settings.limits_for(_cfg, "nl-filter")["feature"].values()))
check('an unknown key under features is ignored',
      not any(ai_settings.limits_for(
          {"features": {"help": {"daily_bananas": 5}}}, "help")["feature"].values()))


# ---- T1793: co znaczy BRAK pliku ai.json -----------------------------------
# Na prawdziwym load(), nie na stubie: stub udowodnilby tylko, ze slownik da sie
# rozpakowac. Katalog tymczasowy, zeby nie czytac cudzego tenanta.
import shutil                                                     # noqa: E402
import tempfile                                                    # noqa: E402
import json as _json                                               # noqa: E402
_TD = tempfile.mkdtemp(prefix="t1793_")
_orig_dir = ai_settings.tenant_settings_dir
ai_settings.tenant_settings_dir = lambda _t: _TD
try:
    check('DEFAULT_ENABLED istnieje i jest boolem',
          isinstance(ai_settings.DEFAULT_ENABLED, bool))
    check('T1793: domyslna = WYLACZONE', ai_settings.DEFAULT_ENABLED is False)
    check('brak pliku -> AI wylaczone', ai_settings.load("nowy")["enabled"] is False)
    check('DEFAULTS zgadza sie ze stala',
          ai_settings.DEFAULTS["enabled"] is ai_settings.DEFAULT_ENABLED)

    # Migracja zapisala tenantom JAWNE true -- ten zapis musi wygrywac z domyslna.
    ai_settings.save("stary", {"enabled": True})
    check('jawne true przezywa zmiane domyslnej',
          ai_settings.load("stary")["enabled"] is True)

    # Plik BEZ klucza "enabled" (rzecz, ktora rozjezdzala sie miedzy czterema
    # czytelnikami) idzie za ta sama stala co brak pliku.
    with open(ai_settings._path("bezklucza"), "w", encoding="utf-8") as _fh:
        _json.dump({"daily_calls": 5}, _fh)
    check('plik bez klucza "enabled" tez jest wylaczony',
          ai_settings.load("bezklucza")["enabled"] is False)
finally:
    ai_settings.tenant_settings_dir = _orig_dir
    shutil.rmtree(_TD, ignore_errors=True)

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('kernel checks passed')
