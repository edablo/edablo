#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_drill_export_context.py -- regression for T797 x T838.

WHAT WAS WRONG. build_drill_documents renders the drill list through a SYNTHETIC
widget whose id is the grid's registry key -- String(tableId) -- because
ListPanel's TableWidget carries no widget id. _render_view then hands that id to
_build_export as body['widgetId'], and T838's context gate resolves it against
the page config. String(tableId) is never a page widget, so the gate returned
(None, None) and the route answered

    403 {"detail": "This export has no widget context -- open the view and export from it"}

for EVERY stat-tile drill. Measured on beta 2026-08-25 (sandbox page
x_t797drill, tile w_t797stat): 403, no document. A CHART drill survived only by
accident -- its clicked segment ships scopeRowIds, which the same gate accepts as
its second shape ('scoped'), so the two halves of one feature disagreed.

THE RULE. The widget that authorises a drill document is the SPAWNING tile, and
build_drill_documents has already resolved it, checked _perm_is_widget_accessible
and checked widget_prints before it renders anything. So the drill's table state
carries that id as actionWidgetId, and the gate resolves the widget it was always
entitled to. Nothing is loosened: the id is set server-side, from a widget this
request already passed, and a client-sent actionWidgetId is left alone.

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_drill_export_context.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402  -- T1507

try:
    from backend import pdf_render
except Exception as exc:                                  # pragma: no cover
    # T1507: one skip policy for the whole suite. A blanket skip here answered
    # "nothing to see" in green when the module was simply broken -- and
    # edablo-build-ok read that as a pass after every deploy.
    skip_import("test_drill_export_context", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  [" + str(detail) + "]") if detail else ""))


PAGE = {
    "_v": 3,
    "views": [{"id": "v1", "label": "V", "sections": [{
        "id": "s1",
        "header": {"visible": False, "title": "", "print": True},
        "body": {"kind": "composer", "layout": [
            {"id": "w_stat", "type": "stat", "x": 0, "y": 0, "w": 8, "h": 6,
             "config": {"title": "Active", "tableId": "938", "aggregation": "count_records",
                        "print": True, "onClick": {"action": "filtered_list"}}},
        ]},
    }]}],
}

STATES = {
    "w_stat": {"kind": "stat", "mode": "single",
               "query": {"tableId": "938", "aggregation": "count_records", "where": "", "filters": ""}},
    "938": {"kind": "view", "viewType": "table", "tableId": "938", "pageId": "p1",
            "widgetId": "938", "filters": "", "scopeRowIds": None,
            "columns": [{"fieldId": "field_1", "header": "Name"}],
            "groupBy": [], "aggregations": [], "search": "", "sort": [], "rowOrder": [],
            "rowNumbers": "none", "colorRules": None, "tz": "UTC"},
}

seen = {}


def _fake_render_view(widget, state, current, page_id):
    """Capture what _render_view would forward to _build_export as its context."""
    seen["wid"] = state.get("actionWidgetId") or widget.get("id")
    seen["synth_id"] = widget.get("id")
    return "<div>rows</div>"


def _run(states, page=PAGE):
    seen.clear()
    orig = {
        "_render_view": pdf_render._render_view,
        "_render_widget": pdf_render._render_widget,
        "_perm_is_widget_accessible": pdf_render._perm_is_widget_accessible,
        "widget_prints": pdf_render.widget_prints,
    }
    pdf_render._render_view = _fake_render_view
    pdf_render._render_widget = lambda *a, **k: "<div>tile</div>"
    pdf_render._perm_is_widget_accessible = lambda *a, **k: True
    pdf_render.widget_prints = lambda *a, **k: True
    try:
        return pdf_render.build_drill_documents(page, "p1", "w_stat", "938", {"tenant_id": "t"},
                                                states=states, draft=True)
    finally:
        for k, v in orig.items():
            setattr(pdf_render, k, v)


# 1 -- the bug: without the fix the context is the grid's own key, which never resolves.
_run({k: dict(v) for k, v in STATES.items()})
check("the drill list exports under the SPAWNING widget's id, not String(tableId)",
      seen.get("wid") == "w_stat", "widgetId sent to the export layer=%r" % seen.get("wid"))
check("T2493: the list is painted as the spawning widget itself, bound to its table",
      seen.get("synth_id") == "w_stat", "synth id=%r" % seen.get("synth_id"))

# 2 -- T2493 (R2-65): a client-sent actionWidgetId is dropped. It names on whose behalf
# rows are read and exported; honouring it let a request borrow another widget's rights.
st = {k: dict(v) for k, v in STATES.items()}
st["938"]["actionWidgetId"] = "w_from_client"
_run(st)
check("an actionWidgetId from the browser is ignored",
      seen.get("wid") == "w_stat", "widgetId=%r" % seen.get("wid"))

# 2b -- a table the tile does not read never prints.
_run_ok = pdf_render.drill_leads_to
pdf_render.drill_leads_to = lambda cur, w, tid: tid == 938
try:
    st = {k: dict(v) for k, v in STATES.items()}
    st["938"]["tableId"] = "777"
    html = _run(st)[0]
    check("a drill list of a table the tile does not read is refused",
          "does not belong to the widget" in html and not seen, seen)
finally:
    pdf_render.drill_leads_to = _run_ok

# 3 -- the caller's own state dict is not mutated (states are shared per request).
st2 = {k: dict(v) for k, v in STATES.items()}
_run(st2)
check("the caller's state dict is not mutated in place",
      "actionWidgetId" not in st2["938"], "keys=%s" % sorted(st2["938"]))

# 4 -- no table state at all still yields the placeholder, not a crash.
try:
    html = _run({"w_stat": dict(STATES["w_stat"])})[0]
    check("a drill with no list state still renders the placeholder",
          "Not printed" in html, html[-120:])
except Exception as exc:
    check("a drill with no list state still renders the placeholder", False, "raised %s" % exc)

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
raise SystemExit(1 if FAIL else 0)
