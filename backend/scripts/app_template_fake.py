# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/app_template_fake.py -- T2294: an in-memory Baserow
# for the app-template tests (apply, export). Not a test itself: it holds the
# fake both test files drive the REAL engine with, so they cannot drift apart.
# Named without the test_ prefix on purpose: the CI loop runs every test_*.py.


class Killed(BaseException):
    """Stands in for SIGKILL: not an Exception, so no `except` in apply runs."""


class FakeBaserow:
    """Just enough Baserow: tables with fields and rows, trash deletes, and the
    two side stores (table access, people mapping). Every mutation is counted so
    a test can say WHICH ids were deleted."""

    def __init__(self):
        self.automations = {}
        self.tables = {}          # id -> {name, app, trashed, fields: {fid: body}, rows: {rid: body}}
        self.seq = 1000
        self.deleted_tables = []
        self.access = {}          # tenant -> set(table ids)
        self.people = {}          # tenant -> (table, field)
        self.fail_on = None       # callable(opname, args) -> raise
        self.ghost_create = False

    def _id(self):
        self.seq += 1
        return self.seq

    def _maybe(self, op, *a):
        if self.fail_on:
            self.fail_on(op, a)

    # lookups
    def table_names(self, tenant_id):
        return {t['name'].strip().casefold() for t in self.tables.values() if not t['trashed']}
    def max_table_id(self, app_id):
        return max(self.tables) if self.tables else 0
    def list_tables(self, app_id):
        return [{'id': i, 'name': t['name']} for i, t in self.tables.items()
                if t['app'] == app_id and not t['trashed']]
    def table_alive(self, tenant_id, tid):
        return tid in self.tables and not self.tables[tid]['trashed']
    # tables
    def create_table(self, app_id, name, primary_name):
        self._maybe('create_table', name)
        tid, fid = self._id(), self._id()
        self.tables[tid] = {'name': name, 'app': app_id, 'trashed': False,
                            'fields': {fid: {'name': primary_name, 'type': 'text', 'primary': True}},
                            'rows': {}}
        if self.ghost_create:           # the write landed, the answer did not
            self.ghost_create = False
            raise TimeoutError("may still be applied")
        return tid, fid
    def restrict_table(self, tenant_id, tid, actor=None):
        self._maybe('restrict_table', tid)
        self.access.setdefault(tenant_id, set()).add(tid)
    def forget_table_access(self, tenant_id, tid, actor=None):
        self.access.get(tenant_id, set()).discard(tid)
    def delete_table(self, tid):
        self._maybe('delete_table', tid)
        self.tables[tid]['trashed'] = True
        self.deleted_tables.append(tid)
    # files
    def upload_file(self, tenant_id, path, name):
        self._maybe('upload_file', name)
        self.files = getattr(self, 'files', []) + [name]
        return 'stored_' + name
    # fields
    def create_field(self, tid, body):
        self._maybe('create_field', body.get('name'))
        fid = self._id()
        made = dict(body, id=fid)
        if body.get('select_options'):
            made['select_options'] = [dict(o, id=self._id()) for o in body['select_options']]
        if body.get('has_related_field'):
            rid = self._id()
            self.tables[body['link_row_table_id']]['fields'][rid] = {'name': 'rel', 'type': 'link_row'}
            made['link_row_related_field_id'] = rid
        self.tables[tid]['fields'][fid] = made
        return made
    def rename_field(self, fid, name):
        for t in self.tables.values():
            if fid in t['fields']:
                t['fields'][fid]['name'] = name
    def set_select_default(self, fid, option_id):
        for t in self.tables.values():
            if fid in t['fields']:
                assert option_id in [o['id'] for o in t['fields'][fid]['select_options']]
                t['fields'][fid]['single_select_default'] = option_id
    def schema_changed(self, tid):
        pass
    # rows
    def create_rows(self, tid, items):
        self._maybe('create_rows', tid)
        out = []
        for it in items:
            rid = self._id()
            self.tables[tid]['rows'][rid] = dict(it)
            out.append(rid)
        return out
    def date_field_ids(self, tid):
        return [i for i, f in self.tables[tid]['fields'].items() if f['type'] == 'date']
    def read_rows(self, tid, ids, fids):
        return {i: {f: self.tables[tid]['rows'][i].get(f'field_{f}') for f in fids}
                for i in ids if i in self.tables[tid]['rows']}
    def update_rows(self, tid, items):
        self._maybe('update_rows', tid)
        for it in items:
            self.tables[tid]['rows'][it['id']].update({k: v for k, v in it.items() if k != 'id'})
    def delete_rows(self, tid, ids):
        for i in ids:
            self.tables[tid]['rows'].pop(i, None)
        return len(ids)
    # automations: {workflow id: [step]}, never switched on
    def create_automation(self, tenant_id, name):
        self._maybe('create_automation', name)
        wf = self._id(); self.automations[wf] = {'name': name, 'steps': []}
        return wf
    def add_step(self, tenant_id, wf, kind, service, after=None, output=None, position=None):
        self._maybe('add_step', kind)
        nid = self._id()
        self.automations[wf]['steps'].append({'id': nid, 'type': kind, 'service': service, 'after': after, 'output': output, 'position': position})
        return nid
    def delete_automation(self, tenant_id, wf):
        self._maybe('delete_automation', wf)
        self.automations.pop(wf, None)
    # people
    def has_people_map(self, tenant_id):
        return tenant_id in self.people
    def set_people_map(self, tenant_id, tid, field):
        self._maybe('set_people_map', tid)
        self.people[tenant_id] = (tid, field)
    def clear_people_map(self, tenant_id, tid):
        if self.people.get(tenant_id, (None,))[0] == tid:
            del self.people[tenant_id]
