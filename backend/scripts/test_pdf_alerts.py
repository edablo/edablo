#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_alerts.py -- T1403: the printed alert board is the
board as it stood, not a fresh reading.

The fixture deliberately mixes the four states a rule can be in -- firing,
quiet, quiet-with-a-custom-label, and failed -- with DIFFERENT numbers, so a
painter that ignored `firing`, printed the threshold instead of the value, or
turned an error into a zero all fail.
    python3 backend/scripts/test_pdf_alerts.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_instruments import _render_alerts, _alert_num
except Exception as e:   # noqa: BLE001
    skip_import("test_pdf_alerts", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

W = {'type': 'alerts', 'id': 'w1'}
def paint(al):
    return _render_alerts(W, {'kind': 'alerts', 'alerts': al} if al is not None else {}, None, 'p1')

RULES = [
    {'key': 'a', 'label': 'Zalegle zlecenia', 'firing': True, 'value': 17, 'op': '>', 'threshold': 5, 'severity': 'red'},
    {'key': 'b', 'label': 'Magazyn ponizej minimum', 'firing': False, 'value': 3, 'op': '>', 'threshold': 10,
     'quietLabel': 'Zapas OK', 'severity': 'amber'},
    {'key': 'c', 'label': 'Faktury bez platnosci', 'firing': False, 'value': 0, 'op': '>', 'threshold': 1},
    {'key': 'd', 'label': 'Zepsuta regula', 'firing': False, 'value': None, 'error': 'field not found'},
]
h = paint({'firing': 1, 'total': 4, 'rules': RULES})

ok("summary counts the firing rules", '1 of 4 need a reaction' in h)
ok("every rule label printed", all(r['label'] in h for r in RULES))
ok("the firing rule is marked", 'al-hot' in h)
ok("firing rule shows its THRESHOLD as the note", 'Threshold &gt; 5' in h or 'Threshold > 5' in h)
ok("firing rule prints its VALUE, not its threshold", '17' in h)
ok("custom quiet label used when given", 'Zapas OK' in h)
ok("default quiet label when none given", 'Within limits' in h)
ok("rule order preserved", h.index('Zalegle') < h.index('Magazyn') < h.index('Faktury'))

# a failed rule must not look like a measurement
ok("failed rule prints its error", 'field not found' in h)
# isolate the failed rule: in the full board a DIFFERENT rule legitimately reads 0,
# so counting zeros across the whole board tests nothing about this one
f = paint({'firing': 0, 'total': 1, 'rules': [RULES[3]]})
ok("failed rule prints a dash, never a zero", '—' in f and '>0<' not in f)
ok("a real zero IS printed", '>0<' in paint({'firing': 0, 'total': 1, 'rules': [RULES[2]]}))

# all-quiet summary
q = paint({'firing': 0, 'total': 2, 'rules': RULES[1:3]})
ok("all quiet says so", 'All quiet' in q and 'need a reaction' not in q)
ok("all quiet is not marked hot", 'al-sum al-hot' not in q)

# T2549: a rule that checks nothing is not quiet
u = paint({'firing': 0, 'unchecked': 1, 'total': 2, 'rules': [RULES[2], RULES[3]]})
ok("an unchecked rule keeps the summary from saying all quiet", '1 of 2 not checked' in u and 'All quiet' not in u)

# empty / absent
ok("no rules -> placeholder", 'ph' in paint({'firing': 0, 'total': 0, 'rules': []}))
ok("no state -> placeholder", 'ph' in paint(None))

# numbers and escaping
ok("null value is a dash, as on screen", _alert_num(None) == '—')
ok("integer keeps no decimals, as on screen", _alert_num(17) == '17')
ok("fraction gets two decimals, as on screen", _alert_num(3.5).replace('\u202f',' ') in ('3,50', '3.50'), _alert_num(3.5))
ok("label escaped", '<b>x</b>' not in paint({'firing': 0, 'total': 1,
   'rules': [{'key': 'x', 'label': '<b>x</b>', 'firing': False, 'value': 1}]}))
ok("error text escaped", '<i>e</i>' not in paint({'firing': 0, 'total': 1,
   'rules': [{'key': 'x', 'label': 'x', 'firing': False, 'value': None, 'error': '<i>e</i>'}]}))
ok("junk rules dropped", 'Zalegle' in paint({'firing': 1, 'total': 1, 'rules': [None, 'x', RULES[0]]}))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
