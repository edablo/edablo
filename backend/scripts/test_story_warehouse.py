#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2663: the warehouse story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_warehouse.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/warehouse.py."""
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
from backend.template_stories import warehouse as story  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
LINKS = {('items', 'supplier'): 'suppliers', ('places', 'item'): 'items', ('orders', 'customer'): 'customers', ('orders', 'picker'): 'people', ('orders', 'driver'): 'people', ('deliveries', 'supplier'): 'suppliers',
         ('moves', 'item'): 'items', ('moves', 'into'): 'places', ('moves', 'out_of'): 'places', ('moves', 'order'): 'orders', ('moves', 'delivery'): 'deliveries', ('moves', 'person'): 'people'}
FORBIDDEN = re.compile(r'\b(health|illness|sick|birth|child|married|salary|wage|income|religio|nationality|origin|family|pregnan|disab)', re.I)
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


def check(today):
    r = story.rows(today)
    need(story.rows(today) == r, 'the same day gives the same rows', today)
    for (table, key), to in LINKS.items():
        need(all(0 <= n < len(r[to]) for row in r[table] for n in row.get(key, [])), 'every link leads to a row', today, (table, key))
    for t in texts(r):
        need(set(t) == LANGS and all(t.values()), 'every text in five languages', today, t)
        need(not FORBIDDEN.search(t['en']), 'nothing about a person that is nobody\'s business', today, t['en'])
    firms = [x for t in ('people', 'customers', 'suppliers') for x in r[t]]
    mails = [x['email'] for x in firms]
    need(all(m.endswith('.example') or m == '@me.email' for m in mails) and len(set(mails)) == len(mails), 'made-up mail addresses, each once', today, [m for m, c in Counter(mails).items() if c > 1])
    for x in LANGS:
        names = [p['name'][x] for p in r['people']] + [p['contact'][x] for t in ('customers', 'suppliers') for p in r[t]]
        need(len(set(names)) == len(names), 'nobody has the name of somebody else', today, [n for n, c in Counter(names).items() if c > 1])
    need(len({p['phone']['en'] for p in firms}) == len(firms), 'every phone number once', today)
    for t, table in r.items():
        for x in LANGS:
            twice = [n for n, c in Counter(row['name'][x] for row in table).items() if c > 1]
            need(not twice, 'every record has its own name', today, (t, x, twice[:3]))

    items, places, orders, deliveries, moves = r['items'], r['places'], r['orders'], r['deliveries'], r['moves']
    need((len(r['people']), len(items), len(places)) == (8, 34, 47), '8 people, 34 articles, 47 places', today, len(places))
    codes = [i['code'] for i in items]
    need(len(set(codes)) == len(codes) and all(re.fullmatch(r'2\d{12}', c) and sum(int(d) * (3 if n % 2 else 1) for n, d in enumerate(c)) % 10 == 0 for c in codes), 'every article has a valid number of its own, from the range for use inside a house', today)

    # the shelves, day by day
    held, lines_o, lines_d = [p['opening'] for p in places], defaultdict(list), defaultdict(list)
    need(min(held) >= 0, 'no place starts below zero', today)
    kinds = {'delivery': (True, False), 'issue': (False, True), 'move': (True, True), 'damage': (False, True), 'count': (False, True)}
    days = [off(m['day']) for m in moves if m['status'] == 'done']
    need(days == sorted(days) and days[-1] == 0 and days[0] < -330, 'the lines are in the order of the days and cover a year', today, (days[0], days[-1]))
    for m in moves:
        name = m['name']['en']
        need(('into' in m, 'out_of' in m) == kinds[m['kind']], 'a line knows where the goods come from and go to', today, name)
        need(m['quantity'] > 0, 'a line has pieces', today, name)
        need(all(places[m[k][0]].get('item') == m['item'] for k in ('into', 'out_of') if k in m), 'a place holds one article', today, name)
        need((m['kind'] == 'issue') == ('order' in m) and (m['kind'] == 'delivery') == ('delivery' in m), 'an issue has its order, a delivery its delivery', today, name)
        if 'order' in m:
            lines_o[m['order'][0]].append(m)
        if 'delivery' in m:
            lines_d[m['delivery'][0]].append(m)
        if m['status'] == 'done':
            if 'into' in m:
                held[m['into'][0]] += m['quantity']
                need(held[m['into'][0]] <= places[m['into'][0]]['fits'], 'a place is never over full', today, (name, held[m['into'][0]], places[m['into'][0]]['fits']))
            if 'out_of' in m:
                held[m['out_of'][0]] -= m['quantity']
                need(held[m['out_of'][0]] >= 0, 'no place is ever below zero', today, (name, m['day'], held[m['out_of'][0]]))

    # orders and deliveries
    for n, o in enumerate(orders):
        mine, state, name = lines_o[n], o['status'], o['name']['en']
        done = sum(m['status'] == 'done' for m in mine)
        need(len(mine) >= 2, 'an order has lines', today, name)
        need((state == 'shipped') == ('shipped_on' in o), 'what is shipped has a day', today, name)
        need(done == len(mine) if state in ('shipped', 'packed') else 0 < done < len(mine) if state == 'picking' else done == 0, 'the lines of an order fit its status', today, (name, state, done))
        need(off(o['ordered_on']) <= min(0, off(o['ship_by'])), 'nothing is shipped before it is ordered', today, name)
        need(state == 'new' or 'picker' in o, 'somebody picks every order that is under way', today, name)
        if state == 'shipped':
            need(all(m['day'] == o['shipped_on'] for m in mine), 'the goods leave with their order', today, name)
    late = [n for n, o in enumerate(orders) if o['status'] != 'shipped' and off(o['ship_by']) < 0]
    need(len(late) == 1 and [m['item'][0] for m in lines_o[late[0]] if m['status'] == 'open'] == [story.ITEM['string']], 'one order is late, and it waits for the string lights', today, late)
    need(sum(o.get('shipped_on') == '@today' for o in orders) == 2 and sum(o['status'] != 'shipped' and off(o['ship_by']) == 0 for o in orders) == 3, 'five orders leave today, two are gone', today)
    need(sum(o.get('picker') == [0] and o['status'] != 'shipped' for o in orders) == 2, 'whoever looks has two orders to pick', today)
    for n, x in enumerate(deliveries):
        state, name = x['status'], x['name']['en']
        need(all((m['status'] == 'done') == (state == 'arrived') for m in lines_d[n]) and lines_d[n], 'the lines of a delivery fit its status', today, name)
        need((state == 'arrived') == ('arrived_on' in x) and (state == 'request') == ('ordered_on' not in x), 'a delivery has the days it can have', today, name)
        need('ordered_on' not in x or off(x['ordered_on']) <= min(0, off(x['expected'])), 'nothing comes before it is ordered', today, (name, x.get('ordered_on'), x['expected']))
        need(all(items[m['item'][0]]['supplier'] == x['supplier'] for m in lines_d[n]), 'a supplier delivers his own goods', today, name)
    need(sum(x['status'] in ('ordered', 'confirmed') and off(x['expected']) < 0 for x in deliveries) == 1, 'one delivery is late', today)
    months = r['months']
    need(len(months) == 12 and all(m['revenue'] > m['cost'] > 0 and m['on_time'] <= m['orders'] and m['stock_value'] > 0 for m in months), 'twelve months of figures', today)
    need(all(40000 < m['revenue'] < 160000 for m in months), 'the turnover fits a firm of eight', today, [m['revenue'] for m in months])
    files = {n for t in r.values() for x in t for n in template_files.names(x.get('photo') or [])}
    return r, files


def evaluated(tpl, today, raw):
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    return tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])


def counted(tpl, today, raw):
    """The installed app counts what the story counts."""
    got = evaluated(tpl, today, raw)
    held = [p['opening'] for p in raw['places']]
    for m in raw['moves']:
        if m['status'] == 'done':
            for k, sign in (('into', 1), ('out_of', -1)):
                if k in m:
                    held[m[k][0]] += sign * m['quantity']
    need([g['quantity'] for g in got['places']] == held, 'counted: pieces at every place', today)
    on_shelf = Counter()
    for p, q in zip(raw['places'], held):
        if 'item' in p:
            on_shelf[p['item'][0]] += q
    need(all(g['stock'] == on_shelf[n] for n, g in enumerate(got['items'])), 'counted: the stock of an article is what its places hold', today)
    keys = [x[0] for x in story.ITEMS]
    states = {keys[n]: g['state'] for n, g in enumerate(got['items'])}
    need({k for k, v in states.items() if v == 'Below minimum'} == {*story.LOW, *story.ASKED}, 'counted: what is low and not on order', today, states)
    need({k for k, v in states.items() if v == 'Low, on order'} == {*story.COMING, *story.SHORT}, 'counted: what is low with a delivery on its way', today, states)
    need({keys[n] for n, g in enumerate(got['items']) if g['order_one']} == set(story.LOW), 'counted: what has to be ordered', today)
    need({keys[n] for n, g in enumerate(got['items']) if g['free'] < 0} == set(story.SHORT), 'counted: what is promised twice', today, {keys[n]: g['free'] for n, g in enumerate(got['items']) if g['free'] < 0})
    need({keys[n] for n, g in enumerate(got['items']) if g['sleeping_one']} == set(story.ASLEEP), 'counted: what nobody buys', today, [keys[n] for n, g in enumerate(got['items']) if g['sleeping_one']])
    need(sum(g['late_one'] for g in got['orders']) == 1 and sum(g['late_one'] for g in got['deliveries']) == 1, 'counted: one late order, one late delivery', today)
    need(sum(g['short_n'] > 0 for g in got['orders']) == 2, 'counted: two orders wait for goods', today, [g['short_n'] for g in got['orders'] if g['short_n']])
    need(not any(g['no_place_one'] for g in got['moves']), 'counted: no line without a place', today)
    need(sum(g['count_due_one'] for g in got['places']) == 4, 'counted: four places to count', today, sum(g['count_due_one'] for g in got['places']))
    price = [i['price'] for i in raw['items']]
    sale = Counter()
    for m in raw['moves']:
        if m['kind'] == 'issue':
            sale[m['order'][0]] += m['quantity'] * price[m['item'][0]]
    need(all(abs(g['total'] - sale[n]) < 1 + len(raw['moves']) * .005 for n, g in enumerate(got['orders'])), 'counted: the total of an order', today)


def moves(tpl, today):
    """One press moves the stock, with every automation switched off."""
    def look(change):
        raw = story.rows(today)
        change(raw)
        return evaluated(tpl, today, raw)
    raw, before = story.rows(today), look(lambda r: None)
    lines = raw['moves']

    def differs(change, wanted, what):
        got = look(change)
        diff = {n: g['stock'] - b['stock'] for n, (g, b) in enumerate(zip(got['items'], before['items'])) if g['stock'] != b['stock']}
        need(diff == wanted, what, today, (diff, wanted))
        return got
    pick = next(n for n, m in enumerate(lines) if m['kind'] == 'issue' and m['status'] == 'open')
    got = differs(lambda r: r['moves'][pick].update(status='done'), {lines[pick]['item'][0]: -lines[pick]['quantity']}, 'a picked line leaves the shelf')
    need(got['items'][lines[pick]['item'][0]]['free'] == before['items'][lines[pick]['item'][0]]['free'], 'what was promised is no longer promised once it is picked', today)
    for table, link, state, sign in (('orders', 'order', 'shipped', -1), ('deliveries', 'delivery', 'arrived', 1)):
        n = next(k for k, x in enumerate(raw[table]) if x['status'] in ('new', 'confirmed'))
        want = Counter()
        for m in lines:
            if m.get(link) == [n]:
                want[m['item'][0]] += sign * m['quantity']
        differs(lambda r, n=n, table=table, state=state: r[table][n].update(status=state), dict(want), f'one press on "{state}" moves every line')
    refill = next(n for n, m in enumerate(lines) if m['kind'] == 'move' and m['status'] == 'open')
    got = differs(lambda r: r['moves'][refill].update(status='done'), {}, 'a refill changes places, not the stock')
    to = lines[refill]['into'][0]
    need(got['places'][to]['quantity'] == before['places'][to]['quantity'] + lines[refill]['quantity'], 'a refill fills the shelf', today)


def run(days):
    tpl = at.load_app_template('warehouse')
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
    gone = sorted(n for n in files if not template_files.path('warehouse', n))
    if gone:
        bad['every file is there'], seen['every file is there'] = len(gone), gone
    for what, n in bad.most_common():
        print(f'FAIL {what}: {n}x, first {seen[what]}')
    print(f'test_story_warehouse: {"FAILED" if bad else "OK"} -- {a.days} days, {total // max(1, a.days)} rows a day, {len(files)} files')
    sys.exit(bool(bad))
