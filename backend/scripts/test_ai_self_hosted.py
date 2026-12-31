#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_ai_self_hosted.py -- T2339 (epic T719): AI on the installation's own key.

WHAT IS GUARDED
  1. UNSET = multi = today: the monthly budget is the PLAN's credits, the 429
     names credits, the operator gets its alert, a missing key is still 501.
  2. single: no plan credits at all; the optional AI_MONTHLY_LIMIT_USD cap from
     .env (unset/0 = no cap, a typo refuses to boot); 80%/100% levels in USD; the
     429 wording does NOT say "AI credits" (the front would show the plan text);
     no message to EDABLO's operator channel, only the owner mail.
  3. single without a key: every AI gate answers 409 with the sentence naming the
     fix -- never a 5xx -- and builder_mcp (the customer's own model) is exempt.
  4. The key never leaves as text: redact() on the usage `detail`, on Sentry
     events (before_send), and /api/ai/budget carries a bool, never the value.
  5. Through the REAL app (backend.main + TestClient): /api/ai/budget and an AI
     endpoint in both modes, no database (DB seams patched).

Named test_* so CI and edablo-build-ok pick it up by glob.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = 0
FAIL = 0

# A key-SHAPED fake -- never a real one. The real key of this machine is never
# read by this test (KL-291): os.environ is overwritten for the run and restored.
FAKE_KEY = "sk-ant-api03-FAKEfakeFAKEfake0123456789_test-key"
SAVED = {k: os.environ.get(k) for k in ("EDABLO_MODE", "ANTHROPIC_API_KEY", "AI_MONTHLY_LIMIT_USD")}


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print("FAIL  " + name + (("\n      " + str(detail)) if detail else ""))


def env(name, value):
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def mode(v):
    env("EDABLO_MODE", v)


from fastapi import HTTPException                     # noqa: E402

from backend import ai_budget as B                    # noqa: E402
from backend import ai_key as K                       # noqa: E402
from backend import anthropic_client as AC            # noqa: E402

# DB seams: no database in this test.
B.credits_limit_orig = B.credits_limit
B._plan_limits_by_tenant = lambda: {"t": 1000}
STATE = {"credits_used": 0, "usd_used": 0.0}
B.credits_used = lambda t, now=None: STATE["credits_used"]
B.usd_used = lambda now=None: STATE["usd_used"]


def raises(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except HTTPException as e:
        return e
    return None


try:
    # ── 1. multi (unset) = today ───────────────────────────────────────────────
    print("[1] EDABLO_MODE unset = multi = today's credit pool")
    mode(None)
    env("AI_MONTHLY_LIMIT_USD", "5")          # must be IGNORED in multi
    check("plan credits apply (registry 1000)", B.credits_limit("t") == 1000)
    STATE["credits_used"] = 500
    st = B.status("t")
    check("status in credits, no unit field (wire shape unchanged)",
          st["limit"] == 1000 and st["used"] == 500 and "unit" not in st and "key_configured" not in st, st)
    STATE["credits_used"] = 1000
    e = raises(B.check, "t", "help-ask")
    check("100% of plan -> 429 naming AI credits", e is not None and e.status_code == 429
          and "AI credits" in e.detail, e and e.detail)
    check("AI_MONTHLY_LIMIT_USD ignored in multi (startup ok, None)",
          B.validate_at_startup() is None)
    env("AI_MONTHLY_LIMIT_USD", "fifty")
    check("bad AI_MONTHLY_LIMIT_USD does not stop OUR servers", B.validate_at_startup() is None)
    env("AI_MONTHLY_LIMIT_USD", None)

    # alerts: operator + mail, as today
    sent, claims = [], set()
    B._claim = lambda t, p, l: (t, p, str(l)) not in claims and not claims.add((t, p, str(l)))
    B._release = lambda t, p, l: claims.discard((t, p, str(l)))
    B._owner_email = lambda t: "owner@example.com"
    B._notify_operator = lambda text: sent.append(("op", text)) or True
    import backend.mailer as mailer           # noqa: E402
    mailer.deliver = lambda to, subj, html="", text="": (sent.append(("mail", subj, text)), ("delivered", ""))[1]
    STATE["credits_used"] = 850
    B._alert_budget("t")
    check("multi 80% -> operator AND owner mail", sorted(s[0] for s in sent) == ["mail", "op"], sent)
    check("multi mail talks credits and EDABLO", "credits" in sent[-1][2] or "credits" in [s for s in sent if s[0] == "mail"][0][2])

    env("ANTHROPIC_API_KEY", None)
    e = raises(AC._require_key, "AI", None)
    check("multi, no key -> 501 as today", e is not None and e.status_code == 501, e and e.status_code)

    # ── 2. single: own key, no credit pool ────────────────────────────────────
    print("[2] EDABLO_MODE=single: no plan credits, optional USD cap")
    mode("single")
    env("ANTHROPIC_API_KEY", FAKE_KEY)
    env("AI_MONTHLY_LIMIT_USD", None)
    check("no plan credits in single", B.credits_limit("t") is None)
    st = B.status("t")
    check("no cap -> limit None, unit usd, key_configured True",
          st["limit"] is None and st["unit"] == "usd" and st["key_configured"] is True, st)
    check("status never carries the key", FAKE_KEY not in repr(st))
    STATE["usd_used"] = 10 ** 6
    check("no cap -> never blocks however much was spent", raises(B.check, "t", "help-ask") is None)
    for v in ("", "0", "-3"):
        env("AI_MONTHLY_LIMIT_USD", v)
        check("AI_MONTHLY_LIMIT_USD=%r -> no cap" % v, B.installation_limit_usd() is None)
    env("AI_MONTHLY_LIMIT_USD", "fifty")
    try:
        B.validate_at_startup()
        check("typo in AI_MONTHLY_LIMIT_USD refuses to boot", False)
    except RuntimeError as ex:
        check("typo in AI_MONTHLY_LIMIT_USD refuses to boot", "AI_MONTHLY_LIMIT_USD" in str(ex))
    check("per-request typo -> no cap, no exception", B.installation_limit_usd() is None)
    env("AI_MONTHLY_LIMIT_USD", "nan")
    try:
        B.validate_at_startup()
        check("NaN refuses to boot", False)
    except RuntimeError:
        check("NaN refuses to boot", True)
    env("AI_MONTHLY_LIMIT_USD", "50")
    check("valid cap passes startup", B.validate_at_startup() == 50.0)
    STATE["usd_used"] = 20.0
    st = B.status("t")
    check("40% -> level 0, USD values", st["limit"] == 50.0 and st["used"] == 20.0 and st["pct"] == 40
          and st["level"] == 0, st)
    check("40% passes", raises(B.check, "t", "help-ask") is None)
    STATE["usd_used"] = 41.0
    check("82% -> level 80", B.status("t")["level"] == 80)
    STATE["usd_used"] = 50.0
    e = raises(B.check, "t", "help-ask")
    check("100% -> 429", e is not None and e.status_code == 429, e)
    check("429 names the .env knob, not plan credits",
          e is not None and "AI_MONTHLY_LIMIT_USD" in e.detail and "AI credits" not in e.detail, e and e.detail)
    check("builder_mcp exempt from the cap too", raises(B.check, "t", "builder_mcp") is None)

    sent.clear(); claims.clear()
    STATE["usd_used"] = 45.0
    B._alert_budget("t")
    check("single 80% -> owner mail ONLY, nothing to EDABLO's operator",
          [s[0] for s in sent] == ["mail"], sent)
    check("single mail names USD and the .env knob, not EDABLO credits",
          sent and "USD" in sent[0][2] and "AI_MONTHLY_LIMIT_USD" in sent[0][2] and "credits" not in sent[0][2],
          sent)
    B._daily_checked_at = 0.0
    called = []
    B.pg_connect = lambda **kw: called.append(1)
    B._alert_daily()
    check("single: operator daily-cost alert never runs", called == [])

    # ── 3. single without a key ───────────────────────────────────────────────
    print("[3] single without a key: 409 with the fix, never 5xx")
    env("ANTHROPIC_API_KEY", None)
    e = raises(AC._require_key, "AI", "Help assistant not configured")
    check("client backstop -> 409", e is not None and e.status_code == 409, e and e.status_code)
    check("message names ANTHROPIC_API_KEY and .env", e is not None and "ANTHROPIC_API_KEY" in e.detail
          and ".env" in e.detail)
    st = B.status("t")
    check("budget says key_configured False", st["key_configured"] is False)

    from backend import ai_gate as G           # noqa: E402
    from backend import ai_usage as U          # noqa: E402
    calls = []
    U.check_limits = lambda *a, **k: calls.append(a)
    G.ai_usage.check_limits = U.check_limits
    G.ai_allowed = lambda current, feature: True
    e = raises(G.require_ai, {"tenant_id": "t"}, "help-ask")
    check("require_ai -> 409 before the kill-switch/budget", e is not None and e.status_code == 409
          and calls == [], (e and e.status_code, calls))
    e = raises(G.require_ai, {"tenant_id": "t"}, "builder_mcp")
    check("builder_mcp NOT refused for a missing key (customer's own model)", e is None and len(calls) == 1)
    mode(None)
    calls.clear()
    e = raises(G.require_ai, {"tenant_id": "t"}, "help-ask")
    check("multi: require_ai unchanged (no key check there)", e is None and len(calls) == 1)
    mode("single")

    from backend import router_ai_chat as RC   # noqa: E402
    RC.ai_allowed = lambda current, feature: True
    RC.previewing = lambda current: False
    e = raises(RC._gate, {"tenant_id": "t"}, "design")
    check("assistant gate -> no_key code, status 409",
          e is not None and e.status_code == 409 and isinstance(e.detail, dict)
          and e.detail.get("code") == "no_key", e and (e.status_code, e.detail))
    check("_code_of maps the single 409 to no_key", RC._code_of(AC.no_key_error()) == "no_key")
    check("_code_of: an unrelated 409 stays internal",
          RC._code_of(HTTPException(status_code=409, detail="conflict")) == "internal")

    # T2743: a key that is right, on an account without credit
    import httpx                                # noqa: E402
    def refused(status, text):
        cls = AC.anthropic.BadRequestError if status == 400 else AC.anthropic.APIStatusError
        r = httpx.Response(status, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
        return AC._map_error(cls(text, response=r, body=None), "AI", 1)
    for status, text in ((400, "Your credit balance is too low to access the Anthropic API."), (402, "billing")):
        e = refused(status, text)
        check("no credit (%d) -> says so, 501 = the administrator's to fix" % status,
              e.status_code == 501 and "no credit left" in e.detail, (e.status_code, e.detail))
    e = refused(400, "messages: at least one message is required")
    check("any other 400 is not about credit", e.status_code == 502 and "credit" not in e.detail, e.detail)

    # ── 4. the key never leaves as text ──────────────────────────────────────
    print("[4] redaction")
    env("ANTHROPIC_API_KEY", FAKE_KEY)
    check("redact() hides the configured key", FAKE_KEY not in K.redact("auth failed for " + FAKE_KEY))
    other = "sk-ant-admin01-AnotherKeyShaped_value-123"
    check("redact() hides any key-shaped value", other not in K.redact("x " + other))
    check("redact() leaves normal text alone", K.redact("rate limited (429)") == "rate limited (429)")
    rows = []

    class _Cur:
        def execute(self, sql, args=None):
            if args and "INSERT INTO panel.ai_usage" in sql:
                rows.append(args)

        def fetchone(self):
            return (1,)

    class _Conn:
        def cursor(self):
            return _Cur()

        def commit(self):
            pass

        def close(self):
            pass

    U._DDL_DONE = True
    U.pg_connect = lambda **kw: _Conn()
    from backend import ai_usage as U2         # same module, real record()
    U2.record(None, "help-ask", "claude-haiku-5", status="error", tenant_id="t",
              detail="AuthenticationError: invalid x-api-key " + FAKE_KEY)
    check("usage detail column never stores the key", rows and FAKE_KEY not in repr(rows[-1])
          and "[redacted]" in rows[-1][-1], rows and rows[-1][-1])
    from backend.observability import sentry_backend as SB   # noqa: E402
    ev = {"exception": {"values": [{"value": "boom " + FAKE_KEY, "stacktrace": {"frames": []}}]},
          "breadcrumbs": {"values": [{"message": "header x-api-key: " + FAKE_KEY}]},
          "extra": {"nested": [("t", FAKE_KEY)]}}
    out = SB._before_send(ev, {})
    check("Sentry event scrubbed everywhere", out is not None and FAKE_KEY not in repr(out), out)

    # ── 5. through the real app ──────────────────────────────────────────────
    print("[5] real app (TestClient)")
    os.environ.setdefault("JWT_SECRET", "test-secret-t2339")
    # T2340: main.py runs the first-run bootstrap in `single`, which needs a
    # Postgres and a Baserow. This test has neither and exercises the AI gates
    # only, so it takes the documented switch (the bootstrap has its own test).
    os.environ["EDABLO_BOOTSTRAP"] = "off"
    from fastapi.testclient import TestClient  # noqa: E402
    from backend.main import app               # noqa: E402
    from backend.deps import get_current_user  # noqa: E402
    # T2340: no registry here -- without this every request in `single` waits out
    # a Postgres connect timeout resolving the host to "the one tenant".
    from backend import tenant_context as _TC  # noqa: E402
    _TC.single_tenant_id = lambda include_inactive=False: None
    from backend import router_ai as RA        # noqa: E402
    app.dependency_overrides[get_current_user] = lambda: {"tenant_id": "t", "role": "owner",
                                                          "real_role": "owner", "email": "o@example.com"}
    RA.can_edit_schema = lambda current: True
    RA.require_ai = G.require_ai
    client = TestClient(app, raise_server_exceptions=False)

    mode("single")
    env("ANTHROPIC_API_KEY", None)
    env("AI_MONTHLY_LIMIT_USD", None)
    r = client.get("/api/ai/budget")
    j = r.json() if r.status_code == 200 else {}
    check("single /api/ai/budget 200: unit usd, key_configured false, no cap",
          r.status_code == 200 and j.get("unit") == "usd" and j.get("key_configured") is False
          and j.get("limit") is None, (r.status_code, r.text[:200]))
    r = client.post("/api/ai/text-assist", json={"instruction": "shorter", "text": "hello"})
    check("single, no key: AI endpoint 409 with the fix (not 5xx)",
          r.status_code == 409 and "ANTHROPIC_API_KEY" in r.text, (r.status_code, r.text[:200]))

    env("ANTHROPIC_API_KEY", FAKE_KEY)
    r = client.get("/api/ai/budget")
    check("single with key: budget says key_configured true and never the key",
          r.status_code == 200 and r.json().get("key_configured") is True and FAKE_KEY not in r.text,
          r.text[:200])

    mode(None)
    env("ANTHROPIC_API_KEY", None)
    r = client.get("/api/ai/budget")
    j = r.json() if r.status_code == 200 else {}
    check("multi /api/ai/budget: plan credits, no unit/key fields (today's shape)",
          r.status_code == 200 and j.get("limit") == 1000 and "unit" not in j and "key_configured" not in j,
          (r.status_code, r.text[:200]))
    r = client.post("/api/ai/text-assist", json={"instruction": "shorter", "text": "hello"})
    check("multi, no key: AI endpoint still 501 (unchanged)", r.status_code == 501, (r.status_code, r.text[:200]))
    app.dependency_overrides.clear()
finally:
    for k, v in SAVED.items():
        env(k, v)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
