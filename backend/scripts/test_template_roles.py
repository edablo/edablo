#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_template_roles.py -- T2593 E4: the roles an app template brings.

What must hold, asked through the REAL gates (table_access, field rules, row rules, the menu
predicate) on a temp data dir: a role gets exactly what the template says; a role the workspace
had before is not touched and gets nothing; a slot in use is never taken; a failed install
leaves no role, no rule and no open table.
    python3 backend/scripts/test_template_roles.py
"""
import copy, json, os, shutil, sys, tempfile, types
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2593roles_")
os.environ["PANEL_DATA_DIR"] = _TMP
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import app_template_apply as ap, app_template_ops as real, app_templates as at
    from backend import table_access, template_roles, tenant_settings as ts
    from backend.baserow_rows_common import _op_allowed
    from backend.widget_context import widget_buttons
    from backend.permissions import _widget_table_id, widget_op_allowed
    from backend.permissions_common import _iter_widgets_any, can_access_widget
    from backend.permissions_fields import field_edit_blocked_cols
    from backend.permissions_common import _field_meta_fields
    from backend.row_scope_store import identity_map, load as load_rules
    from backend.tenant_paths import NS_DRAFT, page_configs_dir, record_layouts_dir as real_layouts, sidebar_config_dir, tenant_data_root
except Exception as e:   # noqa: BLE001
    skip_import("test_template_roles", e)
from backend.scripts.app_template_fake import FakeBaserow  # noqa: E402

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (f"  => {extra}" if (extra != '' and not cond) else ""))

TENANT, APP, ME = "tplroles", 77, {'name': 'Test Owner', 'email': 'owner@example.com'}
USERS = [{'email': 'a@example.com', 'roles': ['owner']}, {'email': 'b@example.com', 'roles': ['role7']}]
ap.access_audit.log_change = lambda *a, **k: None     # the history lives in the database
real.list_tenant_users = lambda tenant_id: USERS


class Ops(FakeBaserow):
    """Tables in memory; roles, table access, row rules and people map are the real stores."""

    def tables_kept(self, ids):
        return {t for t in ids if t in self.tables}

    def restrict_table(self, tenant_id, tid, actor=None):
        super().restrict_table(tenant_id, tid, actor)
        table_access.set_table_roles(tenant_id, tid, ['owner'], actor)


for _n in ('free_role_slots', 'role_names', 'add_roles', 'remove_roles', 'set_row_rule', 'open_table',
           'has_people_map', 'set_people_map', 'clear_people_map', 'forget_table_access'):
    setattr(Ops, _n, types.FunctionType(getattr(real.BaserowOps, _n).__code__, vars(real), _n,
                                        getattr(real.BaserowOps, _n).__defaults__))


def fresh():
    shutil.rmtree(tenant_data_root(TENANT), ignore_errors=True)
    for store in (table_access, sys.modules['backend.row_scope_store']):
        store._CACHE.clear()
    os.makedirs(sidebar_config_dir(TENANT, NS_DRAFT), exist_ok=True)
    ts.seed_tenant_roles(TENANT)
    # role9: switched off and nameless, but a page still names it
    with open(os.path.join(page_configs_dir(TENANT, NS_DRAFT), 'x_mine.json'), 'w') as f:
        json.dump({'pageId': 'x_mine', 'visibleTo': ['role9']}, f)
    return Ops()


CLINIC = next(t for i, t, e in at.load_all() if i == 'clinic' and t and not e)
KEYS = [r['key'] for r in CLINIC['roles']]

# ---- free slots -------------------------------------------------------------------------
fb = fresh()
before = ts.load_tenant_roles(TENANT)
free = fb.free_role_slots(TENANT)
ok('a switched-on role is not free', not {'role1', 'role2', 'role3', 'role4'} & set(free), free)
ok('a slot somebody holds is not free', 'role7' not in free)
ok('a slot a page still names is not free', 'role9' not in free)
ok('the others are', free[:3] == ['role5', 'role6', 'role8'], free)
real.list_tenant_users = lambda tenant_id: []
try:
    fb.free_role_slots(TENANT); ok('an unreadable list of users stops it', False)
except RuntimeError:
    ok('an unreadable list of users stops it', True)
real.list_tenant_users = lambda tenant_id: USERS

# ---- the install ------------------------------------------------------------------------
ts.save_tenant_roles(TENANT, {'role3': {'label': 'Practice manager'}})
before = ts.load_tenant_roles(TENANT)
rec = ap.apply(TENANT, APP, CLINIC, fb, lang='en', me=ME, actor='t', with_roles=True)
after = ts.load_tenant_roles(TENANT)
slot = {r['key']: s for r, s in zip(CLINIC['roles'], rec['roles'])}
ok('four roles are there and on', [after[s]['label'] for s in rec['roles']][:3] == ['Reception', 'Practitioner', 'Assistant']
   and all(after[s]['active'] for s in rec['roles']), rec['roles'])
ok('a name that is taken gets a number', after[slot['manager']]['label'] == 'Practice manager 2')
ok('no role from before is changed', all(after[s] == before[s] for s in before if s not in rec['roles']))

T = rec['tables']
fid = {}
for tk, tid in T.items():
    fid.update({(tk, f['name']): f'field_{i}' for i, f in fb.tables[tid]['fields'].items()})
def f(tk, fk):
    spec = at._field_index(CLINIC)[tk][fk]
    return fid[(tk, at.tr(spec['name'], 'en'))]
def closed(role):
    hidden = table_access.hidden_tables({slot.get(role, role)}, TENANT)
    return {tk for tk, tid in T.items() if tid in hidden}
def readonly(role, tk):
    return field_edit_blocked_cols(T[tk], {slot[role]}, TENANT)
def hidden(role, tk):
    return {c for c, e in _field_meta_fields(T[tk], TENANT).items() if e.get('roleAccess') and slot[role] not in e['roleAccess']}

for r in CLINIC['roles']:
    ok(f'{r["key"]}: sees exactly the tables named', closed(r['key']) == set(T) - set(r['tables']), closed(r['key']))
ok('a role from before sees none of the new tables', closed('role1') == set(T))
ok('practitioner: status and room of a visit, nothing else',
   not {f('appointments', 'status'), f('appointments', 'room')} & readonly('practitioner', 'appointments')
   and {f('appointments', k) for k in ('name', 'patient', 'start', 'price')} <= readonly('practitioner', 'appointments'))
ok('reception: edits the visit', not readonly('reception', 'appointments'))
ok('reception: cannot change a service, the manager can', f('services', 'price') in readonly('reception', 'services')
   and not readonly('manager', 'services'))
ok('assistant: a patient is a name', f('patients', 'phone') in hidden('assistant', 'patients')
   and f('patients', 'name') not in hidden('assistant', 'patients') and not hidden('reception', 'patients'))
rules = load_rules(TENANT)
ok('practitioner: only the own patients', json.dumps(rules[T['patients']][slot['practitioner']]).count('{{currentUser}}') == 1
   and f('patients', 'practitioner') in json.dumps(rules[T['patients']][slot['practitioner']]))
mine_ = rules[T['patients']][slot['practitioner']]['conditions']
ok('...the ones they treat OR have a visit with (T2738)', len(mine_) == 1 and mine_[0]['type'] == 'group' and mine_[0]['logicalOperator'] == 'or'
   and [(c['field'], c['operator'], c['value']) for c in mine_[0]['conditions']] == [
       (f('patients', 'practitioner'), 'link_row_has', '{{currentUser}}'), (f('patients', 'seen_by'), 'equal', '{{currentUser.email}}')], mine_)
ok('assistant: not who a patient has visits with', f('patients', 'seen_by') in hidden('assistant', 'patients'))
ok('nobody else has a rule on patients', set(rules[T['patients']]) == {slot['practitioner']})
ok('reception: approved absences only', 'Approved' in json.dumps(rules[T['absences']][slot['reception']]))
menu = json.load(open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json')))
seen = {k: [s['label'] for sec in menu['sections'] if can_access_widget({slot[k]}, sec) for s in sec['subs'] if can_access_widget({slot[k]}, s)] for k in KEYS}
ok('the menu of the assistant', seen['assistant'] == ['Calendar', 'My day', 'Rooms', 'Supplies'], seen['assistant'])
ok('the menu of the manager is all of it', len(seen['manager']) == len(CLINIC['pages']))
ok('a role from before sees no new page', not [s for sec in menu['sections'] if can_access_widget({'role1'}, sec) for s in sec['subs'] if can_access_widget({'role1'}, s)])
text = ''.join(open(os.path.join(page_configs_dir(TENANT, NS_DRAFT), p + '.json')).read() for p in rec['pages'])
ok('Add is offered only to a role that may add', '"allowCreateRecordPerms"' in text and '"allowDragEditPerms"' in text)

# ---- without roles, and undo ------------------------------------------------------------
fb = fresh()
rec = ap.apply(TENANT, APP, CLINIC, fb, lang='en', me=ME, actor='t')
menu = json.load(open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json')))
ok('without the choice nothing of it is written', rec['roles'] == {} and not load_rules(TENANT)
   and ts.load_tenant_roles(TENANT) == ts.clamp_roles_config({}))
ok('and every table stays with the owner', all(v == ['owner'] for v in table_access.load(TENANT).values())
   and all(s['visibleTo'] is None for s in menu['sections']))

for step in ('settings', 'menu', 'people', 'roles'):
    fb = fresh()
    was = ts.load_tenant_roles(TENANT)
    try:
        ap.apply(TENANT, APP, CLINIC, fb, lang='en', me=ME, actor='t', with_roles=True, fail_after=step); ok(f'fails after {step}', False)
    except ap.ApplyFailed as e:
        ok(f'failure after {step}: roles, rules, tables and people map are as before', e.rolled_back and ts.load_tenant_roles(TENANT) == was
           and not load_rules(TENANT) and not table_access.load(TENANT) and not identity_map(TENANT), (e.leftovers, str(e)))

# ---- a template that was tried and deleted gives its slots back ----------------------------
fb = fresh()
rec = ap.apply(TENANT, APP, CLINIC, fb, lang='en', me=ME, actor='t', with_roles=True)
used = set(rec['roles'])
ts.save_tenant_roles(TENANT, {s: {'label': '', 'active': False} for s in used})
for pid in rec['pages']:
    os.remove(os.path.join(page_configs_dir(TENANT, NS_DRAFT), f'{pid}.json'))
shutil.rmtree(sidebar_config_dir(TENANT, NS_DRAFT))
for tid in rec['tables'].values():
    fb.delete_table(tid)
kept = table_access.load(TENANT)
ok('tables in the trash still hold their slots', not used & set(fb.free_role_slots(TENANT)), fb.free_role_slots(TENANT))
last = max(rec['tables'].values())
for tid in rec['tables'].values():
    if tid != last:
        del fb.tables[tid]
ok('one table left in the trash still holds its slots', used - set(fb.free_role_slots(TENANT)))
del fb.tables[last]
ok('gone from the trash: every slot is free again', used <= set(fb.free_role_slots(TENANT)), fb.free_role_slots(TENANT))
ok('nothing is opened by it', table_access.load(TENANT) == kept)

fb = fresh()
ts.save_tenant_roles(TENANT, {f'role{i}': {'label': f'R{i}', 'active': True} for i in range(5, 19)})
try:
    ap.apply(TENANT, APP, CLINIC, fb, lang='en', me=ME, with_roles=True); ok('too few free roles', False)
except ap.ApplyFailed as e:
    ok('too few free roles: refused before anything is made', e.status == 409 and not fb.tables and '4 roles' in str(e), str(e))

# ---- the file ---------------------------------------------------------------------------
def broken(change):
    t = copy.deepcopy(CLINIC); change(t['roles'][1]); return ' | '.join(at.validate_template(t))
ok('a page with a closed table is refused', 'closed to the role' in broken(lambda r: r['tables'].pop('appointments')))
ok('an unknown page is refused', '"nope" does not exist' in broken(lambda r: r['pages'].append('nope')))
ok('an unknown field is refused', 'field "nope" does not exist' in broken(lambda r: r['tables'].update(patients={'hide': ['nope']})))
ok('an unknown right is refused', 'access is' in broken(lambda r: r['tables'].update(patients={'delete': True})))
ok('an unknown field inside "any" is refused', 'field "nope" does not exist' in broken(lambda r: r['tables'].update(patients={'rows': [{'any': [['nope', 'me']]}]})))
ok('a rule that cannot be written is refused', 'roles:' in broken(lambda r: r['tables'].update(appointments={'rows': [['status', 'equal', 'nope']]})))

shutil.rmtree(_TMP, ignore_errors=True)

# ---- T2713: the clinic practitioner -------------------------------------------------------
ops_ = fresh()
rec_ = ap.apply(TENANT, APP, CLINIC, ops_, lang='en', me=ME, actor='t', with_roles=True)
T_ = rec_['tables']
slot_of = {r['key']: s for r, s in zip(CLINIC['roles'], rec_['roles'])}


def col_(tk, fk):
    spec = at._field_index(CLINIC)[tk][fk]
    return next(f'field_{i}' for i, x in ops_.tables[T_[tk]]['fields'].items() if x['name'] == at.tr(spec['name'], 'en'))


def blocked_(role, tk, fk):
    access = (_field_meta_fields(T_[tk], TENANT).get(col_(tk, fk)) or {}).get('roleAccess')
    return bool(access) and slot_of[role] not in access


ok('the practitioner sees neither the balance nor the phones on the visits',
   blocked_('practitioner', 'patients', 'balance') and blocked_('practitioner', 'appointments', 'patient_phone'))
ok('...and still the phone of an own patient', not blocked_('practitioner', 'patients', 'phone'))
ok('reception and the manager see all of it', not any(
    blocked_(r, tk, fk) for r in ('reception', 'manager') for tk, fk in (('patients', 'balance'), ('appointments', 'patient_phone'))))


def tabs_(node):
    if isinstance(node, dict):
        yield from node.get('userTabs') or []
        for v in node.values():
            yield from tabs_(v)
    elif isinstance(node, list):
        for v in node:
            yield from tabs_(v)


PAGES_ = page_configs_dir(TENANT, NS_DRAFT)
tabs = [t for n in os.listdir(PAGES_) for t in tabs_(json.load(open(os.path.join(PAGES_, n), encoding='utf-8')))]
owing = [t for t in tabs if col_('patients', 'balance') in json.dumps(t['filters'])]
ok('the tab "Open balance" is not offered to the practitioner', owing and all(
    slot_of['practitioner'] not in t.get('visibleTo', [slot_of['practitioner']])
    and {slot_of['reception'], slot_of['manager']} <= set(t['visibleTo']) for t in owing), owing)
ok('a tab on fields everybody sees stays open', any('visibleTo' not in t for t in tabs), [(t.get('name'), t.get('visibleTo')) for t in tabs])

# A list of roles on a computed field is the last word (permissions_fields: explicit beats
# inherited). So a role on it must also see what the field is computed from.
from backend import template_compute as tc  # noqa: E402
from backend.template_roles import access  # noqa: E402


def unseen(tpl):
    index = at._field_index(tpl)
    for tk, cols in index.items():
        for fk, spec in cols.items():
            if spec.get('type') not in tc.COMPUTED or not any(access(r, tk) and fk in access(r, tk)['hide'] for r in tpl['roles']):
                continue
            reads = [(tk, a) if kind == 'field' else (cols[a]['to'], b) for kind, a, b in tc.refs(spec.get('formula')) if kind != 'option']
            if spec.get('through'):
                reads += [(tk, spec['through']), (cols[spec['through']]['to'], spec.get('target'))]
            for r in tpl['roles']:
                if access(r, tk) and fk not in access(r, tk)['hide']:
                    yield from (f'{tpl["id"] if "id" in tpl else ""} {r["key"]} {tk}.{fk} <- {t}.{x}' for t, x in reads
                                if not access(r, t) or x in access(r, t)['hide'])


with_roles = [t for _i, t, e in at.load_all() if t and not e and t.get('roles')]
ok('templates with roles are looked at', len(with_roles) >= 9, len(with_roles))
# Meant so: the owner of a building sees its totals, not the single rents and repair costs.
MEANT = {'owner buildings.rent_month <- units.rent_now', 'owner buildings.income <- units.income',
         'owner buildings.repair_cost <- repairs.cost'}
gaps = [g for t in with_roles for g in unseen(t) if g.split(' ', 1)[1] not in MEANT]
ok('no template shows a role a value computed from what it hides from it', not gaps, gaps)

# ---- T2694: the other side of a link follows the link ------------------------------------
# Every shipped template with roles, installed: a role that may not edit a link field may not
# write its reverse field either, named by the template or not.
for tid_, tpl, err in at.load_all():
    if err or not tpl or not tpl.get('roles'):
        continue
    ops_ = fresh()
    rec_ = ap.apply(TENANT, APP, tpl, ops_, lang='en', me=ME, actor='t', with_roles=True)
    T_ = rec_['tables']
    cols = {}
    for tk_, table_id in T_.items():
        cols.update({(tk_, x['name']): f'field_{i}' for i, x in ops_.tables[table_id]['fields'].items()})
    index = at._field_index(tpl)
    wrong, seen = [], 0
    for table in tpl['tables']:
        sk = table['key']
        for spec in table.get('fields') or []:
            if spec.get('type') != 'link_row' or spec.get('to') == sk or spec.get('reverse_of'):
                continue
            to = spec['to']
            back = next((c for c in index[to].values() if c.get('reverse_of') == spec['key'] and c.get('to') == sk), None)
            name = at.tr(back['name'], 'en') if back else f"{at.tr(table['name'], 'en')} - {at.tr(spec['name'], 'en')}"
            fwd, rev = cols[(sk, at.tr(spec['name'], 'en'))], cols.get((to, name))
            if rev is None:
                wrong.append(f'no reverse field {to}.{name}')
                continue
            seen += 1
            for role, slot_ in zip(tpl['roles'], rec_['roles']):
                hidden = table_access.hidden_tables({slot_}, TENANT)
                if T_[to] in hidden:
                    continue
                may = T_[sk] not in hidden and fwd not in field_edit_blocked_cols(T_[sk], {slot_}, TENANT)
                writes = rev not in field_edit_blocked_cols(T_[to], {slot_}, TENANT)
                hid = role['tables'].get(to)
                if writes and not may:
                    wrong.append(f"{role['key']} writes {to}.{name}")
                if may and not writes and not (isinstance(hid, dict) and hid.get('hide')):
                    wrong.append(f"{role['key']} is refused {to}.{name}")
    ok(f'{tid_}: reverse links follow their link ({seen})', seen and not wrong, wrong[:6])

# ---- T2699: a button is offered to the roles that may press it, and to all of them --------
def _placed(node, home, tables):
    """(button, table id) of every button that writes or adds."""
    if isinstance(node, dict):
        homes = [node] + [node[k] for k in ('shared', 'config') if isinstance(node.get(k), dict)]
        home = next((int(h['tableId']) for h in homes if str(h.get('tableId')) in tables), home)
        if isinstance(node.get('action'), dict) and 'roles' in node:
            yield node, home
        for v in node.values():
            yield from _placed(v, home, tables)
    elif isinstance(node, list):
        for v in node:
            yield from _placed(v, home, tables)


for tid_, tpl, err in at.load_all():
    if err or not tpl or not tpl.get('roles'):
        continue
    ops_ = fresh()
    rec_ = ap.apply(TENANT, APP, tpl, ops_, lang='en', me=ME, actor='t', with_roles=True)
    where = {f'field_{i}': t for t in rec_['tables'].values() for i in ops_.tables[t]['fields']}
    known, found = {str(t) for t in rec_['tables'].values()}, []
    for t in rec_['cards']:
        with open(os.path.join(real_layouts(TENANT, NS_DRAFT), f'{t}.json')) as fh:
            found += _placed(json.load(fh), t, known)
    for p in rec_['pages']:
        with open(os.path.join(page_configs_dir(TENANT, NS_DRAFT), f'{p}.json')) as fh:
            found += _placed(json.load(fh), None, known)
    wrong = []
    for role, slot_ in zip(tpl['roles'], rec_['roles']):
        closed_ = table_access.hidden_tables({slot_}, TENANT)
        adds = {rec_['tables'][tk] for tk in role['tables'] if template_roles.access(role, tk)['add']}
        for b, home in found:
            if home in closed_:
                continue
            act = b['action']
            sets = [*(act.get('values') or {}), *(i for v in (act.get('alsoSet') or {}).values() for i in v)]
            may = int(act['tableId']) in adds if act['kind'] == 'form' else all(
                where[i] not in closed_ and i not in field_edit_blocked_cols(where[i], {slot_}, TENANT) for i in sets)
            if can_access_widget({slot_}, {'visibleTo': b['roles'], 'ownerOnly': False}) != may:
                wrong.append(f"{role['key']}: {b['label']} is {'refused' if not may else 'missing'}")
    ok(f'{tid_}: every button is offered to exactly the roles that may press it ({len(found)})', not wrong, sorted(set(wrong)))

    # A list answers a direct request with its id, too: adding (also by copy and import) and
    # deleting are refused there to a role that may not, whatever the page shows.
    lists, wrong = [], []
    for p in rec_['pages']:
        with open(os.path.join(page_configs_dir(TENANT, NS_DRAFT), f'{p}.json')) as fh:
            lists += _iter_widgets_any(json.load(fh))
    for t in rec_['cards']:
        with open(os.path.join(real_layouts(TENANT, NS_DRAFT), f'{t}.json')) as fh:
            lists += [w for lay in json.load(fh)['layouts'] for sec in lay['sections']
                      for w in ((sec.get('body') or {}).get('widgets') or {}).values()]
    keys_ = {str(t): tk for tk, t in rec_['tables'].items()}
    lists = [(w, keys_[str(_widget_table_id(w))]) for w in lists if str(_widget_table_id(w)) in keys_]
    for role, slot_ in zip(tpl['roles'], rec_['roles']):
        me_ = {'user': {'roles': [slot_]}, 'role': slot_, 'tenant_id': TENANT}
        for w, tk in lists:
            a = template_roles.access(role, tk)
            if not a:
                continue
            for op, may in (('allowAddRow', a['add']), ('allowCreateRecord', a['add']), ('allowCopy', a['add']),
                            ('allowImport', a['add']), ('allowDelete', a['edit'] is True)):
                views = [v.get('viewId') for v in w.get('views') or []] or [None]
                if any(widget_op_allowed(me_, w, op, view_id=v) != bool(may) for v in views):
                    wrong.append(f"{role['key']}: {op} on {tk} is {'refused' if may else 'open'}")
    ok(f'{tid_}: no list adds or deletes for a role that may not ({len(lists)})', lists and not wrong, sorted(set(wrong)))
    # A form button of a list adds to ANOTHER table: the button decides, not the Add of the list.
    adds, tried, wrong = [('allowAddRow', 'allowAdd'), ('allowCreateRecord', 'allowAdd')], 0, []
    for role, slot_ in zip(tpl['roles'], rec_['roles']):
        me_ = {'user': {'roles': [slot_]}, 'role': slot_, 'tenant_id': TENANT}
        for w, tk in lists:
            if not template_roles.access(role, tk):
                continue
            into = {keys_[str(b['action']['tableId'])] for b in widget_buttons(w)
                    if b['action'].get('kind') == 'form' and str(b['action'].get('tableId')) in keys_}
            for to in into | {tk}:
                a = template_roles.access(role, to)
                tried += 1
                if a and _op_allowed(me_, w, adds, int(rec_['tables'][to])) != bool(a['add']):
                    wrong.append(f"{role['key']}: a form of a list on {tk} into {to} is {'refused' if a['add'] else 'open'}")
    ok(f'{tid_}: a form button works for the roles that may add there ({tried})', tried and not wrong, sorted(set(wrong)))

print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
