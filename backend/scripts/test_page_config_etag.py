#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_page_config_etag.py -- T1580

The page-config endpoint answers 304 when the caller already holds the body. The
property that has to hold is narrow and easy to lose: the validator must follow
what is SENT, not what is stored.

This endpoint does not serve the file. It normalises four legacy shapes, strips
the columns the caller's role may not see, and stamps per-tenant image tokens --
so ONE file is several different bodies depending on who asks. A validator taken
from the file (mtime, size, content hash) would hand a designer the reader's
stripped config, or the reverse, and it would do it silently, which is the worst
kind: a cache that answers correctly to the wrong question.

Run: python3 backend/scripts/test_page_config_etag.py
"""
import os
import sys
# three levels: backend/scripts/<file> -> repo root, the same bootstrap the
# sibling guards use (test_ai_fill_coerce.py); the package is imported as
# `backend.<module>` so relative imports inside it resolve.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.router_pageconfig import _config_response   # noqa: E402


class FakeRequest:
    def __init__(self, inm=None):
        self.headers = {'if-none-match': inm} if inm else {}


PASS, FAILS = 0, []


def ok(cond, what):
    global PASS
    if cond:
        PASS += 1
    else:
        FAILS.append(what)


CFG = {'pageId': 'x_demo', '_v': 3, 'views': [{'id': 'v1', 'sections': []}]}

r = _config_response(CFG, FakeRequest())
etag = r.headers.get('etag')
ok(r.status_code == 200, 'a first request gets the body')
ok(bool(etag), 'and a validator to keep')
ok(r.headers.get('cache-control') == 'no-cache',
   'no-cache, not no-store: the browser must STORE it to be able to revalidate')

r2 = _config_response(CFG, FakeRequest(etag))
ok(r2.status_code == 304, 'the same body answers 304')
ok(r2.headers.get('etag') == etag,
   '304 repeats the validator -- without it the browser has nothing to hold for the NEXT request')
ok(not r2.body, '304 carries no body (that is the entire saving)')

# the designer saves: one key changes, the validator must not
CHANGED = {'pageId': 'x_demo', '_v': 3, 'views': [{'id': 'v1', 'sections': [{'id': 's1'}]}]}
r3 = _config_response(CHANGED, FakeRequest(etag))
ok(r3.status_code == 200,
   'a changed config is sent in full even though the caller offered the old validator')
ok(r3.headers.get('etag') != etag, 'and its validator differs')

# THE ONE THAT MATTERS: same file, different caller. The reader's copy has had a
# column stripped, so the two bodies are different documents and must never share
# a validator -- this is what a file-based ETag would have got wrong.
DESIGNER = {'pageId': 'x', 'views': [{'cols': [{'id': 'a'}, {'id': 'secret'}]}]}
READER = {'pageId': 'x', 'views': [{'cols': [{'id': 'a'}]}]}
ok(_config_response(DESIGNER, FakeRequest()).headers['etag']
   != _config_response(READER, FakeRequest()).headers['etag'],
   'a role-stripped body gets its OWN validator (a file-based ETag would collide here)')

# `*` means "any representation I might have"
ok(_config_response(CFG, FakeRequest('*')).status_code == 304, 'If-None-Match: * is honoured')
# a browser may send several, and quotes/spacing vary
ok(_config_response(CFG, FakeRequest('"other", ' + etag)).status_code == 304,
   'one match among several validators is a match')
ok(_config_response(CFG, FakeRequest('"other"')).status_code == 200,
   'a validator for something else is not')

if FAILS:
    print(f'test_page_config_etag: {len(FAILS)} of {PASS + len(FAILS)} FAILED')
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print(f'test_page_config_etag: all {PASS} checks passed')
