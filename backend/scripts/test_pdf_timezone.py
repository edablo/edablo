#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_timezone.py -- T2396: every print root runs its clock in the
zone of the person who pressed Print.

A record without a linked table sends no widget states, and the states were the only
carrier of the zone -- so the record's header said 08:05 while the table printed a
minute later said 09:05. Self-skips when the import chain is unavailable.
    python3 backend/scripts/test_pdf_timezone.py
"""
import datetime as dt
import inspect
import os
import re
import sys
from zoneinfo import ZoneInfo

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_common, pdf_record, pdf_render, router_pdf
    from backend.pdf_data import doc_tz
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_timezone", e)

failed = 0


def ok(label, cond, extra=''):
    global failed
    failed += (not cond)
    print(("PASS  " if cond else "FAIL  ") + label + (("  => %s" % (extra,)) if not cond else ""))


class Req:
    def __init__(self, zone=None):
        self.headers = {} if zone is None else {'x-time-zone': zone}


# 1. the header: a known zone passes, anything else is "not named", never a crash
ok('a known zone passes', router_pdf._print_tz(Req('Europe/Berlin')) == 'Europe/Berlin')
for bad in (None, '', 'Mars/Base', '../../etc/passwd', '/etc/passwd', 'x' * 500, 'Europe'):
    ok('unusable zone %r -> none' % (str(bad)[:20],), router_pdf._print_tz(Req(bad)) == '', router_pdf._print_tz(Req(bad)))

# 2. the request wins, the states are the fallback for an old tab, and neither = UTC
ok('request zone wins over a widget state', doc_tz('Asia/Tokyo', {'w': {'tz': 'Europe/Berlin'}}) == 'Asia/Tokyo')
ok('widget state when the request is silent', doc_tz('', {'w': {'tz': 'Europe/Berlin'}}) == 'Europe/Berlin')
ok('nothing named -> empty (UTC)', doc_tz(None, {}) == '')

# 3. the record print: no states at all, and the clock is still the viewer's
layout = {'layoutId': 'x', 'sections': []}
for zone in ('Asia/Tokyo', 'America/New_York'):
    pdf_common._PRINT_TZ.set('')
    try:
        html = ' '.join(str(p) for p in pdf_record.build_record_documents(
            layout, 1, 1, {'id': 1}, {'tenant_id': 'x'}, states={}, title='T', tz=zone)[1:3])
    except Exception:   # noqa: BLE001 -- no database here: the zone is parked before the first read
        html = pdf_common._chrome_html('header', 'T', pdf_common.doc_now_text())
    ok('record print parks %s' % zone, pdf_common._PRINT_TZ.get() == zone, pdf_common._PRINT_TZ.get())
    now = dt.datetime.now(ZoneInfo(zone))
    want = {(now - dt.timedelta(minutes=m)).strftime('%H:%M') for m in (0, 1)}
    ok('... and the header clock shows it', any(w in html for w in want), (want, re.findall(r'\d\d:\d\d', html)))

# 4. all four roots take the zone, and all four routes hand it over
for fn in (pdf_render.build_documents, pdf_render.build_drill_documents,
           pdf_render.build_widget_documents, pdf_record.build_record_documents):
    ok('%s takes tz' % fn.__name__, 'tz' in inspect.signature(fn).parameters)
ok('four routes pass the zone', inspect.getsource(router_pdf).count('tz=_print_tz(request)') == 4)

sys.exit(1 if failed else 0)
