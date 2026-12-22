#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_link_filter_namespace.py -- which namespace each picker-filter surface
reads (T1154).

`permissions._link_filter_local` resolves the owner-set filter that narrows a
link picker. It has THREE surfaces, and they drifted apart one at a time:
create-form went draft-aware in T948, record-detail in T949, and the canvas
column stayed LIVE-only until T1154 -- so a filter set on a table column did
nothing until Publish, while the popover already read "Filtered - 1".

The failure mode is silence, not an error: the picker answers from the published
page while the designer is looking at an unpublished one, and there is no third
state to tell them apart. So the assertions below are about WHICH FILTER COMES
BACK, and the interesting cases are the ones a live-only read gets confidently
wrong -- a filter that exists only in draft, and a filter REMOVED in draft while
live still carries it.

The gate is asserted too, and it is the security-relevant half: a NON-designer
sending draft=1 must still be answered from live. interface_namespace enforces
that, not the client.

Pure stdlib, no DB, no HTTP: the tenant config dirs are temp directories and
page_configs_dir is monkeypatched in the permissions namespace.
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import permissions as P
# T1179 S3: patch the module that OWNS `_page_path`, not the hub that re-exports
# it. permissions.py was split; `_page_path` -- the only reader of
# page_configs_dir -- now lives in permissions_common and resolves the name from
# THAT module's globals. Rebinding `P.page_configs_dir` would leave the real
# resolver in place and this test would read the developer's live data root
# instead of its own tmpdir. Same trap as KL-528, one file further.
from backend import permissions_common as PC  # noqa: E402
  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print(f"FAIL  {label}\n        got  {got!r}\n        want {want!r}")


PAGE = "x_t1154"
WIDGET = "w_1"
FIELD = "field_500"

DESIGNER = {"tenant_id": "t", "user": {"designer": True}}
ENDUSER = {"tenant_id": "t", "user": {}}


def flt(tag):
    return {"logicalOperator": "and",
            "conditions": [{"id": "c1", "type": "condition", "field": "field_9",
                            "fieldUidt": "SingleLineText", "operator": "contains",
                            "value": tag}]}


def page(link_filter):
    """A minimal v2-envelope page carrying one table widget with one column."""
    col = {"visible": True}
    if link_filter is not None:
        col["linkFilter"] = link_filter
    return {"pageId": PAGE, "widgets": [
        {"id": WIDGET, "type": "table",
         "config": {"tableId": 1, "columns": {FIELD: col}}}]}


def write(root, ns, cfg):
    d = os.path.join(root, ns)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, PAGE + ".json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def resolve(current, draft):
    return P._link_filter_local(current, page_id=PAGE, widget_id=WIDGET,
                                field_col=FIELD, draft=draft)


def scenario(name, live_filter, draft_filter, cases):
    """cases: [(label, current, draft_flag, expected_value_or_None)]"""
    root = tempfile.mkdtemp()
    orig = PC.page_configs_dir
    try:
        PC.page_configs_dir = lambda tenant_id=None, namespace=None: os.path.join(
            root, namespace or P.NS_LIVE)
        if live_filter is not _SKIP:
            write(root, P.NS_LIVE, page(live_filter))
        if draft_filter is not _SKIP:
            write(root, P.NS_DRAFT, page(draft_filter))
        for label, current, draft, want in cases:
            got = resolve(current, draft)
            got_val = None
            if got:
                got_val = got["conditions"][0]["value"]
            chk(f"{name}: {label}", got_val, want)
    finally:
        PC.page_configs_dir = orig
        shutil.rmtree(root, ignore_errors=True)


class _Skip:
    pass


_SKIP = _Skip()

# ── 1. live and draft disagree: each reader gets its OWN namespace ───────
# This is the whole ticket. Before T1154 every row below returned "published".
scenario("live=published draft=unpublished", flt("published"), flt("unpublished"), [
    ("designer reading draft -> the filter on screen", DESIGNER, 1, "unpublished"),
    ("designer reading live  -> the published filter", DESIGNER, 0, "published"),
    # The gate. A non-designer may ASK for draft; the server answers live anyway.
    ("end user asking for draft -> still live", ENDUSER, 1, "published"),
    ("end user reading live", ENDUSER, 0, "published"),
])

# ── 2. the filter exists ONLY in draft (just set, never published) ───────
# The reported symptom: popover says "Filtered - 1", picker offers everything.
scenario("filter set but never published", None, flt("fresh"), [
    ("designer reading draft -> the fresh filter applies", DESIGNER, 1, "fresh"),
    ("designer reading live  -> nothing yet, correctly", DESIGNER, 0, None),
    ("end user -> nothing until Publish", ENDUSER, 1, None),
])

# ── 3. the filter was REMOVED in draft, live still carries it ────────────
# The inverse, and the one a live-only read gets wrong in the widening
# direction: the designer deletes the condition and the picker must go back to
# the full list immediately, not keep filtering by a published leftover.
scenario("filter removed in draft", flt("stale"), None, [
    ("designer reading draft -> back to the full list", DESIGNER, 1, None),
    ("designer reading live  -> still filtered, correctly", DESIGNER, 0, "stale"),
    ("end user -> still filtered until Publish", ENDUSER, 1, "stale"),
])

# ── 4. the page itself exists only in draft (never published) ────────────
scenario("page never published", _SKIP, flt("draftonly"), [
    ("designer reading draft", DESIGNER, 1, "draftonly"),
    ("designer reading live -> no page, no filter", DESIGNER, 0, None),
    ("end user -> no page, no filter", ENDUSER, 1, None),
])

# ── 5. parity: all three surfaces answer the same question the same way ──
# A guard against the drift this ticket is: the canvas branch is now the same
# shape as the two that were fixed before it. If a fourth surface appears, it
# belongs here too.
# T1179 S3: read the file that now HOLDS _link_filter_local. This assertion
# inspects SOURCE, so the split moved its target exactly the way it moved a
# monkeypatch target elsewhere in this suite (KL-528) -- and a source grep fails
# loudly (ValueError) rather than passing vacuously, which is the one mercy here.
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "permissions_linkfilter.py"), encoding="utf-8").read()
# T2332: the three branches moved into _placement_configs (shared with the
# "+ New" override gate); _link_filter_local only folds what it returns.
body = src[src.index("def _placement_configs"):]
body = body[:body.index("\ndef _link_filter_local")]
chk("all three surfaces resolve a namespace",
    body.count("interface_namespace(current, draft)"), 3)
chk("no surface loads a page config without one",
    "_load_page_config(page_id, tenant_id)" in body, False)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
