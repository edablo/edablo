# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2214: chart axis fieldIds are stored as field_NNNN, whatever the writer sent.

Run: python3 backend/scripts/test_chart_field_ids.py   (pure function, no data -- belongs in CI)
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.chart_field_ids import canonicalize_chart_field_ids  # noqa: E402


def _card():
    # The shape measured on the northwind project card (table 857): a chart VIEW
    # inside a linked widget, axis id written bare by a script.
    return {"layouts": [{"sections": [{"body": {"widgets": {"w_pl_b_wierc": {
        "type": "linked", "config": {"fieldId": "field_8579", "envelope": {"views": [{
            "type": "chart", "typeConfig": {
                "chartType": "progress",
                "x": {"fieldId": "8704", "sort": "options"},
                "group": None, "y": {"agg": "count"},
                "progress": {"roles": {"Gotowe": "done"}}}}]}}}}}}]}]}


def test_bare_axis_on_card_is_canonicalised():
    cfg = _card()
    assert canonicalize_chart_field_ids(cfg) == 1
    tc = cfg["layouts"][0]["sections"][0]["body"]["widgets"]["w_pl_b_wierc"]["config"]["envelope"]["views"][0]["typeConfig"]
    assert tc["x"]["fieldId"] == "field_8704"
    # The linked widget's own fieldId is not a chart axis and was already canonical.
    assert cfg["layouts"][0]["sections"][0]["body"]["widgets"]["w_pl_b_wierc"]["config"]["fieldId"] == "field_8579"


def test_all_axes_and_int_ids():
    c = {"chartType": "bar", "x": {"fieldId": 12}, "group": {"fieldId": "13"},
         "y": {"agg": "sum", "fieldId": "14"}, "y2": {"agg": "max", "fieldId": "field_15"}}
    assert canonicalize_chart_field_ids(c) == 3
    assert [c[k]["fieldId"] for k in ("x", "group", "y", "y2")] == \
        ["field_12", "field_13", "field_14", "field_15"]


def test_idempotent_and_leaves_non_charts_alone():
    cfg = _card()
    canonicalize_chart_field_ids(cfg)
    snap = copy.deepcopy(cfg)
    assert canonicalize_chart_field_ids(cfg) == 0
    assert cfg == snap
    # No chartType -> not a chart; a bare id there is someone else's business.
    other = {"type": "stat", "x": {"fieldId": "99"}}
    assert canonicalize_chart_field_ids(other) == 0
    assert other["x"]["fieldId"] == "99"


def test_odd_values_untouched():
    c = {"chartType": "bar", "x": {"fieldId": ""}, "group": {"fieldId": None},
         "y": {"fieldId": True}, "y2": {"fieldId": "abc"}}
    assert canonicalize_chart_field_ids(c) == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
