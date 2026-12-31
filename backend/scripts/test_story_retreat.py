#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2606: the retreat story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_retreat.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/retreat.py."""
import argparse
import datetime as dt
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import app_templates as at  # noqa: E402
from backend import template_compute as tc  # noqa: E402
from backend.template_stories import retreat  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
LINKS = {('rooms', 'place'): 'places', ('retreats', 'place'): 'places', ('registrations', 'retreat'): 'retreats',
         ('registrations', 'participant'): 'participants', ('registrations', 'room'): 'rooms', ('payments', 'registration'): 'registrations',
         ('programme', 'retreat'): 'retreats', ('programme', 'leader'): 'team', ('crew', 'retreat'): 'retreats', ('crew', 'person'): 'team',
         ('pickups', 'retreat'): 'retreats', ('pickups', 'passengers'): 'registrations', ('pickups', 'driver'): 'team', ('tasks', 'retreat'): 'retreats',
         ('tasks', 'responsible'): 'team', ('costs', 'retreat'): 'retreats', ('shopping', 'retreat'): 'retreats'}
FORBIDDEN = re.compile(r'health|allerg|diagnos|illness|medic|birth|heal(s|ing)?\b|cure|therap', re.I)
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


def apart(spans):
    spans = sorted(spans)
    return all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))


def texts(node, path=''):
    if isinstance(node, dict) and 'en' in node:
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from texts(v, f'{path}.{k}')
    elif isinstance(node, list):
        for v in node:
            yield from texts(v, path)


def check(today):
    r = retreat.rows(today)
    need(retreat.rows(today) == r, 'the same day gives the same rows', today)
    for (table, key), to in LINKS.items():
        need(all(0 <= n < len(r[to]) for row in r[table] for n in row.get(key, [])), 'every link leads to a row', today, (table, key))
    for path, t in texts(r):
        need(set(t) == LANGS and all(t.values()), 'every text in five languages', today, path)
        if path != '.team.name':
            need(not FORBIDDEN.search(t['en']), 'no health word and no promise', today, t['en'])
    need(not any(FORBIDDEN.search(k) for rows in r.values() for row in rows for k in row), 'no health field', today)

    ret, regs, team = r['retreats'], r['registrations'], r['team']
    span = [(off(x['start']), off(x['end'])) for x in ret]
    need([x['status'] for x in ret] == ['finished'] * 3 + ['running', 'open', 'open', 'open', 'planned'], 'eight retreats, one runs', today)
    need([a <= 0 <= b for a, b in span] == [i == 3 for i in range(8)], 'the status fits the day', today, span)
    need(max(b for _a, b in span) - min(a for a, _b in span) <= 372, 'within twelve months', today, span)
    need({x['place'][0] for x in ret} == set(range(6)), 'every place is used', today)
    months = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
    season = [months[(today + dt.timedelta(days=a)).month - 1] in r['places'][x['place'][0]]['months'] for x, (a, _b) in zip(ret, span)]
    need(season[3], 'the running retreat is in season', today)
    need(sum(season) >= 6, 'six of eight in the best months', today, season)
    for p in range(6):
        need(apart([(a, b) for x, (a, b) in zip(ret, span) if x['place'] == [p]]), 'one retreat at a time in a place', today, p)
    need(sum(max(a, c) < min(b, d) for i, (a, b) in enumerate(span) for c, d in span[:i]) == 1, 'one pair runs at the same time', today)
    beds = Counter()
    for room in r['rooms']:
        beds[room['place'][0]] += room['beds']

    # people
    taken = Counter(x['retreat'][0] for x in regs if x['status'] in ('confirmed', 'new'))
    sure = Counter(x['retreat'][0] for x in regs if x['status'] == 'confirmed')
    free = [x['places'] - sure[i] for i, x in enumerate(ret)]
    need(all(x['places'] >= taken[i] for i, x in enumerate(ret)) and taken[4] - sure[4] == 1 and free[4] == 1 and free[5] == 0 and free[6] >= 10, 'free places tell the story', today, free)
    need(all(beds[x['place'][0]] >= x['places'] for x in ret), 'beds for every place sold', today)
    need({x['retreat'][0] for x in regs if x['status'] == 'waiting'} == {5}, 'only the full one has a waiting list', today)
    need(100 <= len(r['participants']) <= 125, 'about 110 participants', today, len(r['participants']))
    stays = Counter(x['participant'][0] for x in regs if 'participant' in x)
    need(set(stays) == set(range(len(r['participants']))) and 10 <= sum(n > 1 for n in stays.values()) <= 20, 'some come again', today)
    need(len({p['name']['en'] for p in r['participants']}) == len(r['participants']), 'names are unique', today)
    pairs = Counter((x['participant'][0], x['retreat'][0]) for x in regs if 'participant' in x)
    need(max(pairs.values()) == 1, 'nobody is twice in one retreat', today)
    for x in regs:
        need(('participant' in x) == (x['status'] != 'new'), 'a new sign-up has no participant yet', today, x['status'])
        need('participant' not in x or r['participants'][x['participant'][0]]['email'] == x['email'], 'the contact is that of the participant', today)
        need(off(x['received']) <= min(0, off(ret[x['retreat'][0]]['start'])), 'signed up before today and before the start', today)
        need(x['price'] == ret[x['retreat'][0]]['price'], 'the price is that of the retreat', today)
        need((x['status'] == 'confirmed' and x['retreat'][0] < 6) == ('room' in x), 'a room for everybody confirmed', today, x['status'])
        need('room' not in x or r['rooms'][x['room'][0]]['place'] == ret[x['retreat'][0]]['place'], 'the room is in that house', today)

    # rooms
    sleeps = Counter((x['retreat'][0], x['room'][0]) for x in regs if 'room' in x)
    need(all(n <= r['rooms'][room]['beds'] for (_i, room), n in sleeps.items()), 'no bed is given twice', today)
    half = [r['rooms'][room]['kind'] for (i, room), n in sleeps.items() if i == 3 and n < r['rooms'][room]['beds']]
    need(half == ['double'], 'one double room with a free bed', today, half)

    # the team
    crew = [c for c in r['crew'] if c['status'] != 'replaced']
    need([c['person'][0] for c in r['crew'] if c['status'] == 'replaced'] == [1], 'one teacher changed', today)
    at, jobs = defaultdict(list), defaultdict(set)
    for c in crew:
        at[c['person'][0]].append(span[c['retreat'][0]])
        jobs[c['retreat'][0]] |= set(c['responsible'])
    need(all(apart(v) for v in at.values()), 'nobody is in two retreats at once', today)
    need(all({'host', 'yoga', 'meditation', 'kitchen', 'house', 'pickups'} <= jobs[i] for i in range(7)), 'every job has a person', today)
    there = {(c['retreat'][0], c['person'][0]) for c in crew}

    # the programme
    by_retreat, by_leader = defaultdict(list), defaultdict(list)
    for s in r['programme']:
        i, times = s['retreat'][0], (minute(s['start']), minute(s['end']))
        need(span[i][0] <= off(s['start']) == off(s['end']) <= span[i][1] and times[0] < times[1], 'a session is inside its retreat', today, s['name']['en'])
        by_retreat[i].append(times)
        need(('leader' in s) == (s['name']['en'] != 'Free time'), 'a session has a leader', today, s['name']['en'])
        for who in s.get('leader', []):
            by_leader[who].append(times)
            need((i, who) in there, 'the leader is at that retreat', today, (i, who))
            if s['kind'] == 'yoga':
                need(team[who]['role'] == 'yoga', 'yoga is led by a yoga teacher', today)
            if s['kind'] == 'meditation' and i != 5:
                need(team[who]['role'] == 'meditation', 'meditation is led by its teacher', today)
    need(all(apart(v) for v in by_retreat.values()), 'sessions do not overlap', today)
    need(all(apart(v) for v in by_leader.values()), 'nobody leads two sessions at once', today)
    need(set(by_retreat) == set(range(7)), 'a programme for all but the planned one', today)
    need(sum(off(s['start']) == 0 for s in r['programme']) == 8, 'today has a full day', today)

    # pick-ups
    drives, met = defaultdict(list), Counter()
    for p in r['pickups']:
        i = p['retreat'][0]
        met.update(p['passengers'])
        drives[p['driver'][0]].append((minute(p['at']), minute(p['at']) + 130))
        need((i, p['driver'][0]) in there, 'the driver is at that retreat', today)
        need(1 <= len(p['passengers']) <= (8 if p['car'] == 'van' else 3), 'everybody has a seat', today, len(p['passengers']))
        need(all(regs[n]['retreat'] == [i] and regs[n]['arrives'] == p['at'] for n in p['passengers']), 'the van is there on time', today)
        need((p['status'] == 'done') == (minute(p['at']) < 11 * 60), 'the status of a pick-up fits the time', today)
    need(met == Counter(n for n, x in enumerate(regs) if x['pickup'] and x['status'] == 'confirmed'), 'everybody who asked is met once', today)
    need(all(apart(v) for v in drives.values()), 'time between two pick-ups', today)
    for x in regs:
        need(x['arrival'] != 'train' or ret[x['retreat'][0]]['place'][0] in (0, 2, 3), 'a train only where there is a railway', today, x['arrival'])
        need(x['pickup'] == (x['arrival'] != 'car'), 'who has no car is met', today)
    now = [p for p in r['pickups'] if off(p['at']) == 0]
    need(Counter(p['status'] for p in now) == {'done': 1, 'planned': 2}, 'three pick-ups today', today, [p['status'] for p in now])
    need(sum(minute(p['at']) > 22 * 60 for p in now) == 1, 'one flight lands tonight', today)

    # money
    paid, plan = Counter(), Counter()
    for p in r['payments']:
        n, sign = p['registration'][0], -1 if p['kind'] == 'refund' else 1
        need(p['amount'] > 0 and (p['status'] == 'received') == ('received_on' in p) == ('way' in p), 'a received payment has a date', today)
        need('received_on' not in p or off(regs[n]['received']) <= off(p['received_on']) <= 0, 'money comes after the sign-up, not in the future', today)
        plan[n] += sign * p['amount']
        paid[n] += sign * p['amount'] * (p['status'] == 'received')
    for n, x in enumerate(regs):
        want = {'confirmed': x['price'], 'cancelled': 0}.get(x['status'])
        need(plan[n] == want if want is not None else n not in plan, 'the payments make up the price', today, (x['status'], plan[n], want))
        need(x['status'] != 'cancelled' or paid[n] == 0, 'a cancelled deposit went back', today)
        need(x['retreat'][0] > 3 or x['status'] != 'confirmed' or paid[n] == x['price'], 'nobody owes for a retreat that began', today)
    late = [p for p in r['payments'] if p['status'] == 'expected' and off(p['due']) < 0]
    need(len(late) == 1 and late[0]['kind'] == 'rest', 'one payment is late', today, len(late))
    spent = Counter()
    for c in r['costs']:
        need(off(c['day']) <= 0 and c['amount'] >= 0, 'a cost is not in the future', today)
        spent[c['retreat'][0]] += c['amount']
    result = [sum(paid[n] for n, x in enumerate(regs) if x['retreat'] == [i]) - spent[i] for i in range(8)]
    need(all(x > 0 for x in result[:3]), 'a finished retreat earns something', today, result)

    # tasks, shopping
    for t in r['tasks']:
        need((t['retreat'][0], t['responsible'][0]) in there, 'a task belongs to somebody who is there', today)
        need(t['status'] == 'done' or off(t['due']) >= 0 or t['retreat'] == [4], 'an old task is done', today, t['name']['en'])
    need(sum(off(t['due']) < 0 and t['status'] != 'done' for t in r['tasks']) <= 1, 'at most one task is late', today)
    need(sum(off(t['due']) == 0 for t in r['tasks']) >= 3, 'something to do today', today)
    need({s['retreat'][0] for s in r['shopping']} == {3, 4} and all(s['amount'] > 0 for s in r['shopping']), 'shopping for now and next', today)
    files = {f for row in r['places'] for f in row['photos']} | {row['photo'] for t in ('rooms', 'retreats', 'programme', 'team') for row in r[t] if 'photo' in row}
    need(all(4 <= len(p['photos']) <= 5 for p in r['places']), 'four or five photos of a place', today)
    shots = [x['photo'] for x in r['retreats']]
    need(len(set(shots)) == 8 and not set(shots) & {p['photos'][0] for p in r['places']}, 'every retreat has its own picture', today, shots)
    need(all(x['photo'].startswith('team-') for x in r['team']), 'a portrait of everybody in the team', today)
    return sum(map(len, r.values())), 8 - sum(season), files


def counted(tpl, today):
    """The installed app counts what the story counts."""
    raw = retreat.rows(today)
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    regs, ret = raw['registrations'], got['retreats']

    def people(i, *states):
        return [n for n, x in enumerate(regs) if x['retreat'] == [i] and x['status'] in states]

    paid = Counter()
    for p in raw['payments']:
        paid[p['registration'][0]] += (p['status'] == 'received') * p['amount'] * (-1 if p['kind'] == 'refund' else 1)
    for i, x in enumerate(ret):
        sure = people(i, 'confirmed')
        need(x['signed'] == len(sure) and x['free'] == raw['retreats'][i]['places'] - len(sure), 'counted: confirmed and free', today, i)
        need(x['left'] == raw['retreats'][i]['places'] - len(people(i, 'confirmed', 'new')), 'counted: a new sign-up holds its place', today, i)
        need(x['waiting'] == len(people(i, 'waiting')) and x['eaters'] == len(sure), 'counted: waiting and at the table', today, i)
        need([x[d] for d in ('vegetarian', 'vegan', 'ask')] == [sum(regs[n]['diet'] == d for n in sure) for d in ('vegetarian', 'vegan', 'ask')], 'counted: food', today, i)
        need(x['paid'] == sum(paid[n] for n in range(len(regs)) if regs[n]['retreat'] == [i]), 'counted: paid', today, i)
        need(x['open'] == sum(regs[n]['price'] - paid[n] for n in sure), 'counted: still open', today, i)
        need(x['cost'] == sum(c['amount'] for c in raw['costs'] if c['retreat'] == [i]) and x['result'] == x['paid'] - x['cost'], 'counted: costs and result', today, i)
    need([x['state'] for x in ret] == ['Finished'] * 3 + ['Running', 'Open', 'Full', 'Open', 'Planned'], 'counted: a retreat without a free place is full', today)
    need(all(x['to_plan'] == 0 for x in got['registrations']), 'counted: every confirmed guest has a payment plan', today)
    seen, again = set(), Counter()
    for i in sorted(range(8), key=lambda i: off(raw['retreats'][i]['start'])):
        for n in people(i, 'confirmed'):
            again[i] += regs[n]['participant'][0] in seen
            seen.add(regs[n]['participant'][0])
    need([x['returning'] for x in ret] == [again[i] for i in range(8)], 'counted: guests who come again', today)
    need(sum(x['sleeping'] for x in got['rooms']) == len(people(3, 'confirmed')) and sum(x['free_bed'] for x in got['rooms']) == 1, 'counted: beds tonight', today)
    need(Counter(x['state'] for x in got['payments'])['Late'] == 1, 'counted: one late payment', today)
    need([x['coming_one'] for x in got['registrations']] == [int(off(raw['retreats'][x['retreat'][0]]['end']) >= 0) for x in regs], 'counted: registrations of retreats that are not over', today)
    need([x['beds'] for x in got['places']] == retreat.BEDS, 'counted: beds of a place', today)
    need([x['seats'] for x in got['pickups']] == [len(p['passengers']) for p in raw['pickups']], 'counted: people in a pick-up', today)


def stretch(span):
    return [check(START + dt.timedelta(days=n)) for n in range(*span)], problems, first


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--days', type=int, default=400)
    args.add_argument('--workers', type=int, default=min(4, os.cpu_count() or 1))
    args.add_argument('--files', action='store_true', help='list the pictures the story names')
    opt = args.parse_args()
    step = -(-opt.days // opt.workers)
    seen = []
    with story_pool(opt.workers) as pool:
        for out, bad, where in pool.map(stretch, [(a, min(opt.days, a + step)) for a in range(0, opt.days, step)]):
            seen += out
            problems.update(bad)
            for k, v in where.items():
                first.setdefault(k, v)
    sizes = [s for s, _m, _f in seen]
    print(f'{opt.days} days from {START}: {min(sizes)} to {max(sizes)} rows, retreats out of season at most {max(m for _s, m, _f in seen)}, {len(problems)} rule(s) broken')
    tpl = next((t for tid, t, _e in at.load_all() if tid == 'retreat'), None)
    if tpl:
        err = at.validate_template(at.stories.with_rows(tpl, START))
        need(not err, 'the template is valid', START, err[:3])
        no_form = {t['key'] for t in tpl['tables']} - {f['table'] for f in tpl['forms'] if not f.get('id')}
        need(not no_form, 'every table has a form: without one no page offers "Add"', START, sorted(no_form))
        may = {r['key']: r['tables'] for r in tpl['roles']}
        need(not {'registrations', 'participants', 'payments', 'costs'} & (set(may['teacher']) | set(may['driver']) | set(may['kitchen'])), 'guests and money are closed to teacher, driver and kitchen', START)
        need(may['driver']['pickups']['rows'] == [['driver', 'me']], 'a driver sees the own trips only', START)
        for n in range(0, opt.days, 37):        # eleven days, spread over the year
            if not err:
                counted(tpl, START + dt.timedelta(days=n))
    if opt.files:
        print('\n'.join(sorted(set().union(*(f for _s, _m, f in seen)))))
    for what, n in problems.most_common():
        print(f'FAIL {what} ({n}x), first {first[what]}')
    print('FAILED' if problems else 'OK')
    sys.exit(1 if problems else 0)
