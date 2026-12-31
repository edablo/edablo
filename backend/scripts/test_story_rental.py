#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2602: the rental template tells the Northfield story, on every one of 400 days in a row.

    python3 backend/scripts/test_story_rental.py [--days N]

No database, no network. The story itself is held by test_demo_rental_story.py; here: what
cut_window() keeps is complete, and the installed app counts what the full story counts."""
import argparse
import datetime as dt
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import app_templates as at  # noqa: E402
from backend import template_compute as tc  # noqa: E402
from backend.scripts import demo_rental_story as story  # noqa: E402
from backend.template_stories import rental  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
DAY = re.compile(r'@today([+-]\d+)?(?:T\d\d:\d\d)?\Z')
problems = Counter()
first = {}
with open(os.path.join(at.APP_TEMPLATES_DIR, 'rental.json'), encoding='utf-8') as fh:
    TPL = json.load(fh)
INDEX = at._field_index(TPL)


def need(cond, what, day, detail=''):
    if not cond:
        problems[what] += 1
        first.setdefault(what, f'{day}: {detail}')


def offset(token):
    return int(DAY.match(token).group(1) or 0)


def near(a, b, by=0.0001):
    return abs((a or 0) - (b or 0)) <= by


def check(today):
    S = rental.cut(today)
    r = rental.tell(S, today)
    raw = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()}
                for row in table] for tk, table in r.items()}
    got = tc.evaluate(INDEX, raw, today, lambda o: o['label']['en'])
    rentals, machines, hand, bills = r['rentals'], r['equipment'], r['handovers'], r['invoices']

    for tk, table in r.items():
        for fk, spec in INDEX[tk].items():
            if spec['type'] == 'number':
                need(all(len(str(row[fk]).partition('.')[2]) <= tc.places(spec) for row in table if fk in row), 'no more decimals than the field has', today, (tk, fk))

    # the window
    owing = {i['rental'][0] for i in bills if 'paid_on' not in i}
    for n, b in enumerate(rentals):
        need(machines[b['equipment'][0]]['name']['en'] not in b['name']['en'], 'a booking is not named by its machine, it can move to another', today, b['name']['en'])
        need(n in owing or (offset(b['date_to']) >= -rental.BACK and offset(b['date_from']) <= rental.AHEAD), 'inside the window', today, b['name']['en'])
    status = Counter(b['status'] for b in rentals)
    need(all(status[s] for s in ('reserved', 'out', 'returned', 'invoiced', 'cancelled')), 'every status is there', today, status)

    # hand-overs go with their booking
    per = defaultdict(list)
    for h in hand:
        per[h['rental'][0]].append(h)
        b = rentals[h['rental'][0]]
        need(h['equipment'] == b['equipment'] and h['customer'] == b['customer'], 'a hand-over names its booking', today, h['name'])
        need('in_at' not in h or offset(h['in_at']) <= 0, 'nothing came back tomorrow', today, h['name'])
    for n, b in enumerate(rentals):
        open_ = [h for h in per[n] if 'in_at' not in h]
        need(len(open_) == (b['status'] == 'out'), 'a machine that is out has one open hand-over', today, (b['name']['en'], b['status']))
    out = {b['equipment'][0] for b in rentals if b['status'] == 'out'}
    need({n for n, m in enumerate(machines) if m['status'] == 'out'} == out, 'machines on hire are the ones handed over', today)

    # what the panel counts is what the whole year counts
    for m, e, c in zip(machines, S['Equipment'], got['equipment']):
        if e['_metered']:
            need(near(c['meter'], e['_stats']['hour_meter'], .06), 'hour meter', today, (m['code'], c['meter'], e['_stats']['hour_meter']))
            need(near(c['to_service'], e['_stats']['hours_to_next'], .11), 'hours to the next service', today, (m['code'], c['to_service'], e['_stats']['hours_to_next']))
    for b, s, c in zip(rentals, S['Bookings'], got['rentals']):
        need(c['days'] == s['Days'] and near(c['value'], story.calc_value(s)), 'value of a booking', today, (s['Number'], c['value']))
        need(c['late'] == (s['Status'] == 'Out' and s['To'] < today), 'overdue booking', today, s['Number'])
    book = {b['Number']: b for b in S['Bookings']}
    for i, s, c in zip(bills, S['Invoices'], got['invoices']):
        need(near(c['net'], story.calc_invoice_net(s, book)) and near(c['gross'], story.calc_invoice_gross(s, book)), 'invoice amounts', today, (i['name'], c['net'], c['gross']))
        need((i['status'] == 'paid') == ('paid_on' in i) and (i['status'] == 'overdue') == ('paid_on' not in i and offset(i['due']) < 0), 'invoice status', today, i['name'])
    for c, g in zip(r['customers'], got['customers']):
        limit, balance = c.get('credit_limit') or 0, g['balance']
        need(c['status'] == ('blocked' if limit and balance > 1.25 * limit else 'on_hold' if limit and balance > limit else 'active'),
             'credit status follows the balance', today, (c['name']['en'], c['status'], balance, limit))
    for m in r['months']:
        need((today + dt.timedelta(days=offset(m['month']))).day == 1 and 0 < m['rented_days'] <= m['available_days'], 'a month is rented at most full', today, m)
    need(len(r['months']) == 12, 'twelve months', today)

    # a company that is paid by most of its customers
    overdue = [n for n, i in enumerate(bills) if 'paid_on' not in i and offset(i['due']) < 0]
    need(len(overdue) == rental.OVERDUE, 'about eight overdue invoices', today, len(overdue))
    need(1 <= sum(c['status'] != 'active' for c in r['customers']) <= 4, 'a customer or two over the limit', today, Counter(c['status'] for c in r['customers']))
    need(all('paid_on' not in i or offset(i['issued']) <= offset(i['paid_on']) <= 0 for i in bills), 'paid after it was issued', today)

    # the day has something to show
    need(sum(offset(h['out_at']) == 0 for h in hand) + sum(b['status'] == 'reserved' and offset(b['date_from']) == 0 for b in rentals) >= 1, 'something goes out today', today)
    need(any(b['status'] == 'reserved' and offset(b['date_from']) <= 3 for b in rentals), 'the page "Today in the yard" has a next hand-over', today)
    need(sum(g['late'] for g in got['rentals']) == 2, 'two machines are overdue', today, sum(g['late'] for g in got['rentals']))
    need({'planned', 'progress', 'waiting'} <= {s['status'] for s in r['service']}, 'the workshop has work', today, Counter(s['status'] for s in r['service']))
    need(any(x['state'] == 'Reorder' for x in got['parts']), 'a part is to be ordered', today)
    need(not at.missing_translations({**TPL, 'tables': [{**t, 'rows': r[t['key']]} for t in TPL['tables']]}), 'five languages', today)
    return sum(map(len, r.values()))


def stretch(span):
    """One stretch of days in a process of its own: (sizes, problems, first)"""
    return [check(START + dt.timedelta(days=n)) for n in range(*span)], problems, first


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--days', type=int, default=400)
    days = args.parse_args().days
    step = max(1, days // 16)
    sizes = []
    with story_pool(min(6, os.cpu_count() or 1)) as pool:
        for size, bad, where in pool.map(stretch, [(a, min(days, a + step)) for a in range(0, days, step)], chunksize=1):
            sizes += size
            for k in bad:
                problems[k] = max(problems[k], bad[k])
                first.setdefault(k, where[k])
    print(f'{days} days from {START}: {min(sizes)} to {max(sizes)} rows, {len(problems)} rule(s) broken')
    err = at.validate_template(at.stories.with_rows(TPL, START))
    need(not err, 'the template is valid', START, err[:3])
    for what, n in problems.most_common():
        print(f'FAIL {what} ({n}x), first {first[what]}')
    print('FAILED' if problems else 'OK')
    sys.exit(1 if problems else 0)
