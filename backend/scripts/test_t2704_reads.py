#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2704 -- Host names are read strictly; record history reads a bounded amount.
    python3 backend/scripts/test_t2704_reads.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from backend import row_history as RH
    from backend import tenant_context as TC
except ImportError as e:
    skip_import("test_t2704_reads", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


TC.is_single = lambda: False
TC.any_tenants = lambda: True
root = TC._ROOT_DOMAIN
for ok in ("localhost:8083", "127.0.0.1", "[::1]:8083", "[fe80::1%eth0]", "www." + root, root + ".", "other-name.test"):
    check("known: %s" % ok, TC.is_known_host(ok))
for bad in ("[x]." + root, "[x." + root, "x." + root + "]", "a b." + root):
    check("refused: %s" % bad, TC.is_known_host(bad), False)
check("an IPv6 address keeps its name", TC.host_name("[::1]:8083"), "::1")


class Cur:
    def execute(self, sql, params):
        self.sql, self.params = sql, params

    def fetchall(self):
        return []


cur = Cur()
RH.read_row_history(cur, 1, 2)
check("the history query has a byte bound", (cur.params[-1], "upto - size <" in cur.sql), (RH.MAX_BYTES, True))

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
