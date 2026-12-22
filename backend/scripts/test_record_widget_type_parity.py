#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_record_widget_type_parity.py -- T1531

The record widget type list exists TWICE: in the panel
(frontend/src/widgets/recordWidgets/registry.js, RECORD_WIDGET_TYPES) and in the
server (backend/recordlayout_schema.py, RECORD_WIDGET_TYPES). They must agree, and
when they do not the failure is SILENT in the worst direction:

  normalize_record_layouts() runs BEFORE validate_record_layouts() on the PUT
  path, so a type the server does not know is STRIPPED before the validator can
  object. The designer saves the layout, the API answers {"ok": true}, and the
  widget is gone. No error, no 422, nothing in the log.

Measured 2026-09-12: a `stages` widget written into a record layout vanished
twice, with a successful response both times, before anyone looked at this list.
The 18-point DoD checklist for a new widget does not name this step -- which is
why the gate is here rather than a sentence in a document.

This is a PARITY check, not a count: it names the symmetric difference in both
directions, because "the server knows a type the panel cannot draw" is a different
defect from "the panel offers a type the server will silently drop".
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY_FILE = os.path.join(ROOT, "backend", "recordlayout_schema.py")
JS_FILE = os.path.join(ROOT, "frontend", "src", "widgets", "recordWidgets", "registry.js")

# The panel's list is the KEYS of RECORD_WIDGET_TYPES. Read the block by brace
# balance rather than by regexing the whole file: an entry's `description` string
# can contain a brace, and a regex that counts characters would silently take the
# wrong slice -- the same shape this file exists to catch.
def js_types():
    src = open(JS_FILE, encoding="utf-8").read()
    i = src.index("RECORD_WIDGET_TYPES")
    i = src.index("{", i)
    depth, j = 0, i
    while j < len(src):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    block = src[i:j + 1]
    # A key sits at one indent level inside the object: `  name: {`
    return set(re.findall(r"^  ([a-z_]+):\s*\{", block, re.M))


def py_types():
    src = open(PY_FILE, encoding="utf-8").read()
    m = re.search(r"RECORD_WIDGET_TYPES\s*=\s*\{(.*?)\}", src, re.S)
    assert m, "RECORD_WIDGET_TYPES not found in recordlayout_schema.py"
    return set(re.findall(r'"([a-z_]+)"', m.group(1)))


def main():
    js, py = js_types(), py_types()
    assert len(js) >= 8, "read only %d panel types -- the reader is broken, not the code" % len(js)
    assert len(py) >= 8, "read only %d server types -- the reader is broken, not the code" % len(py)

    only_js = sorted(js - py)
    only_py = sorted(py - js)
    ok = True
    if only_js:
        ok = False
        print("FAIL  the panel offers %s, which the server does not know -- a layout using"
              % ", ".join(only_js))
        print("      it saves with ok:true and loses the widget, silently.")
    if only_py:
        ok = False
        print("FAIL  the server accepts %s, which the panel cannot draw" % ", ".join(only_py))
    if ok:
        print("ok    both record widget type lists agree (%d types)" % len(js))
    print("\n%d passed, %d failed" % (1 if ok else 0, 0 if ok else 1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
