#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_public_upload.py -- T1533: the public form's upload boundary.

Run: python3 backend/scripts/test_public_upload.py   (plain python, no DB, no network)

This endpoint is the ONE write path a person with no account can reach, so the
properties below are asserted rather than trusted. Each has the case that must
come out the OTHER way beside it -- a rule that only ever fires in one direction
says nothing about a boundary whose whole job is telling two situations apart.

The one that matters most and looks like a detail: the stored MIME type comes
from the file's MAGIC BYTES, never from what the client claimed (T1418). An
uploader that trusts the claim serves an .html as text/html from our domain, and
nothing about the upload looks wrong at the time.
"""
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
# .env only supplies BASEROW_TOKEN, which this guard never uses: it asserts on
# module structure and the pure MIME rule, and CI has no .env at all.
# silent-ok: a missing .env must not stop the guard from running
except Exception:
    pass

from backend.router_files import _stored_mime            # noqa: E402
import backend.router_public_upload as pu                # noqa: E402

passed, failed = 0, []


def ok(name, cond, detail=None):
    global passed
    if cond:
        passed += 1
        print('  OK   ' + name)
    else:
        failed.append(name)
        print('  FAIL ' + name + ('  -- ' + repr(detail) if detail is not None else ''))


print('=== the stored type comes from the BYTES, not the claim (T1418, by reuse) ===')
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 32
ok('a real PNG claiming to be HTML is stored as PNG',
   _stored_mime(PNG, 'text/html') == 'image/png', _stored_mime(PNG, 'text/html'))
# The pair: nothing recognisable, and an executable claim.
ok('an HTML claim with no magic is defused to octet-stream',
   _stored_mime(b'<html><script>alert(1)</script>', 'text/html') == 'application/octet-stream',
   _stored_mime(b'<html>', 'text/html'))
ok('an SVG claim is defused too (it executes in a browser)',
   _stored_mime(b'<svg xmlns="http://www.w3.org/2000/svg"/>', 'image/svg+xml') == 'application/octet-stream')
# ...and the control that proves the rule is not "everything becomes octet-stream".
ok('a harmless claim with no magic survives',
   _stored_mime(b'plain text here', 'text/plain') == 'text/plain',
   _stored_mime(b'plain text here', 'text/plain'))
ok('a real PDF is recognised by its signature', _stored_mime(b'%PDF-1.7 ...', '') == 'application/pdf')

print('\n=== the endpoint the public channel gets is NOT the panel one ===')
paths = [r.path for r in pu.router.routes]
ok('it is mounted under the form token', paths == ['/api/public-form/{token}/upload'], paths)
src = (ROOT / 'backend' / 'router_public_upload.py').read_text(encoding='utf-8')
ok('it never calls the role-gated /api/upload-file', '/api/upload-file' not in src.split('# WHY THIS IS NOT')[1].split('router = APIRouter()')[1])
ok('it authorises through the LINK, not a session',
   '_guard_public' in src and 'get_current_user' not in src)
ok('it reuses the panel MIME defence rather than repeating it',
   'from .router_files import' in src and '_stored_mime' in src)

print('\n=== limits are per TOKEN and actually bite ===')
ok('the public cap is smaller than the panel ceiling',
   pu._MAX_PUBLIC_UPLOAD_BYTES < 64 * 1024 * 1024, pu._MAX_PUBLIC_UPLOAD_BYTES)
pu._rate.clear()
allowed = sum(1 for _ in range(pu._RATE_MAX * 3) if pu._rate_ok('token-a'))
ok('a burst is capped at the per-minute limit', allowed == pu._RATE_MAX, allowed)
# The pair: the cap must be per token, or one visitor silences the form for everyone.
ok('a DIFFERENT token is unaffected by that burst', pu._rate_ok('token-b'))
pu._rate.clear()
for i in range(pu._rate.max_keys + 50):
    pu._rate_ok(f'flood-{i}')
ok('the map does not grow without bound', len(pu._rate._hits) <= pu._rate.max_keys, len(pu._rate._hits))
pu._rate.clear()

print('\n=== the response tells a stranger nothing about the tenant ===')
returned = src.split('return JSONResponse({')[1].split('})')[0]
for leak in ('url', 'thumbnails', 'table_id', 'tenant', 'path'):
    ok(f"the response carries no '{leak}'", f'"{leak}"' not in returned, returned.strip()[:120])
ok('it does carry the name a submit needs', '"name"' in returned)
ok('...and the type WE decided, not the claim', 'mime_type": mime_type' in returned)

print('\n=== the front end reaches this endpoint, and only this one ===')
FE = ROOT / 'frontend' / 'src'
api = (FE / 'api' / 'publicLinks.js').read_text(encoding='utf-8')
ok('the public client posts to the token door',
   '/api/public-form/${encodeURIComponent(token)}/upload' in api)
# Comments are stripped first: this file NAMES the panel endpoint in a comment
# explaining why it does not use it, and matching that is the "probe measured the
# wrong thing" class -- the assertion must read CODE, not prose.
api_code = '\n'.join(l.split('//')[0] for l in api.split('\n'))
ok('...and NOT to the role-gated one', '/api/upload-file' not in api_code)
ok('it sends the field name, so the server can check the target', "fd.append('field', field)" in api)
body = (FE / 'components' / 'PublicFormBody.jsx').read_text(encoding='utf-8')
ok('the renderer has a file branch', 'f.type === "file"' in body and 'FileInput' in body)
ok('the upload transport is INJECTED, not imported',
   'onUpload' in body and 'publicLinks' not in body)
# The pair: the designer preview is signed in, so it uses the PANEL door -- the
# preview must not be less capable than the page (T941), and must not hand a
# stranger the panel endpoint either.
modal = (FE / 'components' / 'StandingFormLinkModal.jsx').read_text(encoding='utf-8')
ok('the designer preview uploads through the panel door', "'/api/upload-file'" in modal)
page = (FE / 'pages' / 'PublicFormPage.jsx').read_text(encoding='utf-8')
ok('the anonymous page uploads through the token door', 'uploadPublicFormFile(token' in page)

print()
print(f'{passed} passed, {len(failed)} failed' + (': ' + ', '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
