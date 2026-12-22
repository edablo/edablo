#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2513 -- the two gates turn red on the mistake, stay green on the fix.
Run: python3 backend/scripts/test_t2513_gates.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []


def run(gate, src):
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "backend"))
        with open(os.path.join(d, "backend", "router_x.py"), "w") as fh:
            fh.write(src)
        return subprocess.run([sys.executable, os.path.join(HERE, gate), "--root", d],
                              capture_output=True, text=True)


def expect(gate, name, rc, src):
    p = run(gate, src)
    good = p.returncode == rc
    print(("PASS  " if good else "FAIL  ") + gate + ": " + name + ("" if good else "  -- rc %s\n%s%s" % (p.returncode, p.stdout, p.stderr)))
    if not good:
        FAILS.append(name)


HEAD = "@router.get('/x')\ndef x(table_id: str, body: dict = None):\n"
I, R = "check_request_int.py", "check_raw_error_text.py"
expect(I, "int() of a path value", 1, HEAD + "    return int(table_id)\n")
expect(I, "int() of a body value through a variable", 1, HEAD + "    v = body.get('rowId')\n    return int(v or 0)\n")
expect(I, "request_int", 0, HEAD + "    return request_int(table_id)\n")
expect(I, "a caught int()", 0, HEAD + "    try:\n        return int(table_id)\n    except ValueError:\n        return 0\n")
expect(I, "a marker with a reason", 0, HEAD + "    return int(table_id)   # int-ok: checked above\n")
TRY = "def x():\n    try:\n        f()\n    except Exception as e:\n"
expect(R, "f-string of the exception in an answer", 1, TRY + "        raise HTTPException(502, f'failed: {e}')\n")
expect(R, "str(e) under an error key", 1, TRY + "        return {'error': str(e)[:200]}\n")
expect(R, "another service's body", 1, "def x(r):\n    raise HTTPException(502, r.text)\n")
expect(R, "public_text", 0, TRY + "        return {'error': public_text(e, 'failed', 'x')}\n")
expect(R, "a log line", 0, TRY + "        log.warning('%s', e)\n        raise HTTPException(502, 'failed')\n")
for g in (I, R):
    with tempfile.TemporaryDirectory() as d:
        rc = subprocess.run([sys.executable, os.path.join(HERE, g), "--root", d], capture_output=True).returncode
        print(("PASS  " if rc == 2 else "FAIL  ") + g + ": an empty tree is not a pass")
        if rc != 2:
            FAILS.append("empty")
print("\ntest_t2513_gates: %d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
