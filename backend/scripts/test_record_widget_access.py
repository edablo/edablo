# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_record_widget_access.py -- T1141 S7.
#
# is_record_widget_accessible is the record-layout twin of is_widget_accessible.
# The cases below pin the four properties that are easy to regress and hard to
# notice, because every one of them fails SILENTLY in the permissive direction:
# a gate that stops denying looks exactly like a gate that was never called.
#
# ROLES ARE OPAQUE SLOTS (T65): the allowlists key on role1..role20, never on a
# label. coerce_roles CLAMPS to the pool, so a test written with 'technician' /
# 'office' resolves to the EMPTY role set -- and an empty set is disjoint from
# every allowlist, which makes half these cases pass for the wrong reason (they
# deny because the caller has no roles at all, not because the gate works).
# On this tenant the seed maps role1=Technician, role2=Office.
#
# Run: python3 backend/scripts/test_record_widget_access.py   (from the repo root)
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import permissions as P   # noqa: E402

TECH = "role1"    # labelled "Technician" on the seed tenant
OFFICE = "role2"  # labelled "Office"

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


def user(*roles):
    return {"tenant_id": "t_test", "user": {"roles": list(roles)}}


def layout(widget_perms=None, section_perms=None, layout_id="rl_a", wid="w1"):
    """One record layout holding widget `wid` inside a section."""
    widget = {"type": "linked", "config": dict(widget_perms or {})}
    header = {"title": "S"}
    header.update(section_perms or {})
    return {"layoutId": layout_id, "name": layout_id,
            "sections": [{"id": "sec_1", "header": header,
                          "body": {"widgets": {wid: widget}}}]}


def with_layouts(layouts, fn):
    """Point record_layouts_dir at a temp tree holding these layouts for table 1."""
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "live"), exist_ok=True)
        with open(os.path.join(tmp, "live", "1.json"), "w", encoding="utf-8") as f:
            json.dump({"tableId": 1, "layouts": layouts}, f)

        import backend.tenant_paths as TP
        orig = TP.record_layouts_dir

        def fake(tenant_id=None, namespace=None):
            return os.path.join(tmp, "live")

        TP.record_layouts_dir = fake
        try:
            return fn()
        finally:
            TP.record_layouts_dir = orig


def call(u, **kw):
    kw.setdefault("table_id", 1)
    kw.setdefault("record_widget_id", "w1")
    return P.is_record_widget_accessible(u, **kw)


print("T1141 S7 -- is_record_widget_accessible")

# 0. The guard that keeps the rest of this file honest: these role ids must
#    actually survive coerce_roles, or every "deny" below is vacuous.
check("test roles are real pool slots", P.coerce_roles([TECH, OFFICE]), {TECH, OFFICE})

# 1. No context at all -> allow. Parity with is_widget_accessible's fail-open:
#    an unanswerable question is not a restriction.
check("no recordWidgetId -> allow",
      P.is_record_widget_accessible(user(TECH), table_id=1), True)
check("no tableId -> allow",
      P.is_record_widget_accessible(user(TECH), record_widget_id="w1"), True)

# 2. The widget's OWN allowlist denies.
with_layouts([layout(widget_perms={"visibleTo": [OFFICE]})], lambda: (
    check("widget visibleTo excludes role -> deny", call(user(TECH)), False),
    check("widget visibleTo includes role -> allow", call(user(OFFICE)), True),
    check("owner bypasses everything", call(user("owner")), True),
))

# 3. THE POINT OF THE TICKET: the section denies even though the widget admits.
#    the maintainer, 2026-08-23: "jak produkcja nie widzi sekcji to nawet jak produkcja
#    jest zaznaczona na widgecie to i tak go nie widzi".
with_layouts([layout(widget_perms={"visibleTo": [TECH]},
                     section_perms={"visibleTo": [OFFICE]})], lambda: (
    check("section denies while widget admits -> deny", call(user(TECH)), False),
    check("both admit -> allow", call(user(OFFICE, TECH)), True),
))

# 4. ownerOnly on the section shuts out every non-owner.
with_layouts([layout(section_perms={"ownerOnly": True})], lambda: (
    check("section ownerOnly -> deny non-owner", call(user(OFFICE)), False),
    check("section ownerOnly -> allow owner", call(user("owner")), True),
))

# 5. T937 scope. Two layouts carry the SAME widget id (pre-T936 twins) and only
#    one restricts. With no layoutId named, the NARROWING direction must win --
#    "first hit wins" would let the permissive twin answer for a request that
#    named neither, which is the fail-open bug T937 fixed elsewhere.
twins = [layout(layout_id="rl_open"),
         layout(widget_perms={"visibleTo": [OFFICE]}, layout_id="rl_shut")]
with_layouts(twins, lambda: (
    check("twins, none named -> any denial denies", call(user(TECH)), False),
    check("twins, permissive one named -> allow",
          call(user(TECH), layout_id="rl_open"), True),
    check("twins, restrictive one named -> deny",
          call(user(TECH), layout_id="rl_shut"), False),
))

# 6. An unknown layoutId resolves to NOTHING, never to a stand-in (T937), and a
#    widget id present in no layout leaves the gate with nothing to say.
with_layouts([layout(widget_perms={"visibleTo": [OFFICE]})], lambda: (
    check("unknown layoutId -> no layout in scope -> allow",
          call(user(TECH), layout_id="rl_gone"), True),
    check("unknown widget id -> allow",
          call(user(TECH), record_widget_id="w_nope"), True),
))

# 7. A missing layouts file must not deny (fail-open), or every tenant without
#    record layouts would lose its linked widgets.
check("missing layouts file -> allow",
      P.is_record_widget_accessible(user(TECH), table_id=999999,
                                    record_widget_id="w1"), True)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - %s" % f)
    sys.exit(1)
print("all passed")
