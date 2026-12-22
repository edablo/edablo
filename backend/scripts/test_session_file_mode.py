#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_session_file_mode.py -- T1570: the session store is 0600,
and stays 0600 after the next login.

The live store held 1232 VALID tokens at -rw-r--r-- (measured 2026-09-06 while
clearing T1519's abandoned copies). Every entry is a complete session cookie
with its login, tenant and capability snapshot, so world-readable on the box is
one process away from being everybody's session.

The half that makes this a TEST and not a chmod: `_save()` writes a temp file and
`os.replace`s it over the store, and the replaced file inherits the TEMP file's
mode. So `chmod 600 .sessions.json` survives exactly until the next person signs
in, and then umask puts it back. Measured on beta before the fix: 0600 -> login
-> 0644. The mode therefore has to be set where the file is CREATED, which is
what this guard pins.

Pure python: SESSION_FILE points at a tmpdir, no server, no real sessions.
    python3 backend/scripts/test_session_file_mode.py
"""
import atexit
import os
import shutil
import stat
import sys
import tempfile
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

_DIR = tempfile.mkdtemp(prefix="sessmode_")
# T1581: this directory holds a REAL session store the moment auth._save() runs
# below, so leaving it behind makes this file a producer of exactly the thing
# T1581 exists to stop -- an abandoned store outside the sanctioned path. It is
# the sharpest possible example of the cause named in that ticket ("nothing says
# it must disappear, and nothing checks that it stayed"): the test PROVING the
# store is created 0600 was minting one abandoned store per run, 52 of them
# between 2026-09-06 and 2026-09-10. The tokens are fixtures, so nothing leaked
# -- but the same env-var route (SESSION_FILE pointing anywhere) is the third way
# a fifth store gets made, and this proves it is not theoretical.
# atexit, not try/finally: skip_import() exits before the body ever runs.
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
os.environ["SESSION_FILE"] = os.path.join(_DIR, ".sessions.json")

try:
    import auth
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_session_file_mode", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def mode(p):
    return oct(stat.S_IMODE(os.stat(p).st_mode))


F = auth._SESSION_FILE
ok("the test drives the module's real file, not a copy", F.startswith(_DIR), F)

auth.SESSIONS["tok-a"] = {"login": "a@example.org", "created": time.time(), "ttl": 3600, "view_as": None}
auth._save()
ok("a saved store exists", os.path.exists(F))
ok("...and it is 0600, not 0644", mode(F) == '0o600', mode(F))

# THE REGRESSION THIS EXISTS FOR. A later save must not hand the mode back: the
# store is replaced, not rewritten in place, so the new file's mode is whatever
# the temp file had. Setting it by hand on the store is undone by the next login.
os.chmod(F, 0o644)
ok("(setup) the store was put back to 0644", mode(F) == '0o644', mode(F))
auth.SESSIONS["tok-b"] = {"login": "c@example.org", "created": time.time(), "ttl": 3600, "view_as": None}
auth._save()
ok("the NEXT save restores 0600 -- a login cannot loosen it again", mode(F) == '0o600', mode(F))

# CONTROL: the point is the MODE, not the writing. The store must still hold what
# it held -- a guard that tightened permissions by dropping sessions would pass
# the check above and log everyone out.
data = auth._read_file() or {}
ok("CONTROL: both tokens survived the tightening (they are LIVE sessions --\n    an expired one is pruned on read and would test the wrong thing)",
   # T1787 P-16: the store keeps a DIGEST of each token, so look for either shape.
   all(t in data or auth.session_key(t) in data for t in ("tok-a", "tok-b")), sorted(data))

# No stray temp file may be left behind carrying the same tokens at 0644.
strays = [f for f in os.listdir(_DIR) if ".tmp" in f]
ok("no temp copy of the store is left lying around", strays == [], strays)

src = open(os.path.join(_ROOT, "auth.py"), encoding="utf-8").read()
i_chmod, i_replace = src.find("os.chmod(tmp"), src.find("os.replace(tmp")
ok("the mode is set on the TEMP file, before the replace (the only order that holds)",
   0 < i_chmod < i_replace, (i_chmod, i_replace))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
