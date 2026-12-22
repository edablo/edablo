#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_skip_policy.py -- T1343: the guard that guards the guards.

skip_policy exists so a regression suite can tell "this environment lacks the
module" from "somebody broke the module". If IT is wrong, every test that uses
it goes quiet in the same direction, and quiet is the failure mode the whole
ticket is about -- so this file runs the policy as a subprocess and reads the
exit code, rather than importing it and trusting a boolean.

The control that matters is the LAST one: with EDABLO_STRICT_IMPORTS=1 a broken
import must exit NON-ZERO. Before T1343 a dozen guards answered 0 to exactly
that question, in CI, where every dependency was installed two steps earlier.

Run: python3 backend/scripts/test_skip_policy.py   (pure stdlib, no network)
"""

import os
import subprocess
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

PASS = FAIL = 0


def chk(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


def run(body, strict):
    """Run a throwaway guard in a subprocess. Returns (exit code, output)."""
    env = dict(os.environ)
    env.pop("EDABLO_STRICT_IMPORTS", None)
    if strict:
        env["EDABLO_STRICT_IMPORTS"] = "1"
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False,
                                     dir=os.path.join(_ROOT, "backend", "scripts")) as fh:
        fh.write(body)
        path = fh.name
    try:
        p = subprocess.run([sys.executable, path], capture_output=True, text=True,
                           env=env, cwd=_ROOT, timeout=60)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    finally:
        os.unlink(path)


_HEAD = (
    "import os, sys\n"
    "_R = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))\n"
    "sys.path.insert(0, _R)\n"
    "from backend.scripts.skip_policy import skip_import, skip_env, strict\n"
)

# The environment split is probed with a THIRD-PARTY package, deliberately.
# It used to import `backend.this_module_does_not_exist`, and the follow-up rule
# below (ours()) reclassified that as OUR code, so the probe stopped measuring
# the thing its label claimed -- the test said so, in red, which is the whole
# reason a control run exists. A missing external package is the only shape for
# which "skip on a laptop, fail in CI" is the right answer.
BROKEN_IMPORT = _HEAD + (
    "try:\n"
    "    import a_third_party_package_nobody_installed\n"
    "except Exception as e:\n"
    "    skip_import('probe', e)\n"
    "print('REACHED THE BODY')\n"
)

ENV_SKIP = _HEAD + "skip_env('probe', 'no PostgreSQL here')\nprint('REACHED')\n"

GOOD_IMPORT = _HEAD + (
    "try:\n"
    "    from backend.scripts.skip_policy import ENV\n"
    "except Exception as e:\n"
    "    skip_import('probe', e)\n"
    "print('REACHED THE BODY')\n"
)

# ── a broken import: the whole point ─────────────────────────────────────────
rc, out = run(BROKEN_IMPORT, strict=False)
chk("without the variable, a missing third-party package SKIPS (exit 0)", rc == 0, rc)
chk("  and says SKIP", "SKIP probe" in out, out[:120])
chk("  and does not run the body", "REACHED THE BODY" not in out)

rc, out = run(BROKEN_IMPORT, strict=True)
chk("with EDABLO_STRICT_IMPORTS=1, a missing third-party package FAILS (exit 1)", rc == 1, rc)
chk("  and says FAIL", "FAIL probe" in out, out[:160])
chk("  and explains that the environment claims to be complete",
    "every dependency" in out, out[:200])
chk("  and still does not run the body", "REACHED THE BODY" not in out)

# ── an environmental skip stays a skip, strict or not ────────────────────────
# Strict mode asserts that PACKAGES are installed. It says nothing about a
# database, and pretending otherwise would push people to unset the variable --
# which would take the import check down with it.
for s in (False, True):
    rc, out = run(ENV_SKIP, strict=s)
    chk("an environmental skip stays a skip (strict=%s)" % s, rc == 0, rc)
    chk("  and never claims to have run (strict=%s)" % s, "REACHED" not in out)

# ── the control in the other direction ───────────────────────────────────────
# A guard whose import WORKS must reach its body under both settings; otherwise
# the two checks above would also pass with a policy that fails everything.
for s in (False, True):
    rc, out = run(GOOD_IMPORT, strict=s)
    chk("a working import runs the body (strict=%s)" % s,
        rc == 0 and "REACHED THE BODY" in out, (rc, out[:120]))

# ── OUR code broken: fails WITHOUT the variable too ──────────────────────────
# The T1343 split was by environment, so on a laptop -- where nobody sets the
# variable -- a SyntaxError in this repo still read as "dependency missing".
# Found by the peer session on T1342, which measured six guards going green over
# a backend that would not parse. These four checks are that hole closed.
SYNTAX_BROKEN = _HEAD + (
    "try:\n"
    "    raise SyntaxError('invalid syntax', ('backend/pdf_render.py', 12, 4, 'def ('))\n"
    "except Exception as e:\n"
    "    skip_import('probe', e)\n"
    "print('REACHED THE BODY')\n"
)
# ModuleNotFoundError naming a module under `backend` -- the package lives in
# this repo, so its absence is never a statement about the machine.
OURS_MISSING = _HEAD + (
    "try:\n"
    "    import backend.no_such_module_at_all\n"
    "except Exception as e:\n"
    "    skip_import('probe', e)\n"
    "print('REACHED THE BODY')\n"
)
# The control that keeps this from becoming "fail on everything": a genuinely
# EXTERNAL package is still a skip without the variable.
THIRD_PARTY_MISSING = _HEAD + (
    "try:\n"
    "    import a_package_that_is_not_installed_anywhere\n"
    "except Exception as e:\n"
    "    skip_import('probe', e)\n"
    "print('REACHED THE BODY')\n"
)

rc, out = run(SYNTAX_BROKEN, strict=False)
chk("a SyntaxError in our own file FAILS without the variable", rc == 1, (rc, out[:140]))
chk("  and says it is our code, not a missing dependency", "our own code" in out, out[:160])

rc, out = run(OURS_MISSING, strict=False)
chk("a missing backend.* module FAILS without the variable", rc == 1, (rc, out[:140]))

rc, out = run(THIRD_PARTY_MISSING, strict=False)
chk("a missing THIRD-PARTY package still skips without the variable", rc == 0, (rc, out[:140]))
rc, out = run(THIRD_PARTY_MISSING, strict=True)
chk("  and fails under the variable, as before", rc == 1, (rc, out[:140]))

# ── strict() reads the variable, and only the exact value ────────────────────
_probe = _HEAD + "print('strict=%s' % strict())\n"
rc, out = run(_probe, strict=True)
chk("strict() is True when the variable is 1", "strict=True" in out, out[:80])
rc, out = run(_probe, strict=False)
chk("strict() is False when it is unset", "strict=False" in out, out[:80])

print()
print("%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
