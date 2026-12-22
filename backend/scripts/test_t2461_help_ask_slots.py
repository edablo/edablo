#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2461 (R2-31) -- the daily Help limit is checked before the model call and counted
after it, so questions sent at the same moment all passed the check.
  python3 backend/scripts/test_t2461_help_ask_slots.py
"""
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_help as H                    # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label)
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


used, limit, broken = {}, [1], [False]
lock = threading.Lock()


def require_ai(cur, feature):
    if used.get(cur['session']['login'], 0) >= limit[0]:
        raise HTTPException(429, 'daily limit')


def call_tools(*a, current=None, **kw):
    time.sleep(0.15)
    if broken[0]:
        raise HTTPException(502, 'model down')
    with lock:
        who = current['session']['login']
        used[who] = used.get(who, 0) + 1
    return {'text': 'Answer.\nSOURCES:', 'rounds': 1}


H.require_ai, H.call_tools = require_ai, call_tools


def who(login, tenant='t'):
    return {'tenant_id': tenant, 'session': {'login': login}}


def fire(people, question='How do I hide a field?'):
    out, gate = [], threading.Barrier(len(people))

    def one(p):
        gate.wait()
        try:
            H.help_ask(H.AskRequest(question=question), p)
            out.append(200)
        except HTTPException as e:
            out.append(e.status_code)
    ts = [threading.Thread(target=one, args=(p,)) for p in people]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return sorted(out)


def fresh():
    used.clear()
    rate = getattr(H, '_ask_rate', None)
    if rate:
        rate.clear()


codes = fire([who('a')] * 10)
check('10 at once with a daily limit of 1 -> exactly 1 is billed', used.get('a') == 1, used)
check('  the others are refused with 429', codes == [200] + [429] * 9, codes)

fresh(); limit[0] = 1000
codes = fire([who(f'p{i}') for i in range(10)])
check('one company: no more than 6 answers at a time', codes.count(200) <= 6, codes)
check('  another company is not held back', fire([who('z', 'other')]) == [200])

fresh(); broken[0] = True
check('a failed answer is an error, not a 429', fire([who('a')]) == [502])
broken[0] = False
check('  and frees the place', fire([who('a')]) == [200])
check('a refused question (empty) frees the place too',
      [fire([who('a')], ' '), fire([who('a')])] == [[400], [200]])

fresh()
H.call_tools = lambda *a, **kw: {'text': 'Answer.\nSOURCES:', 'rounds': 1}
codes = [fire([who('a')])[0] for _ in range(12)]
check('one person: 10 questions a minute, then 429', codes == [200] * 10 + [429] * 2, codes)
check('  another person asks on', fire([who('b')]) == [200])

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
