#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_collection_revision: a save built on a stale list is refused, not applied.

Guards T1025 S1. The merge (test_collection_merge.py) protects the KEYS inside an
item; it cannot protect the MEMBERSHIP of the list, because "my list has no fm_3"
reads identically whether the user just deleted fm_3 or never learned that
someone else did. Observed 2026-08-13 on northwind: a form deleted in one tab came
back when an older designer tab, still holding the pre-delete collection in its
state, autosaved on close. Last writer won with a snapshot minutes old.

So the envelope carries a revision. A client that read rev 7 says so when it
writes; if storage has moved to 8, the write is refused (409) instead of applied
blind. Each item also carries the revision at which its CONTENT last changed --
unused by S1, recorded by S1, and the thing S2 will use to prove two concurrent
saves touched different forms and let those through without asking.

The two compatibility directions are asserted below, because getting either
wrong is worse than the bug: refusing when staleness cannot be PROVEN would
block real work (a first save, a file written before this feature, a client that
sends no base), and that is not a trade worth making for a hypothetical.

Pure stdlib.

    python3 backend/scripts/test_collection_revision.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.recordlayout_schema import (   # noqa: E402
    collection_rev, is_stale_write, merge_record_forms, merge_record_layouts,
    normalize_record_forms, normalize_record_layouts,
    stamp_record_forms_rev, stamp_record_layouts_rev,
)

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append("%s: got %r, want %r" % (label, got, want))


def sec(sid='sec_root'):
    return {"id": sid, "body": {"kind": "composer", "grid": [], "widgets": {}}}


def form(fid, name, **extra):
    return dict({"formId": fid, "name": name, "sections": [sec()],
                 "headerGrid": [], "headerWidgets": {}}, **extra)


def save(stored, payload, table_id=873):
    """The server write path in the order the router runs it."""
    cfg = normalize_record_forms(merge_record_forms(payload, stored), table_id)
    return stamp_record_forms_rev(cfg, stored)


# ── the revision advances on every write ───────────────────────────────────
v1 = save({}, {"forms": [form("fm_a", "A"), form("fm_b", "B")]})
check("a first save starts at rev 1", v1["_rev"], 1)
check("collection_rev reads it back", collection_rev(v1), 1)

v2 = save(v1, {"forms": [form("fm_a", "A"), form("fm_b", "B renamed")]})
check("the next save advances the envelope", v2["_rev"], 2)

# ── item stamps record WHEN the content changed, not when it was rewritten ─
# The whole collection is rewritten on every save. If that made every item look
# freshly touched, S2 could never find two saves that do not collide.
check("the edited form carries the new stamp", v2["forms"][1]["_rev"], 2)
check("the untouched form keeps its old stamp", v2["forms"][0]["_rev"], 1)

v3 = save(v2, {"forms": [form("fm_a", "A"), form("fm_b", "B renamed"), form("fm_c", "C")]})
check("a new form is stamped with the current revision", v3["forms"][2]["_rev"], 3)
check("...and the other two keep theirs", [f["_rev"] for f in v3["forms"][:2]], [1, 2])

# A rewrite that changes nothing at all still advances the envelope (the write
# happened) but moves no item stamp.
v4 = save(v3, {"forms": [form("fm_a", "A"), form("fm_b", "B renamed"), form("fm_c", "C")]})
check("a no-op save advances the envelope", v4["_rev"], 4)
check("...and touches no item stamp", [f["_rev"] for f in v4["forms"]], [1, 2, 3])

# ── the refusal: the 2026-08-13 incident ───────────────────────────────────
# Tab A read rev 2. Tab B then deleted fm_c (rev 3). Tab A closes and autosaves
# its old list, which still contains fm_c.
after_delete = save(v3, {"forms": [form("fm_a", "A"), form("fm_b", "B renamed")]})
check("the delete landed", [f["formId"] for f in after_delete["forms"]], ["fm_a", "fm_b"])
check("a stale base is refused", is_stale_write(after_delete, 2), True)
check("the current base is accepted", is_stale_write(after_delete, after_delete["_rev"]), False)

# And that refusal is the ONLY thing standing between the incident and a
# resurrection -- without it the stale list writes fm_c straight back.
resurrected = save(after_delete, {"forms": [form("fm_a", "A"), form("fm_b", "B renamed"), form("fm_c", "C")]})
check("...because applying the stale list DOES bring the form back",
      [f["formId"] for f in resurrected["forms"]], ["fm_a", "fm_b", "fm_c"])

# ── never refuse on a maybe ────────────────────────────────────────────────
check("no base sent -> allowed (pre-S1 client)", is_stale_write(v3, None), False)
check("nothing stored yet -> allowed (first save)", is_stale_write({}, 5), False)
check("a file from before this feature -> allowed", is_stale_write({"forms": []}, 5), False)
check("a non-int revision on disk counts as missing", is_stale_write({"_rev": "3"}, 5), False)
check("a bool is not a revision", is_stale_write({"_rev": True}, 5), False)
check("a negative revision counts as missing", is_stale_write({"_rev": -2}, 5), False)
check("a non-int base counts as missing", is_stale_write(v3, "3"), False)
check("rev 0 stored, base 0 -> not stale", is_stale_write({"_rev": 0}, 0), False)
check("rev 0 stored, base 1 -> stale", is_stale_write({"_rev": 0}, 1), True)

# ── the stamp does not disturb what the earlier tickets settled ────────────
# Retirement still fires (T922 / T930) and un-modelled keys still survive, with
# the revision riding along beside them.
stored = {"_rev": 1, "forms": [dict(form("fm_a", "A", submitLabel="Send it",
                                          visibleTo=["role3"], ownerOnly=True, default=True),
                                    _rev=1)]}
out = save(stored, {"forms": [form("fm_a", "A")]})
check("an un-modelled key still survives a save", out["forms"][0].get("submitLabel"), "Send it")
check("visibleTo is still retired", "visibleTo" in out["forms"][0], False)
check("ownerOnly is still retired", "ownerOnly" in out["forms"][0], False)
check("default is still retired", "default" in out["forms"][0], False)
# The item DID change (three keys were dropped), so it earns the new stamp.
check("a retirement counts as a content change", out["forms"][0]["_rev"], 2)

# ── neither argument is mutated ────────────────────────────────────────────
payload = {"forms": [form("fm_a", "A")]}
save(v3, payload)
check("the payload item gains no stamp", "_rev" in payload["forms"][0], False)
check("the stored envelope keeps its revision", v3["_rev"], 3)

# ── the layout twin runs on the same helpers ──────────────────────────────
lay = {"layoutId": "rl_1", "name": "L", "sections": [sec()], "headerGrid": [], "headerWidgets": {}}
l1 = stamp_record_layouts_rev(
    normalize_record_layouts(merge_record_layouts({"layouts": [lay]}, {}), 861), {})
check("layouts start at rev 1", l1["_rev"], 1)
check("layout items are stamped", l1["layouts"][0]["_rev"], 1)
check("a stale layout write is refused too", is_stale_write(l1, 0), True)

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_collection_revision: OK")
