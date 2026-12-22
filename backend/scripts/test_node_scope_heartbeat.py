#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2425: node scripts started from backend/scripts by cron do not depend on a zero-byte
package.json above them, and the heartbeat says "could not run" when its script did not start.

No browser, no network.  Run: python3 backend/scripts/test_node_scope_heartbeat.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from backend.scripts.skip_policy import skip_env  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else "  -> %s" % (detail,)))
    if not cond:
        FAILS.append(name)


# 1. a script run the way cron runs it, below a zero-byte package.json
if not shutil.which("node"):
    skip_env("test_node_scope_heartbeat", "no node")
node = shutil.which("node")


def run_below_empty(with_ours):
    with tempfile.TemporaryDirectory() as top:
        d = os.path.join(top, "backend", "scripts")
        os.makedirs(d)
        open(os.path.join(top, "package.json"), "w").close()
        if with_ours:
            shutil.copy(os.path.join(HERE, "package.json"), d)
        with open(os.path.join(d, "x.cjs"), "w") as f:
            f.write("require('some-module'); console.log('ran');")
        mods = os.path.join(top, "mods", "some-module")
        os.makedirs(mods)
        with open(os.path.join(mods, "index.js"), "w") as f:
            f.write("module.exports = 1;")
        with open(os.path.join(mods, "package.json"), "w") as f:
            f.write("{}")
        return subprocess.run([node, os.path.join(d, "x.cjs")], capture_output=True, text=True, cwd="/",
                              env={"PATH": "/usr/bin:/bin", "NODE_PATH": os.path.dirname(mods)})


bare = run_below_empty(False)
check("without our package.json the script dies (the fault is real)",
      bare.returncode != 0 and "package.json" in bare.stderr, bare.stderr[-200:])
ours = run_below_empty(True)
check("with backend/scripts/package.json it runs", ours.stdout.strip() == "ran", ours.stderr[-300:])
with open(os.path.join(HERE, "package.json"), encoding="utf-8") as f:
    pkg = json.load(f)
check("it changes neither module type nor dependencies",
      not {"type", "dependencies", "exports", "imports", "name"} & set(pkg), sorted(pkg))

# 2. what the heartbeat says (the script is not part of the public tree)
path = os.path.join(HERE, "glitchtip_heartbeat.py")
if os.path.exists(path):
    spec = importlib.util.spec_from_file_location("glitchtip_heartbeat", path)
    hb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hb)
    CRASH = ("node:internal/modules/package_json_reader:93\n        throw error;\n\n"
             "SyntaxError: Error parsing /x/package.json: Unexpected end of JSON input\n"
             "    at parse (<anonymous>) {\n  path: '/x/package.json'\n}\n\nNode.js v20.20.2\n")

    def beat_with(run):
        real = hb.subprocess
        hb.subprocess = types.SimpleNamespace(run=run, TimeoutExpired=real.TimeoutExpired)
        try:
            return hb.beat("h.example", "token")
        finally:
            hb.subprocess = real

    def finished(code, out, err=""):
        return lambda *a, **k: types.SimpleNamespace(returncode=code, stdout=out, stderr=err)

    def raising(exc):
        def run(*a, **k):
            raise exc
        return run

    state, why = beat_with(finished(1, "", CRASH))
    check("node crash = NOT RUN, with the line that names the error",
          state == hb.NOT_RUN and "Unexpected end of JSON input" in why, (state, why))
    check("node missing = NOT RUN", beat_with(raising(FileNotFoundError("node")))[0] == hb.NOT_RUN)
    check("no answer in time = NOT RUN",
          beat_with(raising(subprocess.TimeoutExpired("node", 120)))[0] == hb.NOT_RUN)
    line = '{"host": "h", "sdk": "yes", "envelope": 403, "error": null}'
    check("the page ran and the report was refused = FAILED", beat_with(finished(0, line))[0] == hb.FAILED)

    text = hb.message([("h.example", state, why)])
    check("message: the check could not run", "could not run" in text, text)
    check("message: no claim that crashes are not reported", "NOT be reported" not in text, text)
    text = hb.message([("h.example", hb.FAILED, "envelope answered 403")])
    check("a real failure still says so", "NOT be reported" in text and "could not run" not in text, text)
    text = hb.message([("a.example", hb.FAILED, "x"), ("b.example", hb.NOT_RUN, "y")])
    check("mixed: both parts are there", "NOT be reported" in text and "could not run" in text, text)

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
