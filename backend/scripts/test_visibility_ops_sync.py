#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cross-language sync gate: the visibility operator whitelist exists once per
LANGUAGE and must stay identical.

frontend/src/components/FilterControl/visibilityOps.js -> VISIBILITY_SAFE_OPS (the picker
    narrows to it, paste is pruned against it)
backend/form_visibility.py                      -> VISIBILITY_OPS       (the server
    twin implements it)

A token present on one side only is the T874 failure mode wearing a new coat: the
UI offers an operator the server cannot execute (or the server accepts one the UI
will never build), and nothing raises -- the condition just evaluates to nothing.
Same idea as check_palette_sync / check_groupable_sync: two files, one meaning.

Run: python3 backend/scripts/test_visibility_ops_sync.py   (exit 0 = in sync).
"""
import os
import re
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

# Through the PACKAGE -- form_visibility carries a relative import (T1073), which
# resolves only when the module is loaded as backend.form_visibility.
from backend import form_visibility as fv  # noqa: E402

JS = os.path.join(_REPO, "frontend", "src", "components", "FilterControl", "visibilityOps.js")

with open(JS, encoding="utf-8") as fh:
    src = fh.read()

m = re.search(r"export const VISIBILITY_SAFE_OPS = new Set\(\[(.*?)\]\);", src, re.S)
if not m:
    print("FAIL: VISIBILITY_SAFE_OPS not found in " + JS)
    sys.exit(1)

js_ops = set(re.findall(r"'([a-z_]+)'", m.group(1)))
py_ops = set(fv.VISIBILITY_OPS)

only_js = sorted(js_ops - py_ops)
only_py = sorted(py_ops - js_ops)

if only_js or only_py:
    if only_js:
        print("FAIL: offered by the picker, not implemented by the server twin: " + ", ".join(only_js))
    if only_py:
        print("FAIL: implemented by the server twin, never offered by the picker: " + ", ".join(only_py))
    sys.exit(1)

if not js_ops:
    print("FAIL: parsed an EMPTY whitelist -- the gate would pass on anything")
    sys.exit(1)

print("OK visibility whitelist in sync (%d operators)" % len(js_ops))
sys.exit(0)
