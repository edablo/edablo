#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_chat.py
# T2107 (AI Builder G2) -- the in-panel assistant engine, with no model and no database.
# Run from repo root:  python3 backend/scripts/test_ai_chat.py
#
# What it locks down:
#   loop        stream_tools streams text, runs tools, feeds results back, and writes
#               ONE panel.ai_usage row per message with the tokens of every round --
#               the daily limit counts messages, not rounds (a limit of 2 must let
#               two messages through even when each one read the schema first).
#   retry       a 529 before the first byte is retried invisibly; a failure AFTER
#               text reached the browser is not (it would duplicate the answer).
#   no apply    the model is offered no apply/undo tool, ever.
#   contract    the SSE event order and the refusal codes the UI (G3, T2108) reads.
#   counter     "used X of Y" names the budget that refuses first.
#   ai.json     a per-feature model survives save/load; garbage is dropped.
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-not-used-for-a-real-call")

import anthropic                                        # noqa: E402
from fastapi import HTTPException                       # noqa: E402

from backend import ai_settings, ai_tools, ai_usage     # noqa: E402
import backend.anthropic_client as ac                   # noqa: E402

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


class _Block:
    def __init__(self, type_, **kw):
        self.type = type_
        for k, v in kw.items():
            setattr(self, k, v)


def _text(t):
    return _Block("text", text=t)


def _tool(name, inp, id_):
    return _Block("tool_use", name=name, input=inp, id=id_)


class _Final:
    def __init__(self, content, stop_reason, tin=10, tout=5):
        self.content = content
        self.stop_reason = stop_reason
        self.usage = {"input_tokens": tin, "output_tokens": tout,
                      "cache_read_input_tokens": 1, "cache_creation_input_tokens": 0}


class _HttpResponse:
    def __init__(self, status_code):
        self.status_code = status_code
        self.headers = {}
        self.request = None


def _err(cls, status):
    return cls("boom", response=_HttpResponse(status), body=None)


class _Stream:
    """One scripted round: chunks to stream, then a final message -- or an error,
    raised either before the first chunk or after `fail_after` chunks."""
    def __init__(self, step):
        self.step = step

    def __enter__(self):
        if isinstance(self.step, Exception):
            raise self.step
        return self

    def __exit__(self, *a):
        return False

    @property
    def text_stream(self):
        chunks, _final, fail = self.step
        for i, c in enumerate(chunks):
            if fail is not None and i == fail:
                raise _err(anthropic.OverloadedError, 529)
            yield c

    def get_final_message(self):
        return self.step[1]


class _Messages:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def stream(self, **kw):
        self.calls.append(json.loads(json.dumps(kw, default=str)))
        return _Stream(self.script.pop(0))


class _Client:
    def __init__(self, script):
        self.messages = _Messages(script)


RECORDED = []


def _install(script):
    fake = _Client(script)
    ac._get_client = lambda _key: fake
    RECORDED.clear()
    ai_usage.record = lambda current, feature, model, **kw: RECORDED.append(
        dict(feature=feature, model=model, **kw)) or len(RECORDED)
    return fake


time.sleep = lambda s: None


def _round(chunks, content, stop, fail=None, tin=10, tout=5):
    return (chunks, _Final(content, stop, tin, tout), fail)


# ════════════════════════════════════════════════════════════════
# 1. the loop
# ════════════════════════════════════════════════════════════════
calls = []


def h_schema(a):
    calls.append(("schema", a))
    return {"tables": [{"tableId": 1, "name": "Tickets"}]}


def h_boom(a):
    raise HTTPException(422, {"error": "proposal_rejected", "reasons": ["bad op"]})


fake = _install([
    _round(["Let me ", "look."], [_text("Let me look."), _tool("edablo_schema", {}, "t1"),
                                   _tool("edablo_propose", {"proposal": {}}, "t2")], "tool_use"),
    _round(["Done."], [_text("Done.")], "end_turn", tin=20, tout=7),
])
evs = list(ac.stream_tools("claude-sonnet-4-6", "sys", [{"role": "user", "content": "build"}],
                           [{"name": "edablo_schema"}], {"edablo_schema": h_schema, "edablo_propose": h_boom},
                           feature="builder_chat"))
kinds = [e["type"] for e in evs]
check("events: text, text, tool_use, tool_result x2, text, end",
      kinds == ["text", "text", "tool_use", "tool_result", "tool_use", "tool_result", "text", "end"])
check("tool ran with the model's input", calls == [("schema", {})])
r2 = fake.messages.calls[1]["messages"][-1]["content"]
check("tool results go back in ONE user message", len(r2) == 2 and all(x["type"] == "tool_result" for x in r2))
check("tool_result content is a STRING (the API takes no bare dict)",
      isinstance(r2[0]["content"], str) and json.loads(r2[0]["content"])["tables"][0]["name"] == "Tickets")
check("a failing tool returns is_error with the 422 reasons, loop continues",
      r2[1].get("is_error") is True and "bad op" in r2[1]["content"] and kinds[-1] == "end")
check("ONE usage row for the whole message", len(RECORDED) == 1)
row = RECORDED[0]
check("row: feature builder_chat, ok, tokens of BOTH rounds",
      row["feature"] == "builder_chat" and row["status"] == "ok"
      and row["tokens_in"] == 30 and row["tokens_out"] == 12 and row["cache_read"] == 2)
check("row detail names the rounds", "rounds=2" in row["detail"])
check("row detail logs each tool result's size in characters, in call order (T2143)",
      ("tools=edablo_schema:%d,edablo_propose:%d" % (len(r2[0]["content"]), len(r2[1]["content"]))) in row["detail"])
end = evs[-1]
check("each round marks ONE cache breakpoint, on the newest message only",
      [json.dumps(c["messages"]).count("cache_control") for c in fake.messages.calls] == [1, 1]
      and "cache_control" in json.dumps(fake.messages.calls[1]["messages"][-1]))
check("the stored transcript stays unmarked", "cache_control" not in json.dumps(evs[-1]["messages"]))
check("row carries the loop's own price", abs(row["cost_usd"] - evs[-1]["cost_usd"]) < 1e-9 and row["cost_usd"] > 0)
u = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
     "cache_creation_input_tokens": 2_000_000,
     "cache_creation": {"ephemeral_5m_input_tokens": 1_000_000, "ephemeral_1h_input_tokens": 1_000_000}}
_install([(["x"], type("F", (), {"content": [_text("x")], "stop_reason": "end_turn", "usage": u})(), None)])
e2 = list(ac.stream_tools("claude-sonnet-4-6", [{"type": "text", "text": "s", "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
                          [{"role": "user", "content": "x"}], [], {}, feature="builder_chat"))[-1]
check("cache writes priced by their own TTL: 1M@5m (3.75) + 1M@1h (6.00) = 9.75",
      abs(e2["cost_usd"] - 9.75) < 1e-6 and abs(RECORDED[0]["cost_usd"] - 9.75) < 1e-6)
check("end: all text joined, cost > 0", end["text"] == "Let me look.\n\nDone." and end["cost_usd"] > 0)

# ---- retry before the first byte, not after -------------------------------
_install([_err(anthropic.OverloadedError, 529), _round(["hi"], [_text("hi")], "end_turn")])
evs = list(ac.stream_tools("m", "s", [{"role": "user", "content": "x"}], [], {}, feature="builder_chat"))
check("529 before the first byte is retried invisibly", [e["type"] for e in evs] == ["text", "end"])
check("... and counted as attempts=2 in ONE row", len(RECORDED) == 1 and RECORDED[0]["attempts"] == 2)

_install([_round(["a", "b"], [_text("ab")], "end_turn", fail=1)])
got, err = [], None
try:
    for e in ac.stream_tools("m", "s", [{"role": "user", "content": "x"}], [], {}, feature="builder_chat"):
        got.append(e)
except HTTPException as e:
    err = e
check("a failure AFTER text is not retried -> 503", err is not None and err.status_code == 503
      and [e["type"] for e in got] == ["text"])
check("... and still leaves one row, status error", len(RECORDED) == 1 and RECORDED[0]["status"] == "error")

# ---- max_rounds ------------------------------------------------------------
_install([_round([], [_tool("edablo_schema", {}, "a%d" % i)], "tool_use") for i in range(3)])
evs = list(ac.stream_tools("m", "s", [{"role": "user", "content": "x"}], [], {"edablo_schema": h_schema},
                           feature="builder_chat", max_rounds=3))
check("a looping model stops at max_rounds, truncated", evs[-1]["type"] == "end" and evs[-1]["truncated"])

# ---- T2120: Sonnet 5.5 -- thinking blocks are replayed unchanged ----------
th = _Block("thinking", thinking="", signature="sig-abc")
rth = _Block("redacted_thinking", data="enc-xyz")
fake = _install([
    _round([], [th, rth, _tool("edablo_schema", {}, "s1")], "tool_use"),
    _round(["ok"], [_text("ok")], "end_turn"),
])
evs = list(ac.stream_tools("claude-sonnet-5-5", "sys", [{"role": "user", "content": "x"}], [],
                           {"edablo_schema": h_schema}, feature="builder_chat",
                           **ac.effort_kwargs("claude-sonnet-5-5", "medium")))
sent = fake.messages.calls[1]["messages"][-2]["content"]
check("T2120: round 2 replays the thinking blocks first, unchanged (signature kept)",
      sent[0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
      and sent[1] == {"type": "redacted_thinking", "data": "enc-xyz"} and sent[2]["type"] == "tool_use")
check("T2120: the cache mark never lands on a thinking block",
      all("cache_control" not in b for b in sent))
check("T2120: effort travels on every round", all(c.get("output_config") == {"effort": "medium"}
                                                 for c in fake.messages.calls))
check("T2120: no thinking/tool_choice param is sent (disabled + forced choice 400 on 5.5)",
      all(not ({"thinking", "tool_choice", "temperature"} & set(c)) for c in fake.messages.calls))
check("T2120: end carries the stop reason", evs[-1]["stop_reason"] == "end_turn")
_install([_round([], [], "refusal")])
evs = list(ac.stream_tools("claude-sonnet-5-5", "s", [{"role": "user", "content": "x"}], [], {},
                           feature="builder_chat"))
check("T2120: a refusal ends the loop with stop_reason refusal", evs[-1]["stop_reason"] == "refusal")
# ---- T2490: the account has no access to the model -> the previous one answers
def _no_model():
    return _err(anthropic.NotFoundError, 404)


ac._unavailable.clear()
fake = _install([_round([], [], "end_turn"), _round(["hi"], [_text("hi")], "end_turn")])
_real_stream, _first = fake.messages.stream, [True]


def _refuse_once(**kw):
    st = _real_stream(**kw)
    if _first and _first.pop():
        raise _no_model()
    return st


fake.messages.stream = _refuse_once
evs = list(ac.stream_tools("claude-sonnet-5-6", "s", [{"role": "user", "content": "x"}], [], {},
                           feature="builder_chat"))
check("T2490: stream: 404 on 5.6 -> the same round runs on 5.5",
      [c["model"] for c in fake.messages.calls] == ["claude-sonnet-5-6", "claude-sonnet-5-5"]
      and evs[-1]["text"] == "hi")
check("T2490: stream: the usage row and the end event name the model that answered",
      RECORDED[0]["model"] == "claude-sonnet-5-5" and evs[-1]["model"] == "claude-sonnet-5-5")
ac._unavailable.clear()
import backend.router_ai_chat as _rc  # noqa: E402
import backend.ai_settings as _as      # noqa: E402
check("T2490: assistant default is Sonnet 5.6 at medium",
      _rc.DEFAULT_MODEL == "claude-sonnet-5-6" and _rc.DEFAULT_EFFORT == "medium")
check("T2120: ai.json effort is kept when valid, dropped when not",
      _as._feature({"effort": "high"}) == {"effort": "high"} and _as._feature({"effort": "turbo"}) == {})

# ════════════════════════════════════════════════════════════════
# 2. the model is never offered apply/undo
# ════════════════════════════════════════════════════════════════
offered = {t["name"] for t in ai_tools.assistant_tools("en")}
check("no apply/undo tool is offered to the assistant",
      "edablo_apply" not in offered and "edablo_undo" not in offered and "edablo_propose" in offered)

# ════════════════════════════════════════════════════════════════
# 3. the route: refusals and the SSE contract
# ════════════════════════════════════════════════════════════════
from backend import ai_chat, router_ai_chat as rc   # noqa: E402

USER = {"tenant_id": "sandbox", "session": {"login": "claude@example.com"}}
rc.ai_allowed = lambda cur, feat: cur.get("ok", True)


def refusal(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code, (e.detail or {}).get("code")
    return None


rc.ai_usage.check_limits = lambda *a, **k: None
check("role refused -> 403 forbidden", refusal(lambda: rc._gate(dict(USER, ok=False))) == (403, "forbidden"))


def _raise(status, msg):
    def f(*a, **k):
        raise HTTPException(status, msg)
    return f


rc.ai_usage.check_limits = _raise(403, "AI features are turned off for this workspace.")
check("kill-switch -> 403 disabled", refusal(lambda: rc._gate(USER)) == (403, "disabled"))
rc.ai_usage.check_limits = _raise(429, "You have used your daily AI limit for builder_chat (2 requests).")
check("daily limit -> 429 limit", refusal(lambda: rc._gate(USER)) == (429, "limit"))
try:
    rc._gate(USER)
except HTTPException as e:
    check("the limit message names the assistant, not the feature key",
          "for the AI assistant" in e.detail["message"] and "builder_chat" not in e.detail["message"])
rc.ai_usage.check_limits = lambda *a, **k: None
rc.is_configured = lambda: False
check("no key -> 501 no_key", refusal(lambda: rc._gate(USER)) == (501, "no_key"))
rc.is_configured = lambda: True
check("all clear -> no refusal", refusal(lambda: rc._gate(USER)) is None)

# The chat stream, with the history and tools faked.
STORE = []
OPENED = []
ai_chat.open_thread = lambda t, w, tid, msg, mode="design": (OPENED.append(mode), ("thr_x", ai_chat.title_from(msg)))[1]
ai_chat.append = lambda thread, role, content, meta=None: STORE.append((role, content, meta))
ai_chat.messages = lambda *a, **k: {"messages": []}
_real_system = rc._system
rc._system = lambda cur, lang, mode="design", request=None: "sys"
rc.counter = lambda cur, feature="builder_chat": {"used": 1, "limit": 2, "scope": "user"}
rc._budget = lambda tid: None
rc.ai_settings.load = lambda tid: {"features": {}}
rc.ai_tools.handlers = lambda cur: {
    "edablo_schema": h_schema,
    "edablo_propose": lambda a: {"proposal_id": "prp_1", "status": "proposed", "summary": "Add page",
                                 "preview": "/panel/ai-proposals/prp_1", "risk": "low", "will": ["x"]}}
_install([
    _round(["Ok"], [_text("Ok"), _tool("edablo_propose", {"proposal": {}}, "p1")], "tool_use"),
    _round([" proposed."], [_text(" proposed.")], "end_turn"),
])
resp = rc.chat(rc.ChatIn(message="build a page"), current=USER)


def _drain(response):
    import asyncio

    async def collect():
        return [c async for c in response.body_iterator]
    out = []
    for chunk in asyncio.run(collect()):
        chunk = chunk.decode() if isinstance(chunk, bytes) else chunk
        for block in chunk.strip().split("\n\n"):
            ev, data = block.split("\n", 1)
            out.append((ev[len("event: "):], json.loads(data[len("data: "):])))
    return out


sse = _drain(resp)
names = [e for e, _ in sse]
check("SSE order: thread, delta, tool start/end, proposal, delta, usage, done",
      names == ["thread", "delta", "tool", "tool", "proposal", "delta", "usage", "done"])
check("thread event carries the id and a title", sse[0][1] == {"thread_id": "thr_x", "title": "build a page"})
prop = dict(sse)["proposal"]
check("proposal event: id + preview_url to the review screen (E)",
      prop["id"] == "prp_1" and prop["preview_url"] == "/panel/ai-proposals/prp_1")
check("usage event = the counter + the shared monthly budget",
      dict(sse)["usage"] == {"used": 1, "limit": 2, "scope": "user", "budget": None})
check("history: the user turn, then the answer with its proposal",
      [r for r, _c, _m in STORE] == ["user", "assistant"] and STORE[1][1] == "Ok\n\nproposed."
      and STORE[1][2]["proposals"][0]["id"] == "prp_1")
check("one usage row for the message, feature builder_chat",
      len(RECORDED) == 1 and RECORDED[0]["feature"] == "builder_chat")

check("no mode -> a design thread", OPENED == ["design"])

# ════════════════════════════════════════════════════════════════
# 3b. T2134 -- the Ask mode
# ════════════════════════════════════════════════════════════════
DATA_DEFS = [{"name": n, "kind": "read", "audience": ["connector", "assistant"],
              "description": {"pl": n, "en": n}, "input_schema": {"type": "object"}}
             for n in ("edablo_tables", "edablo_search", "edablo_record")]
_real_load = ai_tools.load
# Built from whatever ai_tools.json says NOW (H1/T2133 landed in d9918e2a1), so the
# test does not flip red when the definition file changes underneath it.
_base = [t for t in _real_load()["tools"] if t["name"] not in rc.DATA_TOOLS]
_pre_h1 = dict(_real_load(), tools=_base)
_with_data = dict(_real_load(), tools=_base + DATA_DEFS)
ai_tools.load = lambda path=None: _pre_h1
check("Ask without data tools in the file: the record propose alone (T2135; edablo_schema out since T2143)",
      [t["name"] for t in rc.tools_for("ask")] == ["edablo_propose"])
check("Design = every assistant tool except the data tools",
      [t["name"] for t in rc.tools_for("design")]
      == [t["name"] for t in ai_tools.assistant_tools("en") if t["name"] not in rc.DATA_TOOLS])
ai_tools.load = lambda path=None: _with_data
ask_h1 = {t["name"] for t in rc.tools_for("ask")}
check("Ask with H1's data tools: tables/search/record + comments (T2578) + propose (T2135), nothing else",
      ask_h1 == {"edablo_tables", "edablo_search", "edablo_record", "edablo_comments", "edablo_buttons", "edablo_file", "edablo_download", "edablo_public_link", "edablo_changes", "edablo_propose"})
check("T2578: Designer mode does not get the comments, the buttons (T2579) nor the files (T2580)", not {"edablo_comments", "edablo_buttons", "edablo_file", "edablo_download", "edablo_public_link", "edablo_changes"} & {t["name"] for t in rc.tools_for("design")})
check("NEG T2143: Ask never gets edablo_schema (every field of every table in one result)",
      "edablo_schema" not in ask_h1)
from backend import ai_docs  # noqa: E402
def _sys_text(mode):
    sysp = _real_system(USER, "pl", mode)
    return sysp if isinstance(sysp, str) else "\n".join(b.get("text", "") for b in sysp)


_sys_ask = _sys_text("ask")
check("T2143 r2: the Ask prompt forbids text between tool calls and repeating tool notes; search by link name",
      "write NOTHING until you\n   have the answer" in _sys_ask and "never repeat them to the person" in _sys_ask
      and "query also\n   matches the names in link fields" in _sys_ask
      and "check its e-mail history before you answer" in _sys_ask)
check("T2143: the Ask prompt carries no Designer guide; Design keeps both",
      "edablo_tables lists the tables" in _sys_ask and ai_docs.read_resource("edablo://docs/concepts", "en")[:200] not in _sys_ask
      and ai_docs.read_resource("edablo://docs/concepts", "en")[:200] in _sys_text("design"))
check("Ask never gets pages/docs/location/apply/undo",
      not ask_h1 & {"edablo_pages", "edablo_docs", "edablo_location", "edablo_apply", "edablo_undo"})
from backend import ai_data_write as _adw
_ask_prop = [t for t in rc.tools_for("ask") if t["name"] == "edablo_propose"]
check("T2135: Ask's edablo_propose carries the RECORD description, not the builder's",
      len(_ask_prop) == 1 and _ask_prop[0]["description"] == _adw.DESCRIPTION
      and "RECORDS" in _ask_prop[0]["description"])
_bad_p = dict(_with_data, tools=[dict(t, kind="read") if t["name"] == "edablo_propose" else t
                                  for t in _with_data["tools"]])
ai_tools.load = lambda path=None: _bad_p
check("T2135: edablo_propose is offered in Ask only while its kind is propose",
      "edablo_propose" not in {t["name"] for t in rc.tools_for("ask")})
ai_tools.load = lambda path=None: _with_data
check("Design never gets the data tools",
      not {t["name"] for t in rc.tools_for("design")} & set(rc.DATA_TOOLS))
_bad = dict(_with_data, tools=[dict(t, kind="propose") if t["name"] == "edablo_search" else t
                                for t in _with_data["tools"]])
ai_tools.load = lambda path=None: _bad
check("a data tool that is not kind=read is NOT offered in Ask, whatever its name",
      "edablo_search" not in {t["name"] for t in rc.tools_for("ask")})
ai_tools.load = _real_load

# the gate per mode
_ROLE = {"builder_chat": False, "data_chat": True}       # a technician: no designer role
rc.ai_allowed = lambda cur, feat: cur.get("roles", {}).get(feat, True)
TECH = dict(USER, roles=_ROLE)
rc.ai_settings.load = lambda tid: {"features": {}, "data_chat": True}
check("technician: Designer mode -> 403 forbidden", refusal(lambda: rc._gate(TECH, "design")) == (403, "forbidden"))
check("technician: Ask mode passes when the tenant switch is on", refusal(lambda: rc._gate(TECH, "ask")) is None)
check("technician: modes = [ask]", rc.modes_for(TECH) == ["ask"])
check("designer: modes = [design, ask]", rc.modes_for(USER) == ["design", "ask"])
rc.ai_settings.load = lambda tid: {"features": {}, "data_chat": False}
check("switch OFF: Ask -> 403 disabled", refusal(lambda: rc._gate(TECH, "ask")) == (403, "disabled"))
check("switch OFF: Designer unchanged", refusal(lambda: rc._gate(USER, "design")) is None)
check("switch OFF: designer modes = [design], technician none",
      rc.modes_for(USER) == ["design"] and rc.modes_for(TECH) == [])
# T2142: an owner under View-As keeps AI (real role) but only Ask, never Design
VA = dict(USER, user={"roles": ["owner"]}, session={"login": "o@x", "view_as": ["role1"]})
check("View-As: preview is detected", rc.previewing(VA) and not rc.previewing(dict(USER, user={"roles": ["owner"]})))
check("View-As: switch OFF -> no modes", rc.modes_for(VA) == [])
rc.ai_settings.load = lambda tid: {"features": {}, "data_chat": True}
check("View-As: modes = [ask] only", rc.modes_for(VA) == ["ask"])
check("View-As: Designer mode -> 403 forbidden", refusal(lambda: rc._gate(VA, "design")) == (403, "forbidden"))
check("View-As: Ask passes", refusal(lambda: rc._gate(VA, "ask")) is None)
rc.ai_settings.load = lambda tid: {"features": {}, "data_chat": False}
st = rc.status(current=TECH)
check("switch OFF: technician status = disabled, no modes (the button hides)",
      st["reason"] == "disabled" and st["modes"] == [] and st["enabled"] is False)
CHECKED = []
rc.ai_usage.check_limits = lambda cur, feat, **k: CHECKED.append(feat)
rc.ai_settings.load = lambda tid: {"features": {}, "data_chat": True}
rc._gate(TECH, "ask")
check("Ask counts against the budget as data_chat (shared tenant scope)", CHECKED == ["data_chat"])
rc.ai_usage.check_limits = lambda *a, **k: None
check("an unknown mode is a 400, not a silent design",
      refusal(lambda: rc.mode_of("admin")) == (400, "internal"))

# the Ask stream: only the read tools reach the executor; usage row = data_chat
OPENED.clear()
STORE.clear()
RECORDED.clear()
SEEN_TOOLS = []
_real_stream = rc.stream_tools


def _spy(model, system, messages, tools, handlers, **kw):
    SEEN_TOOLS.append((sorted(t["name"] for t in tools), sorted(handlers)))
    return _real_stream(model, system, messages, tools, handlers, **kw)


rc.stream_tools = _spy
_install([_round(["Z. 1379 przyszlo."], [_text("Z. 1379 przyszlo.")], "end_turn")])
sse = _drain(rc.chat(rc.ChatIn(message="czy Z. 1379 przyszlo?", mode="ask"), current=TECH))
rc.stream_tools = _real_stream
check("Ask stream: thread opened in mode ask", OPENED == ["ask"])
_ask_names = sorted(t["name"] for t in rc.tools_for("ask"))
check("Ask stream: the model and the executor see exactly the Ask tools, nothing else",
      SEEN_TOOLS == [(_ask_names, sorted(set(_ask_names) & {"edablo_schema", "edablo_propose", "edablo_comments", "edablo_buttons", "edablo_file", "edablo_download", "edablo_public_link", "edablo_changes"}))]
      and set(_ask_names) <= set(rc.ASK_TOOLS) | {rc.ASK_PROPOSE})
check("Ask stream: one usage row, feature data_chat",
      len(RECORDED) == 1 and RECORDED[0]["feature"] == "data_chat")
check("Ask stream: the turn is stored with mode ask", STORE[-1][2].get("mode") == "ask")
# T2143: in Ask a short text before a tool call is narration -- dropped, never shown
_narr = "Query may not match primary field; try other variants."
_install([_round([_narr], [_text(_narr), _tool("edablo_tables", {}, "n1")], "tool_use"),
          _round(["Z. 1379 ", "przyszlo."], [_text("Z. 1379 przyszlo.")], "end_turn")])
sse = _drain(rc.chat(rc.ChatIn(message="czy Z. 1379 przyszlo?", mode="ask"), current=TECH))
_deltas = "".join(d["text"] for e, d in sse if e == "delta")
check("Ask: narration before a tool call never reaches the person, the answer does",
      "Query may not" not in _deltas and _deltas.strip() == "Z. 1379 przyszlo."
      and STORE[-1][1] == "Z. 1379 przyszlo.")
_long = "Przeczytam jeszcze najnowsze zamowienie, bo jest otwarte. " * 10
_install([_round([_long], [_text(_long), _tool("edablo_tables", {}, "n2")], "tool_use"),
          _round(["Koniec."], [_text("Koniec.")], "end_turn")])
sse = _drain(rc.chat(rc.ChatIn(message="q", mode="ask"), current=TECH))
_deltas = "".join(d["text"] for e, d in sse if e == "delta")
check("Ask: ANY text of a round that ends in a tool call is dropped, however long",
      _deltas.strip() == "Koniec.")
_install([_round([_narr], [_text(_narr), _tool("edablo_schema", {}, "n3")], "tool_use"),
          _round(["Done."], [_text("Done.")], "end_turn")])
sse = _drain(rc.chat(rc.ChatIn(message="q", mode="design"), current=USER))
check("NEG: Design mode streams every text as before (no hold)",
      "".join(d["text"] for e, d in sse if e == "delta").startswith(_narr))
_install([_round([], [_tool("edablo_search", {"table": "Zamowienia wychodzace", "query": "x"}, "p1"),
                      _tool("edablo_record", {"table": "875", "id": 1}, "p2")], "tool_use"),
          _round(["Ok."], [_text("Ok.")], "end_turn")])
sse = _drain(rc.chat(rc.ChatIn(message="q", mode="ask"), current=TECH))
_starts = [d for e, d in sse if e == "tool" and d.get("phase") == "start"]
check("T2143 r4: a tool start names the table the model gave (progress line); a bare id is not shown",
      _starts[0].get("table") == "Zamowienia wychodzace" and "table" not in _starts[1])
_install([_round(["x"], [_text("x")], "end_turn")])
check("technician asking in Designer mode is refused before any stream",
      refusal(lambda: rc.chat(rc.ChatIn(message="build", mode="design"), current=TECH)) == (403, "forbidden"))

# an upstream failure mid-conversation becomes an error event, then done
STORE.clear()
_install([_err(anthropic.AuthenticationError, 401)])
sse = _drain(rc.chat(rc.ChatIn(message="hi"), current=USER))
check("rejected key -> error event no_key, then usage + done",
      [e for e, _ in sse] == ["thread", "error", "usage", "done"] and sse[1][1]["code"] == "no_key")

# ════════════════════════════════════════════════════════════════
# 4. history for the model
# ════════════════════════════════════════════════════════════════
h = rc._history_for_model([
    {"role": "assistant", "text": "orphan"}, {"role": "user", "text": "a"},
    {"role": "user", "text": "b"}, {"role": "assistant", "text": ""},
    {"role": "assistant", "text": "c"}])
check("history alternates, starts with user, merges repeats, drops empty",
      h == [{"role": "user", "content": "a\n\nb"}, {"role": "assistant", "content": "c"}])

h = rc._history_for_model([
    {"role": "user", "text": "build"},
    {"role": "assistant", "text": "Proposed.", "meta": {
        "proposals": [{"id": "prp_1", "status": "proposed", "summary": "Add page"}],
        "tools": ["edablo_schema", "edablo_propose", "edablo_schema"]}}])
check("an earlier turn carries the record of the proposal it really created",
      "edablo_propose created proposal prp_1 (proposed): Add page" in h[1]["content"]
      and "tools read in that turn: edablo_schema]" in h[1]["content"])
check("an assistant turn with nothing done carries no note",
      rc._history_for_model([{"role": "user", "text": "a"}, {"role": "assistant", "text": "b", "meta": {}}])[1]["content"] == "b")

# T2578: files attached to a message
_rows_of = rc.ai_chat_files._rows
rc.ai_chat_files._rows = lambda cur, where, args, limit: [{"name": n, "visible_name": "offer.pdf", "size": 2048}
                                                          for n in args[0] if n == "up_1.pdf"]
STORE.clear()
_install([_round(["Seen."], [_text("Seen.")], "end_turn")])
SENT = []


def _spy2(model, system, messages, tools, handlers, **kw):
    SENT.append(messages[-1]["content"])
    return _real_stream(model, system, messages, tools, handlers, **kw)


rc.stream_tools = _spy2
_drain(rc.chat(rc.ChatIn(message="", mode="ask", files=["up_1.pdf"]), current=TECH))
rc.stream_tools = _real_stream
_u = [x for x in STORE if x[0] == "user"][0]
check("T2578: files alone are a message; the turn keeps their names", _u[2]["files"] == [{"name": "up_1.pdf", "visible_name": "offer.pdf", "size": 2048}])
check("T2578: the model reads the names and how to look inside (T2580)", "offer.pdf" in SENT[0] and "edablo_file (without table and id)" in SENT[0]
      and '"type": "application/pdf", "size": "2.0 KB"' in SENT[0])
check("T2578: a later turn still knows them", "offer.pdf" in rc._history_for_model([{"role": "user", "text": "a", "meta": _u[2]}])[0]["content"])
check("T2578: a file this person did not attach: 422, nothing stored", (lambda n: refusal(lambda: rc.chat(
    rc.ChatIn(message="x", mode="ask", files=["up_2.pdf"]), current=TECH))[0] == 422 and len(STORE) == n)(len(STORE)))
check("T2578: in Designer mode: 422", refusal(lambda: rc.chat(rc.ChatIn(message="x", files=["up_1.pdf"]), current=USER))[0] == 422)
check("T2578: no text and no file is still empty", refusal(lambda: rc.chat(rc.ChatIn(message=" ", mode="ask"), current=TECH))[0] == 400)
rc.ai_chat_files._rows = _rows_of

# ════════════════════════════════════════════════════════════════
# 5. the counter names the budget that refuses FIRST
# ════════════════════════════════════════════════════════════════
import importlib  # noqa: E402
rc2 = importlib.reload(rc)
DAY = {("builder_chat", "claude@example.com"): 3, (None, "claude@example.com"): 9,
       ("builder_chat", None): 3, (None, None): 40}
rc2.ai_usage.day_totals = lambda tid, feature=None, actor=None: (DAY[(feature, actor)], 0)
rc2.ai_settings.load = lambda tid: {"user_daily_calls": 10, "daily_calls": 100,
                                    "features": {"builder_chat": {"user_daily_calls": 5}}}
check("tenant per-user (1 left) refuses before feature per-user (2 left) -> shown",
      rc2.counter(USER) == {"used": 9, "limit": 10, "scope": "user", "counts": "all_ai"})
rc2.ai_settings.load = lambda tid: {"features": {"builder_chat": {"user_daily_calls": 5}}}
check("only the feature limit -> used 3 of 5 assistant messages",
      rc2.counter(USER) == {"used": 3, "limit": 5, "scope": "user", "counts": "assistant"})
rc2.ai_settings.load = lambda tid: {"features": {}}
check("no limit -> limit None, used still counted",
      rc2.counter(USER) == {"used": 3, "limit": None, "scope": "user", "counts": "assistant"})

# ════════════════════════════════════════════════════════════════
# 6. ai.json: the per-feature model
# ════════════════════════════════════════════════════════════════
importlib.reload(ai_settings)
check("a model id survives normalisation",
      ai_settings._feature({"model": "claude-haiku-4-5", "user_daily_calls": "3"})
      == {"model": "claude-haiku-4-5", "user_daily_calls": 3})
check("garbage model is dropped", "model" not in ai_settings._feature({"model": "gpt-4; rm -rf"}))
# T2147 (S-3): the stored model is re-judged on every read. A model on the allowlist
# that costs no more than the default is used; one that is not on the list is NOT --
# this check used to expect "claude-x-1" back, i.e. any string shaped like a model id.
check("model_for falls back to the default",
      ai_settings.model_for({"features": {}}, "builder_chat", "claude-sonnet-5-5") == "claude-sonnet-5-5"
      and ai_settings.model_for({"features": {"builder_chat": {"model": "claude-haiku-5-5"}}},
                                "builder_chat", "claude-sonnet-5-5") == "claude-haiku-5-5")
check("model_for ignores a stored model that is not on the allowlist (T2147)",
      ai_settings.model_for({"features": {"builder_chat": {"model": "claude-x-1"}}},
                            "builder_chat", "claude-sonnet-5-5") == "claude-sonnet-5-5")
check("limits_for ignores the model key",
      ai_settings.limits_for({"features": {"builder_chat": {"model": "claude-x-1"}}}, "builder_chat")
      ["feature"] == {"daily_calls": 0, "daily_tokens": 0, "user_daily_calls": 0})

print()
print("%d FAILED" % len(FAILS) if FAILS else "ALL PASS")
sys.exit(1 if FAILS else 0)
