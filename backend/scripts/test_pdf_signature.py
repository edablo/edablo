#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_signature.py -- T1440: the signature widget prints the
signature, and prints the RIGHT one.

The obvious assertion (an <img> appears) is not the one that matters. The widget
appends in `append` mode and shows the MOST RECENT image on screen, while
_inline_image resolves the FIRST file of whatever it is handed -- so the natural
implementation prints a signature that is genuine, correctly placed, and not the
one the reader is looking at. That failure leaves no trace on paper: a signed
document with the wrong signature looks exactly like a signed document.

So the fixture carries THREE images and the test demands the third.

Run: python3 backend/scripts/test_pdf_signature.py   (plain python, no server)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import pdf_record as PRec                        # noqa: E402

fails = []
asked = {}


def check(name, ok, detail=''):
    if not ok:
        fails.append(name + (' — ' + detail if detail else ''))
    print(('PASS  ' if ok else 'FAIL  ') + name + (('  — ' + detail) if (detail and not ok) else ''))


SIG_FIELD = 4242
FMAP = {SIG_FIELD: ('Signature', 'filefield')}


def shot(n):
    return {'name': 'sig%d.png' % n, 'visible_name': 'signature-%d.png' % n,
            'mime_type': 'image/png', 'is_image': True}


def render(record, cfg=None):
    """Drive the REAL record dispatch. _inline_image is stubbed to echo which file
    it was given, so the assertions can name the signature that reached paper --
    the network is not what is under test."""
    orig = PRec._inline_image
    asked['box'] = None

    def _stub(f, box=128):
        asked['box'] = box
        return ('data:image/png;base64,' + str((f or {}).get('name'))) if f else None

    PRec._inline_image = _stub
    try:
        w = {'id': 'w_sig', 'type': 'signature',
             'config': cfg if cfg is not None else {'fieldId': 'field_%d' % SIG_FIELD, 'label': 'Signed by the client'}}
        ctx = PRec._RecordCtx(938, 7, record, FMAP, {}, {'tenant_id': 'northwind'})
        return PRec._render_record_widget(w, ctx, 'pg_x')
    finally:
        PRec._inline_image = orig


# 1. It prints at all -- the reported bug was the placeholder.
html = render({'Signature': [shot(1)]})
check('a signature prints as a picture', '<img class="sig-im"' in html, html[:160])
check('...and not as the old placeholder', 'Not printed' not in html, html[:160])

# 2. THE assertion: three appended signatures, the LAST one is the one on paper.
html3 = render({'Signature': [shot(1), shot(2), shot(3)]})
check('the MOST RECENT signature is the one printed',
      'sig3.png' in html3 and 'sig1.png' not in html3, html3[:200])

# 2b. T2503: a photo added AFTER the signature is not the signature. The mark in the
#     name is the start of the stored file's hash; a wrong one proves nothing.
SHA = 'ab12' * 16
signed = {'name': 'u1_%s.png' % SHA, 'visible_name': 'signature-2026-12-22-10-00-00-%s.png' % SHA[:12],
          'mime_type': 'image/png', 'is_image': True}
photo = {'name': 'u2_%s.png' % ('c' * 64), 'visible_name': 'signature-2026-12-22-11-00-00-%s.png' % SHA[:12],
         'mime_type': 'image/png', 'is_image': True}
htmlp = render({'Signature': [shot(1), signed, photo]})
check('T2503: the sure signature prints, not a later photo named like one', 'u1_' in htmlp and 'u2_' not in htmlp, htmlp[:200])

# 3. The signature asks for a BIGGER raster than the card budget. Measured on
#    paper before this was added: at the default 128 px the signature printed
#    27.7 x 5.3 mm -- present, and not what a signature is for. Asserted rather
#    than left to hold by accident, because nothing on paper would say it changed
#    back: a too-small signature still looks like a signature.
check('the signature asks for more than the 128 px card budget',
      isinstance(asked.get('box'), int) and asked['box'] > 128, 'box=%r' % (asked.get('box'),))

# 4. The caption the designer configured rides along.
check('the configured label prints under it', 'Signed by the client' in html, html[:200])

# 4. Not signed yet says so -- an empty box is indistinguishable from a widget
#    that failed to print (the state T1342 replaced with placeholders).
empty = render({'Signature': []})
check('an unsigned record says "Not signed"', 'Not signed' in empty, empty[:160])
check('...and draws no picture', '<img' not in empty, empty[:160])
none = render({})
check('T2493: a column the role strip took out prints nothing, not even "Not signed"', none == '', none[:160])

# 5. A non-image attachment is not a signature: the widget writes PNGs, and a
#    stray PDF in the same column must not be drawn as one.
doc = render({'Signature': [{'name': 'terms.pdf', 'visible_name': 'terms.pdf',
                             'mime_type': 'application/pdf'}]})
check('a non-image attachment is not printed as a signature', 'Not signed' in doc, doc[:160])

# 6. Misconfigured widget names the SETUP, not the record -- the reader must not
#    be told the record is unsigned when nobody picked a field.
bad = render({'Signature': [shot(1)]}, cfg={})
check('no field configured -> the message points at the setup',
      'widget setup' in bad and 'Not signed' not in bad, bad[:200])
gone = render({'Signature': [shot(1)]}, cfg={'fieldId': 'field_9999'})
check('a field that no longer exists -> the same setup message', 'widget setup' in gone, gone[:200])

# 7. Control: another record widget type is untouched by this arm.
w_btn = {'id': 'w_b', 'type': 'buttons', 'config': {}}
ctx = PRec._RecordCtx(938, 7, {}, FMAP, {}, {'tenant_id': 'northwind'})
check('a buttons widget still prints nothing', PRec._render_record_widget(w_btn, ctx, 'pg_x') == '')

print()
if fails:
    print('FAIL: %d problem(s)' % len(fails))
    for f in fails:
        print('  - ' + f)
    sys.exit(1)
print('PASS: the signature reaches paper, and it is the one on screen')
