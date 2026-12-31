#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2607: the kitchen story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_kitchen.py [--days N] [--workers N]

No database, no network. The portions, the money and the days are counted here a second
time, one day after another; the template counts them with formulas."""
import argparse
import datetime as dt
import math
import os
import re
import sys
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import app_templates as at  # noqa: E402
from backend import template_compute as tc  # noqa: E402
from backend.template_stories import kitchen, kitchen_recipes  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
LINKS = {('customers', 'driver'): 'team', ('orders', 'customer'): 'customers', ('orders', 'line'): 'lines', ('skips', 'order'): 'orders', ('menu', 'line'): 'lines',
         ('menu', 'dish'): 'dishes', ('payments', 'customer'): 'customers', ('events', 'customer'): 'customers', ('events', 'dishes'): 'dishes',
         ('ingredients', 'supplier'): 'suppliers', ('recipes', 'dish'): 'dishes', ('recipes', 'ingredient'): 'ingredients'}
FORBIDDEN = re.compile(r'health|allerg|diagnos|illness|medic|diet|calori|kcal|slim|detox|heal(s|ing)?\b|cure|therap', re.I)
problems, first = Counter(), {}


def need(cond, what, day, detail=''):
    if not cond:
        problems[what] += 1
        first.setdefault(what, f'{day}: {detail}')


def off(token):
    return int(REL.match(token).group(1) or 0)


def texts(node, path=''):
    if isinstance(node, dict) and 'en' in node:
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from texts(v, f'{path}.{k}')
    elif isinstance(node, list):
        for v in node:
            yield from texts(v, path)


def days_of(r, today):
    """[{day: portions}] of every order, day by day, without the skipped days."""
    skipped = defaultdict(set)
    for s in r['skips']:
        skipped[s['order'][0]].add(off(s['day']))
    return [{n: o['portions'] for n in range(off(o['start']), off(o['end']) + 1)
             if n not in skipped[i] and (o['days'] == 'every' or (today + dt.timedelta(days=n)).weekday() < 5)} for i, o in enumerate(r['orders'])]


def check(today):
    r = kitchen.rows(today)
    need(kitchen.rows(today) == r, 'the same day gives the same rows', today)
    for (table, key), to in LINKS.items():
        need(all(0 <= n < len(r[to]) for row in r[table] for n in row.get(key, [])), 'every link leads to a row', today, (table, key))
    for path, t in texts(r):
        need(set(t) == LANGS and all(t.values()), 'every text in five languages', today, path)
        need(not FORBIDDEN.search(t['en']), 'no health word and no promise', today, t['en'])
    need(not any(FORBIDDEN.search(k) for rows in r.values() for row in rows for k in row), 'no health field', today)
    orders, customers, by_day = r['orders'], r['customers'], days_of(r, today)

    # customers and their stops
    need(len(customers) == 90 and len({c['name']['en'] for c in customers}) == 90, 'ninety customers, no name twice', today)
    need({o['customer'][0] for o in orders} == set(range(90)), 'every customer has an order', today)
    need(len({c['stop'] for c in customers}) == 90, 'a stop belongs to one customer', today)
    for c in customers:
        k = [name for name, _d in kitchen.ROUNDS].index(c['round'])
        need(100 * (k + 1) < c['stop'] < 100 * (k + 2) and c['driver'] == [kitchen.ROUNDS[k][1]], 'the stop, the round and the driver fit', today, c['stop'])
        need(r['team'][c['driver'][0]]['role'] == 'driver', 'a driver drives', today)
        need(c['email'].endswith('.example'), 'no real mail address', today, c['email'])
    blank = [n for n, c in enumerate(customers) if 'address' not in c]
    need(len(blank) == 1 and any(o['customer'] == blank and off(o['end']) >= 0 for o in orders), 'one active customer has no address', today, blank)
    fed = {o['customer'][0] for o, d in zip(orders, by_day) if 0 in d}
    done = {n for n, c in enumerate(customers) if 'delivered' in c}
    need(done < fed and len(done) >= 10 and len(fed - done) >= 10, 'the vans are on the road', today, (len(done), len(fed)))

    # orders
    spans = [(off(o['start']), off(o['end'])) for o in orders]
    need(all(a <= b for a, b in spans), 'an order ends after it starts', today)
    ending, running = [i for i, (_a, b) in enumerate(spans) if 0 <= b <= 7], [i for i, (a, b) in enumerate(spans) if a <= 0 <= b]
    need(12 <= len(ending) <= 18 and all(i in running for i in ending), 'about fourteen orders end within a week', today, len(ending))
    need(55 <= len(running) <= 90, 'most customers eat today', today, len(running))
    need(4 <= sum(a > 0 for a, _b in spans) <= 8, 'a few orders start soon', today)
    for o, (a, b) in zip(orders, spans):
        need(o['price'] == r['lines'][o['line'][0]]['price'], 'the price is that of the line', today)
        need(o['days'] == 'every' or (today + dt.timedelta(days=b)).weekday() == 4 or b < 0, 'a weekday order ends on a Friday', today)
        need(o.get('leave_out') != 'fish' or r['lines'][o['line'][0]]['name']['en'] != 'Green', 'no fish to leave out of Green', today)
    same_line = defaultdict(list)
    for o, s in zip(orders, spans):
        same_line[o['customer'][0], o['line'][0]].append(s)
    need(all(x[1] < y[0] for v in same_line.values() for x, y in zip(sorted(v), sorted(v)[1:])), 'orders of one line do not overlap', today)
    need(len({o['name']['en'] for o in orders}) == len(orders), 'an order number is given once', today)

    # skipped days
    need(20 <= len(r['skips']) <= 30, 'about 25 skipped days', today, len(r['skips']))
    need(len({(s['order'][0], s['day']) for s in r['skips']}) == len(r['skips']), 'a day is skipped once', today)
    for s in r['skips']:
        o, n = orders[s['order'][0]], off(s['day'])
        need(off(o['start']) <= n <= off(o['end']) and (o['days'] == 'every' or (today + dt.timedelta(days=n)).weekday() < 5), 'only a delivery day is skipped', today, n)
    need(sum(off(s['day']) == 1 for s in r['skips']) >= 1, 'somebody skips tomorrow', today)

    # menu
    served = defaultdict(list)
    for m in r['menu']:
        served[off(m['day']), m['line'][0]].append(m)
        dish = r['dishes'][m['dish'][0]]
        need(dish['course'] == m['course'] and dish['photo'] == m['photo'] and dish['name'] == m['name'], 'the menu shows the dish', today, m['name']['en'])
    days = sorted({n for n, _l in served})
    need(days == list(range(days[0], days[0] + 21)) and days[0] <= -7 and days[-1] >= 7, 'three weeks of menu around today', today, (days[0], days[-1]))
    need((today + dt.timedelta(days=days[0])).weekday() == 0, 'the menu starts on a Monday', today)
    need(all(sorted(m['course'] for m in v) == ['main', 'soup', 'sweet'] for v in served.values()) and len(served) == 84, 'soup, main and sweet for every line', today)
    green = next(i for i, x in enumerate(r['lines']) if x['name']['en'] == 'Green')
    need(all(r['dishes'][m['dish'][0]]['kind'] in ('vegetarian', 'vegan') for m in r['menu'] if m['line'] == [green]), 'Green has no meat and no fish', today)
    need(all(('fish' in d['contains']) == (d['kind'] == 'fish') for d in r['dishes']), 'a fish dish contains fish', today)
    need({m['dish'][0] for m in r['menu']} == set(range(len(r['dishes']))), 'every dish is on the menu', today)

    # recipes (T2747)
    made = defaultdict(list)
    for x in r['recipes']:
        made[x['dish'][0]].append(kitchen_recipes.INGREDIENTS[x['ingredient'][0]])
        need(x['amount'] > 0 and x['name'] == r['dishes'][x['dish'][0]]['name'], 'a recipe line has an amount and names its dish', today, x['name']['en'])
    need(set(made) == set(range(len(r['dishes']))) and all(3 <= len(v) == len({x[0] for x in v}) for v in made.values()), 'every dish has a recipe, nothing in it twice', today)
    need({x['ingredient'][0] for x in r['recipes']} == set(range(len(r['ingredients']))), 'every ingredient is used', today)
    for n, parts in made.items():
        d, sources = r['dishes'][n], {x[6] for x in parts}
        need(set(d['contains']) == {a for x in parts for a in x[5]}, 'a dish contains what its ingredients contain', today, d['name']['en'])
        need({'meat': 'meat' in sources, 'fish': 'fish' in sources and 'meat' not in sources, 'vegetarian': not sources & {'meat', 'fish'}, 'vegan': sources == {''}}[d['kind']],
             'the kind of a dish fits its ingredients', today, d['name']['en'])
    need(all(x['email'].endswith('.example') for x in r['suppliers']), 'no real mail address', today)

    # money
    paid, used = Counter(), Counter()
    for p in r['payments']:
        need(p['amount'] > 0 and off(p['day']) <= 0, 'a payment is not in the future', today, p['day'])
        need(customers[p['customer'][0]]['name'] == p['name'], 'a payment names its customer', today)
        paid[p['customer'][0]] += p['amount']
    for o, d in zip(orders, by_day):
        used[o['customer'][0]] += o['price'] * sum(v for n, v in d.items() if n <= 0)
    for e in r['events']:
        used[e['customer'][0]] += e['guests'] * e['price'] * (e['status'] == 'done')
    owing = [c for c in range(90) if used[c] - paid[c] > .005]
    need(len(owing) == 2, 'two customers owe', today, [(c, used[c] - paid[c]) for c in owing])
    need(all(20 < used[c] - paid[c] < 6000 for c in owing), 'they owe a believable amount', today, [used[c] - paid[c] for c in owing])

    # events and the diary
    for e in r['events']:
        need((e['status'] == 'done') == (off(e['at']) < 0), 'only a past event is done', today, e['name']['en'])
    party = [e for e in r['events'] if off(e['at']) == 1 and e['status'] == 'confirmed']
    need(len(party) == 1, 'one party tomorrow', today)
    tomorrow = {m['dish'][0] for m in r['menu'] if off(m['day']) == 1}
    need(all(set(e['dishes']) <= tomorrow for e in party), 'the party eats what is cooked tomorrow', today)
    need([off(x['day']) for x in r['diary']] == list(range(-35, 0)), 'a diary of five weeks', today)
    for x in r['diary']:
        n = off(x['day'])
        want = sum(d.get(n, 0) for d in by_day) + sum(e['guests'] for e in r['events'] if e['status'] == 'done' and off(e['at']) == n)
        need(0 <= x['left'] <= x['cooked'] - want <= 12, 'cooked a little more than needed', today, (n, x['cooked'], want))
    portions = [sum(d.get(n, 0) for d in by_day) for n in range(-7, 8)]
    need(min(portions) >= 60, 'the kitchen has work every day', today, min(portions))
    return sum(map(len, r.values())), min(portions), max(portions), {d['photo'] for d in r['dishes']}


def counted(tpl, today):
    """The formulas of the app count what a loop over the days counts."""
    raw = kitchen.rows(today)
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    by_day, orders = days_of(raw, today), raw['orders']

    def close(a, b):
        return abs(float(a or 0) - b) < .01
    for i, (o, d, x) in enumerate(zip(orders, by_day, got['orders'])):
        a, b = off(o['start']), off(o['end'])
        need(x['today_n'] == d.get(0, 0) and x['tomorrow_n'] == d.get(1, 0), 'counted: portions of an order', today, (i, x['today_n'], x['tomorrow_n'], d.get(0, 0), d.get(1, 0)))
        need(x['length'] == len(d) and close(x['value'], len(d) * o['portions'] * o['price']), 'counted: length and value', today, (i, x['length'], len(d)))
        need(close(x['used'], o['price'] * sum(v for n, v in d.items() if n <= 0)), 'counted: delivered value', today, (i, x['used']))
        need(x['left'] == max(b, 0), 'counted: days left', today, (i, x['left'], b))
        need(x['state'] == ('Starts soon' if a > 0 else 'Over' if b < 0 else 'Ends within a week' if b <= 7 else 'Running'), 'counted: state', today, (i, x['state'], a, b))
        need(x['stop'] == raw['customers'][o['customer'][0]]['stop'] and x['line_price'] == o['price'], 'counted: stop and price of the line', today, i)
    line = [[sum(d.get(n, 0) for o, d in zip(orders, by_day) if o['line'] == [k]) for k in range(4)] for n in (0, 1)]
    need([[x[f] for x in got['lines']] for f in ('today_n', 'tomorrow_n')] == line, 'counted: portions of a line', today, line)
    party = [e for e in raw['events'] if e['status'] == 'confirmed' and off(e['at']) == 1]
    for n, x in enumerate(got['dishes']):
        want = sum(line[1][m['line'][0]] for m in raw['menu'] if off(m['day']) == 1 and m['dish'] == [n]) + sum(e['guests'] for e in party if n in e['dishes'])
        need(x['tomorrow_n'] == want, 'counted: portions of a dish tomorrow', today, (n, x['tomorrow_n'], want))
    # the shopping list: day by day, dish by dish, ingredient by ingredient
    cooked = Counter()
    for n in (1, 2, 3):
        per_line = Counter()
        for o, d in zip(orders, by_day):
            per_line[o['line'][0]] += d.get(n, 0)
        for m in raw['menu']:
            if off(m['day']) == n:
                cooked[m['dish'][0]] += per_line[m['line'][0]]
        for e in raw['events']:
            if e['status'] == 'confirmed' and off(e['at']) == n:
                for dish in e['dishes']:
                    cooked[dish] += e['guests']
    need([x['soon_n'] for x in got['dishes']] == [cooked[n] for n in range(len(raw['dishes']))], 'counted: portions of a dish in three days', today)
    wanted, short = Counter(), 0
    for x in raw['recipes']:
        ing = raw['ingredients'][x['ingredient'][0]]
        size = Decimal(1) if ing['unit'] == 'pcs' else Decimal('0.001')
        wanted[x['ingredient'][0]] += (Decimal(str(x['amount'])) * size * cooked[x['dish'][0]]).quantize(Decimal('0.1'), ROUND_HALF_UP)
    for n, (ing, x) in enumerate(zip(raw['ingredients'], got['ingredients'])):
        buy = max(wanted[n] - Decimal(str(ing['stock'])), Decimal(0))
        if ing['unit'] == 'pcs':
            buy = Decimal(math.ceil(buy))
        short += buy > 0
        need(close(x['need'], float(wanted[n])) and close(x['to_buy'], float(buy)) and close(x['full'], ing['stock'] + float(buy)), 'counted: what to buy', today, (ing['name']['en'], x['need'], x['to_buy'], wanted[n], buy))
        need(x['state'] == ('Buy' if buy > 0 else 'Enough'), 'counted: buy or enough', today, ing['name']['en'])
    need(short >= 10 and sum(v > 0 for v in wanted.values()) - short >= 10, 'something to buy, and something is enough', today, short)
    paid, used = Counter(), Counter()
    for p in raw['payments']:
        paid[p['customer'][0]] += p['amount']
    for o, d in zip(orders, by_day):
        used[o['customer'][0]] += o['price'] * sum(v for n, v in d.items() if n <= 0)
    for e in raw['events']:
        used[e['customer'][0]] += e['guests'] * e['price'] * (e['status'] == 'done')
    for c, x in enumerate(got['customers']):
        need(close(x['paid'], paid[c]) and close(x['used'], used[c]) and close(x['balance'], paid[c] - used[c]), 'counted: the balance of a customer', today, (c, x['balance'], paid[c] - used[c]))
        need(x['today_n'] == sum(d.get(0, 0) for o, d in zip(orders, by_day) if o['customer'] == [c]), 'counted: portions of a customer', today, c)
    need(Counter(x['money_state'] for x in got['customers'])['Owes money'] == 2, 'counted: two customers owe', today)
    need(sum(x['no_address'] == 'Yes' for x in got['customers']) == 1, 'counted: one address is missing', today)


def extended(tpl, today):
    """T2624: an order that was over is extended ("+1w" as action_dynamic_values does it, "gap" from
    gap_next). The days in between are not charged. And only a delivery day can be skipped."""
    index = at._field_index(tpl)

    def count(orders, skips=()):
        rows = {t['key']: [] for t in tpl['tables']}
        rows.update(customers=[{'name': 'A'}], lines=[{'name': 'L', 'price': 10}], skips=[{'name': 's', 'order': [i], 'day': day(n)} for i, n in skips],
                    orders=[{'customer': [0], 'line': [0], 'portions': 2, 'price': 10, **o} for o in orders])
        return tc.evaluate(index, rows, today, lambda o: o['label']['en'])['orders']

    def day(n):
        return (today + dt.timedelta(days=n)).isoformat()

    def cooked(a, b, kind):
        return sum(kind == 'every' or (today + dt.timedelta(days=n)).weekday() < 5 for n in range(a, b + 1))
    for kind in ('every', 'weekdays'):
        for a, b in ((-50, -22), (-9, -1), (-12, -3), (-5, 0), (-5, 4), (3, 9)):
            o = {'start': day(a), 'end': day(b), 'days': kind}
            was = count([o])[0]
            now = count([{**o, 'end': day(max(b, 0) + 7), 'gap': was['gap_next']}])[0]
            late = b < 0                              # over: it goes on from today
            want = cooked(a, min(b, 0), kind) + (cooked(0, 0, kind) if late else 0)
            need(now['used'] == want * 20, 'extended: the days in between are not charged', today, (kind, a, b, now['used'], want * 20))
            need(now['length'] == cooked(a, b, kind) + cooked(0 if late else b + 1, max(b, 0) + 7, kind), 'extended: delivery days', today, (kind, a, b, now['length']))
            need(late or was['gap_next'] == 0, 'extended in time: no gap', today, (kind, a, b))
            twice = count([{**o, 'start': day(a), 'end': day(b), 'gap': 2}])[0]
            need(twice['gap_next'] == was['gap_next'] + 2, 'a second gap is added to the first', today, (kind, a, b))
        # T2747: "Change from tomorrow" ends the order today and starts another one; the past keeps its number
        was = count([{'start': day(-9), 'end': day(20), 'days': kind}])[0]
        old, new = count([{'start': day(-9), 'end': day(0), 'days': kind}, {'start': day(1), 'end': day(20), 'days': kind, 'portions': 5, 'follows': [0]}])
        need(old['used'] == was['used'] and old['today_n'] == was['today_n'] and old['tomorrow_n'] == 0 and new['used'] == 0, 'a change from tomorrow leaves the past alone', today, kind)
        need(new['tomorrow_n'] == was['tomorrow_n'] / 2 * 5 and old['value'] + new['value'] / 5 * 2 == was['value'], 'a change from tomorrow counts from tomorrow', today, kind)
        o = {'start': day(-20), 'end': day(-1), 'days': kind}
        full, skips = count([o])[0], [(0, -30), (0, 5)] + [(0, n) for n in range(-7, 0)]
        need(count([o], skips)[0]['used'] == full['used'] - (7 if kind == 'every' else 5) * 20, 'only a delivery day of the order is skipped', today, kind)


def stretch(span):
    return [check(START + dt.timedelta(days=n)) for n in range(*span)], problems, first


def count_day(n):
    tpl = next(t for tid, t, _e in at.load_all() if tid == 'kitchen')
    counted(tpl, START + dt.timedelta(days=n))
    extended(tpl, START + dt.timedelta(days=n))
    return problems, first


def merge(bad, where):
    problems.update(bad)
    for k, v in where.items():
        first.setdefault(k, v)


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--days', type=int, default=400)
    args.add_argument('--workers', type=int, default=min(4, os.cpu_count() or 1))
    args.add_argument('--files', action='store_true', help='list the pictures the story names')
    opt = args.parse_args()
    step, seen = -(-opt.days // opt.workers), []
    with story_pool(opt.workers) as pool:
        for out, bad, where in pool.map(stretch, [(a, min(opt.days, a + step)) for a in range(0, opt.days, step)]):
            seen += out
            merge(bad, where)
    sizes = [s[0] for s in seen]
    print(f'{opt.days} days from {START}: {min(sizes)} to {max(sizes)} rows, {min(s[1] for s in seen)} to {max(s[2] for s in seen)} portions a day, {len(problems)} rule(s) broken')
    tpl = next((t for tid, t, _e in at.load_all() if tid == 'kitchen'), None)
    if tpl:
        err = at.validate_template(at.stories.with_rows(tpl, START))
        need(not err, 'the template is valid', START, err[:3])
        no_form = {t['key'] for t in tpl['tables']} - {f['table'] for f in tpl['forms'] if not f.get('id')}
        need(not no_form, 'every table has a form: without one no page offers "Add"', START, sorted(no_form))
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'app_templates', 'files', 'kitchen')
        named = set().union(*(s[3] for s in seen)) | set(re.findall(r'\{\{file:([^}]+)\}\}', str(tpl['pages'])))
        need(named == set(os.listdir(folder)) and len(named) == 24, 'a file for every picture named, and none too many', START, sorted(named ^ set(os.listdir(folder))))
        may = {r['key']: r['tables'] for r in tpl['roles']}
        need(not {'customers', 'payments'} & set(may['kitchen']), 'names and money are closed to the kitchen', START)
        need({'customer', 'price', 'value', 'used', 'line_price'} <= set(may['kitchen']['orders']['hide']), 'an order shows the kitchen no name and no price', START)
        need(may['driver']['customers']['rows'] == [['driver', 'me']] and {'paid', 'used', 'balance', 'owes', 'money_state'} <= set(may['driver']['customers']['hide']), 'a driver sees the own stops, no money', START)
        need({'ingredients', 'recipes', 'suppliers', 'dishes'} & set(may['driver']) == set(), 'a driver sees no recipes', START)
        need(not any('mail' in step for a in tpl['automations'] for step in a['steps']), 'no step sends mail', START)
        if not err:                                 # eleven days, spread over the year; a fresh pool, so that nothing is counted twice
            with story_pool(opt.workers, max_tasks_per_child=1) as pool:
                for bad, where in pool.map(count_day, range(0, opt.days, 37)):
                    merge(bad, where)
    if opt.files:
        print('\n'.join(sorted(set().union(*(s[3] for s in seen)))))
    for what, n in problems.most_common():
        print(f'FAIL {what} ({n}x), first {first[what]}')
    print('FAILED' if problems else 'OK')
    sys.exit(1 if problems else 0)
