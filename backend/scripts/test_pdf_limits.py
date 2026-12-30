#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2493 (Gemini re-audit, R2-67/68/70/71/75): one printed document has a size, a wrong
number does not break it, nothing is dropped silently, and an error text stays in the log.

    python3 backend/scripts/test_pdf_limits.py
"""
import base64
import io
import json
import os
import sys
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from PIL import Image
    from backend import (pdf_chart, pdf_gotenberg, pdf_images, pdf_instruments as PI, pdf_map, pdf_prodtree, pdf_route,
                         pdf_sanitize, pdf_views as V, pdf_widget as W, router_chart, router_pdf)
    from backend.pdf_limits import PrintError, cap_state, doc_notes_html, reset_doc_notes
except Exception as e:   # noqa: BLE001
    skip_import("test_pdf_limits", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)[:300]) if (extra and not cond) else ""))


def safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception as exc:   # noqa: BLE001 -- the assertion reads it
        return 'RAISED %s: %s' % (type(exc).__name__, exc)


INF, NAN = float('inf'), float('nan')
CUR = {'tenant_id': 't1', 'user': {'id': 1, 'role': 'owner', 'roles': ['owner']}}
rows = lambda n, **v: [{'kind': 'data', 'rowid': i, 'label': '', 'val': {'f': 'r%d' % i, **v}, 'chips': {}} for i in range(n)]
card = {'slot1FieldId': 'f'}

# 1. ceilings, each with a sentence
reset_doc_notes()
st = cap_state({'columns': [{'fieldId': 'f'}] * 250, 'scheduler': {'lanes': [{'key': 1}] * 900, 'blocks': 'x'},
                'calendar': {'days': ['2026-01-01'] * 1000}, 'matrix': {'cols': [{}, 5, None]}})
ok('lists of a state are bounded', (len(st['columns']), len(st['scheduler']['lanes']), len(st['calendar']['days'])) == (200, 500, 366))
ok('a list of the wrong shape becomes an empty one', st['scheduler']['blocks'] == [] and st['matrix']['cols'] == [{}], st['matrix'])
notes = doc_notes_html()
ok('every cut is announced on the document', all(t in notes for t in ('200 of 250 columns', '500 of 900 scheduler lanes', '366 of 1000 calendar days')), notes)
h = safe(V._render_kanban, rows(3000, s='a'), {'stackFieldId': 's', 'columns': [{'key': 'a'}]}, card, {})
ok('a board column says how many cards it left out', h.count('class="cd ') == 400 and '+ 2600 more cards' in h, h[-200:])
h = safe(V._render_tree, rows(2500), {'rows': {str(i): {'depth': 10 ** 9} for i in range(2500)}}, card, {})
ok('a tree is bounded, in rows and in depth', h.count('tr-row') == 2000 and '+ 500 more records' in h and 'margin-left:168px' in h, h[-200:])
V._build_export = lambda *a, **k: (['A'] * 200, [{'kind': 'data', 'rowid': i, 'cells': ['x'] * 200, 'chips': []} for i in range(2500)], ['textfield'] * 200, False)
V._field_map = lambda t: {}
h = safe(V._render_table, {'id': 'w', 'type': 'table'}, {'tableId': 1, 'columns': [{'fieldId': 'field_1'}]}, CUR, 'p')
ok('a table is bounded by its cells', h.count('<td') == 400_000 and '+ 500 more rows' in h, h[-200:])
h = safe(pdf_prodtree.render_prodtree, {'prodtree': {'groups': [{'label': 'g', 'depth': INF, 'more': NAN, 'chips': [{'label': 'c', 'done': INF}] * 1000}]}})
ok('production tree: chips bounded, Infinity is a zero', '+ 700 more steps' in h, h[-200:])
h = safe(pdf_route._render_route, rows(300), {'stops': [], 'start': 'x', 'end': [], 'totals': 5, 'legs': [{'to': 1, 'km': 'a', 'min': NAN}, {'to': 2, 'distance_m': INF}]}, ['f', 'f'])
ok('a route is bounded and survives numbers that are not', '+ 100 more stops' in h, h[-300:])
router_chart._chart_aggregate = lambda *a: type('R', (), {'body': json.dumps({'categories': ['a'], 'series': [{'name': 's', 'data': [1]}]})})()
for px in (10 ** 9, INF, 'x', NAN):
    h = safe(pdf_chart._render_chart, {'id': 'w', 'type': 'chart'}, {'tableId': 1, 'chartBody': {'x': 'f'}, 'heightPx': px}, CUR, 'p')
    ok('chart height %r is a height' % px, 'viewBox="0 0 640 ' in h and int(h.split('viewBox="0 0 640 ')[1].split('"')[0]) <= 2000, h[:200])

# 2. conversions
for cur in ({'y': INF, 'm': 'x'}, {'y': 10 ** 9, 'm': 3}, {'y': -5}, 'x', {'y': NAN, 'm': NAN}):
    h = safe(V._render_calendar, rows(1, d='2026-01-02'), {'dateFieldId': 'd', 'cursor': cur})
    ok('calendar cursor %r prints a month' % (cur,), 'class="cal"' in h, h)
h = safe(V._render_calendar, rows(1, d='2026-01-02'), {'dateFieldId': 'd', 'scale': 'week', 'days': ['2026-01-02', 'zz', 5, '9' * 5000]})
ok('calendar days that are not days are dropped', h.count('<th>') == 1, h[:300])
for w_, h_ in ((INF, NAN), ('x', None), (NAN, INF)):
    r = safe(V._render_cards, rows(1), {**card, 'photoHeight': h_, 'minW': w_, 'photoSide': 'top', 'lines': 'x', 'slot2Fields': 7}, {0: 'data:x'}, layout='gallery')
    ok('card sizes %r / %r do not raise' % (w_, h_), '<div class="cards-grid"' in r, r)
# T2618: a gallery that fills its photo area prints cropped too; whole picture (the default) prints as before
for fit, side, want in (('cover', 'top', True), ('contain', 'top', False), (None, 'top', False), ('cover', 'left', False)):
    r = safe(V._card_html, rows(1)[0], {**card, 'photoSide': side, 'photoFit': fit}, {rows(1)[0].get('rowid'): 'data:x'})
    ok('photoFit %r on a %s photo: fills = %s' % (fit, side, want), 'class="cd-ph' in r and ('cd-fill' in r) is want, r)
ok('column widths of any shape do not raise', not str(safe(V._colgroup, ['a', 'b'], [{'width': INF}, 5])).startswith('RAISED'))
PI._view_rows = lambda *a, **k: (rows(700), False)
h = safe(PI._render_timer, {'id': 'w'}, {'timer': {'cols': 'x', 'totalSeconds': INF}}, CUR, 'p')
ok('timer: bounded, and an endless total is no total', '+ 200 more entries' in h and 'Total today' not in h, h[-200:])
h = safe(PI._render_scheduler, {'id': 'w'}, {'scheduler': {'lanes': [{'key': 'a', 'label': 'L'}], 'win': {'start': 1e300, 'end': NAN},
         'blocks': [{'key': 'a', 'rowid': 1, 'lane': 'x', 'start': 1e300}, {'key': 'a', 'rowid': 2, 'lane': 2, 'start': {}}]}}, CUR, 'p')
ok('scheduler: mixed types and impossible times print', h.count('sd-blk') == 2, h)
h = safe(PI._render_scanner, {'id': 'w'}, {'scanner': {'hit': {'code': 'c', 'count': 'x', 'records': [{'label': 'r'}] * 900}}}, CUR, 'p')
ok('scanner: a count that is text, and too many records', '+ 400 more records' in h, h[-200:])
h = safe(PI._render_alerts, {'id': 'w'}, {'alerts': {'rules': [{'label': 'a', 'value': INF}, {'label': 'b', 'value': NAN}]}}, CUR, 'p')
ok('alerts: Infinity prints as text', h.count('al-row') == 2, h)

# 3. one widget cannot take the document down, and its error stays in the log
W.bind_state = lambda *a: (_ for _ in ()).throw(ValueError('relation "secret" does not exist'))
h = safe(W.render_widget, {'id': 'w', 'type': 'data'}, {}, CUR, 'p')
ok('a widget that cannot be painted says so, without the reason', 'could not be drawn' in h and 'secret' not in h, h)
r = router_pdf._refusal(ValueError('int() argument secret'), {})
ok('an accidental error answers in general words', r.status_code == 400 and 'secret' not in r.detail, r.detail)
r = router_pdf._refusal(PrintError('Widget not found on this page'), {})
ok('a sentence for the reader is kept, "not found" stays a 404', r.status_code == 404 and 'Widget not found' in r.detail, r.detail)
pdf_gotenberg.requests = type('Q', (), {'post': staticmethod(lambda *a, **k: (_ for _ in ()).throw(OSError('http://10.0.0.7:3200 refused')))})
h = safe(pdf_gotenberg.html_to_pdf, '<p>x</p>')
ok('the PDF service address does not reach the reader', '10.0.0.7' not in h and 'not answering' in h, h)
pdf_gotenberg.requests = type('Q', (), {'post': staticmethod(lambda *a, **k: type('R', (), {'status_code': 500, 'text': 'chromium /tmp/secret', 'content': b''})())})
h = safe(pdf_gotenberg.html_to_pdf, '<p>x</p>')
ok('nor does its answer', 'secret' not in h, h)
h = safe(pdf_gotenberg.html_to_pdf, 'x' * 60_000_001)
ok('a document over the ceiling is refused with a sentence', 'too large to print' in h, h[:200])
# T2724: the title travels in <title>; Gotenberg 9 answers 400 to a "metadata" field
SENT = []
pdf_gotenberg.requests = type('Q', (), {'post': staticmethod(lambda *a, **k: SENT.append(k) or type('R', (), {'status_code': 200, 'text': '', 'content': b'%PDF'})())})
pdf_gotenberg.html_to_pdf('<!DOCTYPE html><html><head><meta charset="utf-8"><style></style></head><body></body></html>', doc_title='Karta & <projekt> \u017c\u00f3\u0142\u0107')
page = SENT[0]['files'][0][1][1].decode('utf-8')
ok('the PDF title is the <title> of the page, escaped', '<meta charset="utf-8"><title>Karta &amp; &lt;projekt&gt; \u017c\u00f3\u0142\u0107</title>' in page, page[:200])
ok('no metadata field is sent', 'metadata' not in SENT[0]['data'], SENT[0]['data'])
for mod in ('pdf_render.py', 'pdf_record.py'):
    src = open(os.path.join(os.path.dirname(pdf_gotenberg.__file__), mod), encoding='utf-8').read()
    ok('%s: every page opens the way the title needs' % mod, src.count('index_html = (') == src.count("index_html = ('<!DOCTYPE html><html>" + pdf_gotenberg._CHARSET) > 0)

# 4. rich text
san = pdf_sanitize.sanitize_rich_html
t0 = time.time()
h = san('<div>' * 100_000 + 'deep')
ok('nesting is bounded, the text stays', h.count('<div>') == 64 and 'deep' in h and time.time() - t0 < 5, (h.count('<div>'), time.time() - t0))
h = san('<table><tr><td colspan="9999" rowspan="0">x</td></tr></table><img width="9999" src="data:image/png;base64,AAAA">')
ok('spans are 1 to 50; an unreadable picture is named', 'colspan="50"' in h and 'rowspan="1"' in h and 'not printed' in h and '<img' not in h, h)
for css in ('width:99999px', 'height:1e9px', 'padding:5000pt', 'font-size:5000px', 'line-height:500', 'margin:0 0 99999cm', 'width:900vw', 'border:9999px solid #123456'):
    ok('style %s is dropped' % css, 'style' not in san('<p style="%s">x</p>' % css), san('<p style="%s">x</p>' % css))
for css in ('font-size:14px', 'color:#123456', 'color:rgb(12, 200, 255)', 'width:100%', 'margin:4px 0 8px 16px', 'font-weight:700', 'line-height:1.6', 'border:1px solid #999999', 'background-color:#4b5563', 'font-size:120%', 'width:640px'):
    ok('style %s is kept' % css, css.replace('"', '') in san('<p style="%s">x</p>' % css), san('<p style="%s">x</p>' % css))


def png(w, h):
    b = io.BytesIO()
    Image.new('1', (w, h)).save(b, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(b.getvalue()).decode()


ok('a normal inline picture prints', '<img' in san('<img src="%s">' % png(400, 300)))
ok('a picture of 64 million pixels does not', '<img' not in san('<img src="%s">' % png(8000, 8000)))
h = san('a' * 10_000_001)
ok('an endless text is cut and says so', 'too long to print' in h, h[-100:])

# 5. route map
big = io.BytesIO()
Image.new('1', (5000, 5000)).save(big, 'PNG')
red = io.BytesIO()
Image.new('RGB', (256, 256), (255, 0, 0)).save(red, 'PNG')
draw = lambda data: Image.open(io.BytesIO(pdf_map.render_route_map([[50, 19], [50.1, 19.1]], [], fetch=lambda *a: data))).convert('RGB').getpixel((5, 5))
ok('a normal tile is drawn', draw(red.getvalue()) == (255, 0, 0), draw(red.getvalue()))
ok('an oversized tile stays grey', draw(big.getvalue()) == (229, 231, 235), draw(big.getvalue()))
import requests as real_requests  # noqa: E402


class Endless:
    headers = {}
    read = 0
    __enter__ = lambda s: s
    __exit__ = lambda s, *a: False
    raise_for_status = lambda s: None

    @property
    def content(self):
        Endless.read = 10 ** 9
        return b'x' * (3 * 1024 * 1024)

    def iter_content(self, n):
        while True:
            Endless.read += n
            yield b'x' * n


real_requests.get = lambda *a, **k: Endless()
import tempfile  # noqa: E402
pdf_map._CACHE_DIR = tempfile.mkdtemp(prefix='t2493tiles_')
ok('a tile server that never stops is cut at 2 MB', safe(pdf_map._fetch_tile, 9, 1, 1) is None and Endless.read < 3 * 1024 * 1024, Endless.read)
from backend import router_map_tiles as mt  # noqa: E402
asked = []
mt.satellite_enabled = lambda *a, **k: True
mt.tiles_today = lambda *a: 0
mt.fetch_tile = lambda v, z, x, y, tenant=None: asked.append(tenant) or (b'', '', '')
pdf_images._DOC_TENANT.set('acme')
pdf_map.satellite_imagery('satellite')['fetch'](3, 1, 1)
ok('a satellite tile of a print is counted on its workspace', asked == ['acme'], asked)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
