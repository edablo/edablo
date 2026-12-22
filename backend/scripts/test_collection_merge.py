#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_collection_merge: a whole-collection PUT may not drop keys it never sent.

Guards the fix from T1025. The bug it locks down: PUT /api/record-forms/{id} and
its layout twin take the WHOLE collection and overwrite the file, while no client
models every stored key -- RecordLayoutsPanel builds an item from
id / name / sections / headerGrid / headerWidgets and nothing else. So a key the
panel never loaded (submitLabel today, the next schema addition tomorrow) is
absent from the payload, the server reads absent as deleted, and the key
disappears from every OTHER item in the collection on a save the user made
somewhere else entirely. Same class as T882 (a key omitted from a request body
vanishing silently), at collection scale.

The fix layers the payload onto the STORED item with the same id, so only keys
the client never mentioned survive from storage. Two things it deliberately does
NOT do, both asserted below: it does not merge nested bodies (a deleted section
must stay deleted) and it does not merge ITEM MEMBERSHIP (a deleted form must
stay deleted -- the stale-client case needs a version check, not a merge).

ORDER IS THE OTHER HALF OF THE FIX. The normalizer is what RETIRES dead keys
(visibleTo / ownerOnly, T922; default, T930) and it can only retire what it sees.
Merge -> normalize drops them as designed. Normalize -> merge would drop them
from the payload and then restore them from storage, quietly undoing both
tickets, which is exactly the trap the 2026-08-13 session fell into from the
other side (it read that retirement working as data loss). Hence the retirement
assertions here: they fail the moment someone reverses the two calls.

Pure stdlib: no registry, no DB, no tenant data root, runs anywhere.

    python3 backend/scripts/test_collection_merge.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.atomic_json import read_json_or_empty, write_json_atomic   # noqa: E402
from backend.recordlayout_schema import (   # noqa: E402
    merge_record_forms, merge_record_layouts,
    normalize_record_forms, normalize_record_layouts,
)

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append("%s: got %r, want %r" % (label, got, want))


def sec(sid='sec_root'):
    return {"id": sid, "body": {"kind": "composer", "grid": [], "widgets": {}}}


def modelled(fid, name, sections=None):
    """Exactly what RecordLayoutsPanel puts in the payload for one form -- the
    five keys its client model carries, and not one more."""
    return {"formId": fid, "name": name, "sections": sections or [sec()],
            "headerGrid": [], "headerWidgets": {}}


def save_forms(stored, payload, table_id=873):
    """The server write path in the order the routers run it."""
    return normalize_record_forms(merge_record_forms(payload, stored), table_id)


# ── the casualty: a stored key the payload does not model ──────────────────
# fm_a is not touched by the user at all; the save is about fm_b.
stored = {"_v": 1, "tableId": 873, "forms": [
    dict(modelled("fm_a", "A"), submitLabel="Send it", futureKey={"keep": True}),
    modelled("fm_b", "B"),
]}
out = save_forms(stored, {"forms": [modelled("fm_a", "A"), modelled("fm_b", "B renamed")]})
a, b = out["forms"][0], out["forms"][1]

check("un-modelled key survives on an untouched form", a.get("submitLabel"), "Send it")
check("a key the schema has not grown yet survives too", a.get("futureKey"), {"keep": True})
check("the edit the user actually made lands", b.get("name"), "B renamed")
check("collection size unchanged", len(out["forms"]), 2)

# ── incoming always wins, including when it clears ─────────────────────────
# The Designer sends submitLabel on every form save, so "" means the user
# cleared the label. A merge that treated "" as "nothing to say" would make the
# label unclearable -- worse than losing it.
out = save_forms(stored, {"forms": [dict(modelled("fm_a", "A"), submitLabel=""), modelled("fm_b", "B")]})
check("an explicit empty clears the stored value", out["forms"][0].get("submitLabel"), "")

out = save_forms(stored, {"forms": [dict(modelled("fm_a", "A"), submitLabel="Zapisz"), modelled("fm_b", "B")]})
check("an explicit value overwrites the stored one", out["forms"][0].get("submitLabel"), "Zapisz")

# ── shallow, one level: nested bodies are replaced whole ───────────────────
# A designer deleting a section sends a shorter array. A deep merge would put it
# back -- turning a fix for lost keys into a source of resurrected content.
two_sections = {"_v": 1, "forms": [dict(modelled("fm_a", "A", [sec("sec_1"), sec("sec_2")]),
                                        submitLabel="Send it")]}
out = save_forms(two_sections, {"forms": [modelled("fm_a", "A", [sec("sec_1")])]})
check("a deleted section stays deleted", [s["id"] for s in out["forms"][0]["sections"]], ["sec_1"])
check("...while the un-modelled key still survives that same save",
      out["forms"][0].get("submitLabel"), "Send it")

# ── items are not merged: membership comes from the payload ────────────────
# Deleting a form must delete it. This is also the boundary of what T1025 fixes:
# a stale client PUTting an old snapshot still wins on the items it carries, and
# no key-level merge can tell that apart from a deliberate delete. That needs a
# version check on the collection -- a different mechanism, still open.
out = save_forms(stored, {"forms": [modelled("fm_b", "B")]})
check("a deleted form does not come back", [f["formId"] for f in out["forms"]], ["fm_b"])

# ── a brand-new item passes through untouched ──────────────────────────────
out = save_forms(stored, {"forms": [modelled("fm_a", "A"), modelled("fm_b", "B"), modelled("fm_c", "C")]})
check("a new form is added", [f["formId"] for f in out["forms"]], ["fm_a", "fm_b", "fm_c"])
check("a new form gains nothing from storage", "submitLabel" in out["forms"][2], False)

# ── ORDER: the normalizer still retires what T922 / T930 retired ───────────
# These four assertions are the ones that fail if merge and normalize are ever
# swapped: the dead keys live in STORAGE, so only a normalizer running AFTER the
# merge can see them at all.
retired = {"_v": 1, "forms": [dict(modelled("fm_a", "A"),
                                   visibleTo=["role3"], ownerOnly=True, default=True,
                                   submitLabel="Send it")]}
out = save_forms(retired, {"forms": [modelled("fm_a", "A")]})
check("visibleTo is still retired from storage (T922)", "visibleTo" in out["forms"][0], False)
check("ownerOnly is still retired from storage (T922)", "ownerOnly" in out["forms"][0], False)
check("default is still retired from storage (T930)", "default" in out["forms"][0], False)
check("a LIVE key is not retired along with them", out["forms"][0].get("submitLabel"), "Send it")

# ── neither argument is mutated ────────────────────────────────────────────
before_payload = {"forms": [modelled("fm_a", "A")]}
save_forms(stored, before_payload)
check("the payload item is untouched", sorted(before_payload["forms"][0]),
      ["formId", "headerGrid", "headerWidgets", "name", "sections"])
check("the stored item is untouched", stored["forms"][0].get("submitLabel"), "Send it")

# ── nothing stored yet -> the payload passes through ───────────────────────
out = save_forms({}, {"forms": [modelled("fm_a", "A")]})
check("a first save needs no stored state", out["forms"][0]["formId"], "fm_a")

# ── the layout twin runs on the same helper ────────────────────────────────
lstored = {"_v": 1, "layouts": [
    {"layoutId": "rl_1", "name": "L", "sections": [sec()], "printScale": 0.8},
    {"layoutId": "rl_2", "name": "M", "sections": [sec()]},
]}
lout = normalize_record_layouts(
    merge_record_layouts({"layouts": [
        {"layoutId": "rl_1", "name": "L", "sections": [sec()]},
        {"layoutId": "rl_2", "name": "M renamed", "sections": [sec()]},
    ]}, lstored), 861)
check("layouts keep un-modelled keys too", lout["layouts"][0].get("printScale"), 0.8)
check("layouts take the edit", lout["layouts"][1].get("name"), "M renamed")

# ── the stored side comes off disk, so read failures must be survivable ────
d = tempfile.mkdtemp(prefix='t1025-')
path = os.path.join(d, '873.json')
write_json_atomic(path, {"forms": [dict(modelled("fm_a", "A"), submitLabel="Send it")]},
                  ensure_ascii=False, indent=2)
check("a written envelope reads back", read_json_or_empty(path)["forms"][0]["submitLabel"], "Send it")
check("a missing file is {}, not an error", read_json_or_empty(os.path.join(d, 'nope.json')), {})
corrupt = os.path.join(d, 'corrupt.json')
with open(corrupt, 'w', encoding='utf-8') as fh:
    fh.write('{"forms": [')
check("a corrupt file is {}, not an error", read_json_or_empty(corrupt), {})
# A half-readable stored file must never block the save: unknown previous state
# means nothing to merge, exactly as it means nothing to lose for the T897 guard.
check("a corrupt stored file still lets the payload through",
      save_forms(read_json_or_empty(corrupt), {"forms": [modelled("fm_a", "A")]})["forms"][0]["formId"],
      "fm_a")

# ── junk shapes are stepped over, never crashed on ─────────────────────────
check("a non-dict stored item is ignored",
      save_forms({"forms": ["nonsense", None]}, {"forms": [modelled("fm_a", "A")]})["forms"][0]["name"], "A")
check("a stored collection that is not a list is ignored",
      save_forms({"forms": "nonsense"}, {"forms": [modelled("fm_a", "A")]})["forms"][0]["name"], "A")
check("a payload without the collection key is left alone",
      merge_record_forms({"_v": 1}, stored), {"_v": 1})

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_collection_merge: OK")
