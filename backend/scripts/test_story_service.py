#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2662: the service story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_service.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/service.py."""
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
from backend.template_stories import service as story  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
LINKS = {('absences', 'person'): 'people', ('contracts', 'customer'): 'customers', ('devices', 'customer'): 'customers', ('tickets', 'device'): 'devices', ('tickets', 'customer'): 'customers', ('visits', 'ticket'): 'tickets',
         ('visits', 'device'): 'devices', ('visits', 'customer'): 'customers', ('visits', 'person'): 'people', ('checks', 'visit'): 'visits', ('parts', 'supplier'): 'suppliers', ('used', 'visit'): 'visits', ('used', 'part'): 'parts',
         ('used', 'person'): 'people', ('purchases', 'part'): 'parts', ('purchases', 'supplier'): 'suppliers', ('purchases', 'ticket'): 'tickets', ('times', 'visit'): 'visits', ('times', 'person'): 'people'}
FORBIDDEN = re.compile(r'\b(health|illness|sick|birth|child|married|salary|wage|income|religio|nationality|origin|family|pregnan|disab)', re.I)
NOW = story.NOW
problems, first = Counter(), {}


def need(cond, what, day, detail=''):
    if not cond:
        problems[what] += 1
        first.setdefault(what, f'{day}: {detail}')


def off(token):
    return int(REL.match(token).group(1) or 0)


def minute(token):
    m = REL.match(token)
    return off(token) * 1440 + int(m.group(2)) * 60 + int(m.group(3))


def texts(node):
    if isinstance(node, dict) and 'en' in node:
        yield node
    elif isinstance(node, (dict, list)):
        for v in node.values() if isinstance(node, dict) else node:
            yield from texts(v)


def check(today):
    r = story.rows(today)
    need(story.rows(today) == r, 'the same day gives the same rows', today)
    for (table, key), to in LINKS.items():
        need(all(0 <= n < len(r[to]) for row in r[table] for n in row.get(key, [])), 'every link leads to a row', today, (table, key))
    for t in texts(r):
        need(set(t) == LANGS and all(t.values()), 'every text in five languages', today, t)
        need(not FORBIDDEN.search(t['en']), 'nothing about a person that is nobody\'s business', today, t['en'])
    mails = [x['email'] for t in ('people', 'customers', 'suppliers') for x in r[t]]
    need(all(m.endswith('.example') or m == '@me.email' for m in mails) and len(set(mails)) == len(mails), 'made-up mail addresses, each once', today)
    names = [x['name']['en'] for x in r['people']] + [x['contact']['en'] for t in ('customers', 'suppliers') for x in r[t]]
    need(len(set(names)) == len(names), 'nobody has the name of somebody else', today, [n for n, c in Counter(names).items() if c > 1])
    phones = [x['phone']['en'] for t in ('people', 'customers', 'suppliers') for x in r[t]]
    need(len(set(phones)) == len(phones), 'every phone number once', today)
    for t in ('customers', 'contracts', 'devices', 'tickets', 'visits', 'parts', 'used', 'months'):
        need(len({x['name']['en'] for x in r[t]}) == len(r[t]), 'every record has its own name', today, t)

    people, devices, tickets, visits = r['people'], r['devices'], r['tickets'], r['visits']
    need(len(people) == 8 and len(r['customers']) == 100 and len(devices) == 185, '8 people, 100 customers, 185 devices', today, len(devices))
    away = {(x['person'][0], d) for x in r['absences'] if x['status'] == 'approved' for d in range(off(x['from']), off(x['to']) + 1)}
    need(len({p for p, d in away if d == 0}) == 1, 'one person is on holiday', today)

    def works(p, d):
        return story.WEEKDAYS[(today + dt.timedelta(days=d)).weekday()] in people[p]['days'] and (p, d) not in away

    # visits: people, places, times
    mine, of_ticket = defaultdict(list), defaultdict(list)
    for n, v in enumerate(visits):
        a, b, p, t = minute(v['start']), minute(v['end']), v['person'][0], tickets[v['ticket'][0]]
        mine[p].append((a, b))
        of_ticket[v['ticket'][0]].append(v)
        need(a < b and a // 1440 == b // 1440 and a % 1440 >= story.OPENS and b % 1440 <= story.CLOSES, 'a visit is inside one working day', today, (v['name']['en'], a, b))
        need(works(p, a // 1440), 'nobody works on a day off', today, (people[p]['name']['en'], a // 1440))
        need(story.KINDS[devices[v['device'][0]]['kind']][1] in people[p]['skills'], 'who does the visit can do it', today, v['name']['en'])
        need(v['device'] == t['device'] and v['customer'] == t['customer'] == devices[v['device'][0]]['customer'] and v['kind'] == t['kind'], 'visit, ticket and device belong together', today, v['name']['en'])
        need(a > minute(t['reported']), 'nobody comes before the ticket', today, (v['name']['en'], v['start'], t['reported']))
        state = v['status']
        need((state == 'done') == (b <= NOW) and (state == 'onsite') == (a <= NOW < b), 'the status fits the clock', today, (v['name']['en'], state))
        need(all((k in v) == (state == 'done') for k in ('outcome', 'actual', 'work', 'signature', 'signed_by')), 'a finished visit has its report, the others do not', today, v['name']['en'])
    for p, spans in mine.items():
        spans.sort()
        need(all(x[1] + story.DRIVE <= y[0] for x, y in zip(spans, spans[1:])), 'one place at a time, and time to drive', today, people[p]['name']['en'])
    busy = defaultdict(set)
    for p, spans in mine.items():
        for a, _b in spans:
            busy[a // 1440].add(p)
    thin = {d: len(busy[d]) for d in range(-7, 7) if len(busy[d]) < 3}
    need(not thin, 'at least three technicians out on every day of two weeks', today, thin)
    own = sorted((v for v in visits if v['person'] == [0] and off(v['start']) == 0), key=lambda v: v['start'])
    need([v['status'] for v in own] == ['done', 'onsite', 'planned', 'planned'], 'whoever looks is on the second of four visits', today, [v['status'] for v in own])
    need(sum(v['status'] == 'onsite' for v in visits) >= 3, 'others are at a customer too', today)

    # tickets
    need(max(minute(t['reported']) for t in tickets) <= NOW, 'no ticket from the future', today)
    late = [t for t in tickets if t['status'] not in ('done', 'closed') and 'answered_on' not in t and off(t['respond_by']) < 0]
    need(len(late) == 2, 'two tickets are late', today, [t['name']['en'] for t in late])
    count = Counter(t['status'] for t in tickets)
    need(count['new'] == 6 and count['waiting'] == 2 and count['progress'] >= 3 and count['planned'] >= 20 and count['done'] >= 20, 'tickets in every state', today, count)
    for n, t in enumerate(tickets):
        vs = of_ticket[n]                   # the visits are in the order of time
        states = [v['status'] for v in vs]
        need((t['status'] == 'new') == (not vs), 'a new ticket has no visit yet', today, t['name']['en'])
        need((t['status'] in ('done', 'closed')) == (bool(vs) and all(s == 'done' for s in states)), 'done means that every visit is done', today, t['name']['en'])
        if t['status'] in ('done', 'closed'):
            need(sum(v['outcome'] == 'solved' for v in vs) == 1, 'a finished ticket was solved once', today, t['name']['en'])
        need(('answered_on' in t) == any(s in ('done', 'onsite') for s in states), 'the first visit has its day', today, t['name']['en'])
        if t['kind'] == 'fault' and t['status'] not in ('done', 'closed'):
            need(devices[t['device'][0]]['state'] == 'fault', 'a device with an open fault says so', today, t['name']['en'])
        need(t['kind'] != 'fault' or any(t['title'] == x[0] for x in story.FAULTS[devices[t['device'][0]]['kind']]), 'the fault fits the device', today)

    # devices
    at_device, faulty = defaultdict(list), {t['device'][0] for t in tickets if t['kind'] == 'fault' and t['status'] not in ('done', 'closed')}
    for v in visits:
        at_device[v['device'][0]].append(v)
    for n, d in enumerate(devices):
        served = [off(v['start']) for v in at_device[n] if v['status'] == 'done' and v['kind'] != 'fault' and v['outcome'] == 'solved']
        need(('last_service' in d) == bool(served) and (not served or off(d['last_service']) == max(served)), 'the last service is a visit', today, d['name']['en'])
        need('installed' not in d or all(off(v['start']) > off(d['installed']) for v in at_device[n] if v['kind'] != 'install'), 'no visit before the device was there', today, d['name']['en'])
        need(d['state'] != 'fault' or n in faulty, 'a fault has a ticket', today, d['name']['en'])
    overdue = [d for d in devices if 'next_service' in d and off(d['next_service']) < 0]
    need(len(overdue) == len(story.OVERDUE) and all(d['state'] == 'due' for d in overdue), 'three devices are past their service day', today, [(d['name']['en'], d['next_service'], d['state']) for d in overdue])
    need(min(off(v['start']) for v in visits) < -300, 'the history covers a year', today)

    # parts and purchases
    coming = {x['part'][0]: off(x['expected']) for x in r['purchases'] if x['status'] in ('ordered', 'confirmed')}
    wanted, on_shelf = Counter(), Counter({n: p['opening'] for n, p in enumerate(r['parts'])})
    for x in r['purchases']:
        on_shelf[x['part'][0]] += x['quantity'] if x['status'] == 'arrived' else 0
    for u in r['used']:
        on_shelf[u['part'][0]] -= u['quantity'] if u['state'] == 'used' else 0
    need(all(p['opening'] >= 0 for p in r['parts']) and all(n >= 0 for n in on_shelf.values()), 'no part is counted below zero', today)
    for u in r['used']:
        v = visits[u['visit'][0]]
        need(u['person'] == v['person'] and off(u['day']) == off(v['start']), 'a part goes with its visit', today, u['name']['en'])
        need((u['state'] == 'used') == (v['status'] == 'done'), 'a part is fitted when the visit is done', today, u['name']['en'])
        if u['state'] == 'take':
            wanted[u['part'][0]] += u['quantity']
            stock = on_shelf[u['part'][0]]
            need(wanted[u['part'][0]] <= stock or off(u['day']) > coming.get(u['part'][0], 999), 'no part is fitted before it has arrived', today, (u['name']['en'], stock, wanted[u['part'][0]]))
    for t in (t for t in tickets if t['status'] == 'waiting'):
        n = tickets.index(t)
        order = [x for x in r['purchases'] if x.get('ticket') == [n]]
        vs = of_ticket[n]
        need(len(order) == 1 and order[0]['status'] == 'confirmed' and [v.get('outcome') for v in vs] == ['part', None] and off(vs[1]['start']) > off(order[0]['expected']), 'who waits for a part has it on order and a visit after it', today, t['name']['en'])
    for x in r['purchases']:
        need((x['status'] == 'arrived') == ('arrived_on' in x), 'what has arrived has a day', today)
        need(x['status'] not in ('ordered', 'confirmed') or off(x['expected']) > 0, 'what is on order is still to come', today)

    # checklists and time
    lists = defaultdict(list)
    for c in r['checks']:
        lists[c['visit'][0]].append(c)
    for n, own_ in lists.items():
        need([c['step'] for c in own_] == [1, 2, 3, 4, 5] and sum(c['done'] for c in own_) == {'done': 5, 'onsite': 2}.get(visits[n]['status'], 0), 'the checklist follows the visit', today, visits[n]['name']['en'])
    need(all(n in lists for n, v in enumerate(visits) if off(v['start']) == 0), 'every visit of today has a checklist', today)
    for x in r['times']:
        v = visits[x['visit'][0]]
        need(v['person'] == x['person'] and v.get('actual', 0) == 0 and minute(x['end']) <= NOW and x['hours'] > 0, 'no hour is counted twice', today, x['name']['en'])
    need(sum(x['person'] == [0] for x in r['times']) >= 3, 'whoever looks has entries', today)
    contracted = Counter(c['customer'][0] for c in r['contracts'])
    need(max(contracted.values()) == 1 and all(off(c['start']) < 0 < off(c['end']) for c in r['contracts']), 'one running contract for each customer', today)
    need(all(m['in_time'] <= m['visits'] and m['solved_first'] <= m['visits'] and m['revenue'] > m['parts_cost'] for m in r['months']) and len(r['months']) == 12, 'twelve months of figures', today)
    files = {n for t in r.values() for x in t for k in ('photo', 'photos_before', 'photos_after', 'signature', 'report') if k in x for n in template_files.names(x[k])}
    return r, files


def counted(tpl, today, raw):
    """The installed app counts what the story counts."""
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    need(sum(g['late_one'] for g in got['tickets']) == 2, 'counted: late tickets', today)
    need(sum(g['overdue_one'] for g in got['devices']) == len(story.OVERDUE), 'counted: overdue services', today)
    need(sum(g['open_one'] == 1 and g['visit_count'] == 0 for g in got['tickets']) == 6, 'counted: tickets without a visit', today)
    kept = {story.PART[k]: v[5] for k, v in story.PARTS.items()}        # what the story wants free on the shelf
    need(all(g['free'] == kept[n] or (g['stock'] == kept[n] and g['on_order']) for n, g in enumerate(got['parts'])), 'counted: the stock of today', today)
    price = {n: p['price'] for n, p in enumerate(raw['parts'])}
    spent = Counter()
    for u in raw['used']:
        if u['state'] == 'used':
            spent[u['visit'][0]] += u['quantity'] * price[u['part'][0]]
    for n, (v, g) in enumerate(zip(raw['visits'], got['visits'])):
        need(abs(g['parts_value'] - spent[n]) < .01, 'counted: parts of a visit', today, v['name']['en'])
        need(v['status'] != 'done' or (g['hours'] > 0 and abs(g['total'] - round(g['hours'] * story.RATE + spent[n])) <= 1), 'counted: a finished visit has hours and a total', today, (v['name']['en'], g['hours'], g['total']))
    low = [p['name']['en'] for p, g in zip(raw['parts'], got['parts']) if g['state'] == 'Below minimum']
    need(low == ['Safety valve'], 'counted: one part is low and not on order', today, low)
    done = [(v['planned'], g['hours']) for v, g in zip(raw['visits'], got['visits']) if v['status'] == 'done']
    need(.9 < sum(h for _p, h in done) / sum(p for p, _h in done) < 1.1, 'counted: planned and real hours are near each other', today)


def moves(tpl, today):
    """The stock changes by itself, and a ticket with a visit is no longer one without (review of 7be74fdb7)."""
    def look(change):
        raw = story.rows(today)
        change(raw)
        rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
        return tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    raw = story.rows(today)
    before = look(lambda r: None)
    line = next(n for n, u in enumerate(raw['used']) if u['state'] == 'take')
    part, pieces = raw['used'][line]['part'][0], raw['used'][line]['quantity']
    for state, off_shelf in (('packed', pieces), ('used', pieces), ('back', 0)):
        got = look(lambda r: r['used'][line].update(state=state))['parts'][part]
        need(got['stock'] == before['parts'][part]['stock'] - off_shelf, 'a part leaves the stock when it is taken, and comes back', today, (state, got['stock']))
    order = next(n for n, x in enumerate(raw['purchases']) if x['status'] == 'ordered')
    part = raw['purchases'][order]['part'][0]
    got = look(lambda r: r['purchases'][order].update(status='arrived'))['parts'][part]
    need(got['stock'] == before['parts'][part]['stock'] + raw['purchases'][order]['quantity'], 'a delivery goes into the stock', today, got['stock'])
    ticket = next(n for n, t in enumerate(raw['tickets']) if t['status'] == 'new')
    got = look(lambda r: r['visits'].append({**r['visits'][-1], 'ticket': [ticket], 'status': 'planned'}))['tickets']
    need(got[ticket]['visit_count'] == 1 and sum(g['open_one'] == 1 and g['visit_count'] == 0 for g in got) == 5, 'a planned visit takes the ticket off the list', today)


def run(days):
    tpl = at.load_app_template('service')
    problems.clear()
    first.clear()
    total, files = 0, set()
    if 0 in days:
        moves(tpl, START)
    for n in days:
        day = START + dt.timedelta(days=n)
        raw, used = check(day)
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
    # T2738: a finished visit is the end of the fault: ticket done, device works
    def buttons(node):
        if isinstance(node, dict):
            if isinstance(node.get('label'), dict) and node['label'].get('en') == 'Finished' and 'set' in node:
                yield node
            node = list(node.values())
        for x in node if isinstance(node, list) else []:
            yield from buttons(x)
    done = [b.get('also') for b in buttons(next(t for i, t, _e in at.load_all() if i == 'service'))]
    if not done or any(b != {'ticket': {'status': 'done'}, 'device': {'state': 'works'}} for b in done):
        bad['Finished closes the ticket and sets the device to Works'], seen['Finished closes the ticket and sets the device to Works'] = 1, done
    gone = sorted(n for n in files if not template_files.path('service', n))
    if gone:
        bad['every file is there'], seen['every file is there'] = len(gone), gone
    for what, n in bad.most_common():
        print(f'FAIL {what}: {n}x, first {seen[what]}')
    print(f'test_story_service: {"FAILED" if bad else "OK"} -- {a.days} days, {total // max(1, a.days)} rows a day, {len(files)} files')
    sys.exit(bool(bad))
