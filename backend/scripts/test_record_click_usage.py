#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_record_click_usage: the row-click pin is a WHERE-USED entry (T1009 S6).

A pin whose layout was deleted is deliberately never auto-cleared -- clearing it
would turn "missing" into "never set" and silently kill the row click, which is
the failure T913 removed. The price of that decision is that a dangling pin can
sit there unnoticed, so it has to be visible from BOTH ends:

  * before the fact -- deleting a pinned layout names "Row click" among the
    places that will break, so the choice is made with the consequence on
    screen (this file);
  * after the fact -- an unresolvable pin emits a GlitchTip event
    (frontend/scripts/test_record_click_pin.cjs).

The pin lives on the layouts envelope ROOT, which the index's item walk never
visits, so without an explicit emit it was invisible to both the "used in N"
badge and the delete confirm. Two details are asserted because getting either
wrong makes the entry silently useless:

  * it is NOT a self-usage. The T944 self-usage drop keys on `item_id`; the pin
    carries none, because it is a setting on the TABLE and not a pin inside the
    layout it names -- it does not die with the delete, it breaks.
  * widget_tables is set EXPLICITLY. `rl_default` is a literal id shared by every
    seeded table, and table_asset_usages attributes a shared id by asking which
    table the PIN'S WIDGET shows. A root pin has no widget, so without this it
    would land in `unattributed` on the one table that certainly owns it.

Runs against a temp data root: no live tenant, no DB.

    python3 backend/scripts/test_record_click_usage.py
"""
import os
import json
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import dependencies as D   # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


LAYOUT = {"layoutId": "rl_default", "name": "Default", "default": True,
          "sections": [{"id": "sec_root", "header": {}, "body": {"kind": "composer", "grid": [], "widgets": {}}}]}


def build(root, files):
    """files: {table_id: envelope}. Returns the freshly built asset index."""
    ldir = os.path.join(root, "record_layouts")
    os.makedirs(ldir, exist_ok=True)
    for tid, env in files.items():
        with open(os.path.join(ldir, f"{tid}.json"), "w", encoding="utf-8") as fh:
            json.dump(env, fh)
    return D._build_index("t")


with tempfile.TemporaryDirectory() as root:
    # One flat dir for every collection (the Northwind shape); raw_views points at an
    # empty one so the walk finds nothing there.
    D._index_dirs = lambda tenant_id, subdir: [os.path.join(root, subdir)]
    D.raw_views_dir = lambda tenant_id: os.path.join(root, "raw_views")
    D.sidebar_page_map = lambda tenant_id: {}
    D.tenant_table_names = lambda tenant_id: {868: "Rejestr czasu pracy", 869: "Zadania"}

    # ── an unpinned table produces no row-click usage ────────────────
    _f, _t, assets, _o = build(root, {868: {"_v": 1, "tableId": 868, "layouts": [LAYOUT]}})
    check(not any(u.get("source") == "record_click" for u in assets.get("rl_default", [])),
          "an unpinned table produced a row-click usage")

    # ── a pinned table produces exactly one, attributed ──────────────
    _f, _t, assets, owners = build(root, {
        868: {"_v": 1, "tableId": 868, "layouts": [LAYOUT], "clickLayoutId": "rl_default"},
        869: {"_v": 1, "tableId": 869, "layouts": [LAYOUT]},
    })
    clicks = [u for u in assets.get("rl_default", []) if u.get("source") == "record_click"]
    check(len(clicks) == 1, f"expected one row-click usage, got {len(clicks)}")
    if clicks:
        u = clicks[0]
        check(u.get("table_id") == 868, "the usage does not name the pinning table")
        check(u.get("kinds") == ["Row click"], f"unexpected kinds {u.get('kinds')}")
        check(u.get("widget_tables") == [868],
              "widget_tables is not pinned to the owning table -- a shared id would go unattributed")
        check("item_id" not in u,
              "the usage carries item_id and would be dropped as a self-usage")

    # ── and it survives the shared-id attribution in the reader ──────
    D._get_index = lambda tenant_id: {
        "fields": _f, "tables": _t, "assets": assets, "asset_owners": owners,
    }
    out = D.table_asset_usages(868, "t")["assets"]["rl_default"]
    check(out.get("shared_id") is not None,
          "rl_default is defined by two tables here, so it must be flagged shared")
    check(any(x.get("source") == "record_click" for x in out["usages"]),
          "the row-click usage was dropped by the shared-id filter -- the delete confirm would not name it")
    check(not out.get("unattributed"),
          "the row-click usage landed in `unattributed` instead of being counted")

    # The OTHER table's identical id must not inherit table 868's pin.
    other = D.table_asset_usages(869, "t")["assets"]["rl_default"]
    check(not any(x.get("source") == "record_click" for x in other["usages"]),
          "table 869 was credited with table 868's row-click pin")

    # ── a DANGLING pin still reports (that is the whole point) ───────
    _f, _t, assets, owners = build(root, {868: {"_v": 1, "tableId": 868, "layouts": [LAYOUT],
                                                "clickLayoutId": "rl_gone"}})
    check(any(u.get("source") == "record_click" for u in assets.get("rl_gone", [])),
          "a pin pointing at a deleted layout vanished from the index")

if FAILS:
    print("FAIL test_record_click_usage")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("PASS test_record_click_usage")
