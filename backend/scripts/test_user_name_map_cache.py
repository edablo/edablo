#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1455: the CreatedBy/LastModifiedBy name map is fetched once a minute, not
# once per data request.
#
# `SELECT ... FROM auth_user` ran on EVERY read -- per widget, per SSE event,
# per poll -- for an answer that changes only when someone is renamed or added.
# The query is cheap; multiplying it by every read in the system was the cost.
#
# The control at the bottom is the one that matters most: the audit warned
# against the "obvious" version of this fix -- skipping the map when no
# CreatedBy/LastModifiedBy column was REQUESTED. That would be wrong, because
# `_lmb` (who touched the row last) rides on every row regardless of `fields=`
# narrowing, so the shortcut would blank the change-flash avatar rather than
# save work. This test fails if someone later adds that condition.
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend import router_baserow as RB   # noqa: E402

FAILS = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("  " + str(detail) if not cond else ""))
    if not cond:
        FAILS.append(label)


class Cur:
    def __init__(self, rows):
        self.rows = rows
        self.queries = 0

    def execute(self, q, *a):
        self.queries += 1
        self.last = q

    def fetchall(self):
        return self.rows


def reset():
    RB._user_map_cache = RB.ScopedTTLCache("user names", RB._USER_MAP_TTL, maxsize=64)


RB.tenant_app_ids = lambda t: [10]   # T2428 p5: the map is per tenant now (its workspaces' people only)


ROWS = [(1, "Ada", "Lovelace", "ada@example.org"),
        (2, "", "", "only-email@example.org"),
        (3, "  Grace  ", "  Hopper ", "gh@example.org")]

reset()
cur = Cur(ROWS)
first = RB._user_name_map(cur, 't')
check("the first call queries auth_user", cur.queries == 1)
check("a full name wins over the email", first[1] == "Ada Lovelace")
check("no name falls back to the email", first[2] == "only-email@example.org")
check("the joined name is stripped at both ends",
      first[3] == first[3].strip() and first[3].startswith("Grace") and first[3].endswith("Hopper"),
      repr(first[3]))

second = RB._user_name_map(cur, 't')
check("a second call inside the TTL does NOT query again", cur.queries == 1)
check("and returns the same map", second == first)

# Expiry: rewind the stamp rather than sleeping 60 s.
RB._user_map_cache.pop('t')   # what an expired entry amounts to
cur.rows = [(1, "Ada", "Byron", "ada@example.org")]      # she married between requests
third = RB._user_name_map(cur, 't')
check("past the TTL it queries again", cur.queries == 2)
check("and a rename is picked up on that fetch", third[1] == "Ada Byron", third)

# An empty user table must not be cached as "nothing to see" forever: the
# falsy-map guard means it re-queries rather than pinning an empty answer.
reset()
empty = Cur([])
RB._user_name_map(empty, 't')
RB._user_name_map(empty, 't')
check("an empty result is not pinned by the cache", empty.queries == 2,
      "an empty map should be retried, not cached")

# --- CONTROL: the fix the audit warned against ------------------------------
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "router_baserow.py"),
           encoding="utf-8").read()
call = [ln for ln in src.split("\n")
        if "_user_name_map(cur" in ln and not ln.lstrip().startswith("def ")]
check("the map is fetched unconditionally at the call site", len(call) == 1, call)
check("it is NOT gated on which columns were requested",
      not re.search(r"if .*(requested|created_by|last_modified).*:\s*$", call[0] if call else ""),
      call[0] if call else "")
check("_lmb still rides on every row (the reason for that)", '"_lmb"' in src or "'_lmb'" in src)

print()
if FAILS:
    print("%d FAILED:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all T1455 user-map cache assertions passed")
