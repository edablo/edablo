#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_image_proxy.py -- T2385: images from other websites through our server.
No network: the fetch function and DNS are replaced."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException                   # noqa: E402
from backend import image_proxy as P                # noqa: E402
from backend import ssrf_guard                      # noqa: E402

ssrf_guard._resolve = lambda host: ['10.0.0.5'] if host.startswith('internal') else ['93.184.216.34']
passed = failed = 0


def ok(label, cond, got=None):
    global passed, failed
    passed, failed = (passed + 1, failed) if cond else (passed, failed + 1)
    print(('PASS  ' if cond else 'FAIL  ') + label + ('' if cond else '   got: %r' % (got,)))


class R:
    def __init__(self, status=200, ctype='image/png', body=b'x' * 10, loc=None):
        self.status_code, self.ok, self._b = status, status < 400, body
        self.headers = {'Content-Type': ctype}
        if loc:
            self.headers['Location'] = loc
    def iter_content(self, n):
        yield self._b
    def close(self):
        pass


def status(fn):
    try:
        fn(); return 200
    except HTTPException as e:
        return e.status_code


D = ['cdn.example.com']
ok('normalize gives the host', P.normalize_domain('HTTPS://Cdn.Example.com/a/b?c') == 'cdn.example.com')
ok('normalize drops a wildcard', P.normalize_domain('*.example.com') == 'example.com')
ok('normalize refuses an IP, a port and words', [P.normalize_domain(x) for x in ('10.0.0.1', 'a.com:8080', 'localhost', 'not a host')] == ['', '', '', ''])
ok('host match: exact and subdomain, not a suffix trick', [P.host_allowed(h, D) for h in ('cdn.example.com', 'a.cdn.example.com', 'evilcdn.example.com', 'cdn.example.com.evil.io')] == [True, True, False, False])
ok('an image on an allowed host is returned', P.fetch_allowed_image('https://cdn.example.com/a.png', D, get=lambda *a, **k: R())[0] == 'image/png')
ok('a host off the list is refused (403)', status(lambda: P.fetch_allowed_image('https://other.com/a.png', D, get=lambda *a, **k: R())) == 403)
ok('an allowed host that resolves to an internal address is refused (400)', status(lambda: P.fetch_allowed_image('https://internal.example.com/a.png', ['example.com'], get=lambda *a, **k: R())) == 400)
ok('a redirect to a host off the list is refused', status(lambda: P.fetch_allowed_image('https://cdn.example.com/a', D, get=lambda *a, **k: R(302, loc='https://evil.io/x.png'))) == 403)
ok('a redirect inside the list is followed', P.fetch_allowed_image('https://cdn.example.com/a', D, get=lambda u, **k: R(302, loc='/b.png') if u.endswith('/a') else R())[0] == 'image/png')
ok('SVG is refused (415)', status(lambda: P.fetch_allowed_image('https://cdn.example.com/a.svg', D, get=lambda *a, **k: R(ctype='image/svg+xml'))) == 415)
ok('a page is refused (415)', status(lambda: P.fetch_allowed_image('https://cdn.example.com/a', D, get=lambda *a, **k: R(ctype='text/html'))) == 415)
ok('an oversized body is refused (413)', status(lambda: P.fetch_allowed_image('https://cdn.example.com/a.png', D, get=lambda *a, **k: R(body=b'x' * (P.MAX_BYTES + 1)))) == 413)
ok('a redirect loop ends (502)', status(lambda: P.fetch_allowed_image('https://cdn.example.com/a', D, get=lambda *a, **k: R(302, loc='/a'))) == 502)
print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
