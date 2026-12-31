#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2664: the building firm's story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_construction.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/construction.py."""
import argparse
import datetime as dt
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import app_templates as at  # noqa: E402
from backend import template_compute as tc  # noqa: E402
from backend import template_files  # noqa: E402
from backend.template_stories import construction as story  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
FORBIDDEN = re.compile(r'\b(health|illness|sick|birth|child|married|salary|wage|income|religio|nationality|origin|family|pregnan|disab|accident|injur)', re.I)
problems, first = Counter(), {}


def need(cond, what, day, detail=''):
    if not cond:
        problems[what] += 1
        first.setdefault(what, f'{day}: {detail}')


def off(token):
    return int(REL.match(token).group(1) or 0)


def texts(node):
    if isinstance(node, dict) and 'en' in node:
        yield node
    elif isinstance(node, (dict, list)):
        for v in node.values() if isinstance(node, dict) else node:
            yield from texts(v)


def check(today, links):
    r = story.rows(today)
    need(story.rows(today) == r, 'the same day gives the same rows', today)
    for table, key, to in links:
        need(all(0 <= n < len(r[to]) for row in r[table] for n in row.get(key, [])), 'every link leads to a row', today, (table, key))
    for t in texts(r):
        need(set(t) == LANGS and all(t.values()), 'every text in five languages', today, t)
        need(not FORBIDDEN.search(t['en']), 'nothing about a person that is nobody\'s business', today, t['en'])
    firms = [x for t in ('people', 'customers', 'suppliers') for x in r[t]]
    mails = [x['email'] for x in firms]
    need(all(m.endswith('.example') or m == '@me.email' for m in mails) and len(set(mails)) == len(mails), 'made-up mail addresses, each once', today)
    need(len({p['phone']['en'] for p in firms}) == len(firms), 'every phone number once', today)
    for x in LANGS:
        names = [p['name'][x] for p in r['people']] + [p['contact'][x] for t in ('customers', 'suppliers') for p in r[t]]
        need(len(set(names)) == len(names), 'nobody has the name of somebody else', today, [n for n, c in Counter(names).items() if c > 1])
        for t in ('sites', 'stages', 'diary', 'defects', 'extras', 'payments', 'photos'):
            twice = [n for n, c in Counter(row['name'][x] for row in r[t]).items() if c > 1]
            need(not twice, 'every record has its own name', today, (t, x, twice[:3]))

    sites, stages, crews = r['sites'], r['stages'], r['crews']
    of = {t: defaultdict(list) for t in ('stages', 'materials', 'diary', 'defects', 'checks', 'payments', 'extras')}
    for t, by in of.items():
        for row in r[t]:
            by[row['site'][0]].append(row)
    # crews: one place at a time, never on a day off, all of them out today
    where = defaultdict(list)
    for x in stages:
        a, b, name = off(x['start']), off(x['end']), x['name']['en']
        need(a <= b, 'a stage ends after it begins', today, name)
        need(x['status'] == ('done' if b < 0 else 'running' if a <= 0 else 'planned'), 'the status of a stage fits its days', today, (name, a, b, x['status']))
        if 'crew' in x:
            c = x['crew'][0]
            need(x['lead'] == crews[c]['lead'], 'the lead of a stage leads its crew', today, name)
            need(all(d % 7 not in story.CREWS[c][1] for d in (a, b)), 'no stage begins or ends on a day off', today, name)
            for d in range(a, b + 1):
                where[c, d].append(name)
    need(not [v for v in where.values() if len(v) > 1], 'a crew is at one site at a time', today, [v for v in where.values() if len(v) > 1][:2])
    need(all((c, 0) in where for c in range(len(crews))), 'every crew is out today', today)
    need(all(sum((c, d) in where for d in range(1, 15)) >= 7 for c in range(len(crews))), 'every crew has work in the next two weeks', today, [sum((c, d) in where for d in range(1, 15)) for c in range(len(crews))])
    need([x['name']['en'] for x in stages if 'crew' not in x and x['status'] == 'planned'] == [x['name']['en'] for x in stages if 'crew' not in x] and sum('crew' not in x for x in stages) == 1, 'one planned stage has no crew yet', today)
    for n, s in enumerate(sites):
        mine, state, name = of['stages'][n], s['status'], s['name']['en']
        spans = [(off(x['start']), off(x['end'])) for x in mine]
        need(all(p[1] < q[0] for p, q in zip(spans, spans[1:])), 'the stages of a site follow one another', today, (name, spans))
        want = {'quote': not mine, 'planned': mine and spans[0][0] > 0, 'running': mine and spans[0][0] <= 0 <= spans[-1][1], 'handover': mine and spans[-1][1] < 0, 'done': mine and spans[-1][1] < 0}[state]
        need(want, 'the status of a site fits its stages', today, (name, state))
        need(('finished_on' in s) == (state == 'done') == ('signature' in s) == ('signed_by' in s), 'a finished site has a day and a signature', today, name)
        if state == 'done':
            need(spans[-1][1] < off(s['finished_on']) < 0, 'a site is handed over after its last stage', today, name)
            need(all(d['status'] in ('fixed', 'accepted') for d in of['defects'][n]) or any(d['found_by'] == 'customer' and d['found_on'] == '@today-1' for d in of['defects'][n]), 'a finished site has no old open defect', today, name)
            need(all(c['done'] for c in of['checks'][n]), 'the handover list of a finished site is done', today, name)
            paid = sum(p['amount'] for p in of['payments'][n])
            agreed = sum(e['price'] for e in of['extras'][n] if e['status'] == 'approved')
            need(paid == s['price'] + agreed, 'the payments of a finished site make up its price', today, (name, paid, s['price'], agreed))
        if state == 'handover':
            need(0 < sum(c['done'] for c in of['checks'][n]) < len(of['checks'][n]) == len(story.CHECKS), 'a handover is under way', today, name)
        if spans:
            need(s['start'] == mine[0]['start'], 'a site begins with its first stage', today, name)
    late = [s['name']['en'] for s in sites if s['status'] not in ('done', 'quote') and off(s['end']) < 0]
    need(len(late) == 1, 'one site is late', today, late)
    need(all(off(s['end']) >= max(off(x['end']) for x in of['stages'][n]) for n, s in enumerate(sites) if s['status'] in ('planned', 'running') and s['name']['en'] not in late), 'the plan keeps the promised day', today, [(s['name']['en'], s['end'],
        of['stages'][n][-1]['end']) for n, s in enumerate(sites) if s['status'] in ('planned', 'running')])
    # material: here before the crew; days that can be
    for m in r['materials']:
        st, name = stages[m['stage'][0]], m['name']['en']
        need(st['site'] == m['site'] and m['needed_on'] == st['start'], 'material belongs to its stage', today, name)
        need(m['quantity'] > 0 and m['price'] > 0, 'material has a quantity and a price', today, name)
        need((m['status'] == 'here') == ('arrived_on' in m) and (m['status'] == 'to_order') == ('ordered_on' not in m), 'material has the days it can have', today, name)
        need(st['status'] == 'planned' or m['status'] == 'here', 'no stage has begun without its material', today, name)
        if 'arrived_on' in m:
            need(off(m['ordered_on']) < off(m['arrived_on']) <= min(0, off(m['needed_on'])), 'material comes after it is ordered and before it is needed', today, name)
        elif 'ordered_on' in m:
            need(off(m['ordered_on']) < 0 and off(m['promised']) < off(m['needed_on']), 'what is ordered comes before it is needed', today, name)
        else:
            need(off(m['order_by']) >= 0, 'nothing was forgotten', today, (name, m['order_by']))
    need(sum(m['status'] == 'ordered' and off(m['promised']) < 0 for m in r['materials']) == 1, 'one delivery is late', today)
    need(sum(m['status'] == 'ordered' and off(m['promised']) == 0 for m in r['materials']) == 3, 'three things arrive today', today)
    need(sum(m['order_by'] == '@today' and m['status'] == 'to_order' for m in r['materials']) == 2, 'two things have to be ordered today', today)
    # the diary: a page for each crew and day of work
    pages = Counter((p['crew'][0], off(p['day'])) for p in r['diary'])
    need(max(pages.values()) == 1, 'one page for a crew and a day', today)
    for p in r['diary']:
        c, d, x = p['crew'][0], off(p['day']), stages[p['stage'][0]]
        need(x['name']['en'] in where[c, d] and d <= 0 and d % 7 not in story.CREWS[c][1], 'a page belongs to a day of work', today, p['name']['en'])
        need((p['status'] == 'written') == ('text' in p and 'hours' in p), 'a written page has a text and hours', today, p['name']['en'])
        need('hours' not in p or 0 < p['hours'] <= 10 * p['people'], 'the hours fit the people', today, p['name']['en'])
        need(p.get('weather') != 'snow' or (today + dt.timedelta(days=d)).month in (12, 1, 2), 'snow only in winter', today, p['day'])
    need(sum(p['status'] == 'open' and p['day'] == '@today' for p in r['diary']) == 4 and sum(p['status'] == 'open' and off(p['day']) < 0 for p in r['diary']) == 1, 'four pages to write today, one is missing', today)
    for d in r['defects']:
        a, name = off(d['found_on']), d['name']['en']
        need(a <= 0 and a <= off(d['due']) and (d['status'] in ('fixed', 'accepted')) == ('fixed_on' in d), 'a defect has the days it can have', today, name)
        need('fixed_on' not in d or a <= off(d['fixed_on']) <= 0, 'a defect is fixed after it is found', today, name)
    need(sum(d['status'] in ('open', 'working') for d in r['defects']) == 8 and sum(d['status'] in ('open', 'working') and off(d['due']) < 0 for d in r['defects']) == 1, 'eight open defects, one is late', today)
    for e in r['extras']:
        need(off(e['asked_on']) < 0 and (e['status'] == 'asked') == ('answered_on' not in e) and ('answered_on' not in e or off(e['asked_on']) <= off(e['answered_on']) <= 0), 'a change has the days it can have', today, e['name']['en'])
    for p in r['payments']:
        a, b, name = off(p['issue_on']), off(p['due']), p['name']['en']
        need(b == a + 14 and (p['status'] == 'planned') == (a > 0) and (p['status'] == 'paid') == ('paid_on' in p), 'a payment has the days it can have', today, name)
        need('paid_on' not in p or a <= off(p['paid_on']) <= 0, 'nobody pays before the invoice', today, (name, p))
    need(sum(p['status'] == 'sent' and off(p['due']) < 0 for p in r['payments']) == 2, 'two payments are late', today, [(p['name']['en'], p['due']) for p in r['payments'] if p['status'] == 'sent'])
    for p in r['photos']:
        need(off(p['day']) <= 0 and ('stage' not in p or off(stages[p['stage'][0]]['start']) <= off(p['day'])), 'a photo shows what has begun', today, p['name']['en'])
    need(max(Counter(p['photo'] for p in r['photos']).values()) <= 2, 'no picture more than twice in the album', today)
    months = r['months']
    need(len(months) == 12 and all(m['on_time'] <= m['finished'] and m['invoiced'] > 0 and m['labour'] > 0 and m['materials'] > 0 for m in months), 'twelve months of figures', today)
    need(all(25000 < m['invoiced'] < 180000 for m in months), 'the turnover fits a firm of ten', today, [m['invoiced'] for m in months])
    files = {n for t in r.values() for x in t for k in ('photo', 'photo_after', 'signature') for n in template_files.names(x.get(k) or [])}
    return r, files


def counted(tpl, today, raw):
    """The installed app counts what the story counts."""
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    hours, goods = Counter(), Counter()
    for d in raw['diary']:
        hours[d['site'][0]] += d.get('hours', 0)
    for m in raw['materials']:
        if m['status'] == 'here':
            goods[m['site'][0]] += m['quantity'] * m['price']
    ones = {t: [n for n, g in enumerate(got[t]) if g['late_one']] for t in ('sites', 'materials', 'defects', 'payments')}
    need({k: len(v) for k, v in ones.items()} == {'sites': 1, 'materials': 1, 'defects': 1, 'payments': 2}, 'counted: what is late', today, ones)
    need(sum(g['order_one'] for g in got['materials']) == 2 and sum(g['nobody_one'] for g in got['stages']) == 1 and sum(g['missing_one'] for g in got['diary']) == 1, 'counted: what has to be done', today)
    need(sum(g['bill_one'] for g in got['payments']) == 0, 'counted: every invoice is sent', today)
    for n, (s, g) in enumerate(zip(raw['sites'], got['sites'])):
        name = s['name']['en']
        need(g['hours'] == hours[n] and abs(g['goods'] - goods[n]) <= 1 and abs(g['cost'] - hours[n] * story.RATE - goods[n]) <= 2, 'counted: the cost of a site', today, (name, g['cost']))
        need((g['progress'] == 100) == (s['status'] in ('done', 'handover')), 'counted: progress', today, (name, g['progress']))
        if s['status'] == 'done':
            need(5 <= g['margin_share'] <= 45, 'counted: a finished site leaves something, and not too much', today, (name, g['margin_share']))
    steps = Counter(g['step'] for g in got['sites'])
    need(steps['Fix the defects'] == 2 and steps['Work goes on'] >= 10 and steps['Finished'] == sum(s['status'] == 'done' for s in raw['sites']), 'counted: what is next on a site', today, steps)
    need(sum(g['over'] > 0 for g in got['stages']) >= 3, 'counted: some stages took longer', today)
    need(any(g['goods'] == 'Not all here' for g in got['stages']), 'counted: some stages wait for material', today)


def run(days):
    tpl = at.load_app_template('construction')
    links = [(t['key'], f['key'], f['to']) for t in tpl['tables'] for f in t['fields'] if f['type'] == 'link_row']
    problems.clear()
    first.clear()
    total, files = 0, set()
    for n in days:
        day = START + dt.timedelta(days=n)
        raw, used = check(day, links)
        total += sum(map(len, raw.values()))
        files |= used
        if n % 3 == 0:                      # the rows are relative to today: the formulas read the same distances on every day
            counted(tpl, day, raw)
    return problems.copy(), dict(first), total, files


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=400)
    ap.add_argument('--workers', type=int, default=min(4, os.cpu_count() or 1))
    a = ap.parse_args()
    parts = [range(w, a.days, a.workers) for w in range(a.workers)]
    bad, seen, total, files = Counter(), {}, 0, set()
    with story_pool(a.workers) as pool:
        for p, f, t, u in pool.map(run, parts):
            bad += p
            total += t
            files |= u
            for k, v in f.items():
                seen[k] = min(v, seen.get(k, v))
    gone = sorted(n for n in files if not template_files.path('construction', n))
    if gone:
        bad['every file is there'], seen['every file is there'] = len(gone), gone
    for what, n in bad.most_common():
        print(f'FAIL {what}: {n}x, first {seen[what]}')
    print(f'test_story_construction: {"FAILED" if bad else "OK"} -- {a.days} days, {total // max(1, a.days)} rows a day, {len(files)} files')
    sys.exit(bool(bad))
