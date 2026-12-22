#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_audit_file_value.py -- T1429: the audit logs what was
STORED for a file field, not the reference the caller sent.

the maintainer reported the symptom from a screenshot: an attachment change read as two
walls of hex. T1421 fixed the FORMATTER, and verifying it on a live record showed
the second half of the same problem -- the size appeared on the old side of the
diff and not on the new one:

    "signature-T1440.png (8 kB) -> protokol-odbioru.png"

because `old` is read from storage and `new` was the payload, and for a file the
payload is a REFERENCE ({name, visible_name}), not the value.

The assertions that matter are the ones about what must NOT be swept up: a
link_row value is also a list of dicts and must keep logging what the caller
sent, or this narrow rule would quietly rewrite the audit convention T85 chose.

Run: python3 backend/scripts/test_audit_file_value.py   (plain python, no server)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.audit import audit_new_value as V   # noqa: E402

fails = []


def check(name, ok, detail=''):
    if not ok:
        fails.append(name + (' — ' + detail if detail else ''))
    print(('PASS  ' if ok else 'FAIL  ') + name + (('  — ' + detail) if (detail and not ok) else ''))


SENT = [{'name': 'abc123_deadbeef.png', 'visible_name': 'protokol-odbioru.png'}]
STORED = [{'name': 'abc123_deadbeef.png', 'visible_name': 'protokol-odbioru.png',
           'size': 2475, 'is_image': True, 'mime_type': 'image/png'}]

# 1. THE assertion: the stored object wins, so the size reaches the log.
got = V('Signature', SENT, {'Signature': STORED})
check('a file field logs the STORED object', got == STORED, repr(got)[:120])
check('...so the size is in the logged value', isinstance(got[0].get('size'), int), repr(got)[:120])

# 2. What must NOT be swept up. A link_row value is ALSO a list of dicts; if this
#    rule caught it, the audit convention would change for a field nobody was
#    talking about.
link_sent = [{'id': 14, 'value': 'czyszczenie'}, {'id': 15, 'value': 'lakierowanie'}]
check('a link_row value is left as sent',
      V('Timer', link_sent, {'Timer': [{'id': 14, 'value': 'x'}]}) == link_sent)
check('a plain string is left as sent', V('Name', 'Nowak', {'Name': 'other'}) == 'Nowak')
check('a number is left as sent', V('Amount', 42, {'Amount': 99}) == 42)
check('a select option is left as sent',
      V('Status', {'id': 1, 'value': 'Done'}, {'Status': {'id': 2}}) == {'id': 1, 'value': 'Done'})
check('an empty list (cleared attachment) is left as sent', V('Signature', [], {'Signature': []}) == [])

# 3. The echo is only trusted when it is plainly about the same thing. A wrong
#    value in an append-only log is worse than a thin one.
check('echo missing the key -> the sent value', V('Signature', SENT, {}) == SENT)
check('echo is None -> the sent value', V('Signature', SENT, None) == SENT)
check('echo of a different length -> the sent value',
      V('Signature', SENT, {'Signature': STORED + STORED}) == SENT)
check('echo of the wrong shape -> the sent value', V('Signature', SENT, {'Signature': 'oops'}) == SENT)

# 4. Two files at once still resolve, since the lengths agree.
two_sent = [{'name': 'a.png'}, {'name': 'b.png'}]
two_stored = [{'name': 'a.png', 'size': 1}, {'name': 'b.png', 'size': 2}]
check('two attachments resolve together', V('Files', two_sent, {'Files': two_stored}) == two_stored)

print()
if fails:
    print('FAIL: %d problem(s)' % len(fails))
    for f in fails:
        print('  - ' + f)
    sys.exit(1)
print('PASS: a file logs what was stored; everything else logs what was sent')
