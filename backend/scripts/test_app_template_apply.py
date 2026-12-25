#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_app_template_apply.py -- T2294: apply is ALL OR NOTHING.

The subject is the ROLLBACK, not the happy path. An app template creates tables,
fields, sample rows, pages and a menu section; a customer whose apply fails
half-way must be left with EXACTLY what they had -- not a stray table to puzzle
over, and never a pre-existing table removed because it happened to share a name.

Runs the real engine (app_template_apply.py) and the real templates against an
in-memory Baserow and a temp data dir: no server, no tenant.
    python3 backend/scripts/test_app_template_apply.py
"""
import copy, json, os, re, shutil, sys, tempfile
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2294_")
os.environ["PANEL_DATA_DIR"] = _TMP
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import app_templates as at
    from backend import app_template_apply as ap
    from backend.tenant_paths import page_configs_dir, sidebar_config_dir, NS_DRAFT, NS_LIVE
except Exception as e:   # noqa: BLE001
    skip_import("test_app_template_apply", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

TENANT, APP = "tpltest", 77


from backend.scripts.app_template_fake import FakeBaserow, Killed  # noqa: E402


def files_state():
    """Every file under the tenant's data dir except rotational history and the
    apply state itself -- i.e. what the tenant HAS."""
    out = {}
    root = os.path.join(_TMP, TENANT)
    for d, _dirs, names in os.walk(root):
        if '.history' in d:
            continue
        for n in names:
            p = os.path.join(d, n)
            if n == 'app_templates.json':
                continue
            with open(p, encoding='utf-8') as f:
                doc = json.load(f)
            if isinstance(doc, dict):
                doc.pop('_rev', None)       # a revision moving forward is not a change of content
            out[os.path.relpath(p, root)] = doc
    return out


def world(fb):
    return {'tables': {i: (t['name'], sorted(t['fields']), sorted(t['rows']))
                       for i, t in fb.tables.items() if not t['trashed']},
            'access': {k: set(v) for k, v in fb.access.items() if v}, 'people': dict(fb.people), 'files': files_state()}


def fresh(with_existing=False):
    shutil.rmtree(os.path.join(_TMP, TENANT), ignore_errors=True)
    os.makedirs(sidebar_config_dir(TENANT, NS_DRAFT), exist_ok=True)
    with open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json'), 'w') as f:
        json.dump({'sections': [], 'globalColor': 'orange', '_rev': 3}, f)
    fb = FakeBaserow()
    if with_existing:
        tid, fid = fb.create_table(APP, 'Customers', 'Name')
        fb.tables[tid]['rows'] = {1: {'x': 'kept'}, 2: {'x': 'kept too'}}
        with open(os.path.join(page_configs_dir(TENANT, NS_DRAFT), 'x_mine.json'), 'w') as f:
            json.dump({'pageId': 'x_mine', '_v': 3, 'views': []}, f)
        with open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json'), 'w') as f:
            json.dump({'sections': [{'id': 'x_sec', 'label': 'Mine', 'subs': [{'id': 'x_mine', 'label': 'Mine', 'url': ''}]}],
                       'globalColor': 'orange', '_rev': 7}, f)
    return fb


TEMPLATES = [(tid, tpl) for tid, tpl, err in at.load_all() if tpl is not None and not err]
ok('at least one valid app template ships', len(TEMPLATES) >= 1, [x[0] for x in at.load_all()])
ME = {'name': 'Test Owner', 'email': 'owner@example.com'}

for tid, tpl in TEMPLATES:
    # ---- happy path --------------------------------------------------------
    fb = fresh()
    rec = ap.apply(TENANT, APP, tpl, fb, lang='en', sample_rows=True, me=ME, actor='t')
    live = [t for t in fb.tables.values() if not t['trashed']]
    ok(f'{tid}: every table created', len(live) == len(tpl['tables']), len(live))
    ok(f'{tid}: every table born owner-only (T2060)', fb.access.get(TENANT) == set(rec['tables'].values()))
    ok(f'{tid}: one page config per page, in DRAFT', all(
        os.path.exists(os.path.join(page_configs_dir(TENANT, NS_DRAFT), p + '.json')) for p in rec['pages'])
        and len(rec['pages']) == len(tpl['pages']))
    ok(f'{tid}: nothing written to LIVE',
       not any(n.endswith('.json') for n in os.listdir(page_configs_dir(TENANT, NS_LIVE))))
    side = json.load(open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json')))
    sec = [s for s in side['sections'] if s['id'] in rec['sectionIds']]
    ok(f'{tid}: the menu sections of the template hold every page once', len(sec) == len(tpl.get('menus') or [1])
       and sec[0]['id'] == rec['sectionId'] and sorted(s['id'] for x in sec for s in x['subs']) == sorted(rec['pages']))
    ok(f'{tid}: menu revision moved past the stored one (stale tabs get refused)', side['_rev'] == 4, side.get('_rev'))
    ok(f'{tid}: untouched menu keys survive', side.get('globalColor') == 'orange')
    n_rows = sum(len(t.get('rows') or []) for t in tpl['tables'])
    ok(f'{tid}: every sample row created and recorded by id',
       sum(len(v) for v in rec['sampleRows'].values()) == n_rows == sum(len(t['rows']) for t in live))
    cfgs = json.dumps([json.load(open(os.path.join(page_configs_dir(TENANT, NS_DRAFT), p + '.json'))) for p in rec['pages']])
    ok(f'{tid}: no placeholder left in any page', '{{table:' not in cfgs and '{{field:' not in cfgs)
    ok(f'{tid}: pages point at the CREATED tables', all(f'"{i}"' in cfgs for i in list(rec['tables'].values())[:1]))
    ok(f'{tid}: no in-progress journal left', ap.load_state(TENANT)['inProgress'] is None)

    # ---- sample rows off ---------------------------------------------------
    fb = fresh()
    rec = ap.apply(TENANT, APP, tpl, fb, sample_rows=False, me=ME)
    ok(f'{tid}: sampleRows off -> zero rows', not rec['sampleRows']
       and all(not t['rows'] for t in fb.tables.values()))

    # ---- forced failure after EVERY step -----------------------------------
    for existing in (False, True):
        for step in ap.STEPS:
            fb = fresh(with_existing=existing)
            before = world(fb)
            try:
                ap.apply(TENANT, APP, tpl, fb, sample_rows=True, me=ME, fail_after=step)
                ok(f'{tid}: failure after "{step}" raises', False)
            except ap.ApplyFailed as e:
                after = world(fb)
                ok(f'{tid}: fail after "{step}" (existing={existing}) -> tenant EXACTLY as before',
                   after == before and e.rolled_back and not e.leftovers,
                   {k: (before[k], after[k]) for k in before if before[k] != after[k]})
                ok(f'{tid}: fail after "{step}" (existing={existing}) -> no journal left',
                   ap.load_state(TENANT)['inProgress'] is None)

    # ---- a real error from Baserow, mid-step -------------------------------
    for op in ('create_field', 'create_rows', 'update_rows', 'restrict_table', 'set_people_map'):
        fb = fresh(with_existing=True)
        before = world(fb)
        calls = {'n': 0}
        def boom(name, a, op=op, calls=calls):
            if name == op:
                calls['n'] += 1
                if calls['n'] == 2 or op in ('set_people_map',):
                    raise RuntimeError(f'baserow said no to {op}')
        fb.fail_on = boom
        try:
            ap.apply(TENANT, APP, tpl, fb, sample_rows=True, me=ME)
            reached = calls['n'] >= (1 if op == 'set_people_map' else 2)
            ok(f'{tid}: {op} error is either unreached or raised', not reached)
        except ap.ApplyFailed as e:
            fb.fail_on = None
            ok(f'{tid}: Baserow error in {op} -> tenant EXACTLY as before', world(fb) == before and e.rolled_back)

# ---- name clash: suffix, never reuse, never overwrite ----------------------
tid, tpl = next((x for x in TEMPLATES if any(at.tr(t['name'], 'en') == 'Customers' for t in x[1]['tables'])),
                TEMPLATES[0])
fb = fresh(with_existing=True)
old_id = next(iter(fb.tables))
old = copy.deepcopy(fb.tables[old_id])
rec = ap.apply(TENANT, APP, tpl, fb, lang='en', sample_rows=True, me=ME)
ok('clash: the existing table is byte-identical after apply', fb.tables[old_id] == old)
ok('clash: the new table got a suffix', rec['tableNames'].get('customers') == 'Customers 2', rec['tableNames'])
ok('clash: the existing table is not among the created ids', old_id not in rec['tables'].values())
side = json.load(open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json')))
ok('clash: the existing menu section and page are untouched',
   side['sections'][0]['id'] == 'x_sec' and os.path.exists(os.path.join(page_configs_dir(TENANT, NS_DRAFT), 'x_mine.json')))

# ---- remove sample data: exactly those rows --------------------------------
any_tid = next(int(t) for t, ids in rec['sampleRows'].items() if ids)
fb.tables[any_tid]['rows'][999999] = {'hand': 'made'}
summary = ap.sample_summary(TENANT)
ok('sample: summary counts the recorded rows', summary and summary[0]['rows'] == sum(len(v) for v in rec['sampleRows'].values()))
removed = ap.remove_sample_rows(TENANT, fb)
ok('sample: removed exactly the recorded rows', removed == sum(len(v) for v in rec['sampleRows'].values()))
ok('sample: a row added by hand survives', fb.tables[any_tid]['rows'] == {999999: {'hand': 'made'}})
ok('sample: the pre-existing table kept its rows', fb.tables[old_id]['rows'] == old['rows'])
ok('sample: nothing left to remove', ap.sample_summary(TENANT) == [] and ap.remove_sample_rows(TENANT, fb) == 0)

# ---- killed mid-apply: the NEXT call recovers ------------------------------
fb = fresh(with_existing=True)
before = world(fb)
def kill(name, a):
    if name == 'create_rows':
        raise Killed()
fb.fail_on = kill
try:
    ap.apply(TENANT, APP, tpl, fb, sample_rows=True, me=ME)
    ok('kill: the process died mid-apply', False)
except Killed:
    ok('kill: half an app is on the tenant and a journal says so',
       world(fb) != before and ap.load_state(TENANT)['inProgress'] is not None)
fb.fail_on = None
ok('kill: recover() rolls the dead apply back', ap.recover(TENANT, fb) is True and world(fb) == before)
ok('kill: nothing to recover the second time', ap.recover(TENANT, fb) is False)

# ---- a create whose answer never arrived -----------------------------------
fb = fresh(with_existing=True)
before = world(fb)
fb.ghost_create = True
try:
    ap.apply(TENANT, APP, tpl, fb, sample_rows=True, me=ME)
    ok('ghost: a timed-out create fails the apply', False)
except ap.ApplyFailed as e:
    ok('ghost: the table we never got an id for is still removed (floor + name)',
       world(fb) == before and e.rolled_back, world(fb)['tables'])
    ok('ghost: the pre-existing same-named table was NOT taken for it',
       next(iter(before['tables'])) in world(fb)['tables'])

# ---- rollback that cannot finish says what is left -------------------------
fb = fresh()
def stuck(name, a):
    if name == 'delete_table':
        raise RuntimeError('baserow down')
fb.fail_on = stuck
try:
    ap.apply(TENANT, APP, tpl, fb, sample_rows=False, me=ME, fail_after='fields')
    ok('stuck: raises', False)
except ap.ApplyFailed as e:
    ok('stuck: a rollback that could not finish is NOT reported as clean',
       e.rolled_back is False and len(e.leftovers) == len(tpl['tables']), e.leftovers)
    ok('stuck: the journal is kept so the next call can finish it', ap.load_state(TENANT)['inProgress'] is not None)
fb.fail_on = None
ok('stuck: the next call finishes the rollback', ap.recover(TENANT, fb) and not world(fb)['tables'])

# ---- rollback deletes by ID only -------------------------------------------
fb = fresh(with_existing=True)
try:
    ap.apply(TENANT, APP, tpl, fb, sample_rows=True, me=ME, fail_after='menu')
except ap.ApplyFailed:
    pass
ok('ids: the pre-existing table was never passed to delete', old_id not in fb.deleted_tables, fb.deleted_tables)

fb = fresh()
try:
    ap.apply(TENANT, APP, tpl, fb, fail_after='nonsense')
    ok('unknown step refused', False)
except ap.ApplyFailed as e:
    ok('unknown step refused with 400 and nothing created', e.status == 400 and not fb.tables)

# ---- a single template page lands in the menu (T1740 rule, server-side) ----
def _side():
    return json.load(open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json')))
fb = fresh(with_existing=True)
r = ap.add_page_to_menu(TENANT, 'x_p1', 'Worker panel', 'UserCheck')
ok('menu: a tenant that has a section -> the page lands in it, nothing created',
   r == {'sectionId': 'x_sec', 'sectionLabel': 'Mine', 'created': False}
   and [b['id'] for b in _side()['sections'][0]['subs']] == ['x_mine', 'x_p1'] and len(_side()['sections']) == 1, r)
ok('menu: the entry is url-less, so it resolves to its own id', _side()['sections'][0]['subs'][-1]['url'] == '')
ok('menu: the revision moved (an open Sidebar Setup cannot overwrite it silently)', _side()['_rev'] == 8)
fb = fresh()
r = ap.add_page_to_menu(TENANT, 'x_p1', 'Worker panel', 'UserCheck')
s0 = _side()['sections']
ok('menu: a tenant with NO section -> one is created, named after the template, wearing its icon',
   r['created'] is True and len(s0) == 1 and s0[0]['label'] == 'Worker panel' and s0[0]['icon'] == 'UserCheck'
   and s0[0]['system'] is False and [b['id'] for b in s0[0]['subs']] == ['x_p1'], s0)
r2 = ap.add_page_to_menu(TENANT, 'x_p2', 'Second', None)
ok('menu: a second page reuses the section the first one created',
   r2['created'] is False and r2['sectionId'] == r['sectionId'] and len(_side()['sections']) == 1)
with open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json'), 'w') as f:
    json.dump({'sections': [{'id': 'sys_workspace', 'label': 'Workspace', 'system': True, 'subs': []}]}, f)
r = ap.add_page_to_menu(TENANT, 'x_p1', 'Worker panel', 'UserCheck')
s0 = _side()['sections']
ok('menu: only SYSTEM sections -> a real one is created, the system one is untouched',
   r['created'] is True and s0[0]['subs'] == [] and s0[1]['id'] == r['sectionId'], s0)

# ---- the colour of the menu: only for an empty workspace, and undone with the rest ----
from backend import template_look as look  # noqa: E402
_menu = os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json')
_look = {'globalColor': 'teal', 'sidebarTone': 'dark', 'accentColor': 'orange'}
_tpl = {**dict(TEMPLATES)['clinic'], 'look': _look}


def _install(menu, fail_after=None):
    fb = fresh()
    with open(_menu, 'w') as f:
        json.dump(menu, f)
    try:
        ap.apply(TENANT, APP, _tpl, fb, lang='en', me=ME, actor='t', fail_after=fail_after)
    except ap.ApplyFailed as e:
        return {**_side(), 'back': e.rolled_back}
    return _side()


_worn = {k: None for k in look.KEYS}
s = _install({'sections': [], 'globalColor': None, 'accentColor': None, 'sidebarTone': 'tint'})
ok('look: an empty workspace gets the colour of the template', {k: s.get(k) for k in _worn} == _look, s)
s = _install({'sections': [{'id': 'sys_workspace', 'system': True, 'subs': []}]})
ok('look: a system section does not count as a menu', s.get('globalColor') == 'teal')
for name, menu in (('a colour', {'sections': [], 'globalColor': 'blue'}), ('an accent', {'sections': [], 'accentColor': 'red'}),
                   ('the dark tone', {'sections': [], 'sidebarTone': 'dark'}),
                   ('a section', {'sections': [{'id': 'x', 'label': 'Mine', 'subs': []}]})):
    s = _install(menu)
    ok(f'look: a workspace with {name} of its own keeps its look', {k: s.get(k) for k in look.KEYS} == {k: menu.get(k) for k in look.KEYS}, s)
_was = {'sections': [], 'globalColor': None, 'sidebarTone': 'tint'}
s = _install(_was, fail_after='menu')
ok('look: undone with the rest', s.pop('back') and {k: v for k, v in s.items() if k != '_rev'} == _was, s)
m = {'sections': []}
note = look.put_on(m, _look)
m['globalColor'] = 'red'
look.take_off(m, note)
ok('look: undo leaves a colour somebody chose since', m['globalColor'] == 'red')
_js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'frontend', 'src', 'components', 'sidebarColors.js'), encoding='utf-8').read()
_ids = set(re.findall(r"\{ id: '([a-z]+)'", _js))
_accents = set(re.findall(r"'([a-z]+)'", _js.split('ACCENT_COLOR_IDS = [')[1].split(']')[0]))
for tid, tpl in TEMPLATES:
    if tpl.get('look'):
        ok(f'look: {tid} uses colours the panel has', tpl['look']['globalColor'] in _ids and tpl['look'].get('accentColor', 'teal') in _accents)
ok('look: a wrong one is refused', all(look.problems(x) for x in ({}, 'teal', {'globalColor': '#fff'}, {'globalColor': 'teal', 'x': 1},
                                                                    {'globalColor': 'teal', 'sidebarTone': 'pale'})))

# ---- T2381: Baserow's short table lock is waited out, nothing else is retried ----
from fastapi import HTTPException  # noqa: E402
from backend import app_template_ops as ops_mod  # noqa: E402


def _calls(refusals, status):
    """create_field against a Baserow that refuses `refusals` times -> (calls, waits, result)."""
    seen, waits = [], []

    def admin(path, *a, **kw):
        seen.append((path, a, kw))
        if len(seen) <= refusals:
            raise HTTPException(status, "refused")
        return {"id": 5}
    real = ops_mod._admin_call, ops_mod.time.sleep, ops_mod.invalidate_schema_cache
    ops_mod._admin_call, ops_mod.time.sleep, ops_mod.invalidate_schema_cache = admin, waits.append, lambda t: None
    try:
        try:
            out = ops_mod.BaserowOps().create_field(8, {"name": "Stage"})
        except HTTPException as e:
            out = e.status_code
    finally:
        ops_mod._admin_call, ops_mod.time.sleep, ops_mod.invalidate_schema_cache = real
    return seen, waits, out


seen, waits, out = _calls(2, 409)
ok('lock: refused twice, then the field is made by the same request',
   out == {"id": 5} and len(seen) == 3 and seen[0] == seen[2] and len(waits) == 2, (seen, waits, out))
seen, waits, out = _calls(99, 409)
ok('lock: a table that stays locked ends as 409 after a bounded wait',
   out == 409 and len(seen) == len(ops_mod._LOCK_WAITS) + 1 and sum(waits) < 15, (len(seen), waits, out))
for code in (502, 422, 423):
    seen, waits, out = _calls(1, code)
    ok(f'lock: {code} is not retried', out == code and len(seen) == 1 and not waits, (len(seen), waits, out))

shutil.rmtree(_TMP, ignore_errors=True)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
