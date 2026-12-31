#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2593 C1: the clinic story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_clinic.py [--days N]

No database, no network. The rules are listed at the top of template_stories/clinic.py."""
import argparse
import datetime as dt
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import app_templates as at  # noqa: E402
from backend import template_compute as tc  # noqa: E402
from backend.template_stories import clinic  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
problems = Counter()
first = {}


def need(cond, what, day, detail=''):
    if not cond:
        problems[what] += 1
        first.setdefault(what, f'{day}: {detail}')


def offset(token):
    return int(REL.match(token).group(1) or 0)


def minute(token):
    m = REL.match(token)
    return int(m.group(2)) * 60 + int(m.group(3))


def check(today):
    r = clinic.rows(today)
    ap, team, services = r['appointments'], r['practitioners'], r['services']
    away = {(a['person'][0], k) for a in r['absences'] if a['status'] == 'approved'
            for k in range(offset(a['first_day']), offset(a['last_day']) + 1)}
    slots = defaultdict(list)
    for i, a in enumerate(ap):
        k, who = offset(a['start']), a['practitioner'][0]
        weekday = (today + dt.timedelta(days=k)).weekday()
        need(k == offset(a['end']) and minute(a['end']) - minute(a['start']) == services[a['service'][0]]['minutes'], 'length is the service', today, i)
        need(team[who]['role'] == services[a['service'][0]]['done_by'], 'the role does the service', today, i)
        need((who, k) not in away, 'nobody works while absent', today, i)
        need(clinic.WEEKDAYS[weekday] in team[who]['days'], 'works that day', today, i)
        need(a['status'] in (('done', 'missed', 'cancelled') if k < 0 else ('booked', 'confirmed') if k > 0 else
                             ('done', 'missed', 'cancelled', 'arrived', 'booked', 'confirmed')), 'status fits the day', today, (k, a['status']))
        need(-21 <= k <= 14, 'inside the window', today, k)
        for what, key in (('person', who), ('room', a['room'][0]), ('patient', a['patient'][0])):
            slots[what, key, k].append((minute(a['start']), minute(a['end'])))
    for key, times in slots.items():
        times.sort()
        need(all(x[1] <= y[0] for x, y in zip(times, times[1:])), f'no overlap: {key[0]}', today, key)

    now = Counter(a['status'] for a in ap if offset(a['start']) == 0)
    for k in range(-2, 3):                      # whatever weekday it is, and for "me" (the first of the team) too
        busy = Counter(a['practitioner'][0] for a in ap if offset(a['start']) == k and a['status'] != 'cancelled')
        need(sum(busy.values()) >= (18 if k == 0 else 10), 'the days around today are full', today, (k, busy))
        need(len(busy) >= (4 if k == 0 else 3), 'most of the team works', today, (k, busy))
        need(busy[0] >= (4 if k == 0 else 3), 'my visits are full', today, (k, busy))
    need(now['arrived'] == 1, 'one patient is waiting', today, now)
    need(now['booked'] == 2, 'two are not confirmed', today, now)
    missed = Counter(a['patient'][0] for a in ap if a['status'] == 'missed')
    need(max(missed.values()) == 2, 'one patient missed two', today, missed.most_common(2))

    billed = Counter(i['appointment'][0] for i in r['invoices'])
    need(billed == Counter(n for n, a in enumerate(ap) if a['status'] == 'done' and a['price']), 'an invoice for every paid service done, and only for it', today)
    for i in r['invoices']:
        need(i['patient'] == ap[i['appointment'][0]]['patient'] and i['amount'] == ap[i['appointment'][0]]['price'], 'invoice matches the visit', today)
        need(('paid_on' in i) == (i['status'] == 'paid') == ('paid_by' in i), 'a paid invoice has a date', today)
        need('paid_on' not in i or offset(i['issued']) <= offset(i['paid_on']) <= 0, 'paid between issue and today', today)
        need((i['status'] == 'overdue') == (i['status'] != 'paid' and offset(i['due']) < 0), 'overdue means past due', today)
    need(sum(i['status'] == 'overdue' for i in r['invoices']) == 3, 'three invoices are overdue', today)

    stock = Counter()
    for m in r['movements']:                    # in the order of their dates
        need(m['quantity'] > 0 or m['kind'] == 'count', 'a quantity is typed without a sign', today, m['name']['en'])
        stock[m['supply'][0]] += -m['quantity'] if m['kind'] == 'use' else m['quantity']
        need(stock[m['supply'][0]] >= 0, 'stock is never below zero', today, m['name']['en'])
    need([offset(m['day']) for m in r['movements']] == sorted(offset(m['day']) for m in r['movements']), 'movements in order', today)
    need([stock[s] for s in range(24)] == [s[7] for s in clinic.SUPPLIES], 'stock is the sum of movements', today)

    for q in r['requests']:
        need((q['status'] == 'booked') == ('appointment' in q), 'a booked request has its visit', today)
        need('appointment' not in q or ap[q['appointment'][0]]['booked_by'] == 'web', 'its visit came from the web', today)
    need(len(set(p['name']['en'] for p in r['patients'])) == len(r['patients']), 'patient names are unique', today)
    need(not any(k in row for row in r['patients'] + ap for k in ('note', 'notes', 'diagnosis', 'birth')), 'no medical record', today)

    month = defaultdict(Counter)                # the months the window covers completely
    for a in ap:
        d = today + dt.timedelta(days=offset(a['start']))
        month[d.year, d.month][a['status']] += 1
    for f in r['months']:
        d = today + dt.timedelta(days=offset(f['month']))
        need(d.day == 1 and 0 < f['booked_minutes'] <= f['open_minutes'], 'a month is booked at most full', today, (d, f['booked_minutes'], f['open_minutes']))
        if (today - d).days <= 21:
            need((f['visits'], f['missed']) == (month[d.year, d.month]['done'], month[d.year, d.month]['missed']), 'monthly figures count the same visits', today, d)
    need(len(r['months']) == 13, 'thirteen months', today)
    return sum(map(len, r.values()))


def stretch(span):
    """One stretch of days in a process of its own: (sizes, problems, first)"""
    return [check(START + dt.timedelta(days=n)) for n in range(*span)], problems, first


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--days', type=int, default=400)
    days = args.parse_args().days
    workers = min(4, os.cpu_count() or 1)
    step = -(-days // workers)
    sizes = []
    with story_pool(workers) as pool:
        for size, bad, where in pool.map(stretch, [(a, min(days, a + step)) for a in range(0, days, step)]):
            sizes += size
            problems.update(bad)
            for k, v in where.items():
                first.setdefault(k, v)
    print(f'{days} days from {START}: {min(sizes)} to {max(sizes)} rows, {len(problems)} rule(s) broken')

    # the installed app counts what the story counts
    tpl = next(t for tid, t, _e in at.load_all() if tid == 'clinic')
    err = at.validate_template(tpl)
    need(not err, 'the template is valid', START, err[:3])
    if not err:
        index, raw = at._field_index(tpl), clinic.rows(START)
        resolved = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', START, {}, at.LOCAL) for k, v in row.items()}
                         for row in table] for tk, table in raw.items()}
        got = tc.evaluate(index, resolved, START, lambda o: o['label']['en'])
        done = [a for a in raw['appointments'] if a['status'] == 'done']
        need(sum(x['value'] for x in got['appointments']) == sum(a['price'] for a in done), 'value of the visits', START)
        need(sum(x['balance'] for x in got['patients']) == sum(i['amount'] for i in raw['invoices'] if i['status'] != 'paid'), 'open balances', START)
        need(sum(x['visits_today'] for x in got['rooms']) == sum(offset(a['start']) == 0 for a in raw['appointments']), 'visits today by room', START)
        need([x['stock'] for x in got['supplies']] == [s[7] for s in clinic.SUPPLIES], 'stock on the card', START)
        need(Counter(x['state'] for x in got['supplies']) == {'OK': 20, 'Low': 3, 'Out': 1}, 'states of the supplies', START,
             Counter(x['state'] for x in got['supplies']))
        need(all(40 <= x['chair_use'] <= 100 for x in got['months']), 'chair use', START, [x['chair_use'] for x in got['months']])
        need(max(x['missed_count'] for x in got['patients']) == 2, 'missed visits on the card', START)
        # T2738: who treats patients sees everybody they have a visit with, and not the others
        for n, p in enumerate(raw['practitioners']):
            mine = {i for i, x in enumerate(raw['patients']) if x['practitioner'] == [n]}
            login, visits = got['practitioners'][n]['login'], {a['patient'][0] for a in raw['appointments'] if a['practitioner'] == [n]}
            by_visit = {i for i, x in enumerate(got['patients']) if login in [v for _j, v in x['seen_by']]}
            need(by_visit == visits, 'seen_by names exactly the people of the visits', START, p['name'])
            if p['role'] in ('dentist', 'hygienist'):
                need(visits and visits <= (mine | by_visit) and len(mine | by_visit) < len(raw['patients']), 'a practitioner sees the patients of the visits, not all', START, p['name'])

    for what, n in problems.most_common():
        print(f'FAIL {what} ({n}x), first {first[what]}')
    print('FAILED' if problems else 'OK')
    sys.exit(1 if problems else 0)
