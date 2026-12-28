#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2619: the property story holds its rules on every one of 400 days in a row.

    python3 backend/scripts/test_story_property.py [--days N] [--workers N]

No database, no network. The rules are listed at the top of template_stories/property.py."""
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
from backend.template_stories import property as story  # noqa: E402
from backend.scripts.story_pool import story_pool  # noqa: E402

START = dt.date(2026, 12, 25)
REL = re.compile(r'@today([+-]\d+)?(?:T(\d\d):(\d\d))?\Z')
LANGS = {'en', 'pl', 'de', 'es', 'it'}
LINKS = {('buildings', 'owner'): 'people', ('buildings', 'manager'): 'people', ('buildings', 'caretaker'): 'people', ('units', 'building'): 'buildings',
         ('leases', 'tenant'): 'tenants', ('leases', 'unit'): 'units', ('rents', 'lease'): 'leases', ('repairs', 'building'): 'buildings', ('repairs', 'unit'): 'units',
         ('repairs', 'contractor'): 'contractors', ('repairs', 'caretaker'): 'people', ('inspections', 'building'): 'buildings', ('inspections', 'contractor'): 'contractors',
         ('enquiries', 'unit'): 'units', ('viewings', 'enquiry'): 'enquiries', ('viewings', 'unit'): 'units', ('viewings', 'shown_by'): 'people', ('handovers', 'unit'): 'units',
         ('handovers', 'lease'): 'leases', ('handovers', 'by'): 'people', ('readings', 'unit'): 'units', ('tasks', 'person'): 'people', ('tasks', 'lease'): 'leases', ('documents', 'lease'): 'leases'}
FORBIDDEN = re.compile(r'\b(health|illness|birth|child|married|salary|income|religio|national|origin|family|pregnan|disab)', re.I)
MONEY_OF_TENANTS = {'leases', 'rents', 'tenants', 'documents'}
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
        need(set(t) == LANGS and (all(t.values()) or not any(t.values())), 'every text in five languages', today, t)
        need(not FORBIDDEN.search(t['en']), 'nothing about a person that is nobody\'s business', today, t['en'])
    need(all(set(x) <= {'name', 'phone', 'email'} for x in r['tenants']), 'of a tenant only name, phone and e-mail', today)
    mails = [x.get('email', '') for t in ('people', 'tenants', 'contractors', 'enquiries') for x in r[t]]
    need(all(m.endswith('.example') or m == '@me.email' for m in mails) and len(set(mails)) == len(mails), 'made-up mail addresses, each once', today)
    names = [x['name']['en'] for t in ('people', 'tenants', 'enquiries') for x in r[t]] + [c['contact']['en'] for c in r['contractors']]
    need(len(set(names)) == len(names), 'nobody has the name of somebody else', today, [n for n, c in Counter(names).items() if c > 1])

    # units and leases
    units, leases = r['units'], r['leases']
    need(len(units) == 45 and Counter(u['kind'] for u in units) == {'flat': 33, 'garage': 8, 'shop': 2, 'office': 2}, '45 units', today)
    need(Counter(u['status'] for u in units) == {'let': 39, 'notice': 2, 'free': 3, 'renovation': 1}, 'what is let, free and renovated', today)
    span, of_unit = [(off(x['start']), off(x['end'])) for x in leases], defaultdict(list)
    for n, x in enumerate(leases):
        a, b = span[n]
        of_unit[x['unit'][0]].append((a, b + 1))
        need(a < b, 'a lease ends after its start', today, (a, b))
        need((x['status'] == 'ended') == (b < 0) and a <= 0, 'the status of a lease fits the day', today, (x['status'], a, b))
        state = units[x['unit'][0]]['status']
        need({'active': 'let', 'notice': 'notice'}.get(x['status'], state) == state and (x['status'] != 'ended' or state in ('free', 'renovation')), 'the status of a unit fits its lease', today, (state, x['status']))
        need('review_on' not in x or 0 < off(x['review_on']) < b, 'a rent review lies ahead and inside the lease', today)
        need(('notice_on' in x) == (x['status'] == 'notice') and off(x.get('notice_on', '@today')) <= 0, 'who gave notice has a day', today)
        need(x['rent'] == units[x['unit'][0]]['rent'] > 0, 'the rent is that of the unit', today)
    need(len(of_unit) == 45 and all(apart(v) for v in of_unit.values()), 'one lease at a time in a unit', today)
    leaving = [b for x, (_a, b) in zip(leases, span) if x['status'] == 'notice' and b <= 6]
    need(len(leaving) == 1 and leaving[0] >= 0, 'one tenant moves out this week', today, leaving)
    need(sum(x['status'] == 'active' and b <= 90 for x, (_a, b) in zip(leases, span)) == 3, 'three leases end soon', today)

    # rent
    late, by_month = [], Counter()
    for x in r['rents']:
        a, b = span[x['lease'][0]]
        need(a <= off(x['month']) <= b, 'rent is due only inside a lease', today, (a, off(x['month']), b))
        need((today + dt.timedelta(days=off(x['month']))).day == 1 and off(x['due']) - off(x['month']) == 2, 'the month starts on the first, rent is due on the third', today)
        need(('received_on' in x) == (x['paid'] > 0) and off(x.get('received_on', '@today')) <= 0, 'no money from the future', today)
        need(0 <= x['paid'] <= x['amount'] == leases[x['lease'][0]]['rent'] + leases[x['lease'][0]]['service'], 'the amount is that of the lease', today)
        need(x['status'] == ('paid' if x['paid'] == x['amount'] else 'late' if off(x['due']) < 0 else 'expected'), 'the status of a rent fits the day', today, x['status'])
        by_month[x['lease'][0], x['month']] += 1
        late += [x['lease'][0]] * (x['status'] == 'late')
    need(max(by_month.values()) == 1, 'one rent per lease and month', today)
    need(len(set(late)) == 2 and 2 <= len(late) <= 3, 'two tenants are late', today, late)

    # repairs and inspections
    need(Counter(x['status'] for x in r['repairs'] if x['status'] != 'done') == {'reported': 3, 'planned': 3, 'in_work': 2, 'waiting': 2}, 'ten repairs are open', today)
    for x in r['repairs']:
        need('unit' not in x or units[x['unit'][0]]['building'] == x['building'], 'a repair is in the building of its unit', today)
        need((x['status'] == 'done') == ('done_on' in x) == ('cost' in x), 'finished work has a day and a cost', today)
        need('done_on' not in x or off(x['reported']) <= off(x['done_on']) <= 0, 'work is finished after the report, not in the future', today)
        need((x['status'] == 'reported') == ('contractor' not in x), 'a planned repair has a contractor', today)
        need('reported_by' not in x or 'unit' in x, 'who reports lives there', today)
        need('after' not in x or x['status'] == 'done', 'a photo after the work only when it is done', today)
        need(x['status'] not in ('planned', 'waiting') or off(x['planned']) >= 0, 'a planned repair lies ahead', today)
    burst = [x for x in r['repairs'] if off(x['reported']) == 0 and x['urgency'] == 'urgent']
    need(len(burst) == 1 and burst[0]['name']['en'].startswith('Burst pipe'), 'one pipe burst today', today, len(burst))
    overdue = [x for x in r['inspections'] if x['status'] != 'done' and off(x['due']) < 0]
    need(len(overdue) == 1 and overdue[0]['kind'] == 'lift', 'one lift inspection is overdue', today)
    need(all((x['status'] == 'done') == ('done_on' in x) and off(x.get('done_on', '@today')) <= 0 for x in r['inspections']), 'a finished inspection has a day', today)

    # letting
    wanted = Counter(x['unit'][0] for x in r['enquiries'] if x['stage'] in ('enquiry', 'viewing', 'offer'))
    need(max(wanted.values()) == 3 and units[max(wanted, key=wanted.get)]['status'] == 'free', 'one free flat with three enquiries', today, wanted)
    need(all(units[x['unit'][0]]['status'] in ('free', 'notice') and off(x['received']) <= 0 for x in r['enquiries']), 'enquiries for what can be let', today)
    show, flat = defaultdict(list), defaultdict(list)
    for x in r['viewings']:
        a, b, e = minute(x['start']), minute(x['end']), r['enquiries'][x['enquiry'][0]]
        need(x['unit'] == e['unit'] and off(x['start']) >= off(e['received']), 'a viewing comes after its enquiry', today, (off(x['start']), e['received']))
        need((x['status'] == 'done') == (off(x['start']) < 0), 'a viewing is done from the next day on, so today fits at any hour', today)
        show[x['shown_by'][0]].append((a, b))
        flat[x['unit'][0]].append((a, b))
        need(r['people'][x['shown_by'][0]]['role'] == 'office', 'the office shows the flats', today)
    need(all(apart(v) for v in (*show.values(), *flat.values())), 'nobody shows two flats at once', today)
    need(sum(off(x['start']) == 0 for x in r['viewings']) == 3, 'three viewings today', today)
    need(all((today + dt.timedelta(days=off(x['start']))).weekday() != 6 or off(x['start']) == 0 for x in r['viewings']), 'no viewing on a Sunday', today)

    monday = -today.weekday()
    shown_on = {off(x['start']) for x in r['viewings']}
    need({d for d in range(monday, 0) if d - monday < 6} <= shown_on, 'every past day of this week has a viewing', today, sorted(shown_on))
    need(sum(monday <= d <= monday + 6 for d in shown_on) >= 3, 'the week looks alive', today, sorted(shown_on))
    to_let = [u['photos'][0] for u in units if u['status'] in ('free', 'notice')]
    need(len(set(to_let)) == len(to_let) == 5, 'no two units to let show the same picture', today, to_let)

    # hand-overs
    busy = defaultdict(list)
    for x in r['handovers']:
        busy[x['by'][0]].append((minute(x['at']), minute(x['at']) + 60))
        need(r['people'][x['by'][0]]['role'] == 'caretaker', 'a caretaker hands over', today)
        need((x['status'] == 'done') == (off(x['at']) < 0) == ('keys' in x), 'the status of a hand-over fits the day', today)
        need('lease' not in x or off(x['at']) == span[x['lease'][0]][x['kind'] == 'out'], 'a hand-over is on the first or last day of the lease', today)
    need(all(apart(v) for v in busy.values()), 'nobody hands over two units at once', today)
    need(sum(x['kind'] == 'out' and 0 <= off(x['at']) <= 6 for x in r['handovers']) == 1, 'one hand-over this week when somebody leaves', today)

    need(all(x['value'] >= x['previous'] and off(x['read_on']) < 0 for x in r['readings']) and len(r['readings']) == 33, 'a meter does not run backwards', today)
    need(sum(x['status'] != 'done' and off(x['due']) < 0 for x in r['tasks']) <= 1, 'at most one task is late', today)
    need({off(x['due']) for x in r['tasks']} & {0}, 'something to do today', today)
    need(all(off(x['dated']) <= 0 for x in r['documents']), 'no document from the future', today)
    lead = {}
    for u in units:
        if u['kind'] == 'flat' and u['number']['en'] != '1':
            lead.setdefault(u['building'][0], []).append(u['photos'][0])
    need(all(a != b for v in lead.values() for a, b in zip(v, v[1:])), 'two flats next to each other show different pictures', today, lead)
    files = {n for t in r.values() for x in t for k in ('photos', 'photo', 'before', 'after', 'file') for n in (x.get(k) if isinstance(x.get(k), list) else [x.get(k)]) if n}
    return sum(map(len, r.values())), files


def counted(tpl, today):
    """The installed app counts what the story counts."""
    raw = story.rows(today)
    rows = {tk: [{k: v if isinstance(v, list) else at.resolve_scalar(v, 'en', today, {}, at.LOCAL) for k, v in row.items()} for row in table] for tk, table in raw.items()}
    got = tc.evaluate(at._field_index(tpl), rows, today, lambda o: o['label']['en'])
    units, leases = raw['units'], raw['leases']
    paid, late = Counter(), Counter()
    for x in raw['rents']:
        paid[x['lease'][0]] += x['paid']
        late[x['lease'][0]] += (x['amount'] - x['paid']) * (off(x['due']) < 0)
    need([(x['paid'], x['late']) for x in got['leases']] == [(paid[n], late[n]) for n in range(len(leases))], 'counted: paid and late per lease', today)
    need([x['ends_in'] for x in got['leases']] == [max(0, off(x['end'])) if x['status'] != 'ended' else 0 for x in leases], 'counted: days to the end of a lease', today)
    need(sum(x['ending_one'] for x in got['leases']) == 5, 'counted: five leases end within 90 days', today)
    for x, g in zip(raw['rents'], got['rents']):
        need(g['late_one'] == int(x['status'] == 'late') and g['late_days'] == (-off(x['due']) if x['status'] == 'late' else 0), 'counted: late rent', today, g)
    for i, g in enumerate(got['buildings']):
        mine = [n for n, u in enumerate(units) if u['building'] == [i]]
        let = [n for n in mine if units[n]['status'] in ('let', 'notice')]
        jobs = [x for x in raw['repairs'] if x['building'] == [i]]
        income, cost = sum(paid[n] for n, x in enumerate(leases) if x['unit'][0] in mine), sum(x.get('cost', 0) for x in jobs)
        need((g['unit_count'], g['let_count'], g['rent_month']) == (len(mine), len(let), sum(units[n]['rent'] for n in let)) and abs(g['occupied'] - 100 * len(let) / len(mine)) <= .5, 'counted: units, let, rent per month', today, i)
        need((g['income'], g['repair_cost'], g['result'], g['open_repairs']) == (income, cost, income - cost, sum(x['status'] != 'done' for x in jobs)), 'counted: income, repairs, result', today, i)
        need(g['result'] > 0, 'a building earns something', today, i)
    need([x['days_left'] for x in got['inspections']] == [0 if x['status'] == 'done' else off(x['due']) for x in raw['inspections']], 'counted: days to an inspection', today)
    need(sum(x['overdue_one'] for x in got['inspections']) == 1, 'counted: one overdue inspection', today)
    need([x['where'] for x in got['repairs']] == [(units[x['unit'][0]] if x.get('unit') else raw['buildings'][x['building'][0]])['name']['en'] for x in raw['repairs']], 'counted: a repair names its unit, or else its building', today)
    need(sorted(x['enquiries_open'] for x in got['units'])[-1] == 3, 'counted: three open enquiries', today)


def stretch(span):
    return [check(START + dt.timedelta(days=n)) for n in range(*span)], problems, first


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--days', type=int, default=400)
    args.add_argument('--workers', type=int, default=min(4, os.cpu_count() or 1))
    opt = args.parse_args()
    step = -(-opt.days // opt.workers)
    seen = []
    with story_pool(opt.workers) as pool:
        for out, bad, where in pool.map(stretch, [(a, min(opt.days, a + step)) for a in range(0, opt.days, step)]):
            seen += out
            problems.update(bad)
            for k, v in where.items():
                first.setdefault(k, v)
    tpl = next((t for tid, t, _e in at.load_all() if tid == 'property'), None)
    need(tpl, 'the template is there', START)
    if tpl:
        full = at.stories.with_rows(tpl, START)
        err = at.validate_template(full)
        need(not err, 'the template is valid', START, err[:3])
        folder = os.path.join(template_files.FILES_DIR, 'property')
        gone = sorted(n for n in set().union(*(f for _s, f in seen)) if not os.path.isfile(os.path.join(folder, n)))
        need(not gone, 'every picture is there', START, gone)
        no_form = {t['key'] for t in tpl['tables']} - {f['table'] for f in tpl['forms'] if not f.get('id')}
        need(not no_form, 'every table has a form: without one no page offers "Add"', START, sorted(no_form))
        may = {x['key']: x['tables'] for x in tpl['roles']}
        need(not MONEY_OF_TENANTS & (set(may['caretaker']) | set(may['owner'])), 'rents and tenants are closed to caretaker and owner', START)
        need(may['owner'] == {'buildings': {'rows': [['owner', 'me']]}}, 'an owner sees the own buildings only', START)
        need(not re.search(r'mail|smtp', str([a['steps'] for a in tpl['automations']]), re.I), 'no automation sends mail', START)
        for n in range(0, opt.days, 37):        # eleven days, spread over the year
            if not err:
                counted(tpl, START + dt.timedelta(days=n))
    print(f'{opt.days} days from {START}: {min(s for s, _f in seen)} to {max(s for s, _f in seen)} rows, {len(problems)} rule(s) broken')
    for what, n in problems.most_common():
        print(f'FAIL {what} ({n}x), first {first[what]}')
    print('FAILED' if problems else 'OK')
    sys.exit(1 if problems else 0)
