#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2665: the design studio's story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_agency.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/agency.py."""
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
from backend.template_stories import agency as story  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
TOKEN = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
FORBIDDEN = re.compile(r'\b(health|illness|sick|birth|child|married|salary|wage|religio|nationality|origin|pregnan|disab|accident|injur)', re.I)
NOW = 10 * 60                                           # the story's "now": ten in the morning
problems, first = Counter(), {}


def need(cond, what, day, detail=''):
    if not cond:
        problems[what] += 1
        first.setdefault(what, f'{day}: {detail}')


def off(token):
    return int(TOKEN.match(token).group(1) or 0)


def minutes(token):
    m = TOKEN.match(token)
    return off(token) * 1440 + int(m.group(2)) * 60 + int(m.group(3))


def texts(node):
    if isinstance(node, dict) and 'en' in node:
        yield node
    elif isinstance(node, (dict, list)):
        for v in node.values() if isinstance(node, dict) else node:
            yield from texts(v)


def overlaps(spans):
    spans = sorted(spans)
    return [(p, q) for p, q in zip(spans, spans[1:]) if q[0] < p[1]]


def check(today, links):
    r = story.rows(today)
    need(story.rows(today) == r, 'the same day gives the same rows', today)
    for table, key, to in links:
        need(all(0 <= n < len(r[to]) for row in r[table] for n in row.get(key, [])), 'every link leads to a row', today, (table, key))
    for t in texts(r):
        need(set(t) == LANGS and all(t.values()), 'every text in five languages', today, t)
        need(not FORBIDDEN.search(t['en']), 'nothing about a person that is nobody\'s business', today, t['en'])
    firms = r['people'] + r['clients'] + [e for e in r['enquiries'] if 'client' not in e]
    mails = [x['email'] for x in firms]
    need(all(m.endswith('.example') or m == '@me.email' for m in mails) and len(set(mails)) == len(mails), 'made-up mail addresses, each once', today)
    need(len({x['phone']['en'] for x in firms}) == len(firms), 'every phone number once', today)
    for x in LANGS:
        names = [p['name'][x] for p in r['people']] + [p['contact'][x] for p in firms if 'contact' in p]
        need(len(set(names)) == len(names), 'nobody has the name of somebody else', today, (x, [n for n, c in Counter(names).items() if c > 1]))
        for t in ('projects', 'tasks', 'drafts', 'extras', 'payments', 'enquiries', 'clients'):
            twice = [n for n, c in Counter(row['name'][x] for row in r[t]).items() if c > 1]
            need(not twice, 'every record has its own name', today, (t, x, twice[:3]))

    projects, tasks = r['projects'], r['tasks']
    away = defaultdict(set)
    for a in r['absences']:
        need(off(a['start']) <= off(a['end']), 'time off ends after it begins', today, a['name']['en'])
        away[a['person'][0]].update(range(off(a['start']), off(a['end']) + 1))
    need(sum(off(a['start']) <= 0 <= off(a['end']) and a['status'] == 'agreed' for a in r['absences']) == 1, 'one person is away today', today)
    # hours: on a day of work, on the task of the person, one place at a time
    spans, worked, per_day = defaultdict(list), defaultdict(set), Counter()
    for t in r['times']:
        task, who, a, b = tasks[t['task'][0]], t['person'][0], minutes(t['start']), minutes(t['end'])
        need(task['person'] == [who], 'hours are written by the person of the task', today, task['name']['en'])
        need(abs((b - a) / 60 - t['hours']) < .01 and 0 < t['hours'] <= 9, 'the hours fit start and end', today, t)
        need(b <= NOW, 'nobody writes hours before the work', today, t['end'])
        need(off(task['start']) <= off(t['start']) <= off(task['due']), 'hours lie on a day of the task', today, task['name']['en'])
        need(off(t['start']) not in away[who] and off(t['start']) % 7 not in story.TEAM[who][3], 'nobody works on a day off', today, (who, t['start']))
        spans[who].append((a, b))
        worked[t['task'][0]].add(off(t['start']))
        per_day[off(t['start'])] += t['hours']
    need(all(per_day[d] for d in range(-13, 1)), 'somebody works on every day of the last two weeks', today, [d for d in range(-13, 1) if not per_day[d]])
    meets = defaultdict(list)
    for m in r['meetings']:
        need(minutes(m['start']) < minutes(m['end']) and off(m['start']) == off(m['end']), 'a meeting ends after it begins', today, m['name']['en'])
        for who in m['people']:
            need(off(m['start']) not in away[who], 'nobody has a meeting on a holiday', today, (who, m['name']['en']))
            meets[who].append((minutes(m['start']), minutes(m['end'])))
    for who in range(len(r['people'])):
        need(not overlaps(meets[who]), 'nobody is in two meetings', today, (who, overlaps(meets[who])[:2]))
        need(not overlaps(spans[who]), 'nobody works on two things at once', today, (who, overlaps(spans[who])[:2]))
    need(sum(off(m['start']) == 0 for m in r['meetings']) == 4 and sum(m['people'][0] == 0 or 0 in m['people'] for m in r['meetings'] if off(m['start']) == 0) == 3, 'four meetings today, three of them mine', today)
    # tasks: planned work is what has a kind of step; small to-dos last a day
    busy = defaultdict(list)
    for n, t in enumerate(tasks):
        a, b, name = off(t['start']), off(t['due']), t['name']['en']
        need(a <= b, 'a task ends after it begins', today, name)
        if t['estimate'] < story.DAY_HOURS:
            need(a == b and t['status'] != 'done', 'a small thing lasts a day', today, name)
            continue
        who = t['person'][0]
        need(t['status'] == ('done' if b < 0 else 'doing' if a <= 0 else 'todo'), 'the status of a task fits its days', today, (name, a, b))
        need(all(d not in away[who] and d % 7 not in story.TEAM[who][3] for d in (a, b)), 'no task begins or ends on a day off', today, name)
        need((n in worked) == (a <= 0), 'work that has begun has hours', today, name)
        busy[who].append((a, b + 1, name))
    need(not [x for w in busy.values() for x in overlaps(w)], 'one planned task at a time', today, [x for w in busy.values() for x in overlaps(w)][:2])
    makers = [n for n, p in enumerate(r['people']) if p['role'] != 'office']
    need(all(any(a <= 0 < b for a, b, _n in busy[w]) for w in makers), 'everybody has work today', today, [w for w in makers if not any(a <= 0 < b for a, b, _n in busy[w])])
    mine = [t for t in tasks if t.get('person') == [0] and t['status'] != 'done']
    need(4 <= sum(off(t['start']) <= 0 for t in mine) <= 7 and sum(off(t['start']) > 0 for t in mine) >= 5, 'the first person has a list for today and for later', today, len(mine))
    need(sum('person' not in t for t in tasks) == 2, 'two tasks have nobody yet', today)
    need(sum(t['status'] != 'done' and off(t['due']) < 0 for t in tasks) == 2, 'two small tasks are late', today)

    of = {k: defaultdict(list) for k in ('tasks', 'drafts', 'extras', 'payments')}
    for k, by in of.items():
        for row in r[k]:
            by[row['project'][0]].append(row)
    for n, p in enumerate(projects):
        name, state, work = p['name']['en'], p['status'], [t for t in of['tasks'][n] if t['estimate'] >= story.DAY_HOURS]
        a, b = min(off(t['start']) for t in work), max(off(t['due']) for t in work)
        need(off(p['start']) == a, 'a project begins with its first task', today, name)
        need({'done': b < 0, 'client': b <= 7 and a < 0, 'running': a <= 0, 'planned': a > 0}[state], 'the status of a project fits its tasks', today, (name, state, a, b))
        need(('finished_on' in p) == (state == 'done') and (state != 'done' or b <= off(p['finished_on']) < 0), 'a finished project has its day', today, name)
        need(p['budget'] > 0 and p['price'] == 10 * round(p['budget'] * story.PRICE / 10), 'the price follows from the hours sold', today, name)
        bills = of['payments'][n]
        agreed = sum(e['price'] for e in of['extras'][n] if e['status'] == 'approved')
        need(sum(x['amount'] for x in bills) == p['price'] + agreed, 'the invoices make up the price', today, (name, sum(x['amount'] for x in bills), p['price'], agreed))
        need(state != 'done' or all(x['status'] != 'planned' for x in bills), 'a finished project is invoiced', today, (name, p.get('finished_on')))
    need(Counter(p['status'] for p in projects)['running'] >= 6 and Counter(p['status'] for p in projects)['planned'] >= 3, 'work now and work to come', today)
    late = [p['name']['en'] for p in projects if p['status'] != 'done' and off(p['end']) < 0]
    need(len(late) == 1, 'one project is late', today, late)
    need(all(off(p['end']) >= max(off(t['due']) for t in of['tasks'][n] if t['estimate'] >= story.DAY_HOURS) for n, p in enumerate(projects) if p['status'] != 'done' and p['name']['en'] not in late), 'the plan keeps the promised day', today)
    # drafts: sent after the work, answered before the next step
    for d in r['drafts']:
        a, name = off(d['sent_on']), d['name']['en']
        need(a <= 0 and off(d['due']) > a and (d['status'] == 'sent') == ('answered_on' not in d), 'a draft has the days it can have', today, name)
        need('answered_on' not in d or a <= off(d['answered_on']) <= 0, 'a draft is answered after it is sent', today, name)
    need(4 <= sum(d['status'] == 'sent' for d in r['drafts']) <= 6 and sum(d['status'] == 'changes' for d in r['drafts']) == 1, 'some drafts are with the client, one has to be changed', today)
    need(1 <= sum(d['status'] == 'sent' and off(d['due']) < 0 for d in r['drafts']) <= 2, 'one or two answers are late', today, [d['name']['en'] for d in r['drafts'] if d['status'] == 'sent' and off(d['due']) < 0])
    for e in r['extras']:
        need(off(e['asked_on']) < 0 and (e['status'] == 'asked') == ('answered_on' not in e) and ('answered_on' not in e or off(e['asked_on']) <= off(e['answered_on']) <= 0), 'an extra wish has the days it can have', today, e['name']['en'])
    for p in r['payments']:
        a, b, name = off(p['issue_on']), off(p['due']), p['name']['en']
        need(b == a + 14 and (p['status'] == 'planned') == (a > 0) and (p['status'] == 'paid') == ('paid_on' in p), 'an invoice has the days it can have', today, name)
        need('paid_on' not in p or a <= off(p['paid_on']) < 0, 'nobody pays before the invoice', today, name)
    need(sum(p['status'] == 'sent' and off(p['due']) < 0 for p in r['payments']) == 2, 'two invoices are late', today)
    for e in r['enquiries']:
        need(off(e['asked_on']) <= 0 and (e['stage'] in ('won', 'lost')) == ('next_on' not in e), 'an open enquiry has a next step', today, e['name']['en'])
    months = r['months']
    need(len(months) == 12 and all(m['on_time'] <= m['finished'] and m['hours'] > 0 for m in months), 'twelve months of figures', today)
    need(all(25000 < m['invoiced'] < 110000 and 350 < m['hours'] < 1100 for m in months), 'the months fit a studio of nine', today, [(m['invoiced'], m['hours']) for m in months])
    files = {n for t in r.values() for x in t for n in template_files.names(x.get('photo') or [])}
    return r, files


def counted(tpl, today, raw):
    """The installed app counts what the story counts."""
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    hours, extra = Counter(), Counter()
    for t in raw['times']:
        hours[raw['tasks'][t['task'][0]]['project'][0]] += t['hours']
    for e in raw['extras']:
        if e['status'] == 'approved':
            extra[e['project'][0]] += e['hours']
    need({t: sum(g['late_one'] for g in got[t]) for t in ('projects', 'tasks', 'payments', 'enquiries')} == {'projects': 1, 'tasks': 2, 'payments': 2, 'enquiries': 1}, 'counted: what is late', today)
    need(sum(g['nobody_one'] for g in got['tasks']) == 2 and sum(g['away_one'] for g in got['absences']) == 1 and not sum(g['bill_one'] for g in got['payments']), 'counted: what has to be done', today)
    states = Counter()
    for n, (p, g) in enumerate(zip(raw['projects'], got['projects'])):
        name, budget = p['name']['en'], p['budget'] + extra[n]
        need(abs(g['hours'] - hours[n]) < .1 and g['budget_all'] == budget and abs(g['cost'] - hours[n] * story.RATE) <= 3, 'counted: hours, budget and cost', today, (name, g['hours'], hours[n], g['cost']))
        need((g['budget_state'] == 'Over budget') == (hours[n] > budget), 'counted: over budget', today, (name, hours[n], budget))
        need(g['progress'] == 100 or p['status'] != 'done', 'counted: a finished project is finished', today, name)
        if p['status'] == 'done':
            need(20 <= g['margin_share'] <= 65 and 60 <= g['per_hour'] <= 130, 'counted: a finished project leaves something, and not too much', today, (name, g['margin_share'], g['per_hour']))
        else:
            states[g['budget_state']] += 1
    need(states['Over budget'] == 1 and 1 <= states['Nearly used up'] <= 3, 'counted: one open project is over, some are close', today, states)
    done = [g for p, g in zip(raw['projects'], got['projects']) if p['status'] == 'done']
    need(.05 <= sum(g['over_one'] for g in done) / len(done) <= .3, 'counted: most finished projects kept their hours', today, sum(g['over_one'] for g in done) / len(done))
    steps = Counter(g['step'] for g in got['projects'])
    need(steps['Final approval'] >= 1 and steps['Client is looking at a draft'] >= 2 and steps['Work in progress'] >= 1, 'counted: what is next', today, steps)


def run(days):
    tpl = at.load_app_template('agency')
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
    gone = sorted(n for n in files if not template_files.path('agency', n))
    if gone:
        bad['every file is there'], seen['every file is there'] = len(gone), gone
    for what, n in bad.most_common():
        print(f'FAIL {what}: {n}x, first {seen[what]}')
    print(f'test_story_agency: {"FAILED" if bad else "OK"} -- {a.days} days, {total // max(1, a.days)} rows a day, {len(files)} files')
    sys.exit(bool(bad))
