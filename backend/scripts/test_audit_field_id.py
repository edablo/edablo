#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_audit_field_id.py
# T85-S0 -- audit `changes` keyed by stable field_<id> (rename-proof redaction).
# Pure unit checks, no DB / no credentials. Run from repo root:
#   python3 backend/scripts/test_audit_field_id.py
# Covers: rekey_changes (title -> field_<id>, value preservation, reserved-key /
# unmapped / empty-map / non-dict passthrough).
# T1501: the diff_fields half left with the function. Its only production caller
# was deliberately dropped (router_baserow_write.py: "diff_fields against the REST
# echo is gone with the REST old read"), so this test was the last thing keeping it
# alive -- coverage of a contract nothing runs. rekey_changes keeps its full cover.
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
envp = os.path.join(ROOT, '.env')
if os.path.exists(envp):
    for line in open(envp):
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            os.environ.setdefault(k, v.strip().strip(chr(34)).strip(chr(39)))
from backend.audit import rekey_changes

_fail = 0
def check(name, cond):
    global _fail
    ok = bool(cond)
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        _fail += 1

# A representative live-schema map (TITLE -> field_<id>) -- the only thing the
# write path resolves from Baserow before keying the audit row.
T2C = {"Cena": "field_8472", "Nazwa": "field_8400", "Status": "field_8501"}

print('== rekey_changes: update diff (title -> field_<id>) ==')
upd = {"Cena": {"old": 10, "new": 12}, "Status": {"old": "A", "new": "B"}}
r = rekey_changes(upd, T2C)
check('update keys are field_<id>', set(r.keys()) == {"field_8472", "field_8501"})
check('update values untouched', r.get("field_8472") == {"old": 10, "new": 12})

print('== rekey_changes: row snapshot keeps reserved + maps titles ==')
row = {"id": 5, "Id": 5, "order": "1.00000000000000000000",
       "Nazwa": "Widget", "Cena": 12}
r = rekey_changes(row, T2C)
check('reserved id/Id/order pass through', all(k in r for k in ("id", "Id", "order")))
check('title field re-keyed to field_<id>', r.get("field_8400") == "Widget" and "Nazwa" not in r)
check('reserved values untouched', r.get("id") == 5 and r.get("order") == "1.00000000000000000000")

print('== rekey_changes: edge cases ==')
check('unmapped key passes through', rekey_changes({"Ghost": 1}, T2C) == {"Ghost": 1})
check('empty map -> unchanged', rekey_changes(upd, {}) == upd)
check('None map -> unchanged', rekey_changes(upd, None) == upd)
check('non-dict -> returned as-is', rekey_changes(["x"], T2C) == ["x"])
check('does not mutate input', (lambda d: (rekey_changes(d, T2C), d == {"Cena": {"old": 1, "new": 2}})[1])({"Cena": {"old": 1, "new": 2}}))

print('')
print('%s (%d failure(s))' % ('ALL PASS' if _fail == 0 else 'FAILURES', _fail))
sys.exit(1 if _fail else 0)
