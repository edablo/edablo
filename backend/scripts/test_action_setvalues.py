#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_action_setvalues.py -- T1528: the "set field values" action
writes through the ORDINARY row path, and is not trusted with its own target.
    python3 backend/scripts/test_action_setvalues.py

WHAT THIS PINS, and why each one is a property somebody could quietly undo:

 1. NOTHING IS WRITTEN IN THE ACTION BRANCH. Like kind='delete', the branch only
    gates the role and resolves the target; the client then runs the same per-row
    PATCH a cell edit uses. A second write path here would bypass the field-level
    gate, the audit diff, the SSE fan-out and the undo stack all at once.

 2. THE VALUES COME FROM THE SERVER-RESOLVED BUTTON, never from the request body.
    This is the same trust rule the module header states for url / webhook: a
    client that could name the fields could aim the button at a column the button
    does not mention. `action.get('values')` yes, `body.get('values')` never.

 3. THE TABLE COMES FROM THE RECORD LAYOUT, not from the request. Same reason.

 4. IT IS NOT ROUTED THROUGH THE FORM PATH. That path passes skip_edit_roles=True
    to _reject_hidden_write -- correct there, because _enforce_form has already
    stripped the role's blocked input and keeps server-owned locked/currentUser
    values it must not re-gate. Inherited here it would make the action SILENT
    about a field the role may not write: a button that says "Approve", confirms,
    and changes nothing. The ordinary path refuses instead, and refuses wholly --
    measured 2026-09-11 on sandbox table 938 (field_15152 editRoles=['role3'],
    caller role1): blocked field alone 403; same caller on an allowed field 200;
    both in ONE body 403 with the allowed field left UNCHANGED.

Pure text, no imports of app code, no server -- the shape of the dispatch is the
thing being guarded, and it must stay readable without executing anything.
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "backend", "router_actions.py")
CLIENT = os.path.join(ROOT, "frontend", "src", "hooks", "useActions.js")

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

src = open(SRC, encoding="utf-8").read()
m = re.search(r"\n    if kind == 'setValues':\n(.*?)\n    if kind == '", src, re.S)
ok("the setValues branch exists in router_actions.py", bool(m))
if not m:
    print("\n%d passed, %d failed" % (passed, failed)); sys.exit(1)
branch = m.group(1)
code = "\n".join(l for l in branch.split("\n") if not l.strip().startswith("#"))

print("\n== 1. the branch RESOLVES, it does not WRITE ==")
for bad in ("_br_j(", "requests.", "patch(", "PATCH", "INSERT", "UPDATE "):
    ok("no %r in the branch body" % bad, bad not in code, code[:200])
ok("it returns a resolved target instead", "'kind': 'setValues'" in code and "'rowId'" in code)

print("\n== 2. values come from the BUTTON, not from the request ==")
ok("reads action.get('values')", "action.get('values')" in code)
ok("never reads body.get('values')", "body.get('values')" not in code, code)
ok("refuses a values-less action", "no values" in branch.lower())

print("\n== 3. the table comes from the record layout, not the request ==")
ok("table_id = rl.get('tableId')", "rl.get('tableId')" in code)
ok("never body.get('tableId')", "body.get('tableId')" not in code, code)
ok("rowId is the only runtime input, and is int-validated",
   "context" in code and "int(" in code and "row_id <= 0" in code)
ok("record-only: refuses on a page surface", "isinstance(rl, dict)" in code)

print("\n== the config stores field IDS; titles are resolved server-side ==")
ok("resolves ids -> titles from the live catalogue", "field_catalog(" in code)
ok("...for the RECORD's table, not one named by the request", "int(table_id)" in code)
# The row PATCH speaks titles (user_field_names). Storing titles in the config
# instead would break on the first rename -- silently, because the button would
# keep reporting success while writing nothing.
ok("a field id no longer in the table REFUSES", "422" in code and "missing" in code)
# NOT "missing.append appears somewhere" -- it appears in the id-parse branch too,
# so that assertion passed even with this behaviour deleted (caught by mutation,
# 2026-09-12). The guard has to name the BRANCH: an unresolved title must reach
# the refusal list, not fall through.
# T1528 (tokens): matched on the BRANCH BODY, not on a whole line of it.
# My first rewrite of this check asserted `"if title is None:" in code and
# "resolved[title] = " in code`, which a mutation replacing the refusal with a
# bare `continue` passed CLEANLY -- both substrings survive a change that drops
# the field silently, which is the exact behaviour this line exists to forbid.
# The assertion has to say that the unresolved branch COLLECTS.
ok("...rather than being dropped from the write",
   bool(re.search(r"if title is None:\s*\n\s*missing\.append", code))
   and "resolved[title] = " in code)
ok("the refusal NAMES the offending field(s)", "'fields': missing" in code)

print("\n== 4. NOT the form path (the silent one) ==")
ok("branch does not mention skip_edit_roles", "skip_edit_roles" not in code)
ok("branch does not call the form enforcer", "_enforce_form" not in code)
ok("the reason is written down where someone would change it",
   "skip_edit_roles" in branch and "_enforce_form" in branch,
   "the comment must NAME the form path, or the next reader re-routes it there")

print("\n== the client executes it through the ordinary per-row PATCH ==")
cl = open(CLIENT, encoding="utf-8").read()
mw = re.search(r"res\.kind === 'setValues' && res\.written(.*?)\} else if", cl, re.S)
ok("T2700: a press the server carried out writes nothing from the page",
   bool(mw) and "pressWritten(" in mw.group(1) and "patchBrRecord" not in mw.group(1) and "writeLinked" not in mw.group(1))
mc = re.search(r"res\.kind === 'setValues' && res\.tableId(.*?)\} else if", cl, re.S)
ok("the client has a setValues branch", bool(mc))
if mc:
    cb = mc.group(1)
    ok("uses patchBrRecord (the cell-edit path)", "patchBrRecord(" in cb)
    ok("passes pageId AND widgetId (T1269: an unjudgeable write used to pass)",
       "pageId" in cb and "widgetId" in cb)
    ok("records an undo step", "undoStore.record(" in cb)
    ok("does not reach for a bulk or form endpoint", "bulkPatch" not in cb and "form" not in cb.lower())

# -- 5. T1528 dynamic values: the resolver is CALLED, not read ----------------
# Everything above reads source text. This section EXECUTES the function, because
# the property that matters is not "the code mentions the session" but "the value
# that comes out IS the session's". A source scan cannot tell those apart, and the
# negative form ("the raw token is absent from the output") is equally true of a
# write that never happened at all.
print("\n== 5. dynamic values resolve, server-side, from the session ==")
# ROOT on the path so this runs from anywhere, like the source reads above.
sys.path.insert(0, ROOT)                                                      # noqa: E402
from backend.router_actions import _resolve_dynamic_value, _DYNAMIC_SOURCES   # noqa: E402
from fastapi import HTTPException as _HX                                      # noqa: E402
import datetime as _d                                                         # noqa: E402

SESSION = {"session": {"login": "Ada@Example.COM"}}


def raises(fn, code):
    try:
        fn()
    except _HX as e:
        return e.status_code == code
    return False


# Literals are untouched -- including the ones that look falsy. 0, False and ''
# are VALUES; a resolver treating them as "nothing to do" would be
# indistinguishable from one that dropped them.
ok("a string literal passes through", _resolve_dynamic_value("hello", SESSION) == "hello")
ok("0 is a value, not an absence", _resolve_dynamic_value(0, SESSION) == 0)
ok("False is a value, not an absence", _resolve_dynamic_value(False, SESSION) is False)
ok("empty string is a value, not an absence", _resolve_dynamic_value("", SESSION) == "")

# The mechanism RAN: compared against a freshly computed answer, not against the
# absence of a token.
ok("today resolves to today's date",
   _resolve_dynamic_value({"mode": "dynamic", "src": "today"}, SESSION)
   == _d.datetime.now().strftime("%Y-%m-%d"))
ok("now resolves to a date-TIME", "T" in _resolve_dynamic_value({"mode": "dynamic", "src": "now"}, SESSION))

# THE SECURITY ONE. The value must equal the SESSION's identity. Asserting only
# that the token is gone would pass for ANY substitution, including one taken
# from the request body.
ok("currentUser resolves to the SESSION's login",
   _resolve_dynamic_value({"mode": "dynamic", "src": "currentUser"}, SESSION) == "ada@example.com")
ok("...and ignores an identity the caller tried to supply",
   _resolve_dynamic_value({"mode": "dynamic", "src": "currentUser", "login": "attacker@example.org"},
                          SESSION) == "ada@example.com")
ok("no signed-in user -> 503, never an empty author",
   raises(lambda: _resolve_dynamic_value({"mode": "dynamic", "src": "currentUser"}, {}), 503))

# An unknown source refuses. Passing it through stores the raw dict in the field;
# dropping it writes nothing while still reporting success. Both are silent.
ok("an unknown source refuses (422)",
   raises(lambda: _resolve_dynamic_value({"mode": "dynamic", "src": "yesterday"}, SESSION), 422))
ok("a dict that is not a dynamic value refuses (422)",
   raises(lambda: _resolve_dynamic_value({"foo": "bar"}, SESSION), 422))
# -- T2009: the calendar sources. Pinned on the PURE function with fixed dates,
# because "resolves to something" (below) would pass for an off-by-one.
from backend.router_actions import _relative_ymd                              # noqa: E402
_D = _d.date
CAL = [
    # (today, src, expected)               why this row exists
    (_D(2026, 10, 23), "tomorrow",         "2026-10-24"),  # Friday -> Saturday: calendar, not working days
    (_D(2026, 1, 31),  "tomorrow",         "2026-02-01"),  # month boundary
    (_D(2026, 12, 31), "tomorrow",         "2027-01-01"),  # year boundary
    (_D(2026, 10, 23), "nextMonday",       "2026-10-26"),  # Friday
    (_D(2026, 10, 26), "nextMonday",       "2026-11-02"),  # ON a Monday: a week later, never today
    (_D(2026, 11, 1),  "nextMonday",       "2026-11-02"),  # Sunday: the very next day
    (_D(2026, 10, 23), "firstOfNextMonth", "2026-11-01"),
    (_D(2026, 12, 15), "firstOfNextMonth", "2027-01-01"),  # December -> January of the next year
    (_D(2026, 1, 31),  "firstOfNextMonth", "2026-02-01"),  # day 31 must not overflow into March
    (_D(2026, 10, 23), "inOneWeek",        "2026-10-30"),
    (_D(2026, 12, 28), "inOneWeek",        "2027-01-04"),  # year boundary
    (_D(2026, 10, 23), "inOneMonth",       "2026-11-23"),
    (_D(2026, 1, 31),  "inOneMonth",       "2026-02-28"),  # no 31 Feb -> last day, never March
    (_D(2028, 1, 31),  "inOneMonth",       "2028-02-29"),  # leap year
    (_D(2026, 12, 15), "inOneMonth",       "2027-01-15"),  # December -> January
]
for today, s, want in CAL:
    got = _relative_ymd(s, today)
    ok("%s on %s -> %s" % (s, today.isoformat(), want), got == want, got)
ok("tomorrow via the resolver = the clock's tomorrow",
   _resolve_dynamic_value({"mode": "dynamic", "src": "tomorrow"}, SESSION)
   == (_d.date.today() + _d.timedelta(days=1)).strftime("%Y-%m-%d"))

# -- T2035: next Friday AFTER max(today, the field's current value), pure helper first.
from backend.action_dynamic_values import _next_weekday_after, VALUE_SOURCES   # noqa: E402
FRI = [
    (_D(2026, 10, 26), "2026-10-30"),  # Monday -> that week's Friday
    (_D(2026, 10, 30), "2026-11-06"),  # ON a Friday -> a week later, never the same day
    (_D(2026, 10, 31), "2026-11-06"),  # Saturday -> next Friday
    (_D(2026, 12, 28), "2027-01-01"),  # year boundary
]
for base, want in FRI:
    got = _next_weekday_after(base, 4).strftime("%Y-%m-%d")
    ok("next Friday after %s -> %s" % (base.isoformat(), want), got == want, got)
_today = _d.date.today()
def _fri(v):
    return _resolve_dynamic_value({"mode": "dynamic", "src": "nextFridayAfterValue"}, SESSION, v)
_far = (_today + _d.timedelta(days=40))
ok("extend: a value far in the future is the base (never shortened)",
   _fri(_far.isoformat()) == _next_weekday_after(_far, 4).strftime("%Y-%m-%d"))
ok("extend: an empty value counts from today",
   _fri(None) == _next_weekday_after(_today, 4).strftime("%Y-%m-%d"))
ok("extend: a past value counts from today",
   _fri((_today - _d.timedelta(days=30)).isoformat()) == _next_weekday_after(_today, 4).strftime("%Y-%m-%d"))
ok("extend: a datetime-shaped value uses its date part",
   _fri(_far.isoformat() + "T10:00:00Z") == _next_weekday_after(_far, 4).strftime("%Y-%m-%d"))
# -- T2607: whole weeks after max(today, the field's date).
for _src, _n in (("oneWeekAfterValue", 1), ("twoWeeksAfterValue", 2), ("fourWeeksAfterValue", 4)):
    def _wk(v, src=_src):
        return _resolve_dynamic_value({"mode": "dynamic", "src": src}, SESSION, v)
    ok(_src + ": counts from the date of the row and keeps the weekday",
       _wk(_far.isoformat()) == (_far + _d.timedelta(weeks=_n)).isoformat())
    ok(_src + ": an empty or a past date counts from today",
       {_wk(None), _wk((_today - _d.timedelta(days=9)).isoformat())} == {(_today + _d.timedelta(weeks=_n)).isoformat()})
    ok(_src + ": the server reads the row for it", _src in VALUE_SOURCES)
ok("nextFridayAfterValue is declared a VALUE source (router reads the row for it)",
   "nextFridayAfterValue" in VALUE_SOURCES and "nextFridayAfterValue" in _DYNAMIC_SOURCES)
_ra = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "router_actions.py")).read()
ok("router reads the row through get_table_record (the scoped read) for a VALUE source",
   "get_table_record(table_id=str(table_id), row_id=row_id, pageId=None, widgetId=None, current=ctx)" in _ra
   and "_resolve_dynamic_value(val, ctx, base_value(val, title, cur_row, id_to_title))" in _ra)

# -- T2624: the value of another field ("paid" takes "amount").
from backend.action_dynamic_values import base_value   # noqa: E402
_copy = {"mode": "dynamic", "src": "otherField", "field": "field_7"}
_names = {7: "Amount", 8: "Paid"}
def _copied(row, val=_copy):
    try:
        return _resolve_dynamic_value(val, SESSION, base_value(val, "Paid", row, _names))
    except _HX as e:
        return e.status_code
ok("otherField: the named field, not the one it writes", _copied({"Amount": 980.5, "Paid": 0}) == 980.5)
ok("otherField: a whole number has no decimals, an empty field stays empty", str(_copied({"Amount": 3.0})) == "3" and _copied({"Amount": None}) is None)
ok("otherField: a field the person cannot see is refused, not written as empty", _copied({"Paid": 1}) == 422)
ok("otherField: a deleted field, no field, a list: refused", [_copied({"Amount": 1}, {**_copy, "field": f}) for f in ("field_99", "", None)] == [422] * 3 and _copied({"Amount": [1]}) == 422)
ok("otherField is a VALUE source (the server reads the row for it)", "otherField" in VALUE_SOURCES)

ok("every DECLARED source actually resolves to something",
   all(_resolve_dynamic_value({"mode": "dynamic", "src": s}, SESSION, "2026-12-26") is not None
       for s in _DYNAMIC_SOURCES))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
