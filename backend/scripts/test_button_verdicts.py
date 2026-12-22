#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2001: server verdicts for record-surface BUTTON rules (backend/section_rules.py).

The client evaluates a button's `visibleWhen` against the row it received -- and
on northwind table 859 every controller checkbox is field_meta roleAccess ['owner'],
so for any other role the row arrives without it and the browser would show the
button whatever the rule says. section_verdicts() therefore answers button rules
on the WHOLE row (before the strip) and ships `btn:<buttonId>` booleans next to
the section verdicts. Its client twin is frontend/scripts/test_button_condition.cjs.

Pure stdlib + temp files -- no DB, no FastAPI.
Run: python3 backend/scripts/test_button_verdicts.py   (exit 0 = all passed).
"""
import json
import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

from backend import section_rules as sr  # noqa: E402

n = 0
failed = 0


def ok(cond, label):
    global n, failed
    n += 1
    if not cond:
        failed += 1
        print("FAIL %d: %s" % (n, label))
    else:
        print("PASS %d: %s" % (n, label))


def rule(fid, val):
    return {"logicalOperator": "and", "conditions": [
        {"field": fid, "fieldUidt": "Checkbox", "operator": "boolean", "value": val}]}


def btn(bid, vw=None):
    b = {"buttonId": bid, "label": bid, "action": {"kind": "url", "url": "https://example.com"}}
    if vw is not None:
        b["visibleWhen"] = vw
    return b


LAYOUT = {"layouts": [{"layoutId": "rl_default", "sections": [
    {"id": "sec_zad",
     "header": {"title": "Zadania", "visibleWhen": rule("field_1", "true"),
                "buttons": [btn("b_office", rule("field_2", "true")),
                            btn("b_prod", rule("field_2", "false")),
                            btn("b_plain")]},
     "body": {"grid": [{"i": "w_txt"}], "widgets": {
         "w_txt": {"type": "text", "config": {"buttons": [btn("b_txt", rule("field_2", "true"))]}},
         "w_fld": {"type": "field", "config": {"fieldId": "field_1"}}}}},
    {"id": "sec_ghost",
     "header": {"title": "Ghost", "buttons": [btn("b_ghost", rule("field_999", "true")),
                                               btn("b_stat", {"source": "stat", "stat": {}})]}},
]}]}

FIELDS = [(1, "Czy wyswietlac w zadaniach", "booleanfield"), (2, "Pracownik biurowy", "booleanfield")]

tmp = tempfile.mkdtemp(prefix="t2001_verdicts_")
live = os.path.join(tmp, "859.json")
with open(live, "w", encoding="utf-8") as f:
    json.dump(LAYOUT, f)
# Point both namespaces at the fixture: the real resolver needs a tenant dir.
sr._layout_path = lambda table_id, tenant_id, ns: live

office = {"Czy wyswietlac w zadaniach": True, "Pracownik biurowy": True}
prod = {"Czy wyswietlac w zadaniach": True, "Pracownik biurowy": False}

v = sr.section_verdicts(859, office, FIELDS, "northwind")
ok(v.get("sec_zad") is True, "section verdict still produced (no regression)")
ok(v.get("btn:b_office") is True, "office row: office button shown")
ok(v.get("btn:b_prod") is False, "office row: production button hidden")
ok(v.get("btn:b_txt") is True, "button in a body widget (Text block) answered too")
ok("btn:b_plain" not in v, "button without a rule gets no entry (client shows it)")
ok("btn:b_ghost" not in v, "rule on a field the table does not have: no entry (fail-open)")
ok("btn:b_stat" not in v, "stat-arm rule is not answered here")

v2 = sr.section_verdicts(859, prod, FIELDS, "northwind")
ok(v2.get("btn:b_office") is False and v2.get("btn:b_prod") is True, "production row: the opposite pair")

ok(all(k == "sec_zad" or k.startswith(sr.BUTTON_KEY_PREFIX) for k in v), "every button key carries the btn: prefix")
ok(sr.section_verdicts(859, {}, FIELDS, "northwind") == {}, "empty row: nothing answered")

print("\n%d checks, %d failed" % (n, failed))
sys.exit(1 if failed else 0)
