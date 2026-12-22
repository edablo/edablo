#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_form.py -- T1400: the printed multi-step form is the
form the screen shows, filled with the draft. Pure python on a literal form +
field map; the role strip is a literal set. Self-skips when the import chain is
unavailable (CI without backend deps).
    python3 backend/scripts/test_pdf_form.py
"""
import os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_form import blank_record, pick_form, render_wizard_html, step_bar_html
    from backend.pdf_record import _RecordCtx
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_form", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

def fw(key, fid, extra=None):
    return {key: {'type': 'field', 'config': dict({'fieldId': 'field_%d' % fid, 'lastKnownTitle': key}, **(extra or {}))}}

# The sandbox form f_t1306wiz, literally: Basics(Name) / Details(Notes, Budget)
FORM = {'formId': 'f_t1306wiz', 'name': 'T1306 wizard', 'sections': [
    {'id': 's_who', 'header': {'visible': True, 'title': 'Basics', 'frameStyle': 'none', 'bgColor': 'none', 'buttons': [], 'print': True},
     'body': {'kind': 'composer', 'grid': [{'i': 'w_name', 'x': 0, 'y': 0, 'w': 24, 'h': 4}], 'widgets': fw('w_name', 11714, {'required': True})}},
    {'id': 's_more', 'header': {'visible': True, 'title': '', 'frameStyle': 'none', 'bgColor': 'none', 'buttons': [], 'print': True},
     'body': {'kind': 'composer', 'grid': [{'i': 'w_notes', 'x': 0, 'y': 0, 'w': 24, 'h': 4}, {'i': 'w_budget', 'x': 0, 'y': 4, 'w': 12, 'h': 4}],
              'widgets': dict(fw('w_notes', 11720), **fw('w_budget', 11718))}},
]}
FMAP = {11714: ('Name', 'text'), 11720: ('Notes', 'long_text'), 11718: ('Budget', 'number')}   # model = the field type NAME, as field_catalog yields it
CURRENT = {'tenant_id': 'sandbox', 'roles': ['owner'], 'user': {}, 'session': {}}
ROLES = {'owner'}

# 1. blank_record: every readable field present (typed value or ''), blocked field absent
rec = blank_record(FMAP, {'Name': 'Pila B03', 'Budget': 1200}, {'field_11718'})
ok('blank_record: readable fields present, untyped as empty string', rec == {'Name': 'Pila B03', 'Notes': ''}, rec)
ok('blank_record: a value typed into a role-blocked field is NOT carried', 'Budget' not in rec)
ok('blank_record: a non-dict draft is an empty draft', blank_record(FMAP, None, set()) == {'Name': '', 'Notes': '', 'Budget': ''})

# 2. pick_form mirrors the modal (T913/T927): unset -> None, gone -> None, pinned -> that form
cfg = {'forms': [FORM, {'formId': 'other', 'sections': []}]}
ok('pick_form: unset formId opens nothing (no default, no first form)', pick_form(cfg, '') is None)
ok('pick_form: deleted formId is the answer, not some other form', pick_form(cfg, 'gone') is None)
ok('pick_form: pinned form', pick_form(cfg, 'f_t1306wiz') is FORM)

# 3. the paint: whole form as steps, draft filled, blanks blank, current step marked
ctx = _RecordCtx(938, None, blank_record(FMAP, {'Name': 'Pila B03'}, set()), FMAP, {}, CURRENT)
html = render_wizard_html(FORM, ctx, ROLES, 1)
steps = re.findall(r'<span class="wz-step( wz-cur)?"><span class="wz-n">(\d)</span>([^<]*)</span>', html)
ok('step bar: every step named, blank title -> "Step N", the current one marked',
   steps == [('', '1', 'Basics'), (' wz-cur', '2', 'Step 2')], steps)
ok('typed value on paper under its label', 'Name' in html and 'Pila B03' in html)
ok('untyped field still printed as a labelled blank (Notes, Budget)', 'Notes' in html and 'Budget' in html)
ok('both steps painted, in order', html.find('Basics') < html.find('Pila B03') < html.find('Notes'))
ok('nothing but the draft as values: no stray number for Budget', not re.search(r'Budget[^<]*</[^>]+>\s*<[^>]*>\s*\d', html))

# 4. role strip: a blocked field vanishes from the paper entirely (label included)
ctx2 = _RecordCtx(938, None, blank_record(FMAP, {'Budget': 1200}, {'field_11718'}), FMAP, {}, CURRENT)
html2 = render_wizard_html(FORM, ctx2, ROLES, 0)
ok('role-blocked field: neither label nor value on paper', 'Budget' not in html2 and '1200' not in html2, html2)
ok('step clamp: out-of-range / junk step marks the last / first step',
   ' wz-cur"><span class="wz-n">2' in render_wizard_html(FORM, ctx, ROLES, 9) and ' wz-cur"><span class="wz-n">1' in render_wizard_html(FORM, ctx, ROLES, 'x'))
ok('step_bar_html escapes titles', '&lt;b&gt;' in step_bar_html([{'header': {'title': '<b>'}}], 0))
ok('a form with no sections -> placeholder', 'Nothing to print' in render_wizard_html({'sections': []}, ctx, ROLES, 0))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
