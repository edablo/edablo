#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2593 E5: applying in the background, a process that is really killed, and moving the
sample dates to this week. The expected dates are worked out by hand.
    python3 backend/scripts/test_app_template_job.py"""
import copy, datetime, json, os, shutil, signal, sys, tempfile, threading, time
from zoneinfo import ZoneInfo
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2593j_")
os.environ["PANEL_DATA_DIR"] = _TMP
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import app_templates as at, app_template_apply as ap, app_template_job as jobs
    from backend import template_dates as td
    from backend.tenant_paths import sidebar_config_dir
    from backend.scripts.app_template_fake import FakeBaserow, Killed
except Exception as e:   # noqa: BLE001
    skip_import("test_app_template_job", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(('PASS  ' if cond else 'FAIL  ') + label + (f'  {extra}' if extra and not cond else ''))


T, APP, D = 'boats', 7, datetime.date
WARSAW = ZoneInfo('Europe/Warsaw')
TPL = {'id': 'boats', 'label': 'Boats', 'description': 'Boats', 'category': 'rental', 'icon': 'Ship',
       'tables': [{'key': 'trips', 'name': 'Trips', 'primary': {'key': 'name', 'name': 'Trip'},
                   'fields': [{'key': 'day', 'name': 'Day', 'type': 'date'},
                              {'key': 'start', 'name': 'Start', 'type': 'date', 'time': True},
                              {'key': 'month', 'name': 'Month', 'type': 'date', 'shift': 'month'},
                              {'key': 'built', 'name': 'Built', 'type': 'date', 'shift': False}],
                   'rows': [{'name': 'A', 'day': '@today', 'start': '@todayT09:30', 'month': '2027-01-01', 'built': '1999-05-05'},
                            {'name': 'B', 'day': '@today-3'}, {'name': 'C'}]}],
       'menu': {'label': 'Boats', 'icon': 'Ship'},
       'pages': [{'label': 'Trips', 'icon': 'Ship', 'list': 'trips', 'columns': ['name', 'day']}]}
ok('the template is valid', at.validate_template(TPL) == [], at.validate_template(TPL))
bad = copy.deepcopy(TPL); bad['tables'][0]['fields'][0]['shift'] = 'year'
ok('an unknown shift is refused', any('shift' in p for p in at.validate_template(bad)))


def fresh():
    shutil.rmtree(os.path.join(_TMP, T), ignore_errors=True)
    os.makedirs(sidebar_config_dir(T, 'draft'))
    with open(os.path.join(sidebar_config_dir(T, 'draft'), 'full_config.json'), 'w') as f:
        json.dump({'sections': []}, f)
    return FakeBaserow()


def wait(fb):
    for _ in range(200):
        s = jobs.status(T, lambda: fb)
        if not s['running']:
            return s
        time.sleep(0.02)
    raise SystemExit('the job never ended')


# ---- the lock -----------------------------------------------------------------
fresh()
a, b = jobs.TenantLock(T), jobs.TenantLock(T)
ok('one holds the lock, the other does not', a.acquire() and not b.acquire())
a.release()
ok('and gets it once it is free', b.acquire(1))
ok('another tenant is not in the way', jobs.TenantLock('other').acquire())
b.release()

# ---- in the background ----------------------------------------------------------
fb, gate = fresh(), threading.Event()
fb.fail_on = lambda op, _a: gate.wait(5) if op == 'create_rows' else None
lock = jobs.TenantLock(T); lock.acquire()
jobs.start(T, lock, 'j_1', lambda: {'pages': ap.apply(T, APP, TPL, fb, today=D(2027, 1, 13), tz=WARSAW, job='j_1')['pages']})
for _ in range(100):
    s = jobs.status(T, lambda: fb)
    if s.get('progress') and fb.tables:
        break
    time.sleep(0.02)
ok('while it runs: running, whose job, how far', s['running'] and s['jobId'] == 'j_1' and 0 < s['progress']['total'], s)
ok('a second one is refused', not jobs.TenantLock(T).acquire())
gate.set()
s = wait(fb)
ok('the end is remembered with its result', s['last']['jobId'] == 'j_1' and s['last']['ok'] and len(s['last']['pages']) == 1, s)
fb = fresh()
fb.fail_on = lambda op, _a: (_ for _ in ()).throw(RuntimeError('no room')) if op == 'create_rows' else None
lock = jobs.TenantLock(T); lock.acquire()
jobs.start(T, lock, 'j_2', lambda: ap.apply(T, APP, TPL, fb, job='j_2'))
s = wait(fb)
ok('a failure is told, and undone', not s['last']['ok'] and s['last']['rolledBack'] and 'no room' in s['last']['message']
   and all(t['trashed'] for t in fb.tables.values()), s)

# ---- what is reported as a fault (T2745) -------------------------------------------
reported = []
jobs.swallow = lambda where, **ctx: reported.append(type(sys.exc_info()[1]).__name__)


def ends(error):
    reported.clear()
    def work():
        raise error
    held = jobs.TenantLock(T); held.acquire()
    jobs.start(T, held, 'j_r', work)
    return wait(fresh_state)['last'], list(reported)


fresh_state = fresh()
WORDS = 'This template brings 4 roles; your panel has 0 free.'
last, told = ends(ap.ApplyFailed(WORDS, status=409))
ok('a refusal is told in its own words and not reported', last['ok'] is False and last['message'] == WORDS and told == [], (last, told))
for name, error in (('a failed apply', ap.ApplyFailed('no room', step='tables')),
                    ('a refusal that left something behind', ap.ApplyFailed('x', rolled_back=False, leftovers=['table 5'], status=409)),
                    ('an apply not undone', ap.ApplyFailed('x', rolled_back=False, status=409)), ('any other error', KeyError('x'))):
    last, told = ends(error)
    ok(f'{name} is told and reported', last['ok'] is False and told == [type(error).__name__], (last, told))

for title, plan_total in [('the progress reaches its total and no further', None)]:
    fb, seen = fresh(), []
    real = ap.save_state
    ap.save_state = lambda t, d: (seen.append(dict((d.get('inProgress') or {}).get('progress') or {})), real(t, d))[1]
    ap.apply(T, APP, TPL, fb)
    ap.save_state = real
    p = [x for x in seen if x]
    ok(title, p[-1]['done'] == p[-1]['total'] and [x['done'] for x in p] == sorted(x['done'] for x in p), p[-1:])

# ---- a process that is really killed --------------------------------------------
fb = fresh()
pid = os.fork()
if pid == 0:                                    # the child holds the lock and dies in the middle
    jobs.TenantLock(T).acquire()
    keep = jobs.TenantLock(T)
    child = FakeBaserow()
    child.fail_on = lambda op, _a: os.kill(os.getpid(), signal.SIGKILL) if op == 'create_rows' else None
    ap.apply(T, APP, TPL, child, job='j_3')
    os._exit(0)
_, how = os.waitpid(pid, 0)
left = ap.load_state(T)['inProgress']
ok('the process was killed and left its journal', os.WIFSIGNALED(how) and left and left['job'] == 'j_3' and left['tables'])
for tid in left['tables']:                      # what the dead process had made on the server
    fb.tables[tid] = {'name': 'Trips', 'app': APP, 'trashed': False, 'fields': {}, 'rows': {}}
fb.tables[3] = {'name': 'Mine', 'app': APP, 'trashed': False, 'fields': {}, 'rows': {}}
first = jobs.status(T, lambda: fb)
ok('the next question starts the undo', first['running'] and first['progress']['step'] == 'undo', first)
s = wait(fb)
ok('its tables are gone, the others stay', fb.deleted_tables == left['tables'] and not fb.tables[3]['trashed'])
ok('and the window learns why', s['last']['jobId'] == 'j_3' and s['last']['rolledBack'] and 'restarted' in s['last']['message'], s)
ok('no journal is left', ap.load_state(T)['inProgress'] is None)

# ---- move dates to this week ------------------------------------------------------
fb = fresh()
rec = ap.apply(T, APP, TPL, fb, today=D(2027, 1, 13), tz=WARSAW)        # a Wednesday, winter time
table = fb.tables[rec['tables']['trips']]
fid = {f['name']: f'field_{i}' for i, f in table['fields'].items()}
rows = lambda: list(table['rows'].values())  # noqa: E731
ok('09:30 in Warsaw in winter is 08:30 UTC', rows()[0][fid['Start']] == '2027-01-13T08:30:00Z', rows()[0])
summary = lambda day: td.weeks_behind(ap.load_state(T)['applied'][0], day)  # noqa: E731
ok('nothing to move in the same week', [summary(D(2027, 1, d)) for d in (11, 13, 17)] == [0, 0, 0])
ok('one week later there is', summary(D(2027, 1, 18)) == 1)
mine = max(table['rows']) + 1
table['rows'][mine] = {fid['Day']: '2027-01-13'}                        # a row the customer added
gone = rec['sampleRows'][str(rec['tables']['trips'])][2]
del table['rows'][gone]                                                 # a sample row deleted by hand
r = td.move(T, fb, rec['id'], today=D(2027, 4, 1))                      # a Thursday, 11 weeks on, summer time
ok('it says what it did', r['weeks'] == 11, r)
ok('a Wednesday stays a Wednesday', [x[fid['Day']] for x in rows()[:2]] == ['2027-03-31', '2027-03-28'], rows())
ok('09:30 stays 09:30 on the wall', rows()[0][fid['Start']] == '2027-03-31T07:30:00Z', rows()[0])
ok('the first of a month stays one', rows()[0][fid['Month']] == '2027-03-01')
ok('a date that must stay, stays', rows()[0][fid['Built']] == '1999-05-05')
ok('the row of the customer is untouched', table['rows'][mine][fid['Day']] == '2027-01-13')
ok('a second time there is nothing to do', td.move(T, fb, rec['id'], today=D(2027, 4, 1))['weeks'] == 0)

for when in ('before the server got it', 'after the server got it'):
    fb = fresh()
    rec = ap.apply(T, APP, TPL, fb, today=D(2027, 1, 13), tz=WARSAW)
    table = fb.tables[rec['tables']['trips']]
    fid = {f['name']: f'field_{i}' for i, f in table['fields'].items()}
    write = fb.update_rows

    def dies(tid, items):
        if when.startswith('after'):
            write(tid, items)
        raise Killed()
    fb.update_rows = dies
    try:
        td.move(T, fb, rec['id'], today=D(2027, 1, 20))
    except Killed:
        pass
    fb.update_rows = write
    td.move(T, fb, rec['id'], today=D(2027, 1, 20))
    ok(f'a move cut off {when} is not done twice', [x.get(fid['Day']) for x in rows()] == ['2027-01-20', '2027-01-17', None], rows())
ok('without sample rows there is nothing to move', ap.remove_sample_rows(T, fb) == 3 and ap.sample_summary(T) == [])
ok('the end of February', td.shift('2027-01-31', 'month', 0, 1, WARSAW) == '2027-02-28')
ok('text is left alone', td.shift('soon', 'week', 1, 0, WARSAW) is None)

shutil.rmtree(_TMP, ignore_errors=True)
print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
