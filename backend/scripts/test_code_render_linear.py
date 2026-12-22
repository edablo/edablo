#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1530 -- Code128 and EAN-13, asserted without a scanner.

What this cannot see: whether a printed symbol actually scans. It checks the
refusals, which are the half that decides whether a WRONG label gets made.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.code_render import (SYMBOLOGIES, CodeError, code_batch, code_data_uri)

PASS = FAIL = 0


def ok(what, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('PASS ', what)
    else:
        FAIL += 1
        print('FAIL ', what, '--', detail)


def refuses(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return None
    except CodeError as exc:
        return str(exc)


ok('all three symbologies are declared', SYMBOLOGIES == ('qr', 'code128', 'ean13'), str(SYMBOLOGIES))

# ── they draw ───────────────────────────────────────────────────────────────
for kind, text in (('qr', 'ABC-123'), ('code128', 'ABC-123'), ('ean13', '590123412345')):
    uri = code_data_uri(text, kind)
    ok('%s draws an SVG data URI' % kind, uri.startswith('data:image/svg+xml'), uri[:40])

ok('code128 takes letters, which is the point of choosing it',
   code_data_uri('PART/A-99', 'code128').startswith('data:'), '')

# ── EAN-13, where a silent wrong answer is possible and must not be ─────────
{}
msg = refuses(code_data_uri, '5901234123450', 'ean13')
ok('a WRONG check digit is refused, naming the expected one',
   msg and 'expects 7' in msg,
   str(msg) + ' -- a scanner cannot report this: it would simply read a DIFFERENT product number')
ok('the correct 13-digit form is accepted',
   code_data_uri('5901234123457', 'ean13').startswith('data:'), '')
ok('12 digits are accepted and the check digit is computed',
   code_data_uri('590123412345', 'ean13').startswith('data:'), '')
for bad, why in (('ABC', 'letters'), ('12345', 'too short'), ('12345678901234', 'too long')):
    ok('EAN-13 refuses %s' % why, refuses(code_data_uri, bad, 'ean13') is not None, bad)

# ── refusals shared with QR ─────────────────────────────────────────────────
# ⚠ Asserting only THAT it refuses was not enough: with our guard removed the
# library refuses too, so the mutation stayed green. What matters is WHOSE
# refusal reaches the user -- this module exists to replace a library's
# vocabulary with a sentence meant to be read unchanged.
_empty = refuses(code_data_uri, '   ', 'code128')
ok('an empty value is refused, not drawn as an empty symbol', _empty is not None,
   'a blank sticker on a part is worse than no sticker -- it looks labelled')
ok('and the refusal is OURS, naming the cause the reader can act on',
   _empty and 'nothing to encode' in _empty,
   str(_empty) + ' -- a library exception here would reach the user as its own vocabulary')
ok('an over-long value is refused with the limit named',
   'over the' in (refuses(code_data_uri, 'X' * 600, 'code128') or ''), '')
ok('a non-string is refused', refuses(code_data_uri, 42, 'code128') is not None, '')
ok('an unknown symbology is refused rather than falling back to QR',
   'unknown symbology' in (refuses(code_data_uri, 'X', 'pdf417') or ''),
   'a silent fallback would print the WRONG symbol under a right-sounding name')

# ── batching keeps the per-item contract ────────────────────────────────────
rows = code_batch([{'id': 1, 'text': 'OK-1'}, {'id': 2, 'text': ''}, {'id': 3, 'text': 'OK-3'}], 'code128')
ok('one bad row does not abort the batch', len(rows) == 3, str(rows))
ok('the good rows are drawn', 'uri' in rows[0] and 'uri' in rows[2], str(rows))
ok('and the bad row carries its REASON, not a blank',
   'error' in rows[1] and rows[1]['error'], str(rows[1]))

print('\n%d passed, %d failed' % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
