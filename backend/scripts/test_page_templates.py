#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_page_templates.py -- T1542: a template REFUSES before it
applies. Pure stdlib: the tenant's field catalogue is passed in, so the whole
refusal path runs without a server, a tenant or a browser.
    python3 backend/scripts/test_page_templates.py

WHY THE REFUSAL IS THE SUBJECT AND THE HAPPY PATH IS THE FOOTNOTE (the maintainer,
2026-09-08): "a silent template that attaches itself to the wrong table is worse
than an empty page". A layout pointed at a table with no status field does not
throw -- it renders, empty, and the owner concludes the panel does not work. The
expensive failure here is not a crash, it is a page that LOOKS configured.

So the assertions below check that each way of being wrong is (a) caught and
(b) NAMED in the words the template used, because the person reading the message
is choosing a table in a picker, not debugging field ids.
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.page_templates import (load_catalog, load_template, validate_mapping,
                                        render, TemplateProblem)
except Exception as e:   # noqa: BLE001
    skip_import("test_page_templates", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

TPL = {
    'id': 'demo', 'label': 'Demo',
    'requires': [
        {'key': 'main',   'kind': 'table', 'label': 'Tabela zlecen'},
        {'key': 'status', 'kind': 'field', 'table': 'main', 'fieldType': 'singleselectfield', 'label': 'Pole statusu'},
    ],
    'pageConfig': {'_v': 3, 'views': [{'t': '{{table:main}}', 'c': '{{field:status}}', 'raw': '{{fieldId:status}}'}]},
}
# tenant reality: table 938 has a single-select (11717) and a text field (11714)
CATALOG = {938: {11717: 'singleselectfield', 11714: 'textfield'}, 999: {7: 'textfield'}}
GOOD = {'tables': {'main': 938}, 'fields': {'status': 11717}}

print("== REFUSALS -- each way of being wrong, and whether it is NAMED ==")
p = validate_mapping(TPL, {'tables': {}, 'fields': {}}, CATALOG)
ok("no table picked -> refused", len(p) >= 1, p)
ok("...and the message names the table by its template label", any('Tabela zlecen' in x for x in p), p)

p = validate_mapping(TPL, {'tables': {'main': 938}, 'fields': {}}, CATALOG)
ok("no field picked -> refused", len(p) == 1, p)
ok("...named by its template label, not by key", any('Pole statusu' in x for x in p), p)

p = validate_mapping(TPL, {'tables': {'main': 938}, 'fields': {'status': 11714}}, CATALOG)
ok("WRONG TYPE (text where single select is required) -> refused", len(p) == 1, p)
ok("...and the message says BOTH what is needed and what was chosen",
   any('single select' in x and 'text' in x for x in p), p)

p = validate_mapping(TPL, {'tables': {'main': 938}, 'fields': {'status': 7}}, CATALOG)
ok("field from ANOTHER table -> refused", len(p) == 1, p)
ok("...and says so plainly", any('not in the chosen table' in x for x in p), p)

p = validate_mapping(TPL, {'tables': {'main': 555}, 'fields': {'status': 11717}}, CATALOG)
ok("table the tenant does not have -> refused", len(p) >= 1, p)

print("\n== the happy path, which is only reachable through the above ==")
ok("a correct mapping has NO problems", validate_mapping(TPL, GOOD, CATALOG) == [])
out = render(TPL, GOOD)
v = out['views'][0]
ok("{{table:main}} -> the id as a STRING (page configs carry it that way)", v['t'] == '938', v)
ok("{{field:status}} -> field_<id> (the column key)", v['c'] == 'field_11717', v)
ok("{{fieldId:status}} -> the bare id", v['raw'] == '11717', v)
ok("nothing unsubstituted survives", '{{' not in str(out), out)

print("\n== render REFUSES rather than writing a placeholder into a live page ==")
try:
    render(TPL, {'tables': {}, 'fields': {}})
    ok("unmapped placeholder raises", False, 'no exception')
except TemplateProblem as e:
    ok("unmapped placeholder raises", True)
    ok("...naming the placeholder it could not fill", 'table:main' in str(e), str(e))

print("\n== the shipped catalogue is real and self-consistent ==")
cat = load_catalog()
ok("at least the three templates the decision names", len(cat) >= 3, [c['id'] for c in cat])
ok("none is broken/unparseable", not [c for c in cat if c.get('broken')],
   [c['id'] for c in cat if c.get('broken')])
for c in cat:
    t = load_template(c['id'])
    ok(f"{c['id']}: loads", bool(t))
    keys = {r['key'] for r in t.get('requires', [])}
    import re as _re
    used = {m.group(1) for m in _re.finditer(r'\{\{(?:table|field|fieldId):([A-Za-z0-9_]+)\}\}',
                                             __import__('json').dumps(t.get('pageConfig')))}
    # Every placeholder must be declared: an undeclared one is a field the picker
    # never asks for and render() would then refuse at apply time -- a template
    # that cannot be applied at all, discovered by the first person who tries it.
    ok(f"{c['id']}: every placeholder is a declared requirement", used <= keys, sorted(used - keys))
    ok(f"{c['id']}: every requirement is actually used", keys <= used | {'main'}, sorted(keys - used))

print("\n== a template does not carry a value the write path overwrites ==")
for c in cat:
    t = load_template(c['id'])
    # _gridRes is stamped on write. A template carrying one would be ignored, and
    # a number that looks authoritative while being ignored misleads the next author.
    ok(f"{c['id']}: no _gridRes in pageConfig", '_gridRes' not in (t.get('pageConfig') or {}))

print("\n== path safety: the id is used as a FILE NAME ==")
for bad in ('../etc/passwd', 'a/b', '..', 'A' * 200, ''):
    ok(f"rejects {bad[:18]!r}", load_template(bad) is None)

# ---- T2297: every page template speaks all five panel languages ---------------
from backend.page_templates import missing_translations, localized, LANGS, page_config_texts  # noqa: E402
for _c in load_catalog():
    _tpl = load_template(_c['id'])
    _m = missing_translations(_tpl)
    ok(f"{_c['id']}: label, description, requirement labels and every widget text in {'/'.join(LANGS)}", not _m, _m[:6])
    for _lang in LANGS[2:]:
        _loc = localized(_tpl, _lang)
        ok(f"{_c['id']}/{_lang}: localized() changes the label (a real block, not English)", _loc['label'] != _tpl['label'], _loc['label'])
_tpl = load_template(load_catalog()[0]['id'])
_one = sorted(page_config_texts(_tpl))[0]
(_tpl.get('de') or {}).get('texts', {}).pop(_one, None)
ok('one German widget text removed -> incomplete, and named', f'de: texts["{_one}"]' in missing_translations(_tpl), missing_translations(_tpl))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
