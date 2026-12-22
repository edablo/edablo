#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_endpoint_calls_gate.py -- proves check_endpoint_calls.py can FAIL (T1117 S4).

A guard nobody has ever seen red is decoration (KL-195/KL-225). T1111 shipped the
gate with a manual negative test and no fixture, so the widening in T1117 had
nothing to re-run: every rule here gets one fixture that must trip it and one
that must pass, including the two false-positive shapes the wide run surfaced
(a same-named plain helper in its own module; a same-named function imported
from somewhere that is not the route's module).

Pure stdlib + tmp files; CI-safe (no DB, no registry, no app import).
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, "check_endpoint_calls.py")

ROUTE = "\n".join([
    "from fastapi import APIRouter, Depends",
    "router = APIRouter()",
    "",
    "@router.get('/api/thing')",
    "def get_thing(table_id: str, current=Depends(lambda: None)):",
    "    return table_id",
    "",
])

FAILED = 0
PASSED = 0


def run(files):
    """files: {relative path under backend/ -> source}. Returns (rc, stdout)."""
    with tempfile.TemporaryDirectory() as d:
        be = os.path.join(d, "backend")
        for rel, src in files.items():
            p = os.path.join(be, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(src)
        p = subprocess.run([sys.executable, GATE, d], capture_output=True, text=True)
        return p.returncode, p.stdout


def check(name, cond, detail=""):
    global FAILED, PASSED
    if cond:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILED += 1
        print(f"FAIL {name} {detail}")


# --- the clean shapes -------------------------------------------------------
rc, out = run({"router_thing.py": ROUTE})
check("a route with no in-process caller passes", rc == 0, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "from .router_thing import get_thing\n"
                 "def go(c):\n    return get_thing(table_id='1', current=c)\n",
})
check("keyword call passes", rc == 0, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "from .router_thing import get_thing\n"
                 "def go(c):\n    return get_thing('1', current=c)  # noqa: endpoint-call\n",
})
check("noqa escape hatch passes", rc == 0, f"rc={rc} out={out!r}")

# --- the shapes that must trip it ------------------------------------------
rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "from .router_thing import get_thing\n"
                 "def go(c):\n    return get_thing('1', current=c)\n",
})
check("imported route called positionally trips",
      rc == 1 and "caller.py:3" in out and "get_thing" in out, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE + "\ndef alias(c):\n    return get_thing('1', current=c)\n",
})
check("same-module positional call trips",
      rc == 1 and "router_thing.py:9" in out, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "from .router_thing import get_thing as gt\n"
                 "def go(c):\n    return gt('1', current=c)\n",
})
check("aliased import trips under the alias",
      rc == 1 and "caller.py:3" in out, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "def go(c):\n"
                 "    from .router_thing import get_thing\n"
                 "    return get_thing('1', current=c)\n",
})
check("function-level import trips (the cycle-breaking form)",
      rc == 1 and "caller.py:3" in out, f"rc={rc} out={out!r}")

# T1117: the gate is no longer restricted to routes that take a Request. A route
# that has one today is not a different KIND of route -- it is the same route
# after somebody edited it, which is the whole point.
rc, out = run({
    "router_req.py": "from fastapi import APIRouter, Request\n"
                     "router = APIRouter()\n"
                     "\n"
                     "@router.post('/api/x')\n"
                     "def do_x(table_id: str, request: Request):\n"
                     "    return table_id\n",
    "caller.py": "from .router_req import do_x\n"
                 "def go(r):\n    return do_x('1', r)\n",
})
check("a route taking a Request still trips", rc == 1 and "do_x" in out, f"rc={rc} out={out!r}")

# --- the false positives that would get the gate commented out --------------
rc, out = run({
    "router_notif.py": "from fastapi import APIRouter\n"
                       "router = APIRouter()\n"
                       "\n"
                       "@router.get('/prefs')\n"
                       "def get_prefs(current=None):\n"
                       "    return {}\n",
    "notif_email.py": "def get_prefs(tenant_id, login):\n"
                      "    return {}\n"
                      "def wants(t, l):\n"
                      "    return get_prefs(t, l)\n",
})
check("a plain helper sharing a route's name is not a route call",
      rc == 0, f"rc={rc} out={out!r}")

rc, out = run({
    "router_snap.py": "from fastapi import APIRouter\n"
                      "router = APIRouter()\n"
                      "\n"
                      "@router.get('')\n"
                      "def list_snapshots(current=None):\n"
                      "    return []\n",
    "snapshot_manager.py": "def list_snapshots(tenant_id):\n    return []\n",
    "router_raw.py": "from .snapshot_manager import list_snapshots\n"
                     "def recent(t):\n    return list_snapshots(t)\n",
})
check("a same-named import from another module is not a route call",
      rc == 0, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "class Box:\n"
                 "    def get_thing(self, x):\n        return x\n"
                 "def go(b):\n    return b.get_thing('1')\n",
})
check("attribute call sharing the name is not a route call", rc == 0, f"rc={rc} out={out!r}")

rc, out = run({
    "router_thing.py": ROUTE,
    "caller.py": "from .router_thing import get_thing\n"
                 "def go(c):\n    return get_thing()\n",
})
check("a call with no positional args passes", rc == 0, f"rc={rc} out={out!r}")


# ── T1158: a parameter left to its FastAPI DEFAULT ──────────────────────────
# Merged here from test_endpoint_call_gate.py (T1514). The two files differed by
# one letter and pinned the same gate: one held the positional rule, the other
# the default-parameter rule and the false positives that would have got the
# gate silenced. A third session would have added a third file before noticing.
# Nothing was dropped in the merge -- every case below came from that file.
DEFAULT_ROUTE = (
    "from fastapi import Query, Depends\n"
    "router = object()\n\n"
    "@router.get('/api/stat')\n"
    "def get_stat(table_id, hostTable=Query(None), hostRow=Query(None), current=Depends(lambda: 1)):\n"
    "    return (table_id, hostTable, hostRow)\n"
)

rc, out = run({"router_a.py": DEFAULT_ROUTE,
               "caller.py": "from .router_a import get_stat\ndef go():\n    return get_stat(table_id=1)\n"})
check("omitting a Query-defaulted parameter is reported",
      rc == 1 and "hostTable=Query(...)" in out, f"rc={rc} out={out!r}")
check("  and the report names caller, route and parameters",
      # :5 here, not :6 as in the file this came from -- that fixture's source
      # string opened with a newline, so every line in it was one lower. The
      # assertion is about the report naming WHERE the route is, and it has to
      # match this file's fixture, not the old one's.
      "caller.py:3" in out and "router_a.py:5" in out
      and "call to get_stat() leaves hostTable=Query(...), hostRow=Query(...)" in out,
      f"out={out!r}")

rc, out = run({"router_a.py": DEFAULT_ROUTE,
               "caller.py": "from .router_a import get_stat\ndef go():\n"
                            "    return get_stat(table_id=1, hostTable=None, hostRow=None)\n"})
check("passing them explicitly is clean (the CONTROL for the case above)", rc == 0, f"out={out!r}")

rc, out = run({"router_a.py": DEFAULT_ROUTE,
               "caller.py": "from .router_a import get_stat\ndef go():\n"
                            "    return get_stat(table_id=1)  # noqa: endpoint-default\n"})
check("# noqa: endpoint-default silences it", rc == 0, f"out={out!r}")

rc, out = run({"router_a.py": DEFAULT_ROUTE,
               "caller.py": "from .router_a import get_stat\ndef go(kw):\n    return get_stat(**kw)\n"})
check("a **spread is not guessed at", rc == 0, f"out={out!r}")

rc, out = run({"router_a.py": DEFAULT_ROUTE,
               "caller.py": "from .router_a import get_stat\ndef go():\n    return get_stat(1, None, None, 2)\n"})
check("a fully positional call is not ALSO reported as an omission", "leaves" not in out, f"out={out!r}")
check("  ...but is still reported as positional (T1111 unchanged)",
      rc == 1 and "positional call" in out, f"out={out!r}")

# ── the false positives that would get this gate silenced ───────────────────
# A gate whose first result has to be sifted teaches the reader to ignore it,
# so each of these is a name COLLISION that must NOT be reported.
rc, out = run({"router_a.py": DEFAULT_ROUTE,
               "other.py": "def get_stat(a, b):\n    return a\ndef go():\n    return get_stat(a=1, b=2)\n"})
check("a same-named helper in a module that does not import the route is ignored",
      rc == 0, f"out={out!r}")

rc, out = run({"router_x.py": "from fastapi import Query\nrouter = object()\n\n"
                              "@router.get('/api/x')\ndef stream(table_id, fmt=Query(None)):\n    return 1\n",
               "router_webhook.py": "def handler():\n    def stream():\n        yield 1\n    return stream()\n"})
check("a nested local generator sharing a route name is ignored", rc == 0, f"out={out!r}")

rc, out = run({"router_recovery.py": "from fastapi import Query\nrouter = object()\n\n"
                                     "@router.get('/api/d')\ndef schema_diff(a, b=Query(None)):\n    return 1\n",
               "schema_restore.py": "def schema_diff(a, b):\n    return a\n",
               "caller.py": "from .schema_restore import schema_diff\ndef go():\n    return schema_diff(a=1, b=2)\n"})
check("the helper twin of a route name, imported from the HELPER, is ignored",
      rc == 0, f"out={out!r}")

print(f"\n{PASSED} passed, {FAILED} failed")
sys.exit(1 if FAILED else 0)
