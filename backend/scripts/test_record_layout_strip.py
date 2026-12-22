# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_record_layout_strip.py -- T1141 S9.
#
# strip_record_layouts_for_role removes what a caller may not see BEFORE the
# payload leaves the server. Every failure mode here is silent and points the
# same way -- a strip that stops stripping returns a payload that renders
# correctly, because the browser still tidies the view. The tests therefore
# assert on the PAYLOAD, never on what would be drawn.
#
# ROLES ARE OPAQUE SLOTS (KL-318): role1..role20, never labels. A test written
# with semantic names resolves to the empty role set, which is disjoint from
# every allowlist, so each "is stripped" case would pass with the strip deleted.
# Hence the guard assertion first.
#
# Run: python3 backend/scripts/test_record_layout_strip.py   (from the repo root)
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import permissions as P   # noqa: E402

TECH = "role1"
OFFICE = "role2"

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


def user(*roles):
    return {"tenant_id": "t_test", "user": {"roles": list(roles)}}


def cfg():
    """Two sections. `sec_open` is visible to all and holds one open widget plus
    one restricted to OFFICE. `sec_shut` is restricted to OFFICE entirely."""
    return {
        "layouts": [{
            "layoutId": "rl_a",
            "sections": [
                {"id": "sec_open", "header": {"title": "Open"},
                 "body": {"widgets": {"w_open": {"type": "text", "config": {}},
                                      "w_office": {"type": "text", "config": {"visibleTo": [OFFICE]}}},
                          "grid": [{"i": "w_open", "x": 0, "y": 0},
                                   {"i": "w_office", "x": 0, "y": 2}]}},
                {"id": "sec_shut", "header": {"title": "Shut", "visibleTo": [OFFICE]},
                 "body": {"widgets": {"w_inside": {"type": "text", "config": {}}},
                          "grid": [{"i": "w_inside", "x": 0, "y": 0}]}},
            ],
            "headerWidgets": {"hw_office": {"type": "text", "config": {"ownerOnly": True}}},
            "headerGrid": [{"i": "hw_office", "x": 0, "y": 0}],
        }]
    }


def sections(out):
    return [s["id"] for s in out["layouts"][0]["sections"]]


def widgets(out, sec_id):
    for s in out["layouts"][0]["sections"]:
        if s["id"] == sec_id:
            return sorted(s["body"]["widgets"].keys())
    return None


def grid_ids(out, sec_id):
    for s in out["layouts"][0]["sections"]:
        if s["id"] == sec_id:
            return sorted(g["i"] for g in s["body"]["grid"])
    return None


print("T1141 S9 -- strip_record_layouts_for_role")

# 0. Keeps the rest of the file honest.
check("test roles are real pool slots", P.coerce_roles([TECH, OFFICE]), {TECH, OFFICE})

# 1. A role that fails the section allowlist loses the section WHOLE, and the
#    widget inside it goes with it -- that is the maintainer's rule (2026-08-23): the
#    parent wins, and a widget in a section you cannot see is not yours to see.
out = P.strip_record_layouts_for_role(cfg(), user(TECH))
check("section restricted to another role is gone", sections(out), ["sec_open"])

# 2. Inside a section it CAN see, the caller still loses the widgets it cannot.
check("restricted widget inside a visible section is gone",
      widgets(out, "sec_open"), ["w_open"])

# 3. THE HALF THAT IS EASY TO FORGET: the grid entry goes too. A widget removed
#    from `widgets` while its grid entry survives leaves a sized hole, which
#    reads as a broken layout rather than a hidden one.
check("grid entry for the stripped widget is gone too",
      grid_ids(out, "sec_open"), ["w_open"])

# 4. Flat zones are covered, not just sections. ownerOnly on a header-bar widget
#    shuts out every non-owner.
check("ownerOnly header widget is gone",
      sorted(out["layouts"][0]["headerWidgets"].keys()), [])
check("its headerGrid entry is gone",
      out["layouts"][0]["headerGrid"], [])

# 5. The role that IS listed keeps everything.
out_o = P.strip_record_layouts_for_role(cfg(), user(OFFICE))
check("listed role keeps both sections", sections(out_o), ["sec_open", "sec_shut"])
check("listed role keeps the restricted widget",
      widgets(out_o, "sec_open"), ["w_office", "w_open"])

# 6. Owner bypasses, and gets the SAME object back rather than a copy -- the
#    fast path exists precisely so the common case does no deep copy.
src = cfg()
out_owner = P.strip_record_layouts_for_role(src, user("owner"))
check("owner sees everything", sections(out_owner), ["sec_open", "sec_shut"])
check("owner path does not copy", out_owner is src, True)

# 7. NO MUTATION of the caller's config. The normalized cfg may be held by
#    someone else; a strip that edited it in place would hand the next reader a
#    payload already cut down to a previous caller's roles -- which is the shape
#    of a cache poisoning bug and would leak the OTHER way around.
src = cfg()
before = copy.deepcopy(src)
P.strip_record_layouts_for_role(src, user(TECH))
check("input config is untouched", src, before)

# 8. Nothing to strip == unchanged content (a layout with no allowlists anywhere
#    must survive intact, or every tenant that never used roles loses nothing
#    but pays a copy for it).
plain = {"layouts": [{"layoutId": "rl_b", "sections": [
    {"id": "s1", "header": {"title": "T"},
     "body": {"widgets": {"w": {"type": "text", "config": {}}}, "grid": [{"i": "w"}]}}]}]}
check("layout without allowlists is unchanged",
      P.strip_record_layouts_for_role(plain, user(TECH)), plain)

# 9. Junk in, no crash. A malformed payload must not 500 the record modal.
check("non-dict cfg passes through", P.strip_record_layouts_for_role(None, user(TECH)), None)
check("sections not a list is tolerated",
      P.strip_record_layouts_for_role({"layouts": [{"sections": "nope"}]}, user(TECH)),
      {"layouts": [{"sections": "nope"}]})

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - %s" % f)
    sys.exit(1)
print("all passed")
