#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_dev_stats_fallbacks: the /proc readers stay quiet for the environment
and speak up for a bug (T1026).

check_silent_except.py is the ratchet for "a broad except may not be silent",
but it cannot see the failure this test guards. Its rule is structural: a broad
handler whose body is neutral AND does not log. Merge the two handlers in each
reader back into one `except Exception: swallow(...); return None` and the gate
stays GREEN -- the body logs, so it is not silent -- while the behaviour
regresses in the other direction: on a host without cgroup v2 (or without /proc
at all) the environmental miss is permanent, and DevStatsPill polls every ~2 s,
so a reader that reports it would raise a GlitchTip issue and a journal line
several times a second, forever.

So the split is the contract, and it has two halves that must BOTH hold:
  * the failure a reader is built to expect -> quiet None ("unknown", which the
    pill renders as a dash, not as 0);
  * anything else, the refactor-ghost class -> swallow() and still None, so the
    panel survives but the bug is visible.

Pure stdlib. Monkeypatches builtins.open, so it never depends on this host
actually having /proc or a cgroup layout -- it runs the same on the server and on a
CI runner.

    python3 backend/scripts/test_dev_stats_fallbacks.py
"""
import builtins
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import backend.dev_stats as ds                                    # noqa: E402
from backend.observability.swallow import swallow_counts          # noqa: E402

FAILS = []
READERS = [("_rss_bytes", ds._rss_bytes), ("_cgroup_mem", ds._cgroup_mem),
           ("_cpu_percent", ds._cpu_percent), ("_host_mem", ds._host_mem)]


def check(label, got, want):
    if got != want:
        FAILS.append("%s: got %r, want %r" % (label, got, want))


def run_with(exc):
    """Call every reader with /proc reads raising `exc`; return
    {reader: (returned_value, swallow_calls_it_made)}."""
    real = builtins.open
    out = {}

    def boom(*a, **kw):
        if a and isinstance(a[0], str) and a[0].startswith(("/proc", "/sys/fs/cgroup")):
            raise exc
        return real(*a, **kw)

    builtins.open = boom
    try:
        for name, fn in READERS:
            before = swallow_counts().get("dev_stats." + name, 0)
            value = fn()
            after = swallow_counts().get("dev_stats." + name, 0)
            out[name] = (value, after - before)
    finally:
        builtins.open = real
    return out


# ── the environmental miss: no /proc, no cgroup fs -> unknown, and QUIET ────
for name, (value, reported) in run_with(OSError('no such file')).items():
    check("%s answers unknown when the file is missing" % name, value, None)
    check("%s does NOT report a missing file (2s poll would flood)" % name, reported, 0)

# A cgroup v1 line has no "::" -> IndexError, and a non-numeric memory.* value ->
# ValueError. Both are this host being laid out differently, not a bug.
for exc in (IndexError('no :: in the cgroup line'), ValueError('not a number')):
    value, reported = run_with(exc)["_cgroup_mem"]
    check("_cgroup_mem survives a foreign cgroup layout (%s)" % type(exc).__name__, value, None)
    check("_cgroup_mem stays quiet about it (%s)" % type(exc).__name__, reported, 0)

# ── anything else is the refactor-ghost class -> still None, but REPORTED ───
for exc in (AttributeError('ghost after a refactor'), TypeError('wrong shape'),
            NameError('vanished symbol')):
    for name, (value, reported) in run_with(exc).items():
        check("%s still answers unknown on %s" % (name, type(exc).__name__), value, None)
        check("%s REPORTS a %s" % (name, type(exc).__name__), reported, 1)

# ── the readers are still callable for real (no import-time damage) ─────────
# Values are not asserted: this may run where /proc does not exist. Only the
# contract "returns something or None, never raises" is.
for name, fn in READERS:
    try:
        fn()
    except Exception as e:                        # noqa: BLE001 -- the point of the check
        FAILS.append("%s raised %r instead of answering" % (name, e))

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_dev_stats_fallbacks: OK")
