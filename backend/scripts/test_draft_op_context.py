#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_draft_op_context.py -- regression suite for T1289.

WHAT WAS WRONG. T1269 (rightly) turned an ANONYMOUS write into a 403: a request
that does not say which widget it speaks for cannot be judged by a PER-WIDGET
permission, so it is refused rather than trusted. But resolve_op_context read
the LIVE namespace only, while a designer works in DRAFT -- so a widget on an
UNPUBLISHED page resolved to nothing, was classified "anonymous", and every
gated write through it started answering 403: fill-drag, paste, undo of either,
add / duplicate / delete row, link / unlink. Measured on northwind 2026-08-31: the
BOM page (pg_11fdc7) has no live config at all, so `Fill failed - some changes
not saved` was the only thing the fill handle could do.

THE RULE NOW: the resolution reads the caller's OWN namespace -- the same fix
T882 already applied to the export path. Two properties keep it from being a
hole, and both are asserted below:

  LIVE WINS      the draft re-read runs only when live resolved NOTHING, so a
                 widget present in both is still judged by its published config.
  DESIGNER ONLY  the re-read goes through interface_namespace, which hands draft
                 to a designer and live to everyone else -- so for a non-designer
                 the fallback is the same lookup twice and cannot widen a gate.

A widget that exists in NEITHER namespace must still be refused: the point is to
stop misclassifying a real widget, not to soften the refusal.

_load_page_config and record_layout_widgets are STUBBED here on purpose --
tenant_paths derives the data root from the CODE path, so a suite run from a
worktree would read a directory that does not exist, every lookup would miss,
and the tests would pass while proving nothing (T310, T830).

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_draft_op_context.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import permissions as P
except Exception as e:                                  # noqa: BLE001
    skip_import("test_draft_op_context", e)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def user(*roles, **caps):
    # effective_roles reads current['user']['roles']; capabilities() reads the
    # designer/developer flags off the SAME dict -- put either one level up and
    # the gate silently sees an empty role set / no capability.
    u = {"roles": list(roles)}
    u.update(caps)
    return {"tenant_id": "northwind", "user_id": 1, "user": u}


def page(marker):
    """A v3 page carrying one widget tagged with the namespace it came from.

    `_v: 3` is load-bearing: _find_widget delegates to iter_widgets, which only
    descends into views[].sections[].body when is_v3(cfg).
    """
    w = {"id": "wgt_7a1b", "type": "data", "marker": marker,
         "shared": {"tableId": 1234},
         "views": [{"viewId": "v1", "type": "table", "typeConfig": {}}]}
    return {"_v": 3,
            "views": [{"id": "v1", "label": "View 1",
                       "sections": [{"id": "s1", "body": {"layout": [w]}}]}]}


DRAFT_ONLY = "pg_unpublished"      # exists in draft, never published
BOTH       = "pg_published"        # exists in both namespaces

_real_load = P._load_page_config
_real_rlw = P.record_layout_widgets


def _stub_load(page_id, tenant_id=None, namespace=None):
    ns = namespace or "live"       # namespace=None is the historic live-only read
    pid = str(page_id)
    if pid == DRAFT_ONLY:
        return page("draft") if ns == "draft" else None
    if pid == BOTH:
        return page(ns)
    return None


def _stub_rlw(tenant_id, record_table_id, widget_id, namespace=None, section_headers=False):
    ns = namespace or "live"
    if str(widget_id) == "rw_1" and ns == "draft":
        return [{"id": "rw_1", "marker": "draft"}]
    return []


P._load_page_config = _stub_load
P.record_layout_widgets = _stub_rlw

DESIGNER = user("owner", designer=True)
VIEWER = user("role2")

try:
    # Sanity: the stub plus the real descent must actually FIND the widget --
    # otherwise every "refused" below would be refused for the wrong reason.
    check("fixture widget is discoverable",
          P._find_widget(page("draft"), "wgt_7a1b") is not None)
    check("fixture live page is genuinely absent for the draft-only case",
          _stub_load(DRAFT_ONLY) is None)

    # ── the regression itself ────────────────────────────────────────────────
    kind, w = P.resolve_op_context(DESIGNER, DRAFT_ONLY, "wgt_7a1b")
    check("designer on an UNPUBLISHED page -> widget",
          kind == "widget" and (w or {}).get("marker") == "draft", f"got {kind!r}")

    # ── live still wins ──────────────────────────────────────────────────────
    kind, w = P.resolve_op_context(DESIGNER, BOTH, "wgt_7a1b")
    check("a published widget is judged by its LIVE config",
          kind == "widget" and (w or {}).get("marker") == "live",
          f"got {kind!r} marker={(w or {}).get('marker')!r}")

    # ── the fallback cannot widen a gate ─────────────────────────────────────
    kind, _w = P.resolve_op_context(VIEWER, DRAFT_ONLY, "wgt_7a1b")
    check("non-designer gets NO draft fallback -> refused", kind is None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(DESIGNER, DRAFT_ONLY, "wgt_nope")
    check("widget in neither namespace -> still refused", kind is None, f"got {kind!r}")

    kind, _w = P.resolve_op_context(DESIGNER, "pg_missing", "wgt_7a1b")
    check("unknown page -> still refused", kind is None, f"got {kind!r}")

    # An explicit draft:true caller (export / PDF / pivot) is untouched: the
    # fallback is guarded on `not draft`, so their single read still decides.
    kind, w = P.resolve_op_context(DESIGNER, DRAFT_ONLY, "wgt_7a1b", draft=True)
    check("explicit draft=True is unchanged",
          kind == "widget" and (w or {}).get("marker") == "draft", f"got {kind!r}")
    kind, _w = P.resolve_op_context(VIEWER, DRAFT_ONLY, "wgt_7a1b", draft=True)
    check("explicit draft=True from a non-designer still reads live",
          kind is None, f"got {kind!r}")

    # ── record layouts are namespaced the same way (T1243 surface) ───────────
    kind, ws = P.resolve_op_context(DESIGNER, None, "rw_1", record_table_id=859)
    check("designer on an UNPUBLISHED record layout -> record",
          kind == "record" and ws, f"got {kind!r}")

    kind, _ws = P.resolve_op_context(VIEWER, None, "rw_1", record_table_id=859)
    check("non-designer gets no record-layout fallback -> refused",
          kind is None, f"got {kind!r}")

    # ── the write gate on top of it (the shape the fill handle hits) ─────────
    from backend.baserow_rows_common import _require_widget_op
    from fastapi import HTTPException

    def gate(cur, pid):
        try:
            _require_widget_op(cur, pid, "wgt_7a1b", [("allowBulkEdit", None)])
            return "pass"
        except HTTPException as exc:
            return exc.status_code

    check("bulk-patch passes for a designer on an unpublished page",
          gate(DESIGNER, DRAFT_ONLY) == "pass", f"got {gate(DESIGNER, DRAFT_ONLY)!r}")
    check("bulk-patch still refuses a request naming nothing real",
          gate(DESIGNER, "pg_missing") == 403, f"got {gate(DESIGNER, 'pg_missing')!r}")
finally:
    P._load_page_config = _real_load
    P.record_layout_widgets = _real_rlw

print()
if FAILS:
    print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("test_draft_op_context: all checks passed")
