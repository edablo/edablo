#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2171: an empty printout says WHY when the reason is the Export setting.

the maintainer's page had one section with Export: Exclude, and the PDF read a bare
"Nothing to print" -- which looked like a bug. Exercises the real helper and
checks both document builders call it.
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  %s" % name)
    else:
        FAIL += 1
        print("FAIL  %s%s" % (name, ("\n      " + detail) if detail else ""))


from backend.scripts.skip_policy import skip_import  # noqa: E402  -- T1507

try:
    from backend import pdf_common, pdf_render, pdf_record  # noqa: F401
except Exception as e:                       # pragma: no cover - env-dependent
    skip_import("test_pdf_nothing_to_print", e)

print("T2171 empty printout names its reason")

f = pdf_common._nothing_to_print
EXCL = 'Export: Exclude'
off = {'header': {'print': False}}
on = {'header': {'print': True}}
bare = {'header': {}}

check("one excluded section -> names Export: Exclude", EXCL in f([off]))
check("all excluded -> names Export: Exclude", EXCL in f([off, off]))
check("one excluded, one included -> plain", EXCL not in f([off, on]) and 'Nothing to print' in f([off, on]))
check("default (no flag) is not 'excluded'", EXCL not in f([bare]))
check("no sections -> plain", EXCL not in f([]) and 'Nothing to print' in f([]))
check("non-dict entries tolerated", EXCL in f([off, None]))

for mod, fn in ((pdf_render, 'build_documents'), (pdf_record, 'build_record_documents')):
    src = inspect.getsource(getattr(mod, fn))
    check("%s uses _nothing_to_print" % fn, '_nothing_to_print(secs)' in src)
    check("%s no longer has the bare placeholder" % fn, "_placeholder('Nothing to print')" not in src)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
