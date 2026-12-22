#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T701: a Checklist cell in exports and PDFs. Cases shared with
frontend/scripts/test_checklist.cjs (checklist_cases.json). Run:
python3 backend/scripts/test_checklist_value.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from backend.checklist_value import checklist_text  # noqa: E402
from backend.router_export import _flatten_cell  # noqa: E402

fails = 0


def check(name, ok, got=None):
    global fails
    fails += 0 if ok else 1
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  => %r" % (got,)))


with open(os.path.join(HERE, "checklist_cases.json"), encoding="utf-8") as f:
    CASES = json.load(f)
check("the cases file is not empty", len(CASES) > 10, len(CASES))
for c in CASES:
    got = checklist_text(c["raw"])
    check(c["name"], got == c["text"], got)
    flat = _flatten_cell(c["raw"])
    want = c["raw"] if c["text"] is None else c["text"]
    check(c["name"] + ": export keeps what it does not know", flat == want, flat)
check("not a string", checklist_text(None) is None and checklist_text([{"text": "a", "done": True}]) is None)
print("%d failed" % fails)
sys.exit(1 if fails else 0)
