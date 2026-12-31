# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/anthropic_client.py -- T1753 S1: the ONE way this panel talks to a model.
#
# What this replaced (and why the replacement is not a refactor):
# the old file was 53 lines of requests.post against
# https://api.anthropic.com/v1/messages. It had no retry (a 529 "overloaded" --
# the single most common transient failure there is -- surfaced to the user as
# "AI service error (529)"), no streaming, no tool use, no structured outputs,
# and on line 51 it read the response's `usage` block and dropped it on the
# floor, which is why nobody could answer what AI costs this product.
#
# It is the official `anthropic` SDK now (requirements.txt), not requests: the
# wire format, the retry semantics, the typed errors and the streaming protocol
# are things we should be reading from a library, not re-deriving from the docs
# each time somebody adds a feature.
#
# Four entry points, one internal engine (_invoke):
#   call_messages(...)    -> str   the 9 existing call sites, signature unchanged
#   call_structured(...)  -> dict  JSON under a schema, validated server-side
#   call_tools(...)       -> dict  the tool loop, for the Operator work (T1755)
#   stream_messages(...)  -> generator of text chunks, for SSE to the front
#   stream_tools(...)     -> the tool loop as a generator of events (T2107, the
#                            in-panel assistant); ONE usage row per loop
# Everything they share -- key handling, the retry budget, error mapping and the
# panel.ai_usage row -- happens once, in _invoke.
#
# ---- the retry budget, because it is the non-obvious part --------------------
# `timeout` is the TOTAL wall clock a call may take, retries included -- NOT the
# per-attempt timeout it would be if we handed it to the SDK unchanged. A caller
# that asked for 45 s gets an answer or an error within roughly 45 s whether we
# tried once or three times; the alternative (45 s per attempt) silently turns a
# 45-second contract into 135 seconds and the first thing anyone notices is a
# request that hangs. Retries therefore come out of the SAME budget, which also
# happens to be right on the merits: the failures worth retrying (429, 529,
# connection reset) come back FAST, so they leave the budget almost intact,
# while a call that is slow because the model is thinking has nothing to gain
# from being started again.
#
# SDK retries are OFF (max_retries=0) and the loop is ours. That is a deliberate
# departure from "let the SDK do it": the ticket requires the attempt count in
# panel.ai_usage (a 529 that succeeded on retry must be visible as such), and
# the SDK does not report how many attempts it made. We keep the SDK's typed
# exceptions and its retry-after header, which is the part that is actually
# hard to get right.

import logging
import os
import random
import threading
import time

import anthropic
from fastapi import HTTPException

from .public_errors import public_text   # T2513
from . import ai_key, ai_output, ai_usage, edablo_mode

_log = logging.getLogger("edablo.ai")

# Total attempts = 1 + retries. Three is enough for an overloaded upstream and
# short enough that a user is not left waiting through a real outage.
_MAX_ATTEMPTS = max(1, int(os.environ.get("AI_MAX_ATTEMPTS", "3")))
_BACKOFF_BASE = float(os.environ.get("AI_BACKOFF_BASE", "0.6"))
_BACKOFF_CAP = float(os.environ.get("AI_BACKOFF_CAP", "8.0"))
# Below this much remaining budget a retry cannot finish, so we stop and report
# the error we already have instead of burning the caller's last second.
_MIN_RETRY_BUDGET = 2.0

# Transient upstream conditions. RateLimitError is 429, OverloadedError is 529,
# and APITimeoutError is a subclass of APIConnectionError (both are "we never
# got an answer"), so the tuple is ordered widest-last on purpose.
_RETRYABLE = (
    anthropic.RateLimitError,
    anthropic.OverloadedError,
    anthropic.InternalServerError,
    anthropic.ServiceUnavailableError,
    anthropic.DeadlineExceededError,
    anthropic.APITimeoutError,
    anthropic.APIConnectionError,
)

# T2490: an account can be without a model we default to -- a 404 for a model it has
# no access to, a 400 for Claude Opus 5.6 under zero data retention (that model
# requires 30-day retention). A self-hosted panel runs on its admin's own account,
# so this is a normal state there: the call moves to the previous generation (same
# price), says so in the journal, and panel.ai_usage names the model that answered.
_PREVIOUS_MODEL = {
    "claude-opus-5-6": "claude-opus-5-5",
    "claude-sonnet-5-6": "claude-sonnet-5-5",
}
_UNAVAILABLE_FOR = 3600.0      # then the newer model is tried again
_unavailable = {}              # model -> monotonic time until which it is skipped


def _model_refused(exc):
    """Did the API refuse the MODEL (not the request, not the key)?"""
    if isinstance(exc, anthropic.NotFoundError):
        return True
    return isinstance(exc, anthropic.BadRequestError) and "data retention" in str(exc).lower()


def _no_credit(exc):
    """T2743: a key whose account has no credit -- the usual state of a key made a minute ago.
    402 billing_error, or a 400 whose text names the credit balance."""
    return _status_of(exc) == 402 or (isinstance(exc, anthropic.BadRequestError)
                                      and "credit balance" in str(exc).lower())


def _serving_model(model):
    """`model`, or its predecessor while this account is known not to have it."""
    if _unavailable.get(model, 0) > time.monotonic():
        return _PREVIOUS_MODEL.get(model, model)
    return model


def _step_down(model, exc, service, feature):
    """The model to try next after `exc`, or None when the error is not about the
    model or nothing stands behind it."""
    prev = _PREVIOUS_MODEL.get(model)
    if not prev or not _model_refused(exc):
        return None
    _unavailable[model] = time.monotonic() + _UNAVAILABLE_FOR
    _log.warning("[ai] %s %s: this Anthropic account cannot use %s (%s); running %s",
                 service, feature, model, _status_of(exc), prev)
    return prev


_client = None
_client_key = None
_client_lock = threading.Lock()


def is_configured():
    """Is there an API key at all? The three endpoints that check this before
    doing expensive prep (nl-filter, fill-fields, help/ask) keep doing so --
    building a schema catalogue for a call that cannot happen is waste."""
    return ai_key.configured()


# T2339 (self-hosted): in EDABLO_MODE=single the key is the INSTALLATION's own
# (its .env), so "no key" is a state the admin chose or has not finished, not a
# server fault. It answers 409 with a sentence naming the one fix, instead of the
# 501 our own servers keep (multi unchanged): a 5xx is reported to error tracking
# and read by the front as an outage, and a self-hosted panel without AI is
# neither. The front shows the server's sentence as-is (friendlyError).
NO_KEY_SINGLE_STATUS = 409
NO_KEY_SINGLE = ("AI is not set up in this installation. The installation administrator "
                 "adds ANTHROPIC_API_KEY to the .env file and runs: sudo docker compose up -d")


def no_key_error():
    """The refusal for a missing key in single mode (callers check is_single)."""
    return HTTPException(status_code=NO_KEY_SINGLE_STATUS, detail=NO_KEY_SINGLE)


def _get_client(api_key):
    """One shared SDK client (it pools connections; building one per request
    would give up the pooling and the TLS handshake with it). Rebuilt only if
    the key changes, which in practice means a restart with a new .env."""
    global _client, _client_key
    with _client_lock:
        if _client is None or _client_key != api_key:
            _client = anthropic.Anthropic(api_key=api_key, max_retries=0)
            _client_key = api_key
        return _client


def check_key():
    """(ok, sentence) for Workspace > Integrations (T2357): does Anthropic accept the key.
    Lists one model, which costs nothing. The sentence never quotes the service's answer."""
    try:
        _get_client(ai_key.get()).models.list(limit=1, timeout=10)
    except anthropic.APIStatusError as e:
        if e.status_code in (401, 403):
            return False, "Anthropic refused the key. Make a new one in the Anthropic console."
        return False, "Anthropic answered with an error (HTTP %s). Try again in a moment." % e.status_code
    except anthropic.APIError as e:
        print("[integrations] anthropic: %s" % type(e).__name__, flush=True)
        return False, "Anthropic did not answer. Check that this server can reach api.anthropic.com."
    return True, "Anthropic accepted the key. Turn the features on in Workspace, AI."


def _require_key(service, missing_key_detail):
    api_key = ai_key.get()
    if not api_key:
        if edablo_mode.is_self_hosted():
            raise no_key_error()
        raise HTTPException(
            status_code=501,
            detail=missing_key_detail or (service + " not configured (ANTHROPIC_API_KEY missing)"),
        )
    return api_key


def _retry_after(exc, attempt):
    """Seconds to wait: the upstream's own retry-after when it sent one,
    otherwise exponential backoff with jitter. Honouring the header matters --
    guessing shorter than the service asked is how a rate limit becomes a
    longer rate limit."""
    try:
        raw = exc.response.headers.get("retry-after")
        if raw:
            return max(0.0, min(float(raw), _BACKOFF_CAP))
    # A missing or malformed retry-after is expected; the backoff below is the
    # documented default, not a degraded answer.
    # silent-ok: no retry-after header just means "use our own backoff"
    except Exception:
        pass
    return min(_BACKOFF_CAP, _BACKOFF_BASE * (2 ** (attempt - 1))) + random.uniform(0, 0.3)


def _status_of(exc):
    return getattr(exc, "status_code", None)


def _map_error(exc, service, attempts):
    """Upstream failure -> the HTTPException the front will show.

    The split the ticket asks for is retryable vs not, because that is the only
    distinction a USER can act on:
      503  the service is busy or down -- try again shortly (429, 5xx, timeout)
      501  the key is missing or rejected, or the account lacks the model or credit -- an operator has to fix it
      502  we sent something the API refused (4xx) -- a bug on our side
    The upstream status stays in the detail for the journal and for us; the
    sentence in front of it is for the person reading a toast."""
    status = _status_of(exc)
    tried = " after %d attempts" % attempts if attempts > 1 else ""
    if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return HTTPException(
            status_code=501,
            detail=service + " is not configured correctly (the API key was rejected).")
    if _no_credit(exc):
        return HTTPException(
            status_code=501,
            detail=service + " cannot answer: the Anthropic account of this API key has no credit left. "
                             "The administrator adds credit in the Anthropic console.")
    if _model_refused(exc):
        return HTTPException(
            status_code=501,
            detail=service + " is not configured correctly (the AI model is not available "
                             "to this Anthropic account).")
    if isinstance(exc, _RETRYABLE):
        return HTTPException(
            status_code=503,
            detail="%s is busy right now%s. Please try again in a moment. (%s)"
                   % (service, tried, status or type(exc).__name__))
    if isinstance(exc, anthropic.APIStatusError) and status and 400 <= status < 500:
        return HTTPException(
            status_code=502,
            detail="%s could not process that request (%s)." % (service, status))
    return HTTPException(
        status_code=502,
        detail="%s service error (%s)." % (service, status or type(exc).__name__))


def _invoke(kind, model, system, messages, max_tokens, timeout, service,
            missing_key_detail, feature, current, tenant_id, extra):
    """Every call in this module funnels through here: key, retry budget, error
    mapping and exactly one panel.ai_usage row per logical call.

    Returns (response, attempts, elapsed_ms) for the non-streaming kinds. The
    usage row is written on the way out -- including for a call that failed, so
    a tenant burning its budget on errors is visible rather than invisible."""
    api_key = _require_key(service, missing_key_detail)
    client = _get_client(api_key)
    started = time.monotonic()
    deadline = started + max(1.0, float(timeout))
    model = _serving_model(model)
    extra = _thinking_defaults(model, extra)
    if str(model or "").startswith(_EFFORT_FAMILIES):
        max_tokens = max(int(max_tokens or 0), _THINKING_MIN_TOKENS)
    kwargs = dict(model=model, max_tokens=max_tokens, system=system, messages=messages)
    kwargs.update(extra)

    attempt, last, max_attempts = 0, None, _MAX_ATTEMPTS
    while attempt < max_attempts:
        attempt += 1
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            resp = client.messages.create(timeout=remaining, **kwargs)
            elapsed = int((time.monotonic() - started) * 1000)
            counts = ai_usage.usage_from_response(getattr(resp, "usage", None))
            ai_usage.record(current, feature or kind, model, ms=elapsed,
                            attempts=attempt, status="ok", tenant_id=tenant_id,
                            cache_ttl=_cache_ttl_of(system), **counts)
            return resp, attempt, elapsed
        except _RETRYABLE as e:
            last = e
            wait = _retry_after(e, attempt)
            left = deadline - time.monotonic()
            if attempt >= max_attempts or left - wait < _MIN_RETRY_BUDGET:
                break
            _log.warning("[ai] %s %s attempt %d/%d failed (%s); retrying in %.1fs",
                         service, feature or kind, attempt, max_attempts,
                         _status_of(e) or type(e).__name__, wait)
            time.sleep(wait)
        except anthropic.APIError as e:
            last = e
            prev = _step_down(model, e, service, feature or kind)
            if prev:
                model = kwargs["model"] = prev
                max_attempts += 1       # not a transient failure: costs no retry
                continue
            break                       # 4xx and anything else: retrying cannot help

    elapsed = int((time.monotonic() - started) * 1000)
    ai_usage.record(current, feature or kind, model, ms=elapsed, attempts=attempt,
                    status="error", tenant_id=tenant_id,
                    detail=ai_key.redact("%s: %s" % (type(last).__name__, last)) if last else "no attempt fit the timeout")
    if last is None:
        raise HTTPException(status_code=503,
                            detail="%s is busy right now. Please try again in a moment." % service)
    raise _map_error(last, service, attempt)


def _cache_ttl_of(system):
    """Longest cache TTL asked for in a system prompt, for costing the write.

    Read off the request itself rather than passed in as a parameter: the TTL
    and the price of the write must not be able to drift apart, and they can if
    two call sites have to remember to say the same thing twice."""
    if not isinstance(system, list):
        return "5m"
    ttl = "5m"
    for block in system:
        if isinstance(block, dict):
            cc = block.get("cache_control") or {}
            if cc.get("ttl") == "1h":
                ttl = "1h"
    return ttl


def _text_of(resp):
    """Response -> the joined text blocks, exactly what the old client returned
    (so every existing caller's parsing is unaffected). Non-text blocks --
    thinking, tool_use -- are not text and are skipped, as they were before."""
    out = []
    for block in (getattr(resp, "content", None) or []):
        if getattr(block, "type", None) == "text":
            out.append(getattr(block, "text", "") or "")
    return "".join(out).strip()


def _json_text_of(resp):
    """The JSON of a structured answer: the LAST text block (an earlier one can hold
    unfinished JSON), and nothing at all when the API says the output never matched
    the schema (T2490: HTTP 200 with stop_reason schema_enforcement_failed)."""
    if _schema_failed(resp):
        return ""
    texts = [getattr(b, "text", "") or "" for b in (getattr(resp, "content", None) or [])
             if getattr(b, "type", None) == "text"]
    return texts[-1].strip() if texts else ""


def _schema_failed(resp):
    return getattr(resp, "stop_reason", None) == "schema_enforcement_failed"


def call_messages(model, system, messages, max_tokens=1024, timeout=45,
                  service="AI", missing_key_detail=None, *,
                  feature=None, current=None, tenant_id=None, **extra):
    """POST one Messages request; return the joined text content.

    Signature unchanged from the requests-based version on purpose: nine call
    sites pass these seven arguments positionally or by name and none of them
    had to be rewritten to move onto the SDK. The keyword-only additions are
    what the usage row needs -- `feature` names the row, `current` supplies
    tenant and actor. They default to None so a caller that forgets still
    works; the row then carries the internal kind instead of a feature name,
    which is visible in the log rather than missing from it.

    Status mapping is documented on _map_error (501 / 502 / 503)."""
    resp, _attempts, _ms = _invoke("messages", model, system, messages, max_tokens,
                                   timeout, service, missing_key_detail,
                                   feature, current, tenant_id, extra)
    return _text_of(resp)


def call_structured(model, system, messages, schema, max_tokens=1024, timeout=45,
                    service="AI", missing_key_detail=None, *, feature=None,
                    current=None, tenant_id=None, strict=True, **extra):
    """Ask for JSON under `schema` and hand back a VALIDATED dict.

    Two independent belts, and both are wanted:
      1. output_config.format -- the API constrains generation to the schema;
      2. ai_output.validate   -- we check the result anyway, on our side.
    The second is not redundant. It is what proves the first was in effect: a
    model or a route that ignores the output config fails here loudly instead
    of returning a plausible dict with a missing key that some caller three
    layers down then treats as empty.

    `strict=False` returns (value, errors) instead of raising, for a caller
    that would rather degrade than fail -- article-suggest's heuristic
    fallback is that shape."""
    extra = dict(extra or {})
    # MERGED, not setdefault: output_config also carries `effort` (T2120), and a
    # caller that set one must not silently lose the schema constraint.
    oc = dict(extra.get("output_config") or {})
    oc.setdefault("format", {"type": "json_schema", "schema": schema})
    extra["output_config"] = oc
    resp, _attempts, ms = _invoke("structured", model, system, messages, max_tokens,
                                  timeout, service, missing_key_detail,
                                  feature, current, tenant_id, extra)
    left = float(timeout) - ms / 1000.0
    if _schema_failed(resp) and left >= _MIN_RETRY_BUDGET:
        # Asking again can succeed; once, inside the caller's own time budget.
        _log.warning("[ai] %s %s: output never matched the schema; asking once more",
                     service, feature or "structured")
        resp, _attempts, _ms = _invoke("structured", model, system, messages, max_tokens,
                                       left, service, missing_key_detail,
                                       feature, current, tenant_id, extra)
    value = ai_output.parse_json(_json_text_of(resp))
    errors = ai_output.validate(value, schema)
    if errors and strict:
        _log.error("[ai] %s %s returned output the schema rejects: %s",
                   service, feature or "structured", "; ".join(errors[:5]))
        raise HTTPException(
            status_code=502,
            detail="%s returned an answer in the wrong shape. Please try again." % service)
    return value if strict else (value, errors)


def call_tools(model, system, messages, tools, handlers, max_tokens=2048, timeout=90,
               service="AI", missing_key_detail=None, *, feature=None, current=None,
               tenant_id=None, max_rounds=8, **extra):
    """Run the tool loop until the model stops asking for tools.

    `handlers` maps tool name -> callable(input_dict) -> result. A handler that
    raises does NOT abort the run: the exception travels back as a tool_result
    with is_error, which is how the model gets to correct itself. Every round
    is its own panel.ai_usage row (each is a separate billed request), and
    `max_rounds` is a hard stop so a model that loops cannot spend without end.

    Returns {"messages": <full transcript>, "text": <final text>, "rounds": n}.

    Used by nothing in this ticket -- it is the floor T1755 (Operator) stands
    on, built here so the Operator does not arrive with its own private loop.
    Test coverage: backend/scripts/test_ai_kernel.py drives it with a fake."""
    convo = list(messages)
    extra = dict(extra or {})
    extra.setdefault("tools", tools)
    text, rounds = "", 0
    while rounds < max_rounds:
        rounds += 1
        resp, _a, _ms = _invoke("tools", model, system, convo, max_tokens, timeout,
                                service, missing_key_detail, feature, current,
                                tenant_id, extra)
        convo.append({"role": "assistant", "content": resp.content})
        text = _text_of(resp)
        if getattr(resp, "stop_reason", None) != "tool_use":
            return {"messages": convo, "text": text, "rounds": rounds}
        results = []
        for block in (resp.content or []):
            if getattr(block, "type", None) != "tool_use":
                continue
            fn = handlers.get(block.name)
            if fn is None:
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": "No such tool: %s" % block.name, "is_error": True})
                continue
            try:
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": fn(block.input)})
            except Exception as e:
                _log.exception("[ai] tool %s failed", block.name)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": "Tool failed: %s" % e, "is_error": True})
        # All results of one assistant turn go back in ONE user message: split
        # across several, the model learns to stop asking for parallel calls.
        convo.append({"role": "user", "content": results})
    _log.warning("[ai] %s %s hit max_rounds=%d", service, feature or "tools", max_rounds)
    return {"messages": convo, "text": text, "rounds": rounds, "truncated": True}


def stream_messages(model, system, messages, max_tokens=1024, timeout=120,
                    service="AI", missing_key_detail=None, *, feature=None,
                    current=None, tenant_id=None, **extra):
    """Yield text chunks as they arrive, for an SSE route to forward.

    Streaming does NOT go through _invoke's retry loop, and the reason is that
    a retry is only invisible before the first byte reaches the browser. Once
    half an answer has been sent, starting again would duplicate it, so this
    fails on the first error instead of pretending. The usage row is written at
    the end from the final message, with attempts=1 and, on a mid-stream
    failure, status="error" -- the tokens already generated were still billed,
    so they belong in the budget."""
    api_key = _require_key(service, missing_key_detail)
    client = _get_client(api_key)
    started = time.monotonic()
    final = None
    try:
        with client.messages.stream(model=model, max_tokens=max_tokens, system=system,
                                    messages=messages, timeout=timeout,
                                    **(extra or {})) as stream:
            for chunk in stream.text_stream:
                yield chunk
            final = stream.get_final_message()
    except anthropic.APIError as e:
        ai_usage.record(current, feature or "stream", model,
                        ms=int((time.monotonic() - started) * 1000), attempts=1,
                        status="error", tenant_id=tenant_id,
                        # raw-error-ok: a line of the usage ledger, not the answer (T2513)
                        detail=ai_key.redact("%s: %s" % (type(e).__name__, e)))
        raise _map_error(e, service, 1)
    ai_usage.record(current, feature or "stream", model,
                    ms=int((time.monotonic() - started) * 1000), attempts=1,
                    status="ok", tenant_id=tenant_id,
                    **ai_usage.usage_from_response(getattr(final, "usage", None)))


# ---- the tool loop, STREAMED (T2107, in-panel assistant G2) -----------------
# call_tools above returns when the loop is over; a person typing into the panel
# would stare at nothing for the whole loop (schema read, pages read, propose --
# easily 30 s). This is the same loop with each round STREAMED and every step
# reported as an event, so the panel can show text as it arrives and "Reading
# schema..." while a tool runs.
#
# Two deliberate differences from call_tools:
#   * ONE panel.ai_usage row per logical call (the whole loop), not one per
#     round. The unit a person is limited by is "a message I sent", and the
#     daily limits in ai.json count rows -- per-round rows would make a limit of
#     2 refuse the second message because the first one read the schema. Tokens
#     and cost are the SUM of every round, so nothing billed goes missing; the
#     round count is in `detail`.
#   * a retry happens only BEFORE a round has streamed its first byte (same
#     reason as stream_messages: once text reached the browser, starting again
#     would duplicate it).
_TOOL_RESULT_MAX_CHARS = 60000


class _BudgetSpent(Exception):
    pass


def _block_param(block):
    """SDK content block -> the plain dict the next request sends back.

    Thinking blocks go back UNCHANGED (T2120): on the 5-family models thinking is
    always on -- Claude Sonnet 5.5 rejects `disabled` with a 400 -- so a tool round
    answers with thinking + tool_use, and the next round must replay that thinking
    exactly as produced (signature included; "preserved thinking"). Dropping it
    loses the reasoning the model did before calling the tool; editing it is a
    history edit the API may refuse. Anything else unknown is still dropped
    rather than echoed in a shape the API might refuse."""
    t = getattr(block, "type", None)
    if t == "thinking":
        return {"type": "thinking", "thinking": getattr(block, "thinking", "") or "",
                "signature": getattr(block, "signature", "") or ""}
    if t == "redacted_thinking":
        return {"type": "redacted_thinking", "data": getattr(block, "data", "") or ""}
    if t == "text":
        return {"type": "text", "text": getattr(block, "text", "") or ""}
    if t == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name,
                "input": getattr(block, "input", None) or {}}
    return None


def _with_cache_mark(convo):
    """The request's messages with ONE cache breakpoint on the last block.

    Every round of the loop re-sends everything before it -- schema, pages, docs
    the model read -- and without a mark that is billed as fresh input every
    time: measured 2026-10-30 on the sandbox, one "build a page" message cost
    119k uncached input tokens over four rounds ($0.42). With the mark each
    round reads the previous rounds from cache (~0.1x). Only the newest message
    carries it (the API allows four breakpoints; the system prompt holds one),
    and the stored transcript is left unmarked so marks never accumulate."""
    if not convo:
        return convo
    out = list(convo)
    last = dict(out[-1])
    content = last.get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    if not isinstance(content, list) or not content:
        return out
    content = list(content)
    content[-1] = dict(content[-1], cache_control={"type": "ephemeral"})
    last["content"] = content
    out[-1] = last
    return out


class ToolBlocks:
    """T2580: a tool result that is more than text (a PDF, a picture). `value` is what the
    caller's events get; `blocks` are the content blocks the model reads."""

    def __init__(self, value, blocks):
        self.value, self.blocks = value, blocks


def _content_size(content):
    """Characters of a tool result for the usage row (a file counts as it is sent, base64)."""
    if isinstance(content, str):
        return len(content)
    return sum(len(b.get("text") or (b.get("source") or {}).get("data") or "") for b in content)


def _tool_content(value):
    """A handler result -> the string a tool_result carries. Dicts are JSON (the
    API takes a string or content blocks, never a bare dict); a huge result is
    cut with a note, so one wide schema cannot eat the whole context window."""
    import json
    if isinstance(value, ToolBlocks):
        return value.blocks
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(s) > _TOOL_RESULT_MAX_CHARS:
        s = s[:_TOOL_RESULT_MAX_CHARS] + "\n[... cut at %d characters; ask for less]" % _TOOL_RESULT_MAX_CHARS
    return s


def _error_text(exc):
    """What the model reads when a tool failed. An HTTPException's detail is the
    useful part (a 422 from propose lists the reasons the contract rejected). T2513:
    a text that is not ours (SQL, an internal address) is logged, not told."""
    return public_text(exc, "internal error", "anthropic_client.tool", http_below=500)


def stream_tools(model, system, messages, tools, handlers, max_tokens=2048,
                 round_timeout=120, total_timeout=300, service="AI",
                 missing_key_detail=None, *, feature=None, current=None,
                 tenant_id=None, max_rounds=8, **extra):
    """Run the tool loop, yielding events as they happen:

        {"type": "text", "text": chunk}
        {"type": "tool_use", "id", "name", "input"}
        {"type": "tool_result", "id", "name", "ok", "result"}     result: the handler's value or the error text
        {"type": "end", "text": <all text of the turn>, "rounds": n, "truncated": bool,
         "messages": <full transcript>, "usage": {...}, "cost_usd": float,
         "model": <the one that answered>}

    An upstream failure raises the same HTTPException _map_error builds (the
    caller is already streaming, so it turns that into an error event). Handler
    errors do NOT abort: they go back to the model as is_error tool results."""
    api_key = _require_key(service, missing_key_detail)
    client = _get_client(api_key)
    model = _serving_model(model)
    started = time.monotonic()
    deadline = started + max(1.0, float(total_timeout))
    kw = dict(extra or {})
    kw.setdefault("tools", tools)
    convo = list(messages)
    totals = {"tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cache_write": 0}
    # Priced per round: the 1h system prompt and the 5-minute conversation marks
    # are written at different rates, and the API reports them apart.
    cost = [0.0]
    sys_ttl = _cache_ttl_of(system)
    texts, rounds, attempts_total = [], 0, 0
    # T2143: the size of every tool result the model was sent, in characters, in
    # call order -- what each tool cost lands in ai_usage.detail beside the tokens.
    sizes = []
    outcome = {"status": "aborted", "detail": "client went away mid-answer"}
    try:
        while rounds < max_rounds:
            rounds += 1
            attempt, sent, final = 0, False, None
            while True:
                attempt += 1
                attempts_total += 1
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise _BudgetSpent()
                try:
                    with client.messages.stream(model=model, max_tokens=max_tokens, system=system,
                                                messages=_with_cache_mark(convo),
                                                timeout=min(remaining, float(round_timeout)),
                                                **kw) as st:
                        for chunk in st.text_stream:
                            sent = True
                            yield {"type": "text", "text": chunk}
                        final = st.get_final_message()
                    break
                except _RETRYABLE as e:
                    wait = _retry_after(e, attempt)
                    if (sent or attempt >= _MAX_ATTEMPTS
                            or deadline - time.monotonic() - wait < _MIN_RETRY_BUDGET):
                        raise
                    _log.warning("[ai] %s %s round %d attempt %d failed (%s); retrying in %.1fs",
                                 service, feature or "stream_tools", rounds, attempt,
                                 _status_of(e) or type(e).__name__, wait)
                    time.sleep(wait)
                except anthropic.APIStatusError as e:
                    prev = None if sent else _step_down(model, e, service, feature or "stream_tools")
                    if not prev:
                        raise
                    model = prev
            usage = getattr(final, "usage", None)
            counts = ai_usage.usage_from_response(usage)
            for k, v in counts.items():
                totals[k] += v
            split = ai_usage.cache_write_split(usage)
            if split is None:
                cost[0] += ai_usage.estimate_cost(model, cache_ttl=sys_ttl, **counts)
            else:
                w5, w1 = split
                base = dict(counts, cache_write=0)
                # One request, priced in three parts: the long-prompt card is
                # decided by the WHOLE prompt, not by each part (Haiku 5.5).
                prompt = counts["tokens_in"] + counts["cache_read"] + counts["cache_write"]
                cost[0] += (ai_usage.estimate_cost(model, cache_ttl=sys_ttl,
                                                   prompt_tokens=prompt, **base)
                            + ai_usage.estimate_cost(model, cache_write=w5, cache_ttl="5m",
                                                     prompt_tokens=prompt)
                            + ai_usage.estimate_cost(model, cache_write=w1, cache_ttl="1h",
                                                     prompt_tokens=prompt))
            content = [b for b in (_block_param(x) for x in (final.content or [])) if b]
            convo.append({"role": "assistant", "content": content})
            texts.append(_text_of(final))
            stop = getattr(final, "stop_reason", None)
            if stop != "tool_use":
                outcome = {"status": "ok", "detail": "rounds=%d stop=%s" % (rounds, stop)}
                yield _end(texts, rounds, False, convo, totals, cost[0], stop, model=model)
                return
            results = []
            for block in content:
                if block["type"] != "tool_use":
                    continue
                yield {"type": "tool_use", "id": block["id"], "name": block["name"],
                       "input": block["input"]}
                fn = handlers.get(block["name"])
                if fn is None:
                    ok, value = False, "No such tool: %s" % block["name"]
                else:
                    try:
                        ok, value = True, fn(block["input"])
                    except Exception as e:
                        _log.warning("[ai] tool %s failed: %s", block["name"], e)
                        ok, value = False, "Tool failed: %s" % _error_text(e)
                yield {"type": "tool_result", "id": block["id"], "name": block["name"],
                       "ok": ok, "result": value.value if isinstance(value, ToolBlocks) else value}
                r = {"type": "tool_result", "tool_use_id": block["id"], "content": _tool_content(value)}
                sizes.append("%s:%d" % (block["name"], _content_size(r["content"])))
                if not ok:
                    r["is_error"] = True
                results.append(r)
            convo.append({"role": "user", "content": results})
        _log.warning("[ai] %s %s hit max_rounds=%d", service, feature or "stream_tools", max_rounds)
        outcome = {"status": "ok", "detail": "rounds=%d truncated" % rounds}
        yield _end(texts, rounds, True, convo, totals, cost[0], model=model)
    except _BudgetSpent:
        outcome = {"status": "error", "detail": "rounds=%d: total time budget spent" % rounds}
        raise HTTPException(status_code=503,
                            detail="%s is busy right now. Please try again in a moment." % service)
    except anthropic.APIError as e:
        # raw-error-ok: a line of the usage ledger, not the answer (T2513)
        outcome = {"status": "error", "detail": "rounds=%d %s: %s" % (rounds, type(e).__name__, e)}
        raise _map_error(e, service, attempts_total)
    finally:
        detail = outcome["detail"] + (" tools=" + ",".join(sizes) if sizes else "")
        ai_usage.record(current, feature or "stream_tools", model,
                        ms=int((time.monotonic() - started) * 1000),
                        attempts=max(1, attempts_total), status=outcome["status"],
                        tenant_id=tenant_id, detail=detail,
                        cache_ttl=sys_ttl, cost_usd=cost[0], **totals)


def _end(texts, rounds, truncated, convo, totals, cost_usd, stop_reason=None, model=None):
    return {"type": "end", "text": "\n\n".join(t for t in texts if t).strip(),
            "rounds": rounds, "truncated": truncated, "messages": convo,
            "usage": dict(totals), "cost_usd": round(cost_usd, 6),
            "stop_reason": stop_reason, "model": model}


# Model families on which thinking is always on and `output_config.effort` is the
# only depth control (T2120). Older ids keep their old request shape -- no effort
# field at all -- so Sonnet 4.6 / Haiku 4.5 callers behave exactly as before.
_EFFORT_FAMILIES = ("claude-sonnet-5", "claude-haiku-5", "claude-opus-5",
                    "claude-fable-5", "claude-mythos-5")


# The one-shot calls (_invoke: formula, text, filter, operator, article, fill,
# Help, automations) were written for models that did not think unless asked. On
# the 5 family thinking cannot be disabled, so two things are set HERE, once,
# instead of at nine call sites: effort `low` unless the caller chose one (short
# answers to a fixed prompt; `low` skips thinking on most of them), and a
# max_tokens floor, because the cap counts thinking too -- a caller's 300-token
# cap sized for a reply alone would cut the reply off mid-JSON. A cap is not
# billed; only what is generated is.
_DEFAULT_ONE_SHOT_EFFORT = "low"
_THINKING_MIN_TOKENS = 4096


def _thinking_defaults(model, extra):
    extra = dict(extra or {})
    if str(model or "").startswith(_EFFORT_FAMILIES):
        oc = dict(extra.get("output_config") or {})
        oc.setdefault("effort", _DEFAULT_ONE_SHOT_EFFORT)
        extra["output_config"] = oc
    return extra


def effort_kwargs(model, effort):
    """Request kwargs that set the effort level, or {} for a model without it.

    Effort is set EXPLICITLY on the 5 family because the defaults differ per model
    (Sonnet 5.5 `high`, Sonnet 5.6 / Opus 5.6 / Haiku 5.5 `medium`) and a level is the thing a
    route is tuned against; leaving it implicit lets a model switch retune it."""
    if effort and str(model or "").startswith(_EFFORT_FAMILIES):
        return {"output_config": {"effort": effort}}
    return {}


def cached_system(text, *, volatile="", ttl=None):
    """Build a system prompt whose STABLE part is marked for prompt caching.

    `text` is the part that repeats across requests -- a tenant's field
    catalogue, the Help knowledge base -- and carries the cache breakpoint.
    `volatile` is whatever changes per request and MUST come after it: today's
    date is the classic silent invalidator, because a prompt that starts
    "Today is 2026-09-19" is a different prefix tomorrow and, worse, looks
    identical in a diff. Caching is a prefix match: one byte earlier in the
    prefix and the whole cache read is lost (usage.cache_read_input_tokens
    stays at 0, which is exactly how to check this is working).

    `ttl` picks how long the entry lives: None/"5m" is the default, "1h" suits a
    prompt that is both large and re-asked over a working session (the Help KB).
    The longer entry costs more to WRITE (~2x input instead of ~1.25x) and that
    is priced -- ai_usage._CACHE_WRITE_FACTORS reads the TTL back off this block.
    """
    cc = {"type": "ephemeral"}
    if ttl:
        cc["ttl"] = ttl
    blocks = [{"type": "text", "text": text, "cache_control": cc}]
    if volatile:
        blocks.append({"type": "text", "text": volatile})
    return blocks
