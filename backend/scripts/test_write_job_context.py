#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_write_job_context.py -- T1162.

A background write runs on a bare thread, and a bare thread starts with EMPTY
contextvars. That is fine for everything the worker computes itself and fatal
for everything it READS about the tenant: on the beta build the data-root
override (T84-S5) is what points per-tenant config at the LIVE root, and without
it the worker reads field_meta out of the serving tree instead. Measured before
the fix, same table, same second: a long-text field with a T52 default filled in
on the synchronous path and came back EMPTY through the async one.

What this pins:

  1. The spawner captures the override BEFORE starting the thread and sets it
     INSIDE it. Capturing inside would be too late -- the thread is already
     running with an empty context by then.
  2. It captures the override, not the whole context. copy_context() would carry
     the SNAPSHOT override too, and a background write against a frozen
     read-only schema is a different bug wearing this one's clothes.
  3. It is reset when the worker ends, on every path.

Source-level on purpose: reproducing the failure needs a live beta request, and
the property worth protecting is that nobody removes these three lines while
"tidying" the spawner.

    python3 backend/scripts/test_write_job_context.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import contextvars                                    # noqa: E402
from backend import channel_ctx                       # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("  => " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


src = open(os.path.join(ROOT, "backend", "router_baserow_write.py"), encoding="utf-8").read()
spawn = src[src.index("def _spawn_write_job("):]
spawn = spawn[:spawn.index("\ndef ", 10)]

check("the spawner captures the data-root override",
      "get_data_root_override()" in spawn)
check("...OUTSIDE the worker, before the thread exists",
      spawn.index("_data_root = get_data_root_override()") < spawn.index("def _worker():"),
      "captured inside the worker: too late, the context is already empty")
check("...and sets it INSIDE the worker",
      re.search(r"def _worker\(\):[\s\S]{0,300}set_data_root_override\(_data_root\)", spawn) is not None)
check("the override is reset when the worker ends",
      "reset_data_root_override(" in spawn and re.search(r"finally:\s*\n\s*if _ctx_token is not None", spawn) is not None)
# Comments are stripped first: the prose above the fix NAMES copy_context to say
# why it is not used, and a check that reads its own explanation as a violation
# is a check that will be deleted rather than believed.
code_only = "\n".join(l for l in spawn.splitlines() if not l.lstrip().startswith("#"))
check("the whole context is NOT copied (that would drag the snapshot override along)",
      "copy_context(" not in code_only, "copy_context() called in the spawner")
check("the thread is still a daemon (a write must not hold the process open)",
      "daemon=True" in spawn)

# The contextvar itself behaves the way the fix assumes: a fresh thread does not
# inherit it, and setting it inside the thread is visible to that thread only.
seen = {}


def _thread_body():
    seen["inherited"] = channel_ctx.get_data_root_override()
    tok = channel_ctx.set_data_root_override("/tmp/from-thread")
    seen["after_set"] = channel_ctx.get_data_root_override()
    channel_ctx.reset_data_root_override(tok)


import threading                                       # noqa: E402
tok = channel_ctx.set_data_root_override("/live/root")
try:
    t = threading.Thread(target=_thread_body)
    t.start()
    t.join()
    check("a bare thread does NOT inherit the override (the bug this fixes)",
          seen.get("inherited") is None, seen)
    check("setting it inside the thread works and stays there",
          seen.get("after_set") == "/tmp/from-thread"
          and channel_ctx.get_data_root_override() == "/live/root", seen)
finally:
    channel_ctx.reset_data_root_override(tok)

check("contextvars are per-thread by design, so this can only be fixed at the spawn point",
      isinstance(channel_ctx._data_root_override, contextvars.ContextVar))

print()
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
print("test_write_job_context: OK")
