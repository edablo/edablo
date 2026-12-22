#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_record_click_pin: the per-table row-click pin (T1009 S1).

`clickLayoutId` at the record-layouts envelope ROOT names the layout that opens
when a record is opened with NO widget behind it (a Raw Data row click, a global
search hit, a notification deep-link, a linked-record chip). Those opens carry no
layoutId, so before T1009 they resolved to `unset` and every click produced the
T927 "No record layout selected" panel.

What is locked down here is not the feature but its FOUR refusals -- each one a
way the pin could quietly become the implicit fallback T927 removed:

  * never auto-filled: a normalize of an envelope without the key adds nothing,
    and the seeded default collection carries no pin either;
  * `default` is not reused as the pin: _normalize_collection FORCES that flag
    onto the first item, so a pin derived from it would be set on every table
    that ever saved a layout;
  * absent on a PUT means INHERIT, not clear: every client writing this envelope
    today sends {layouts:[...]} and nothing else, so taking the payload root
    verbatim would drop the pin on every rename / duplicate / designer autosave
    (T882 one level up from what merge_items_onto_stored already covers). An
    explicit null is what clears it;
  * a DANGLING pin survives: the same PUT that deletes the pinned layout carries
    the pin, so a referential check here would make the delete impossible -- and
    auto-clearing would turn "missing" into "never set" and silently kill the
    click, the exact failure T913 removed.

Pure stdlib: no registry, no DB, no tenant data root, runs anywhere.

    python3 backend/scripts/test_record_click_pin.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.recordlayout_schema import (   # noqa: E402
    CLICK_LAYOUT_KEY, default_record_layouts, merge_record_layouts,
    normalize_record_layouts, validate_record_layouts,
)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def L(*ids):
    sec = {"id": "sec_root", "header": {}, "body": {"kind": "composer", "grid": [], "widgets": {}}}
    return [{"layoutId": i, "name": i, "sections": [dict(sec)]} for i in ids]


# ── never auto-filled ────────────────────────────────────────────────
n = normalize_record_layouts({"layouts": L("rl_a", "rl_b")}, 865)
check(CLICK_LAYOUT_KEY not in n, "normalize invented a pin out of nothing")
check(n["layouts"][0]["default"] is True,
      "the per-item default flag is still forced onto the first item")
check(CLICK_LAYOUT_KEY not in default_record_layouts(865),
      "the seeded default collection carries a pin")

# An unpinned envelope must stay byte-identical to one written before T1009.
check(normalize_record_layouts({"layouts": L("rl_a"), CLICK_LAYOUT_KEY: None}, 865)
      .get(CLICK_LAYOUT_KEY, "absent") == "absent", "null pin was not dropped")
check(normalize_record_layouts({"layouts": L("rl_a"), CLICK_LAYOUT_KEY: "   "}, 865)
      .get(CLICK_LAYOUT_KEY, "absent") == "absent", "blank pin was not dropped")

# ── kept and trimmed when real ───────────────────────────────────────
n = normalize_record_layouts({"layouts": L("rl_a"), CLICK_LAYOUT_KEY: " rl_a "}, 865)
check(n.get(CLICK_LAYOUT_KEY) == "rl_a", "a real pin was not kept/trimmed")
check(validate_record_layouts(n) == [], "a valid pin was rejected")

# Junk is REJECTED, not silently dropped -- a pin that vanishes on save is worse
# than a 422 saying why.
bad = normalize_record_layouts({"layouts": L("rl_a"), CLICK_LAYOUT_KEY: 7}, 865)
check(any(CLICK_LAYOUT_KEY in e for e in validate_record_layouts(bad)),
      "a non-string pin passed validation")
bad = normalize_record_layouts({"layouts": L("rl_a"), CLICK_LAYOUT_KEY: "rl a!"}, 865)
check(any(CLICK_LAYOUT_KEY in e for e in validate_record_layouts(bad)),
      "a malformed pin id passed validation")

# ── merge: absent inherits, present wins, null clears ────────────────
stored = normalize_record_layouts({"layouts": L("rl_a", "rl_b"), CLICK_LAYOUT_KEY: "rl_b"}, 865)

# The panel's ordinary save: layouts only, no root key in the payload.
m = normalize_record_layouts(merge_record_layouts({"layouts": L("rl_a", "rl_b")}, stored), 865)
check(m.get(CLICK_LAYOUT_KEY) == "rl_b",
      "an ordinary layouts-only save cleared the pin")

m = normalize_record_layouts(merge_record_layouts(
    {"layouts": L("rl_a", "rl_b"), CLICK_LAYOUT_KEY: "rl_a"}, stored), 865)
check(m.get(CLICK_LAYOUT_KEY) == "rl_a", "an explicit pin did not win over storage")

m = normalize_record_layouts(merge_record_layouts(
    {"layouts": L("rl_a", "rl_b"), CLICK_LAYOUT_KEY: None}, stored), 865)
check(CLICK_LAYOUT_KEY not in m, "an explicit null did not clear the pin")

# ── a dangling pin survives the delete that dangles it ───────────────
m = normalize_record_layouts(merge_record_layouts({"layouts": L("rl_a")}, stored), 865)
check(m.get(CLICK_LAYOUT_KEY) == "rl_b",
      "deleting the pinned layout auto-cleared the pin (T913 regression)")
check(validate_record_layouts(m) == [],
      "a dangling pin was rejected -- the delete that dangles it would 422")

if FAILS:
    print("FAIL test_record_click_pin")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("PASS test_record_click_pin")
