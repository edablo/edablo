#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_image_widget.py -- T2173: an UPLOADED image in an Image
widget reaches the PDF.

The widget printer fetched the Baserow media URL itself and sent no Host header, so
the internal container answered with the SPA's 404 page and the paper said "Image
unavailable" under an image the screen showed (tester row #41). It now goes through
_inline_image, the resolver every other print path uses. This pins the two things
that were missing: the Host header on the fetch, and a data: URI on paper.
    python3 backend/scripts/test_pdf_image_widget.py
"""
import io, os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    import requests
    from PIL import Image
    from backend import pdf_images
    from backend import router_baserow
    from backend.baserow_client import br_host_headers
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_image_widget", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

buf = io.BytesIO(); Image.new('RGB', (40, 20), (30, 120, 220)).save(buf, format='PNG')
PNG = buf.getvalue()
calls = []

class Resp:
    def __init__(self, ok_host):
        self.status_code = 200 if ok_host else 404
        self.content = PNG if ok_host else b'<!doctype html><html>SPA 404</html>'
        self.headers = {'Content-Type': 'image/png' if ok_host else 'text/html'}

    def iter_content(self, n):
        return iter([self.content])

    def close(self):
        pass

def fake_get(url, **kw):
    calls.append((url, kw))
    host = (kw.get('headers') or {}).get('Host')
    return Resp(host == br_host_headers().get('Host'))

requests.get = fake_get
router_baserow._br_internal_url = lambda: 'http://172.18.0.9'

class W:
    def __init__(self, cfg):
        self.config = cfg
    def get(self, k, d=None):
        return getattr(self, k, d)

# T2431/T2434: an uploaded name prints only when the printing tenant owns it.
from backend import file_tokens
OWNED = {'t1': {'abc_def.png'}}
DB_DOWN = [False]
def fake_owned(tid, names):
    if DB_DOWN[0]:
        raise RuntimeError('db down')
    return set(names) & OWNED.get(str(tid), set())
file_tokens.owned_names = fake_owned

def render(cfg, current={'tenant_id': 't1'}):
    pdf_images._reset_doc_images(current)
    calls.clear()
    return pdf_images._render_image({'id': 'w', 'type': 'image', 'config': cfg}, current)

html = render({'srcMode': 'upload', 'fileName': 'abc_def.png', 'mimeType': 'image/png'})
ok("upload: the media fetch carries the Baserow Host header",
   calls and (calls[0][1].get('headers') or {}).get('Host') == br_host_headers().get('Host'), calls)
ok("upload: fetched from the internal media path",
   calls and calls[0][0] == 'http://172.18.0.9/media/user_files/abc_def.png', calls)
ok("upload: the image is inlined on paper", 'src="data:image/' in html, html[:160])
ok("upload: no 'Image unavailable' placeholder", 'Image unavailable' not in html, html[:160])

for who, cur in (('another tenant', {'tenant_id': 't2'}), ('no requester', None)):
    html = render({'srcMode': 'upload', 'fileName': 'abc_def.png', 'mimeType': 'image/png'}, cur)
    ok("upload: %s cannot print a name it does not own" % who,
       not calls and 'Image unavailable' in html, (html[:160], calls))
DB_DOWN[0] = True
html = render({'srcMode': 'upload', 'fileName': 'abc_def.png', 'mimeType': 'image/png'})
ok("upload: ledger unavailable -> not printed, no fetch", not calls and 'Image unavailable' in html, (html[:160], calls))
DB_DOWN[0] = False

html = render({'srcMode': 'upload'})
ok("upload with no file says so", 'Image unavailable' in html, html[:160])

# T2431: a URL-mode image is fetched HERE, through ssrf_guard, and inlined -- never
# handed to Gotenberg's Chromium, which has network inside the docker bridge.
from backend import ssrf_guard
_real_guard = ssrf_guard.check_public_url
ssrf_guard.check_public_url = lambda u: None if u.startswith('https://example.com/') else 'private'
_real_get = requests.get
# T2404: a typed address is fetched through outbound_http.public_get, which pins the
# checked IP and never follows a redirect (that is its own test, test_outbound_http).
from backend import outbound_http
_real_public_get = outbound_http.public_get
outbound_http.public_get = lambda url, **kw: (calls.append((url, kw)), type('R', (), {
    'status_code': 200, 'headers': {'Content-Type': 'image/png'}, 'close': lambda self: None,
    'iter_content': lambda self, n: iter([PNG])})())[1]
html = render({'srcMode': 'url', 'src': 'https://example.com/a.png'})
ok("url: fetched server-side without following redirects",
   calls and calls[0][0] == 'https://example.com/a.png', calls)
ok("url: inlined as a data: URI, the URL never reaches the document",
   'src="data:image/' in html and 'example.com' not in html, html[:160])
for bad in ('http://169.254.169.254/latest/meta-data/', 'http://baserow/media/x.png',
            'http://127.0.0.1:8083/api/me', 'file:///etc/passwd', 'javascript:alert(1)'):
    html = render({'srcMode': 'url', 'src': bad})
    ok("url: %s is refused and not printed" % bad,
       not calls and 'Image unavailable' in html and bad not in html, (html[:160], calls))
ssrf_guard.check_public_url = _real_guard
outbound_http.public_get = _real_public_get
requests.get = fake_get

for bad in ('../../../admin/', '..%2f..%2fsecret_file_x', 'a/b/c/d/e/f.png', 'abc def ghi.png'):
    html = render({'srcMode': 'upload', 'fileName': bad, 'mimeType': 'image/png'})
    ok("upload: name %r never becomes an internal path" % bad,
       not calls and 'Image unavailable' in html, (html[:160], calls))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
