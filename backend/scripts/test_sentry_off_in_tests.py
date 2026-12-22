#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_sentry_off_in_tests.py -- T2376: a test run never reports
to error tracking, and a server process still does.

GlitchTip 364 was test_ai_self_hosted.py: its shell had sourced .env, so importing
backend.main armed the SDK with the real DSN and a provoked 503 arrived as a LIVE
incident.

  A. in THIS process (a test_*.py with a DSN set) init_sentry() refuses, and the
     real app imports with Sentry off;
  B. under pytest it refuses as well;
  C. CONTROL -- the same call from a process that is not a test DOES initialise.
     Without it A and B would pass on an init_sentry() that never works;
  D. _before_send drops a TestClient request and keeps a real one.

The DSN points at a reserved .invalid host: nothing can leave.
    python3 backend/scripts/test_sentry_off_in_tests.py
"""
import os
import subprocess
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

DSN = "https://public@errors.invalid/1"
os.environ["GLITCHTIP_BACKEND_DSN"] = DSN
os.environ["EDABLO_BOOTSTRAP"] = "off"
os.environ.setdefault("JWT_SECRET", "test-secret-t2376")

try:
    import sentry_sdk
    import backend.observability.sentry_backend as SB
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_sentry_off_in_tests", e)

_fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        _fails.append(name)


def _child(prelude, argv0):
    """init_sentry() in a fresh process that calls itself `argv0`."""
    code = ("import sys; sys.argv[0] = %r; %s\n"
            "from backend.observability.sentry_backend import init_sentry\n"
            "import sentry_sdk\n"
            "print(init_sentry(), sentry_sdk.get_client().is_active())" % (argv0, prelude))
    r = subprocess.run([sys.executable, "-c", code], cwd=_ROOT, capture_output=True, text=True, timeout=120)
    return r.stdout.strip() or r.stderr[-400:]


def main():
    check("A1 init_sentry() refuses in a test_*.py even with a DSN", SB.init_sentry() is False)
    try:
        import backend.main as app_main
    except Exception as e:   # noqa: BLE001
        skip_import("test_sentry_off_in_tests (backend.main)", e)
    check("A2 the real app imports with Sentry off", app_main._sentry_on is False)
    check("A3 the SDK has no active client", not sentry_sdk.get_client().is_active())

    got = _child("import types; sys.modules['_pytest'] = types.ModuleType('_pytest')", "/usr/bin/anything")
    check("B  init_sentry() refuses under pytest", got == "False False", got)

    got = _child("", "/srv/.local/bin/uvicorn")
    check("C  CONTROL: a server process still initialises", got == "True True", got)
    got = _child("", "/srv/backend/usage_collector.py")
    check("C2 CONTROL: so does the nightly collector", got == "True True", got)

    check("D1 a TestClient request is dropped",
          SB._before_send({"request": {"url": "http://testserver/api/ai/text-assist"}}, {}) is None)
    kept = SB._before_send({"request": {"url": "https://dev.example.com/api/ai/text-assist"}}, {})
    check("D2 CONTROL: a real request is kept", kept is not None)

    print("FAILED: %d" % len(_fails) if _fails else "ALL PASS")
    return 1 if _fails else 0


if __name__ == "__main__":
    sys.exit(main())
