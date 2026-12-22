#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_widget_scope.py -- regression suite for T839 S1.

build_widget_documents is the fourth print root: ONE widget of a page, printed
alone, so a table sharing a section with other widgets can reach paper without
dragging its neighbours along. It exists to let the ReportLab table export go
away, which means the things it must NOT get wrong are the ones the page route
already gets right and a second implementation would quietly drop.

Four of those are locked here:

  * THE PERMISSION GATE IS ACTUALLY CALLED. Deliberately stubbed in BOTH
    directions rather than left to the real resolver -- permissions
    .is_widget_accessible fail-opens when the page config cannot be read, and
    tenant_paths derives the data root from the CODE path, so a test run from a
    worktree reads a directory that does not exist and passes while proving
    nothing (Key learnings T310, and the "a gate that checked nothing must never
    return OK" rule from T830).
  * PRINT=OFF IS HONOURED in both places the flag lives -- `shared` for enveloped
    widgets, `config` for flat ones (widget_prints).
  * ORIENTATION READS THIS WIDGET'S STATE ONLY. On a page the widest printed table
    decides for the whole document; here a wide NEIGHBOUR must not turn a
    three-column export sideways.
  * A MISSING WIDGET AND AN UNSEEN ONE ARE INDISTINGUISHABLE -- both 'not found',
    which router_pdf maps to 404. An "excluded from print" refusal is a different
    message on purpose (400, shown verbatim).

Pure-python: a text widget renders with no Baserow, no network, no thumbnail
cache. Self-skips when the import chain is unavailable (CI without backend deps),
never red.

    python3 backend/scripts/test_pdf_widget_scope.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_render as P
except Exception as e:                                  # noqa: BLE001
    skip_import("test_pdf_widget_scope", e)

# tenant_id is a SLUG (tenant_paths._safe_tenant lowercases it), not a row id.
CUR = {"tenant_id": "northwind", "user_id": 1, "roles": []}

TEXT_W = {"id": "w1", "type": "text", "x": 0, "y": 0, "w": 12, "h": 4,
          "config": {"title": "Notes", "html": "<p>Hello T839</p>"}}

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def page(widget):
    return {"views": [{"id": "v1", "label": "View 1",
                       "sections": [{"id": "s1", "body": {"layout": [widget]}}]}]}


def build(cfg, wid, **kw):
    """-> (html, doc_title, landscape) or ('!' + message, None, None)."""
    try:
        html, _h, _f, title, land = P.build_widget_documents(cfg, "pg_test", wid, CUR, **kw)
        return html, title, land
    except ValueError as exc:
        return "!" + str(exc), None, None


def body_of(html):
    """Only the document BODY -- `.wg-t` is also a CSS rule in the <style> block,
    so a substring test against the whole document always finds it."""
    return html.split("</head>", 1)[-1] if html else ""


# ── the permission gate ──────────────────────────────────────────────────────
_real_gate = P._perm_is_widget_accessible
try:
    P._perm_is_widget_accessible = lambda *a, **k: False
    html, _t, _l = build(page(TEXT_W), "w1")
    check("gate denies -> not found", html.startswith("!") and "not found" in html.lower(),
          f"got {html[:60]!r}")

    P._perm_is_widget_accessible = lambda *a, **k: True
    html, title, _l = build(page(TEXT_W), "w1")
    check("gate allows -> renders", (not html.startswith("!")) and "Hello T839" in html,
          f"got {html[:60]!r}")
    check("doc title from widget", title == "Notes", f"got {title!r}")
    check("self-contained document",
          html.startswith("<!DOCTYPE html>") and "<style>" in html and html.endswith("</html>"))

    # ── lookup + print flag ──────────────────────────────────────────────────
    html, _t, _l = build(page(TEXT_W), "does-not-exist")
    check("missing widget -> not found", html.startswith("!") and "not found" in html.lower(),
          f"got {html[:60]!r}")

    flat_off = dict(TEXT_W, config=dict(TEXT_W["config"], print=False))
    html, _t, _l = build(page(flat_off), "w1")
    check("print=off in config", html.startswith("!") and "excluded" in html.lower(),
          f"got {html[:60]!r}")

    env_off = dict(TEXT_W, shared={"print": False})
    html, _t, _l = build(page(env_off), "w1")
    check("print=off in shared", html.startswith("!") and "excluded" in html.lower(),
          f"got {html[:60]!r}")

    # An "excluded" refusal must NOT read as 'not found' -- router_pdf keys the
    # 400-vs-404 split on exactly that word.
    check("excluded is not a 404", "not found" not in html.lower(), f"got {html[:60]!r}")

    # ── title de-duplication ─────────────────────────────────────────────────
    html, _t, _l = build(page(TEXT_W), "w1", title="Notes")
    check("heading dropped when it repeats the doc title",
          '<div class="wg-t">' not in body_of(html))

    html, _t, _l = build(page(TEXT_W), "w1", title="Quarterly report")
    # T2306: a Text widget prints its title INSIDE its own body (_render_text), so
    # the heading is kept there -- exactly once, never also as a .wg-t line above.
    check("heading kept when it differs (once, in the Text body)",
          body_of(html).count('>Notes</') == 1 and '<div class="wg-t"' not in body_of(html),
          body_of(html)[:300])

    # ── orientation ──────────────────────────────────────────────────────────
    def cols(n):
        return [{"fieldId": str(i)} for i in range(n)]

    wide_neighbour = {"other": {"columns": cols(30)}}

    _h, _t, land = build(page(TEXT_W), "w1", states=dict(
        wide_neighbour, w1={"kind": "view", "viewType": "table", "columns": cols(9)}))
    check("9 own columns -> landscape", land is True, f"got {land!r}")

    _h, _t, land = build(page(TEXT_W), "w1", states=dict(
        wide_neighbour, w1={"kind": "view", "viewType": "table", "columns": cols(3)}))
    check("3 own columns, wide neighbour -> portrait", land is False, f"got {land!r}")

    _h, _t, land = build(page(TEXT_W), "w1", states=wide_neighbour)
    check("no own state -> portrait", land is False, f"got {land!r}")

    # ── a widget that renders nothing ────────────────────────────────────────
    empty = {"id": "w1", "type": "table", "x": 0, "y": 0, "w": 12, "h": 6, "config": {}}
    html, _t, _l = build(page(empty), "w1")
    check("no view state -> visible placeholder, not a blank page",
          (not html.startswith("!")) and "Not printed" in html, f"got {html[:80]!r}")
finally:
    P._perm_is_widget_accessible = _real_gate

print()
if FAILS:
    print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("test_pdf_widget_scope: all checks passed")
