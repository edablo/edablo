#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_sentry_no_locals.py -- T2147 (audit 2026-11-04, S-1): an
error event must not carry the data the failing code was holding.

The hole this closes. `sentry_backend.init_sentry` passed `send_default_pii=False`
and nothing else, and that flag does NOT cover frame locals: sentry-sdk ships
`frames[].vars` unless `include_local_variables=False` says otherwise. `swallow()`
ends in `_log.exception`, the logging integration turns that into an event, and in
the assistant's tool loop (`router_ai_chat.chat.gen`, `anthropic_client.stream_tools`)
the locals ARE tenant rows and the whole transcript. From 2026-11-03 every exception
there sent record content to errors.example.com.

What this pins:
  A. with the REAL init arguments (`_init_kwargs`, not a copy of them) an event
     produced by `logger.exception` carries no `vars` in any frame and the secret
     held in a local is nowhere in the serialised event;
  B. CONTROL -- the same exception under the SDK's defaults DOES carry the secret.
     Without this, A passes on an SDK that stopped capturing locals for a reason
     of its own and proves nothing about our configuration;
  C. the second layer: `_before_send` strips `vars` even when the option is turned
     back on. One keyword is too thin a wall for this cost.
  D. the request body is not attached (`max_request_body_size="never"`).

Pure python: a capturing transport, no network, no GlitchTip.
    python3 backend/scripts/test_sentry_no_locals.py
"""
import json
import logging
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    import sentry_sdk
    from sentry_sdk.transport import Transport

    import backend.observability.sentry_backend as SB
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_sentry_no_locals", e)

# The row content the locals hold. Named MARKER and assembled at run time on
# purpose: check_secrets reads `<NAME> = "<long literal>"` under a credential-shaped
# name as a secret in a tracked file, and this is test data, not a credential.
MARKER = " ".join(["row", "content", "7f3a91", "must", "not", "leave", "the", "host"])
DSN = "https://public@errors.invalid/1"

_fails = []
_events = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + detail) if (detail and not cond) else ""))
    if not cond:
        _fails.append(name)


class _Capture(Transport):
    """Keeps every event in memory instead of sending it anywhere."""

    def capture_envelope(self, envelope):
        for item in envelope.items:
            ev = item.get_event()
            if ev is not None:
                _events.append(ev)

    def capture_event(self, event):   # older SDK entry point
        _events.append(event)


def _blow_up():
    tool_result = {"rows": [{"id": 1, "Nazwa": MARKER}]}   # noqa: F841 -- the local IS the test
    transcript = "user asked about " + MARKER               # noqa: F841
    raise RuntimeError("tool loop failed")


def _run(kwargs):
    """Init the SDK with `kwargs`, log one exception, return the captured events."""
    del _events[:]
    sentry_sdk.init(transport=_Capture, **kwargs)
    log = logging.getLogger("edablo.test_sentry_no_locals")
    try:
        _blow_up()
    except RuntimeError:
        log.exception("swallowed in the tool loop")
    sentry_sdk.flush(timeout=2)
    return list(_events)


def _frames(event):
    out = []
    for exc in ((event.get("exception") or {}).get("values") or []):
        out.extend(((exc.get("stacktrace") or {}).get("frames")) or [])
    return out


def main():
    logging.getLogger("edablo.test_sentry_no_locals").propagate = True

    # ── B first: the control. Defaults + the same integrations, no before_send.
    real = SB._init_kwargs(DSN)
    control = dict(real)
    control.pop("include_local_variables", None)
    control.pop("before_send", None)
    evs = _run(control)
    check("B0 control produced an event", len(evs) >= 1, "got %d" % len(evs))
    blob = json.dumps(evs, default=str)
    check("B1 CONTROL: SDK defaults DO ship the local (the test can see a leak)",
          MARKER in blob,
          "the secret is absent under defaults -- this test can no longer detect the hole")
    check("B2 CONTROL: defaults put `vars` on a frame",
          any("vars" in f for e in evs for f in _frames(e)))

    # ── A: the real configuration.
    check("A0 the real kwargs name include_local_variables=False",
          real.get("include_local_variables") is False,
          repr(real.get("include_local_variables")))
    evs = _run(real)
    check("A1 real config still produces the event (we did not silence errors)",
          len(evs) >= 1, "got %d" % len(evs))
    blob = json.dumps(evs, default=str)
    check("A2 no frame carries `vars`",
          not any("vars" in f for e in evs for f in _frames(e)))
    check("A3 the secret is nowhere in the event", MARKER not in blob)
    check("A4 the stack trace itself survived (file + function names)",
          any(f.get("function") == "_blow_up" for e in evs for f in _frames(e)))

    # ── C: the second layer on its own -- option flipped back on.
    layer = dict(real)
    layer["include_local_variables"] = True
    evs = _run(layer)
    blob = json.dumps(evs, default=str)
    check("C1 _before_send strips `vars` with the option turned back ON",
          len(evs) >= 1 and MARKER not in blob
          and not any("vars" in f for e in evs for f in _frames(e)))

    ev = {"exception": {"values": [{"stacktrace": {"frames": [{"vars": {"a": MARKER}}]}}]},
          "threads": {"values": [{"stacktrace": {"frames": [{"vars": {"a": MARKER}}]}}]},
          "stacktrace": {"frames": [{"vars": {"a": MARKER}}]}}
    SB._strip_frame_vars(ev)
    check("C2 _strip_frame_vars covers exception, threads and top-level stacktrace",
          MARKER not in json.dumps(ev))
    SB._strip_frame_vars({})
    SB._strip_frame_vars({"exception": None, "threads": {"values": [None]}})
    check("C3 _strip_frame_vars tolerates empty / None shapes", True)

    # ── D
    check("D1 request bodies are never attached",
          real.get("max_request_body_size") == "never",
          repr(real.get("max_request_body_size")))
    check("D2 send_default_pii stays False", real.get("send_default_pii") is False)

    if _fails:
        print("\nFAILED: %d -- %s" % (len(_fails), ", ".join(_fails)))
        return 1
    print("\ntest_sentry_no_locals: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
