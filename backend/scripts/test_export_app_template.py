#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_export_app_template.py -- T2294 S6: "Save as template".

The exporter's promise is three sentences, and each is asserted on the PURE
half (build_template), with no Baserow and no tenant:
  1. STRUCTURE ONLY -- it takes field definitions and page configs; there is no
     row anywhere in its input, and none in its output.
  2. NO ID SURVIVES -- every table and field id of the source tenant becomes a
     placeholder, so the template cannot point back at the tenant it came from.
  3. WHAT IT WRITES APPLIES -- the exported file validates and the real apply
     engine builds it on an (in-memory) empty tenant.
And what it cannot carry is NAMED, not dropped in silence.
    python3 backend/scripts/test_export_app_template.py
"""
import json, os, shutil, sys, tempfile
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2294x_")
os.environ["PANEL_DATA_DIR"] = _TMP
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.scripts.export_app_template import build_template, slug
    from backend import app_templates as at
    from backend import app_template_apply as ap
    from backend.scripts.app_template_fake import FakeBaserow
except Exception as e:   # noqa: BLE001
    skip_import("test_export_app_template", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

TABLES = [
    {'id': 501, 'name': 'Klienci', 'fields': [
        {'id': 9001, 'name': 'Nazwa', 'type': 'text', 'primary': True},
        {'id': 9002, 'name': 'E-mail', 'type': 'email'},
        {'id': 9003, 'name': 'Zamówienia - Klient', 'type': 'link_row', 'link_row_table_id': 502, 'link_row_related_field_id': 9012},
        {'id': 9004, 'name': 'Suma', 'type': 'formula'},
        {'id': 9005, 'name': 'Opiekun', 'type': 'link_row', 'link_row_table_id': 777},
    ]},
    {'id': 502, 'name': 'Zamówienia', 'fields': [
        {'id': 9011, 'name': 'Numer', 'type': 'text', 'primary': True},
        {'id': 9012, 'name': 'Klient', 'type': 'link_row', 'link_row_table_id': 501, 'link_row_related_field_id': 9003},
        {'id': 9013, 'name': 'Status', 'type': 'single_select',
         'select_options': [{'id': 1, 'value': 'Nowe', 'color': 'blue'}, {'id': 2, 'value': 'Zakończone', 'color': 'green'}]},
        {'id': 9014, 'name': 'Kwota', 'type': 'number', 'number_decimal_places': 2},
        {'id': 9015, 'name': 'Termin', 'type': 'date', 'date_include_time': False},
    ]},
]
PAGE = {'pageId': 'x_src', 'label': 'Zamówienia', 'icon': 'ClipboardList', 'config': at.list_page_config(502, [9011, 9013, 9014, 9004], 'Zamówienia', 'src')}
PAGE['config'].update({'pageId': 'x_src', '_rev': 12, '_gridRes': 2})

tpl, warnings = build_template(TABLES, [PAGE], template_id='exported', label='Exported app',
                               description='', category='other', icon='Boxes')
raw = json.dumps(tpl, ensure_ascii=False)

ok('the exported template validates', at.validate_template(tpl) == [], at.validate_template(tpl))
ok('STRUCTURE ONLY: every table has an empty rows list', all(t['rows'] == [] for t in tpl['tables']))
ok('NO ID SURVIVES: no source table id', '501' not in raw and '"502"' not in raw, raw[:200])
ok('NO ID SURVIVES: no exported field id', not any(f'field_{i}' in raw for i in (9001, 9002, 9011, 9012, 9013, 9014, 9015)))
ok('table and field keys are template-safe', [t['key'] for t in tpl['tables']] == ['klienci', 'zamowienia'], [t['key'] for t in tpl['tables']])
ok('select options carried with value and colour',
   [(o['label'], o['color']) for f in tpl['tables'][1]['fields'] if f['key'] == 'status' for o in f['options']]
   == [('Nowe', 'blue'), ('Zakończone', 'green')])
ok('number and date settings carried', next(f for f in tpl['tables'][1]['fields'] if f['key'] == 'kwota')['decimals'] == 2)
links = [(t['key'], f['key'], f['to']) for t in tpl['tables'] for f in t['fields'] if f['type'] == 'link_row']
ok('a two-way link is exported ONCE (apply creates the reverse side itself)', len(links) == 1, links)
ok('...and the side that stays is the one a person named, not the automatic reverse',
   links == [('zamowienia', 'klient', 'klienci')], links)
ok('the page became an inline layout with placeholders',
   '{{table:zamowienia}}' in raw and '{{field:zamowienia__status}}' in raw)
ok('page identity and revision are not carried', not any(k in tpl['pages'][0]['pageConfig'] for k in ('pageId', '_rev', '_gridRes')))
w = ' | '.join(warnings)
ok('a field a template cannot create is NAMED', 'Suma' in w and 'formula' in w, w)
ok('a link out of the export is NAMED', 'Opiekun' in w and '777' in w, w)
ok('a page column that lost its field is NAMED', 'field_9004' in w, w)

# ---- it applies ------------------------------------------------------------
os.makedirs(os.path.join(_TMP, 'tx'), exist_ok=True)
fb = FakeBaserow()
rec = ap.apply('tx', 5, tpl, fb, lang='en', sample_rows=True, me={'name': 'a', 'email': 'a@b.c'})
live = {t['name'] for t in fb.tables.values() if not t['trashed']}
ok('the exported template applies on an empty tenant', live == {'Klienci', 'Zamówienia'} and len(rec['pages']) == 1, live)
from backend.tenant_paths import page_configs_dir, NS_DRAFT  # noqa: E402
cfg = json.dumps(json.load(open(os.path.join(page_configs_dir('tx', NS_DRAFT), rec['pages'][0] + '.json'))))
ok('...and its page points at the NEW table and fields', f'"{rec["tables"]["zamowienia"]}"' in cfg and '{{' not in cfg)

taken = set()
ok('slug: Polish letters, spaces, digits first', [slug('Zamówienia 2024', taken, 'f'), slug('2 etap', taken, 'f'), slug('Zamówienia 2024', taken, 'f')]
   == ['zamowienia_2024', 'f_2_etap', 'zamowienia_2024_2'])

shutil.rmtree(_TMP, ignore_errors=True)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
