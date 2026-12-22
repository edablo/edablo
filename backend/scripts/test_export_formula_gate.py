#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2411 p.1-3 -- export neutralises formulas, asks allowExport for scoped/record, caps.
  python3 backend/scripts/test_export_formula_gate.py
"""
import os, sys, io, csv
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_export as E                  # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

# ── p.1 CSV
rows = [{"kind": "data", "cells": ["=1+1", "-5", -5, "+48 000 100 200", "@SUM(A1)", "+cmd|' /C calc'!A0", "plain", 3.5, "\tx", "=HYPERLINK(\"http://e\")"], "chips": []}]
out = E._write_csv(["h1", "=bad", "a", "b", "c", "d", "e", "f", "g", "h"], rows).decode("utf-8-sig")
r = list(csv.reader(io.StringIO(out)))
check('csv: header starting with = is neutralised', r[0][1] == "'=bad", r[0])
c = r[1]
check('csv: =1+1 text gets an apostrophe', c[0] == "'=1+1", c[0])
check('csv: text "-5" stays (a number-ish string)', c[1] == "-5", c[1])
check('csv: real number -5 stays a number', c[2] == "-5", c[2])
check('csv: +48 phone stays', c[3] == "+48 000 100 200", c[3])
check('csv: @SUM neutralised', c[4] == "'@SUM(A1)", c[4])
check('csv: DDE +cmd| neutralised', c[5].startswith("'+cmd"), c[5])
check('csv: plain text and 3.5 untouched', c[6] == "plain" and c[7] == "3.5", c)
check('csv: tab lead neutralised', c[8].startswith("'"), c[8])
check('csv: HYPERLINK neutralised', c[9].startswith("'=HYPERLINK"), c[9])

# ── p.1 XLSX
try:
    from openpyxl import load_workbook
    data = E._write_xlsx(["=h"], [{"kind": "data", "cells": ["=1+1"], "chips": []}, {"kind": "data", "cells": [-5], "chips": []}], [""], "T")
    ws = load_workbook(io.BytesIO(data)).active
    check('xlsx: "=1+1" is a string cell, not a formula', ws["A2"].data_type == "s" and ws["A2"].value == "=1+1", (ws["A2"].data_type, ws["A2"].value))
    check('xlsx: header "=h" is a string cell', ws["A1"].data_type == "s", ws["A1"].data_type)
    check('xlsx: number -5 stays numeric', ws["A3"].data_type == "n" and ws["A3"].value == -5, (ws["A3"].data_type, ws["A3"].value))
except ImportError:
    print("SKIP xlsx: openpyxl missing")

# ── p.2 allowExport on scoped / record
E.require_table_in_tenant = lambda t, ten: None
E._perm_is_widget_accessible = lambda *a, **k: True
class Stop(Exception): pass
E._field_map = lambda tid: (_ for _ in ()).throw(Stop())     # first thing after the gates
E._require_export_table = lambda *a: None
E._require_record_export_table = lambda *a: None   # T2455: the card binding has its own suite (test_t2455_section_header_ops)
USER = {'tenant_id': 't', 'session': {'login': 'a@x'}, 'user': {'roles': ['role1'], 'role': 'role1'}}
def run(ctx, allow, body, user=USER, open_=False):
    E._perm_resolve_op_context = lambda *a, **k: ctx
    E._perm_widget_op_allowed = lambda cur, w, op: allow
    E._perm_record_op_allowed = lambda cur, ws, op: allow
    import backend.bulk_guard as BG
    BG.create_open_without_widget = lambda cur: open_
    try:
        E._build_export(5, body, user)
        return 200
    except Stop:
        return 'passed'
    except HTTPException as e:
        return e.status_code
check('record context with allowExport off -> 403', run(('record', [{}]), False, {}) == 403)
check('record context with allowExport on passes', run(('record', [{}]), True, {}) == 'passed')
check('scoped, no widget named, ordinary role -> 403', run(('scoped', None), True, {'scopeRowIds': [1]}) == 403)
check('scoped, no widget named, owner/designer/token passes', run(('scoped', None), True, {'scopeRowIds': [1]}, open_=True) == 'passed')
os.environ.pop('EXPORT_LEGACY_SCOPED', None)
check('scoped with a widget that resolves nowhere -> 403 (T2455: the legacy shape is off by default)', run(('scoped', None), True, {'scopeRowIds': [1], 'widgetId': 'w'}) == 403)
os.environ['EXPORT_LEGACY_SCOPED'] = '1'
check('...EXPORT_LEGACY_SCOPED=1 lets it through again', run(('scoped', None), True, {'scopeRowIds': [1], 'widgetId': 'w'}) == 'passed')
os.environ.pop('EXPORT_LEGACY_SCOPED')

# ── p.3 caps
E._field_map = lambda tid: {}
check('too many columns -> 422', run(('widget', {}), True, {'columns': [{}] * (E._MAX_EXPORT_COLUMNS + 1)}) == 422)
check('too many group levels -> 422', run(('widget', {}), True, {'groupBy': [{}] * (E._MAX_EXPORT_GROUPS + 1)}) == 422)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
