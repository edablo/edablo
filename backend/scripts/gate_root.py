#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""gate_root.py -- one place where a gate learns, and says, WHICH TREE it read.

T1561. Measured 2026-09-06 by running every gate and looking at its own output:
four tools named the tree they worked on, twelve did not. A gate that says
"OK (601 files)" without naming the root is the same green as a gate that read
somebody else's checkout -- which is how KL-701 happened, and KL-704 after it.

Two functions, deliberately small:

  root_from_argv(default)  consumes an optional `--root <path>` from sys.argv
                           (so a gate that takes positional file arguments keeps
                           taking them) and returns an ABSOLUTE path. Without
                           the flag it returns the caller's default, which is
                           normally derived from __file__ -- i.e. the tree the
                           SCRIPT lives in, not the one the caller is standing
                           in. That default is exactly the trap; naming it out
                           loud is what makes it visible.

  tag(root)                the suffix every gate appends to its verdict.

Why a module and not two lines copied twelve times: twelve copies of a rule is
how the rule drifts (INSTRUKCJA, "no duplication"). Also, one place means the
wording can change once -- and the wording is the point, not the mechanism.
"""
import os
import sys


def root_from_argv(default, argv=None):
    """Pop `--root <path>` out of argv; return an absolute root."""
    argv = sys.argv if argv is None else argv
    root = str(default)
    while "--root" in argv:
        i = argv.index("--root")
        if i + 1 < len(argv):
            root = argv[i + 1]
            del argv[i:i + 2]
        else:                       # `--root` with nothing after it is a caller
            del argv[i]             # error, not a silent fallback to the default
            print("gate_root: --root given with no path", file=sys.stderr)
            sys.exit(2)
    return os.path.abspath(os.path.expanduser(root))


def tag(root):
    """The bit a gate appends to its own verdict line."""
    return " [tree %s]" % os.path.abspath(root)


def nothing_to_check(gate, root, what, *hints):
    """T1669/T1674: the refusal a gate owes a root it could not read. Returns 2.

    A gate that finds nothing and exits 0 says OK about a tree it never searched,
    and the caller cannot tell that from a clean pass -- `check_context_size` even
    printed a COUNT it had not earned ("OK (2 context file(s))" on an empty tree,
    the 2 being the length of a hard-coded list of names). Measured across the 47
    gates in this repo: nine more behave the same way, and all nine are already
    wired into CI, three of them into `edablo-worktree push` as well. In CI the
    root is right, so none of it hurts on a good day -- it hurts precisely when
    something is wrong (a bad --root, a shallow clone, an unfetched worktree), i.e.
    the gate goes quiet in the only situation where it was needed.

    Here rather than copied into each gate because ten hand-rolled prints of the
    same three lines is how the wording drifts -- and the wording is the point.
    The SENTENCES stay per gate (each names its own domain); only the shape is
    shared. stderr, not stdout: this is not a verdict, it is a refusal to give one.

    rc=2, matching `check_endpoint_calls` after T1668 and the 33 gates that already
    refuse this way -- `run_gate` reads 2 as "this gate could not answer", which is
    a different sentence from "this gate answered no".
    """
    print("%s: %s under %s -- NOTHING CHECKED."
          % (gate, what, os.path.abspath(root)), file=sys.stderr)
    for h in hints:
        print("    " + h, file=sys.stderr)
    return 2
