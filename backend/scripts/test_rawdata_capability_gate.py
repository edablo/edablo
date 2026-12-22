#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_rawdata_capability_gate.py -- who may reach Raw Data (T1151).

the maintainer, 2026-08-26: "designer powinien miec dostep do raw data (do workspace) tak
samo jak owner. Musi wiedziec co sie dzieje i co skad pochodzi." So the two Raw
Data gates track the `designer` CAPABILITY, not business roles.

The bug this pins was not a missing feature, it was a LIE that survived two
months of review: hooks/useRawAccess.js said Raw Data "tracks the designer
capability" and that "the server enforces the same", while tenant_settings kept
gating on the pre-capability role lists. Nothing failed loudly -- a non-owner
designer got the page rendered and a wall of 403s. A comment cannot be tested;
this is the assertion that replaces it.

Also pinned: what did NOT move. Users / Roles / API access / Recovery stay
owner-only, because the first two grant capabilities (a designer could grant
themselves anything) and the third mints a Baserow token that bypasses the
panel's field permissions entirely.

T1568 (the maintainer, 2026-09-07) removed the legacy role lists that T1151 had left in
the OR as a migration cushion, so the cases that pinned "a listed business role
still gets in, additively" are gone with them -- and are replaced below by the
assertion that the branch cannot come back by accident. What did NOT change is
the case that matters most: a plain business role is still refused.

Pure stdlib, no DB, and no stubbing needed any more -- the two gates read the
user's capability and nothing off disk.
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import tenant_settings as TS  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print(f"FAIL  {label}  got {got!r} want {want!r}")


def user(role="role1", **caps):
    return {"tenant_id": "t", "user": {"role": role, **caps}}


OWNER = user("owner")
DESIGNER = user("role1", designer=True)
DEVELOPER = user("role1", developer=True)          # developer => designer
PLAIN = user("role1")
OWNER_DESIGNER = user("owner", designer=True)

CASES = [
    ("owner",                       OWNER,          True),
    ("designer (not owner)",        DESIGNER,       True),
    ("developer (implies designer)", DEVELOPER,     True),
    ("owner who is also designer",  OWNER_DESIGNER, True),
    # The audience the maintainer excluded: a plain business role. This is the assertion
    # that must never flip -- widening to the capability must not widen to roles.
    ("plain business role",         PLAIN,          False),
]

print("== can_browse_raw / can_edit_schema ==")
for label, cur, want in CASES:
    chk(f"browse: {label}", TS.can_browse_raw(cur), want)
    chk(f"edit:   {label}", TS.can_edit_schema(cur), want)

# T1568: the grant-list branch is gone -- writer, reader and keys alike. Three
# assertions, because each fails for a different reason. The first two catch a
# revival by name; the third catches the one that would NOT show up by name, a
# gate that starts consulting the tenant's settings file again. That last one is
# the behaviour the ticket is actually about: a hand-edited settings.json was the
# only way left to set these lists, and it must no longer widen anything. Grep on
# the key names alone would not do -- the module header still names them, on
# purpose, so the next reader learns what was removed and why.
print("\n== T1568: the grant-list branch stays gone ==")
for name in ("save_tenant_settings", "load_tenant_settings"):
    chk(f"tenant_settings exposes no {name}", hasattr(TS, name), False)
for fn in (TS.can_browse_raw, TS.can_edit_schema):
    body = inspect.getsource(fn).split('"""')[-1]      # everything after the docstring
    chk(f"{fn.__name__}: body reads no settings file",
        any(tok in body for tok in ("_read_raw", "settings")), False)

# ── what stays owner-only ────────────────────────────────────────────────
# Structural, not behavioural: these routers must keep calling the owner gate.
# If a later ticket widens one of them, this fails and the widening becomes a
# decision someone made on purpose instead of a diff nobody read.
print("\n== owner-only surfaces did NOT move ==")
BE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for mod, why in (("router_provision.py", "Users / Roles -- grants capabilities"),
                 ("router_tokens.py", "API access -- mints an owner-equivalent Baserow token"),
                 ("router_recovery.py", "Recovery -- writes rows back to live")):
    src = open(os.path.join(BE, mod), encoding="utf-8").read()
    # The real gate shape in all three: `effective_role(current) != "owner"`,
    # reached directly or through a local _require_owner -- since T1347 the
    # shared permissions_common.require_owner(current) (same comparison, one
    # body). Counting the CALL (not the word "owner") keeps this from passing
    # on a prose mention alone.
    gates = src.count('effective_role(current) != "owner"') + len(
        [l for l in src.splitlines() if 'require_owner(current)' in l and 'import' not in l and not l.strip().startswith('#')])
    chk(f"{mod} still owner-gated ({why})", gates > 0, True)

# ...and Raw Data no longer is.
for mod in ("router_rawdata.py", "router_rawdata_fields.py", "router_rawdata_views.py"):
    src = open(os.path.join(BE, mod), encoding="utf-8").read()
    calls = [l for l in src.split("\n")
             if "_require_owner(" in l and "import" not in l and not l.strip().startswith("#")]
    chk(f"{mod}: no owner gate left inside Raw Data", calls, [])

# ── S2: the rest of the Workspace group ─────────────────────────────────
# Same decision, wider surface: Snapshots / Automations / Webhooks join Raw Data
# on the designer capability, while Users / Roles / API access / Recovery do not.
print("\n== can_admin_workspace: the Workspace group gate ==")
from backend.permissions import can_admin_workspace  # noqa: E402

for label, cur, want in CASES:
    chk(f"workspace: {label}", can_admin_workspace(cur), want)

print("\n== the three routers moved onto it, and kept no owner comparison ==")
for mod, surface in (("router_snapshot.py", "Snapshots"),
                     ("router_automations.py", "Automations"),
                     ("router_rawwebhooks.py", "Webhooks")):
    src = open(os.path.join(BE, mod), encoding="utf-8").read()
    calls = src.count("_require_workspace(current)")
    chk(f"{surface}: endpoints gate on _require_workspace", calls > 0, True)
    # A leftover `effective_role(current) != "owner"` would mean one endpoint
    # stayed behind while its neighbours moved -- the drift this ticket is about.
    chk(f"{surface}: no owner comparison left",
        src.count('effective_role(current) != "owner"'), 0)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
