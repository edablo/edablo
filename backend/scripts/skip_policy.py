#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/skip_policy.py -- what a regression guard is allowed to skip.

T1343 (audit 2026-09-02 section 11). A dozen guards opened with

    try:
        from backend.X import Y
    except Exception as e:
        print("SKIP test_x: backend import unavailable (%s)" % e)
        sys.exit(0)

which is correct on a laptop with no psycopg2 and WRONG in CI, where every
backend dependency is installed two steps earlier in the same job. There the
only possible reading of a failed import is "somebody broke the module" -- and
the guard answered "nothing to see here", in green. A suite that cannot tell
"this environment lacks the module" from "this module is broken" reports the
same colour for both, which makes the second one invisible exactly where it
matters most.

TWO KINDS OF SKIP, and the distinction is the whole point:

  skip_import  -- the import chain did not load. Under EDABLO_STRICT_IMPORTS=1
                  this is a FAILURE, because the caller has asserted that the
                  environment is complete. Everywhere else it stays a skip.

  skip_env     -- no PostgreSQL, no tenant registry, no live host. This stays a
                  skip even under strict, because a runner honestly cannot
                  answer the question the guard would ask. Strict mode is a
                  claim about INSTALLED PACKAGES, not about infrastructure, and
                  conflating the two would just teach people to unset it.

Pure stdlib, imports nothing from backend: a guard has to be able to load THIS
before it knows whether it can load anything else.
"""

import os
import sys

ENV = "EDABLO_STRICT_IMPORTS"


def strict() -> bool:
    """True when the caller asserts a complete environment (CI sets this)."""
    return os.environ.get(ENV) == "1"


def ours(exc) -> bool:
    """True when this import failure is OUR code being broken rather than an
    absent third-party package.

    Two shapes, and neither can mean "this machine lacks a dependency":

      SyntaxError          -- a file in this repo does not parse. There is no
                              environment in which that is acceptable.
      ModuleNotFoundError  -- for a name under `backend`. The package sits in
                              the repo next to the test; if it cannot be found,
                              either the path setup is wrong or the module was
                              deleted.

    A missing psycopg2 or fastapi is the opposite: a real statement about the
    machine, and on a laptop a skip is the honest answer.

    Credit where due -- the peer session on T1342 found six guards going green
    over an unparseable backend and split them by CAUSE. The T1343 split was by
    ENVIRONMENT (strict in CI, lenient elsewhere), which says nothing on a
    laptop, where nobody sets the variable and a SyntaxError still read as
    "dependency missing". The two are complements, so both are here."""
    if isinstance(exc, SyntaxError):
        return True
    name = getattr(exc, "name", None)
    if isinstance(exc, ImportError) and isinstance(name, str):
        return name == "backend" or name.startswith("backend.")
    return False


def skip_import(test: str, exc) -> None:
    """The backend import chain is unavailable. Never returns.

    Prints one line in the shape the CI log scanner already reads (SKIP/FAIL
    followed by the test name), so nothing downstream needs to learn a new
    format."""
    if ours(exc):
        print("FAIL %s: this repository will not import (%s: %s) -- a %s is our "
              "own code, not a missing dependency, so it fails everywhere"
              % (test, type(exc).__name__, exc, type(exc).__name__))
        sys.exit(1)
    if strict():
        print("FAIL %s: backend import unavailable (%s) -- %s=1 says this "
              "environment has every dependency, so this is a broken module, "
              "not a missing one" % (test, exc, ENV))
        sys.exit(1)
    print("SKIP %s: backend import unavailable (%s)" % (test, exc))
    sys.exit(0)


def skip_env(test: str, reason: str) -> None:
    """The environment genuinely cannot answer this (no DB, no registry, no
    host). A skip under every setting, including strict. Never returns."""
    print("SKIP %s: %s" % (test, reason))
    sys.exit(0)
