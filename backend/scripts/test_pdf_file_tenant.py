#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_file_tenant.py -- T2493 (R2-64): a file of another
workspace never becomes a picture on paper.

pdf_images turned ANY Baserow file name into bytes: the media host answers by name and
knows nothing about workspaces, so an attachment dict typed into a form draft printed
somebody else's photo. A name is now printed only when it arrived in a ROW the server
itself read for this document (trust_row_files) or is in this workspace's file ledger.
    python3 backend/scripts/test_pdf_file_tenant.py
"""
import io, os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    import requests
    from PIL import Image
    from backend import file_tokens, pdf_data, pdf_form, pdf_images, pdf_record, router_baserow, router_thumbnail
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_file_tenant", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

buf = io.BytesIO(); Image.new('RGB', (40, 20), (30, 120, 220)).save(buf, format='PNG')
PNG = buf.getvalue()
BODY = [PNG]
fetched, thumbed = [], []

class Resp:
    status_code = 200
    headers = {'Content-Type': 'image/png'}
    def iter_content(self, n): return iter([BODY[0]])
    def close(self): pass

requests.get = lambda url, **kw: (fetched.append(url), Resp())[1]
router_baserow._br_internal_url = lambda: 'http://media'
router_thumbnail.ensure_thumbnail = lambda name, *a, **k: (thumbed.append(name), ('', 'image/png', PNG))[1]

A_FILE, A_DOC = 'aaaaaaaaaaaa_a1.png', 'aaaaaaaaaaaa_a2.pdf'      # workspace A's
B_FILE, B_DOC = 'bbbbbbbbbbbb_b1.png', 'bbbbbbbbbbbb_b2.pdf'      # workspace B's
LEDGER = {'A': {A_FILE, A_DOC}, 'B': {B_FILE, B_DOC}}
file_tokens.owned_names = lambda tid, names: set(names) & LEDGER.get(str(tid), set())
A = {'tenant_id': 'A'}

def pic(n, **k): return {'name': n, 'is_image': True, 'mime_type': 'image/png', **k}
def doc(n): return {'name': n, 'is_image': False, 'mime_type': 'application/pdf', 'visible_name': 'x.pdf'}
def fresh(cur=A):
    pdf_images._reset_doc_images(cur); fetched.clear(); thumbed.clear()

# ── both functions, direct ───────────────────────────────────────────────────
fresh()
ok("own picture (ledger) prints", str(pdf_images._inline_image(pic(A_FILE))).startswith('data:image/'))
ok("own document thumbnail (ledger) prints", str(pdf_images._inline_image(doc(A_DOC))).startswith('data:image/'))
fresh()
ok("another workspace's picture: nothing, not even a fetch",
   pdf_images._inline_image(pic(B_FILE)) is None and not fetched, fetched)
ok("another workspace's document thumbnail: nothing, not rendered",
   pdf_images._inline_image(doc(B_DOC)) is None and pdf_images._inline_thumb(doc(B_DOC)) is None and not thumbed, thumbed)
for bad in ('../../../etc/passwd', 'a/b/c/d/e/f.pdf', 'short', 'x' * 400):
    ok("thumbnail: %r is not a media name" % bad[:24], pdf_images._inline_thumb(doc(bad)) is None and not thumbed, thumbed)
fresh(None)
ok("no requester -> nothing", pdf_images._inline_image(pic(A_FILE)) is None and not fetched, fetched)

# ── the way in: a form draft ─────────────────────────────────────────────────
FMAP = {1: ('Photo', 'filefield'), 2: ('Doc', 'filefield')}
def form_html(photo, d):
    fresh()
    ctx = pdf_record._RecordCtx(5, None, pdf_form.blank_record(FMAP, {'Photo': [photo], 'Doc': [d]}, set()), FMAP, {}, A)
    return ''.join(pdf_record._render_record_field({'type': 'field', 'config': {'fieldId': 'field_%d' % i}}, ctx) for i in (1, 2))
pdf_record._RecordCtx.field_meta = lambda self, *a, **k: {}
h = form_html(pic(B_FILE), doc(B_DOC))
ok("form draft naming another workspace's files prints no picture", 'data:image' not in h and not fetched and not thumbed, h[:200])
h = form_html(pic(A_FILE), doc(A_DOC))
ok("form draft with files uploaded here still prints them", h.count('data:image') >= 1, h[:200])

# ── rows the server read itself: 24 000 of northwind's files are not in the ledger ─
class R:
    def __init__(self, rows):
        import json; self.body = json.dumps({'list': rows}).encode()
ROWFILE = 'cccccccccccc_row.jpg'
router_baserow.get_table_data = lambda **k: R([{'Id': 7, 'Photo': [pic(ROWFILE)]}])
pdf_data._field_map = lambda tid: FMAP
fresh()
out = pdf_data._photo_map(5, 'field_1', [7], A, 'p', 'w')
ok("a card photo from a fetched row prints without a ledger entry", str(out.get(7)).startswith('data:image/'), out)
fresh()
ok("the trust ends with the document", pdf_images._inline_image(pic(ROWFILE)) is None and not fetched, fetched)
fresh()
pdf_images.trust_row_files([{'id': 1, 'name': B_FILE}, {'id': 2, 'value': B_FILE}])
ok("a person or an option merely NAMED like a file earns no trust", pdf_images._inline_image(pic(B_FILE)) is None and not fetched, fetched)
fresh()
pdf_images.trust_row_files({'L': [{'id': 3, 'value': [pic(ROWFILE)]}]})
ok("a lookup envelope around files is a row file too", str(pdf_images._inline_image(pic(ROWFILE))).startswith('data:'))

# ── the mime is ours, not the caller's ───────────────────────────────────────
BODY[0] = b'not an image at all, Pillow refuses it'
fresh()
u = str(pdf_images._inline_image(pic(A_FILE, mime_type='image/x"><script>')))
ok("a made-up mime never reaches the data: URI", 'script' not in u, u[:80])
fresh()
u = str(pdf_images._inline_image(pic(A_FILE, mime_type='text/html')))
ok("text/html is never a picture", 'text/html' not in u, u[:80])
BODY[0] = PNG

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
