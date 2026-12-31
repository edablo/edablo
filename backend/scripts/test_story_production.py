#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2626: the production story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_production.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/production.py."""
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
from backend.template_stories import production as story  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
LINKS = {('absences', 'person'): 'people', ('materials', 'supplier'): 'suppliers', ('items', 'parent'): 'items', ('items', 'material'): 'materials', ('orders', 'customer'): 'customers', ('orders', 'product'): 'items',
         ('jobs', 'order'): 'orders', ('jobs', 'person'): 'people', ('jobs', 'machine'): 'machines', ('jobs', 'after'): 'jobs', ('needs', 'order'): 'orders', ('needs', 'item'): 'items', ('needs', 'parent'): 'needs',
         ('needs', 'material'): 'materials', ('purchases', 'material'): 'materials', ('purchases', 'supplier'): 'suppliers', ('purchases', 'order'): 'orders', ('purchases', 'part'): 'needs', ('quality', 'order'): 'orders', ('quality', 'job'): 'jobs',
         ('quality', 'found_by'): 'people', ('times', 'job'): 'jobs', ('times', 'person'): 'people'}
FORBIDDEN = re.compile(r'\b(health|illness|sick|birth|child|married|salary|wage|income|religio|national|origin|family|pregnan|disab)', re.I)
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


def apart(spans):
    spans = sorted(spans)
    return all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))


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
    for t in ('orders', 'jobs', 'needs', 'items', 'materials'):
        shown = [x['name']['en'] for x in r[t] if t != 'jobs' or 'order' in x]
        need(len(set(shown)) == len(shown), 'every record has its own name', today, (t, [n for n, c in Counter(shown).items() if c > 1][:3]))

    orders, jobs, needs, people, machines = r['orders'], r['jobs'], r['needs'], r['people'], r['machines']

    # who works when
    need(len(people) == 14 and len(orders) == 120, '14 people, 120 orders', today)
    away = {(x['person'][0], d) for x in r['absences'] if x['status'] == 'approved' for d in range(off(x['from']), off(x['to']) + 1)}
    need(len({p for p, d in away if d == 0}) == 1, 'one person is on holiday', today)

    def works(p, d):
        return story.WEEKDAYS[(today + dt.timedelta(days=d)).weekday()] in people[p]['days'] and (p, d) not in away

    mine, on_machine, chain = defaultdict(list), defaultdict(list), defaultdict(list)
    for n, j in enumerate(jobs):
        a, b, p = minute(j['start']), minute(j['end']), j['person'][0]
        mine[p].append((a, b))
        chain[j['order'][0] if 'order' in j else None].append(n)
        need(a < b and a // 1440 == b // 1440 and a % 1440 >= story.OPENS and b % 1440 <= 17 * 60, 'a job is inside one working day', today, (j['name']['en'], a, b))
        need(works(p, a // 1440), 'nobody works on a day off', today, (people[p]['name']['en'], a // 1440))
        need(j['operation'] in people[p]['skills'], 'who does it can do it', today, (people[p]['name']['en'], j['operation']))
        if 'machine' in j:
            m = j['machine'][0]
            on_machine[m].append((a, b))
            need(machines[m]['operation'] == j['operation'], 'the machine fits the operation', today)
            need(not (machines[m]['state'] == 'service' and -1 <= a // 1440 <= 1), 'no job on a machine in service', today)
        need((j['status'] == 'done') == ('actual' in j) and (j['status'] != 'done' or b <= NOW), 'a finished job has its time and lies behind', today, (j['name']['en'], b))
        need(j['status'] != 'running' or a <= NOW < b, 'a running job runs now', today, (j['name']['en'], a, b))
        need(j['status'] not in ('waiting', 'ready') or a > NOW, 'a job that has not started lies ahead', today, (j['name']['en'], a))
        if 'after' in j:
            before = jobs[j['after'][0]]
            need(before['order'] == j['order'] and minute(before['end']) <= a, 'a job starts after the one it waits for', today, (before['name']['en'], j['name']['en']))
            need(j['status'] != 'ready' or before['status'] == 'done', 'ready means that nothing is before it', today, j['name']['en'])
    need(all(apart(v) for v in mine.values()), 'nobody does two jobs at once', today, [people[p]['name']['en'] for p, v in mine.items() if not apart(v)])
    need(all(apart(v) for v in on_machine.values()), 'no machine does two jobs at once', today)
    need(sum(m['state'] == 'service' for m in machines) == 1, 'one machine is in service', today)

    # every day of the plan is alive, Saturday and Sunday too
    busy = defaultdict(set)
    for p, spans in mine.items():
        for a, _b in spans:
            busy[a // 1440].add(p)
    thin = {d: len(busy[d]) for d in range(-6, 8) if len(busy[d]) < 5}
    need(not thin, 'at least five people at work on every day of two weeks', today, thin)
    running = {j['person'][0] for j in jobs if j['status'] == 'running'}
    need(len(running) >= 6, 'at least six people work at this moment', today, len(running))
    need(any(j['person'] == [0] and j['status'] != 'done' for j in jobs), 'whoever looks has a job of their own', today)

    # orders
    count = Counter(o['status'] for o in orders)
    need(sum(count.values()) - count['delivered'] == 14, '14 orders are open', today, count)
    need(count == {'delivered': 106, 'new': 2, 'planned': 2, 'production': 8, 'check': 1, 'ready': 1}, 'orders in every state', today, count)
    need(sum(o['status'] != 'delivered' and off(o['due']) < 0 for o in orders) == 2, 'two orders are late', today)
    rush = [o for o in orders if o['priority'] == 'rush']
    need(len(rush) == 1 and rush[0]['quantity'] == 24 and 0 < off(rush[0]['due']) <= 13 and rush[0]['customer'] == [0], 'one rush order of 24 chairs', today)
    dates = [off(o['ordered_on']) for o in orders]
    need(max(dates) <= 0 and min(dates) < -330, 'the orders cover a year', today, min(dates))
    need(len({off(o['delivered_on']) // 31 for o in orders if 'delivered_on' in o}) >= 11, 'deliveries in every month', today)
    for i, o in enumerate(orders):
        mine_ = [jobs[n] for n in chain[i]]
        done = [j['status'] == 'done' for j in mine_]
        need(o['photo'] == r['items'][o['product'][0]]['photo'], 'an order shows its product', today)
        need(all(off(j['start']) >= off(o['ordered_on']) for j in mine_), 'no work before the order', today, o['name']['en'])
        need((o['status'] == 'new') == (not mine_), 'a new order has no jobs yet', today)
        if o['status'] in ('delivered', 'ready'):
            need(all(done), 'what is ready is finished', today, o['name']['en'])
        if o['status'] == 'delivered':
            need(off(j_end := mine_[-1]['end']) <= off(o['delivered_on']) <= 0, 'delivered after the last job', today, (o['name']['en'], j_end, o['delivered_on']))
        if o['status'] == 'planned':
            need(not any(done), 'a planned order has not started', today)
        if o['status'] == 'production':
            need(any(done) or any(j['status'] == 'running' for j in mine_), 'an order in production has started', today, o['name']['en'])
        if o['status'] == 'check':
            need(all(j['status'] == 'done' or j['operation'] in ('check', 'pack') for j in mine_), 'at the check everything is built', today)
        if o['status'] in ('planned', 'production', 'check') and off(o['due']) >= 0:
            need(off(mine_[-1]['end']) <= off(o['due']), 'the plan of an order that is not late ends before its due date', today, (o['name']['en'], mine_[-1]['end'], o['due']))

    # parts: never used before they are here
    first_job = {}
    for n, j in enumerate(jobs):
        if 'order' in j:
            first_job[j['order'][0], j['operation']] = j
    word = {'done': 'done', 'running': 'doing'}
    comes = {n: x['expected'] for x in r['purchases'] if x['status'] in ('ordered', 'confirmed') for n in x.get('part', [])}
    need(set(comes) == {n for n, x in enumerate(needs) if x.get('supply') == 'ordered'}, 'a part on order has its purchase', today)
    for n, x in enumerate(needs):
        o = x['order'][0]
        for op in story.OPS:
            if op in x:
                j = first_job.get((o, op))
                need(x[op] == word.get(j['status'] if j else '', 'todo'), 'a part and its job say the same', today, (x['name']['en'], op))
        if n in comes:
            above = r['items'][needs[x['parent'][0]]['item'][0]]
            uses = r['items'][x['item'][0]].get('steps') or above['steps'][:1]
            j = first_job[o, 'upholster' if x['name']['en'].endswith('Fabric cover') else uses[0]]
            need(off(j['start']) >= off(comes[n]) and j['status'] in ('waiting', 'ready'), 'no part is used before it arrives', today, (x['name']['en'], j['start'], comes[n]))
        need(('parent' in x) == (x['kind'] != 'product'), 'every part belongs to something', today)
        if 'material' in x:
            item = r['items'][x['item'][0]]
            need(abs(x['amount'] - item['amount'] * x['pieces']) < .06, 'amount = pieces x material per piece', today)
    waits = {x['order'][0] for n, x in enumerate(needs) if comes.get(n) == '@today+1'}
    need(len(waits) == 1 and orders[next(iter(waits))]['status'] == 'production', 'one order stands still until tomorrow', today, waits)
    need(any(x.get('supply') == 'missing' for x in needs), 'something to order with the button', today)

    # stock and purchases
    held = Counter()
    for x in needs:
        if x.get('supply') == 'aside':
            held[x['material'][0]] += x['amount']
    for n, m in enumerate(r['materials']):
        need(m['counted'] - held[n] >= -.01, 'no more is set aside than there is', today, (m['name']['en'], m['counted'], held[n]))
    for x in r['purchases']:
        need((x['status'] == 'arrived') == ('arrived_on' in x), 'what has arrived has a day', today)
        need(off(x.get('arrived_on', '@today')) <= 0 and ('ordered_on' not in x or off(x['ordered_on']) <= min(0, off(x['expected']))), 'purchases in their order', today)
        need(off(x.get('arrived_on', '@today-9')) < off(r['materials'][x['material'][0]]['counted_on']), 'what has arrived is in the last count', today)
        need(x['status'] not in ('ordered', 'confirmed') or off(x['expected']) > 0, 'what is on order is still to come', today)

    # quality and time
    for x in r['quality']:
        j = jobs[x['job'][0]]
        need(j['order'] == x['order'] and off(x['found_on']) <= 0 and off(x['found_on']) >= off(j['start']), 'a fault is found at or after its job', today, x['name']['en'])
        need(j['status'] != 'waiting' and j['status'] != 'ready', 'no fault at a job that has not started', today)
        need((x['status'] == 'solved') == ('fix' in x), 'a solved fault says what was done', today)
    need(Counter(x['status'] for x in r['quality'])['solved'] == len(r['quality']) - 2, 'two open quality notes', today)
    need(sum(x['person'] == [0] for x in r['times']) >= 3 and len({x['person'][0] for x in r['times']}) > 3, 'entries of whoever looks, and of colleagues', today)
    need(all(jobs[x['job'][0]]['person'] == x['person'] and x['hours'] > 0 and minute(x['start']) == minute(jobs[x['job'][0]]['start']) for x in r['times']), 'an entry is of the person who had the job', today)
    need(all(minute(x['end']) == NOW if jobs[x['job'][0]]['status'] == 'running' else minute(x['end']) <= NOW and jobs[x['job'][0]]['actual'] == 0 for x in r['times']), 'no hour is counted twice', today)
    need(all('photo' in x for x in r['quality']), 'every fault has a picture', today)
    files = {n for t in r.values() for x in t for k in ('photo', 'drawing', 'file') if k in x for n in template_files.names(x[k])}
    return sum(map(len, r.values())), files


def counted(tpl, today):
    """The installed app counts what the story counts."""
    raw = story.rows(today)
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    jobs = defaultdict(list)
    for j in raw['jobs']:
        if 'order' in j:
            jobs[j['order'][0]].append(j)
    for i, (o, g) in enumerate(zip(raw['orders'], got['orders'])):
        done = sum(j['status'] == 'done' for j in jobs[i])
        open_ = o['status'] != 'delivered'
        need(abs(g['progress'] - (100 * done / len(jobs[i]) if jobs[i] else 0)) <= .5, 'counted: progress', today, (i, g['progress']))
        need(g['late_days'] == (max(0, -off(o['due'])) if open_ else 0) and g['open_one'] == int(open_), 'counted: late in days', today, (i, g['late_days']))
        need(g['value'] == o['quantity'] * raw['items'][o['product'][0]]['price'], 'counted: value of an order', today)
        need(g['parts_missing'] == sum(x['order'] == [i] and x.get('supply') in ('missing', 'ordered') for x in raw['needs']), 'counted: missing parts', today)
        need(open_ or g['on_time'] == (100 if off(o['delivered_on']) <= off(o['due']) else 0), 'counted: on time', today)
    share = [g['on_time'] for o, g in zip(raw['orders'], got['orders']) if o['status'] == 'delivered']
    need(75 <= sum(share) / len(share) < 100, 'counted: most orders are on time', today, sum(share) / len(share))
    for n, (m, g) in enumerate(zip(raw['materials'], got['materials'])):
        held = sum(x['amount'] for x in raw['needs'] if x.get('material') == [n] and x['supply'] == 'aside')
        need(abs(g['reserved'] - held) < .06 and abs(g['free'] - (m['counted'] - held)) < .06 and g['stock'] == m['counted'], 'counted: reserved and free', today, (n, g['reserved'], held))
    need(sum(g['state'] != 'Enough' for g in got['materials']) == 3, 'counted: three materials are low', today, [g['state'] for g in got['materials']])
    for j, g in zip(raw['jobs'], got['jobs']):
        before = [raw['jobs'][n]['status'] == 'done' for n in j.get('after', [])]
        free = j['status'] == 'waiting' and before and all(before)
        short = free and got['orders'][j['order'][0]]['parts_missing'] > 0
        word = 'Waits for parts' if short else 'Can start' if free else {'waiting': 'Waiting', 'ready': 'Can start', 'running': 'Running', 'paused': 'Paused', 'done': 'Done'}[j['status']]
        need(g['state'] == word, 'counted: the state of a job', today, (j['name']['en'], g['state'], word))
    need(any(g['state'] == 'Waits for parts' for g in got['jobs']), 'counted: a job waits for the fabric', today)
    plan, real = sum(j['planned'] for j in raw['jobs'] if j['status'] == 'done'), sum(g['hours'] for j, g in zip(raw['jobs'], got['jobs']) if j['status'] == 'done')
    need(.9 < real / plan < 1.2, 'counted: planned and real hours are near each other', today, real / plan)


def run(days):
    tpl = at.load_app_template('production')
    tile = next(w for p in tpl['pages'] for s in p['sections'] for w in s['widgets'] if 'twelve months' in str(w.get('text')))
    assert ['delivered_on', 'date_is_on_or_after', 'months_ago::12'] in tile['where'], 'the tile counts the months it names'
    ask = [a for a in tpl['automations'] if any(x.get('create') == 'purchases' for x in a['steps'])]
    assert ask and all(['asked', 'less', 1] in a['if'] for a in ask), 'a request to buy is made only when none is open'
    problems.clear()
    first.clear()
    total, files = 0, set()
    for n in days:
        day = START + dt.timedelta(days=n)
        size, used = check(day)
        total += size
        files |= used
        counted(tpl, day)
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
    gone = sorted(n for n in files if not template_files.path('production', n))
    if gone:
        bad['every file is there'], seen['every file is there'] = len(gone), gone
    for what, n in bad.most_common():
        print(f'FAIL {what}: {n}x, first {seen[what]}')
    print(f'test_story_production: {"FAILED" if bad else "OK"} -- {a.days} days, {total // max(1, a.days)} rows a day, {len(files)} files')
    sys.exit(bool(bad))
