#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The AI-suggest gate is fail-CLOSED, and nothing may quietly reopen it (T1586).

`backend/permissions_aisuggest.py` had no test and no mention in one. It is the
server-side COST guard for /api/ai/article-suggest, and its polarity is the
OPPOSITE of everything it was extracted from: permissions.py is fail-OPEN,
because a rule it cannot resolve must not hide data. This one must answer False
for missing context, an unreadable config and an absent flag alike.

Two opposite defaults in one codebase is how a reader takes the wrong one for
granted -- the module's own header says so, which is why it lives alone. A test
is the other half of that argument: a refactor that "tidies" a `return False`
into a `return True` on some branch would cost real money per request and break
nothing visible.

T937 is pinned separately because it is the subtle one. On the record-detail
surface the flag is an ENABLE bit, so a default-first scan where "first hit wins"
was the widest possible read: one layout with AI on answered for a request that
named a different layout. The rule now is that only the NAMED layout counts, and
with none named EVERY layout carrying that widget id must have it on.

No network, no database: the two config readers are stubbed on the module that
READS them (KL-732).

    python3 backend/scripts/test_aisuggest_gate.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import permissions_aisuggest as G
except Exception as exc:                       # noqa: BLE001 -- routed to the policy
    skip_import("test_aisuggest_gate", exc)

failures = []


def check(name, cond, detail=''):
    print('  %s   %s%s' % ('ok ' if cond else 'FAIL', name,
                           '' if cond else '   -- ' + str(detail)))
    if not cond:
        failures.append(name)


class Stubs:
    def __init__(self, *targets):
        self.targets, self.saved = targets, []

    def __enter__(self):
        for mod, attr, value in self.targets:
            self.saved.append((mod, attr, getattr(mod, attr, None)))
            setattr(mod, attr, value)
        return self

    def __exit__(self, *exc):
        for mod, attr, old in self.saved:
            setattr(mod, attr, old)
        return False


CUR = {"tenant_id": "northwind"}
ask = G.ai_suggest_enabled_for_request


# ---------------------------------------------------------------- no context
print("\nwithout enough context to name a widget")
check('no arguments at all -> off', ask(CUR) is False)
check('a page and a widget but no COLUMN -> off',
      ask(CUR, page_id="p1", widget_id="w1") is False)
check('a column and a page but no WIDGET -> off',
      ask(CUR, page_id="p1", field_col="field_1") is False)
check('a record widget without a table -> off',
      ask(CUR, record_widget_id="rw1") is False)
check('a record widget with an unparsable table id -> off',
      ask(CUR, record_widget_id="rw1", table_id="not-a-number") is False)
check('no `current` at all -> off, not a crash',
      ask(None, page_id="p1", widget_id="w1", field_col="field_1") is False)


# ------------------------------------------------------- canvas/table surface
print("\ncanvas surface: the flag lives on the COLUMN of the named widget")
WIDGET_ON = {"id": "w1", "config": {"columns": {"field_1": {"aiSuggest": True}}}}
WIDGET_OFF = {"id": "w1", "config": {"columns": {"field_1": {"aiSuggest": "yes"}}}}

with Stubs((G, "_load_page_config", lambda pid, tid: None)):
    check('an unreadable page config -> off (fail-CLOSED, not "no restriction")',
          ask(CUR, page_id="p1", widget_id="w1", field_col="field_1") is False)

with Stubs((G, "_load_page_config", lambda pid, tid: {"widgets": []}),
           (G, "_find_widget", lambda cfg, wid: None)):
    check('a widget that is not on the page -> off',
          ask(CUR, page_id="p1", widget_id="w1", field_col="field_1") is False)

with Stubs((G, "_load_page_config", lambda pid, tid: {}),
           (G, "_find_widget", lambda cfg, wid: WIDGET_ON),
           (G, "_widget_column_maps", lambda w: [w["config"]["columns"]])):
    check('the flag on THAT column -> on',
          ask(CUR, page_id="p1", widget_id="w1", field_col="field_1") is True)
    check('but not for a DIFFERENT column of the same widget',
          ask(CUR, page_id="p1", widget_id="w1", field_col="field_2") is False)

with Stubs((G, "_load_page_config", lambda pid, tid: {}),
           (G, "_find_widget", lambda cfg, wid: WIDGET_OFF),
           (G, "_widget_column_maps", lambda w: [w["config"]["columns"]])):
    check('a truthy value that is not True -> off; the test is `is True`',
          ask(CUR, page_id="p1", widget_id="w1", field_col="field_1") is False,
          'a config written by hand can carry "yes"')


# -------------------------------------------------- record-detail surface (T937)
print("\nrecord-detail surface: with no layout named, EVERY layout must agree")


def layouts(*flags):
    """One layout per flag; None means the layout does not carry the widget."""
    return [{"id": "L%d" % i, "flag": f} for i, f in enumerate(flags)]


def widget_of(layout, rw_id):
    if layout["flag"] is None:
        return None
    return {"id": rw_id, "config": {"aiSuggest": layout["flag"]}}


class _FakeOS:
    """Only what the record-detail branch touches: path.join and path.exists."""
    path = type("P", (), {"join": staticmethod(lambda *a: "/fake/1.json"),
                          "exists": staticmethod(lambda p: True)})()


class _FakeJSON:
    load = staticmethod(lambda f: {"layouts": []})


import builtins  # noqa: E402
_real_open = builtins.open


class _StubOpen:
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _fake_open(*a, **k):
    return _StubOpen()


# The record-detail branch imports record_layouts_dir and normalize_record_layouts
# INSIDE the function, so they are read from their own modules at call time. Stub
# them there, and stub `open` for the one file read.
from backend import tenant_paths, recordlayout_schema  # noqa: E402

def ask_record(scope):
    builtins.open = _fake_open
    try:
        with Stubs(
            (tenant_paths, "record_layouts_dir", lambda tid: "/fake"),
            (recordlayout_schema, "normalize_record_layouts", lambda cfg, tid: {"layouts": scope}),
            (G, "_layouts_in_scope", lambda ls, lid: ls),
            (G, "_record_layout_widget", widget_of),
            (G, "os", _FakeOS()),
            (G, "json", _FakeJSON()),
        ):
            return G.ai_suggest_enabled_for_request(
                CUR, table_id=1, record_widget_id="rw1")
    finally:
        builtins.open = _real_open


check('one layout, flag on -> on', ask_record(layouts(True)) is True)
check('one layout, flag off -> off', ask_record(layouts(False)) is False)
check('TWO layouts, both on -> on', ask_record(layouts(True, True)) is True)
check('TWO layouts, one off -> OFF (T937: not "first hit wins")',
      ask_record(layouts(True, False)) is False,
      'one layout with the toggle on must not answer for another')
check('the off one FIRST -> off as well', ask_record(layouts(False, True)) is False)
check('no layout carries this widget id -> off, never a vacuous True',
      ask_record(layouts(None, None)) is False,
      'an empty scan must not read as "nobody objected"')
check('an empty scope -> off', ask_record([]) is False)

print('')
if failures:
    print('test_aisuggest_gate: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_aisuggest_gate: the cost guard stays shut unless something says otherwise')
