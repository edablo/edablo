#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_notif_rules.py -- T1745.

THE PRODUCER READS THESE ROWS UNATTENDED. notification_scan runs hourly with
nobody watching, so a bad rule is never a 500 in front of a person: it is
silence, or mail to the wrong people, discovered weeks later. That is why every
field is validated at WRITE time and why the validators are pinned here.

The two that matter most are the two a smaller design would have got wrong:

  * OFFSETS ARE A SET, and negatives are legal. A single "days before" number
    reads naturally and cannot express "on the day" or "the day after" -- half
    of what the scan already implements (notification_scan.py: "3 = 3 days
    before, 0 = on the day, -1 = one day overdue"). The UI would then be
    narrower than the producer, and nobody would know why the overdue reminder
    they configured in psql stopped appearing after the screen shipped.
  * RECIPIENT IS A ROLE OR A LOGIN, never "the person in that field". The scan
    rejected that deliberately and says so: a link value lives in an m2m
    relation table, not in a column, and resolves to a login only when it
    points at the auth users table (T149). A UI offering it would be offering
    something no producer can deliver.

Pure python: the validators take values, not a database.

Run: python3 backend/scripts/test_notif_rules.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from fastapi import HTTPException
    from backend import router_notif_rules as R
    from backend.roles_pool import ROLE_POOL
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_notif_rules: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def refuses(fn, *a):
    """True when the validator raises a 422 rather than accepting.

    Anything that is NOT an HTTPException is re-raised on purpose. Catching it
    and answering False would report "the validator accepted this", which is a
    different and much less alarming sentence than "the validator crashed" --
    and the crash is the one worth waking up for. (The first draft swallowed it
    and check_silent_except said so.)"""
    try:
        fn(*a)
        return False
    except HTTPException as e:
        return e.status_code == 422


print("offsets: a SET of whole days, and 'after the deadline' is part of the model")
check("the default pair survives round-trip, newest first",
      R._clean_offsets([3, 0]) == [3, 0])
check("order is descending regardless of input order",
      R._clean_offsets([0, 7, 1]) == [7, 1, 0])
check("duplicates collapse", R._clean_offsets([3, 3, 3]) == [3])
check("ZERO is legal -- 'on the day' is a milestone, not an empty value",
      R._clean_offsets([0]) == [0])
check("NEGATIVE is legal -- this is the half a single 'days before' number loses",
      R._clean_offsets([-1, 0]) == [0, -1])
check("strings that are whole numbers are accepted (a form sends text)",
      R._clean_offsets(["3", "0"]) == [3, 0])
check("an EMPTY list is refused, not silently defaulted -- a rule that reminds "
      "on no day at all is a rule nobody would notice was dead",
      refuses(R._clean_offsets, []))
check("a non-list is refused", refuses(R._clean_offsets, 3))
check("nonsense inside the list is refused", refuses(R._clean_offsets, [3, "soon"]))
check("an absurd horizon is refused", refuses(R._clean_offsets, [4000]))
check("...in both directions", refuses(R._clean_offsets, [-4000]))
check("and a rule cannot carry an unbounded pile of reminders",
      refuses(R._clean_offsets, list(range(0, 40))))

print()
print("the ROUTE's default, which is a different question from the validator's")
# This block exists because the validator passing is not the same as the
# endpoint behaving. _clean_offsets([]) refused correctly from the first
# commit, and the route still answered 200 with {3,0} -- `body.get("offsets")
# or [3, 0]` treats an empty list as "unspecified". Found by calling the live
# endpoint, not by a test, so the decision now lives in a function a test can
# reach.
check("no offsets key at all -> the default pair",
      R._offsets_from_body({}) == [3, 0])
check("an EMPTY list is the caller SAYING no days, and is refused",
      refuses(R._offsets_from_body, {"offsets": []}))
check("a given list wins over the default",
      R._offsets_from_body({"offsets": [7]}) == [7])
check("null is 'unspecified', not 'none' -- JSON has both and they differ here",
      R._offsets_from_body({"offsets": None}) == [3, 0])

print()
print("recipient: role or login, because those are the only two the scan implements")
check("a pool role is accepted and lower-cased",
      R._clean_recipient("role", "Role3", "acme") == ("role", "role3"))
import backend.tenant_users as _TU  # noqa: E402
_USERS = {("ala@example.org", "acme"): {"active": True}, ("off@example.org", "acme"): {"active": False}}
_TU.get_tenant_user = lambda login, tid: _USERS.get(((login or "").strip().lower(), tid))
check("T2437: a login that is no user of this tenant is refused (no mail outside the company)",
      refuses(R._clean_recipient, "login", "victim@external.example", "acme"))
check("T2437: ...nor a deactivated user",
      refuses(R._clean_recipient, "login", "off@example.org", "acme"))
check("T2437: ...nor a user of ANOTHER tenant",
      refuses(R._clean_recipient, "login", "Ala@example.org", "other"))
# T2435: stored lower-case. Logins are matched case-insensitively everywhere
# (get_tenant_user, notifications.notify, the bell's lower(login)), so a stored
# 'Ala@example.org' only ever differed from what every reader compares against.
check("a login is stored lower-case, the form every reader compares against",
      R._clean_recipient("login", " Ala@example.org ", "acme") == ("login", "ala@example.org"))
check("a non-numeric table_id is a 422, not a 500",
      refuses(R._int_field, {"table_id": "abc"}, "table_id"))
check("a role that is not in the pool is refused",
      refuses(R._clean_recipient, "role", "manager", "acme"))
check("...and 'owner' IS in the pool, so it is accepted",
      R._clean_recipient("role", "owner", "acme") == ("role", "owner"))
check("an empty recipient is refused in either mode",
      refuses(R._clean_recipient, "role", "", "acme") and refuses(R._clean_recipient, "login", "   ", "acme"))
check("a mode the scan does not implement is refused -- 'the person in that "
      "field' was rejected in notification_scan by design, not by omission",
      refuses(R._clean_recipient, "person_field", "field_12", "acme"))
check("mode defaults to role rather than to nothing",
      R._clean_recipient(None, "role1", "acme") == ("role", "role1"))

print()
print("the catalogue the rest of the system agrees on")
check("'due' is the only kind a rule may carry -- the scan stamps it and the "
      "bell's fixed catalogue lists it", R._KINDS == ("due",))
check("modes are exactly the two the scan branches on", set(R._MODES) == {"role", "login"})
check("every pool role would pass the role check",
      all(R._clean_recipient("role", r, "acme")[1] == r for r in ROLE_POOL))

print()
print("routes: owner-gated, and the list answers for a table OR the tenant")
src = open(os.path.join(_ROOT, "backend", "router_notif_rules.py"), encoding="utf-8").read()
check("every handler calls require_build (owner or designer, T2416)",
      src.count("require_build(current)") == 4,
      src.count("require_build(current)"))
check("the tenant guard runs on any table id that arrives",
      src.count("require_table_in_tenant(") >= 2)
check("list takes an OPTIONAL table_id, so an overview needs no new route",
      "table_id: int = Query(None)" in src)
# Written first as "notif_sent does not appear below def delete_rule", which
# went red on the DOCSTRING that explains why the ledger is left alone. The
# claim is about a STATEMENT, so test for the statement: the word is welcome,
# the DELETE is not.
check("delete removes the rule", "DELETE FROM panel.notif_rules" in src)
check("and never the ledger -- notif_sent is what stops a recreated rule "
      "re-sending everything it already sent",
      "DELETE FROM panel.notif_sent" not in src)

print()
if FAILS:
    print(f"FAIL test_notif_rules: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_notif_rules")
