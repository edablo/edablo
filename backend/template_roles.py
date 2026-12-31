# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_roles.py -- T2593 E4: the roles an app template brings.
#
# "roles": [{"key", "label", "pages": [page or menu keys] | ["*"], "tables": {table: access}}]
#   access  "read" | "edit" (all fields, and new records)
#           | {"edit": [fields] | true, "add": true, "hide": [fields], "rows": [[field, operator, value], ...]}
#   A table that is not named is closed to the role. "rows" are conditions of template_pages.py;
#   [link to the people table, "me"] = the rows of the person who is signed in;
#   [lookup of their addresses, "me"] = the same through more than one link; {"any": [...]} = one of them.
#
# WHAT IT MAY TOUCH. Only slots that are free: switched off, without a name, held by nobody and
# named in no setting of the workspace (free_slots). An existing role is never renamed, switched
# on or given anything. No user is created or changed, so nobody gains access by an install: the
# owner gives the roles to people in Workspace > Users.
#
# ORDER. The apply writes the field rules first and opens the tables last; until then every table
# is open to the owner only, and a failure in between leaves it that way.
import json
import os

from .roles_pool import BUSINESS_SLOTS


class NoFreeRoles(Exception):
    def __init__(self, need, free):
        super().__init__(f'This template brings {need} roles, and this workspace has {free} unused ones left. '
                         'Add it without its roles.')


_ACCESS_KEYS = {'edit', 'add', 'hide', 'rows'}


def access(role, tk):
    """{'edit': True | [fields], 'add', 'hide', 'rows'} of a role on a table, or None = closed."""
    a = (role.get('tables') or {}).get(tk)
    if a is None:
        return None
    if a in ('read', 'edit'):
        a = {'edit': a == 'edit', 'add': a == 'edit'}
    return {'edit': a.get('edit') or [], 'add': bool(a.get('add')), 'hide': a.get('hide') or [], 'rows': a.get('rows') or []}


def may_edit(a, fk):
    return a['edit'] is True or fk in a['edit']


# -------------------------------------------------------------- the template file --

def _tables_of(node):
    """Every table a page names, in the short notation."""
    if isinstance(node, dict):
        if isinstance(node.get('table'), str):
            yield node['table']
        for v in node.values():
            yield from _tables_of(v)
    elif isinstance(node, list):
        for v in node:
            yield from _tables_of(v)


def sees(role, page):
    names = role.get('pages') or []
    return '*' in names or page.get('key') in names or page.get('menu') in names


def problems(tpl, index, is_text):
    roles = tpl.get('roles')
    if roles is None:
        return []
    if not isinstance(roles, list) or not all(isinstance(r, dict) for r in roles):
        return ['roles must be a list of objects']
    out, pages = [], [p for p in tpl.get('pages') or [] if isinstance(p, dict)]
    known = {p.get('key') for p in pages} | {m.get('key') for m in tpl.get('menus') or []} | {'*'}
    keys = [r.get('key') for r in roles]
    out += [f'role "{k}" is there twice' for k in sorted({str(k) for k in keys if keys.count(k) > 1})]
    if len(roles) > len(BUSINESS_SLOTS):
        out.append('more roles than a workspace can have')
    for r in roles:
        where = f'role "{r.get("key")}"'
        if not r.get('key') or not is_text(r.get('label')):
            out.append(f'{where}: needs key and label')
        out += [f'{where}: page "{p}" does not exist' for p in r.get('pages') or [] if p not in known]
        if not any(sees(r, p) for p in pages):
            out.append(f'{where}: sees no page')
        for tk, a in (r.get('tables') or {}).items():
            out += _access_problems(f'{where}, table "{tk}"', index.get(tk), a)
        for p in pages:
            if sees(r, p):
                out += [f'{where}: page "{p.get("key")}" shows the table "{tk}", which is closed to the role'
                        for tk in sorted(set(_tables_of(p)) - set(r.get('tables') or {}))]
    return out


def _access_problems(where, fields, a):
    if fields is None:
        return [f'{where}: does not exist']
    if a in ('read', 'edit'):
        return []
    if not isinstance(a, dict) or set(a) - _ACCESS_KEYS:
        return [f'{where}: access is "read", "edit" or an object with {sorted(_ACCESS_KEYS)}']
    named = [f for k in ('edit', 'hide') if isinstance(a.get(k), list) for f in a[k]]
    named += [c[0] for r in a.get('rows') or [] for c in (r['any'] if isinstance(r, dict) else [r])]
    out = [f'{where}: field "{f}" does not exist' for f in named if f not in fields]
    if isinstance(a.get('edit'), list):
        out += [f'{where}: "{f}" is hidden and editable' for f in a['edit'] if f in (a.get('hide') or [])]
    return out


# ------------------------------------------------------------------ free slots --

def _by_table(path, name, text):
    """{table id: text} of a settings file that is kept per table, else None."""
    if os.path.basename(path) in ('field_meta', 'record_layouts', 'record_forms') and name[:-5].isdigit():
        return {int(name[:-5]): text}
    if name in ('table_access.json', 'row_scope.json'):
        return {int(k): json.dumps(v) for k, v in (json.loads(text).get('tables') or {}).items()}
    return None


def _mentions(folder, existing):
    """The slots any settings file of the workspace names. A file that cannot be read stops
    the install: "nobody uses this slot" must be known, not guessed.

    What is kept for a deleted table stays: restored from the trash without it, the table would
    be open to everyone. It counts until the table is gone from the trash too (`existing`: ids ->
    those still in the database); otherwise each template tried and deleted uses its slots up."""
    found, tables = set(), {}
    for base, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in ('.history', 'versions')]
        for name in files:
            # app_templates.json is the log of past installs: it gives nobody access
            if name.endswith('.json') and name != 'app_templates.json':
                with open(os.path.join(base, name), encoding='utf-8') as fh:
                    text = fh.read()
                if name == 'settings.json':     # its list of roles names every slot
                    text = json.dumps({k: v for k, v in json.loads(text).items() if k != 'roles'})
                per_table = _by_table(base, name, text)
                if per_table is None:
                    found |= {s for s in BUSINESS_SLOTS if f'"{s}"' in text}
                for tid, part in (per_table or {}).items():
                    tables.setdefault(tid, set()).update(s for s in BUSINESS_SLOTS if f'"{s}"' in part)
    tables = {tid: slots for tid, slots in tables.items() if slots}
    for tid in existing(sorted(tables)) if tables else ():
        found |= tables[tid]
    return found


def free_slots(config, users, folder, existing):
    """Slots that are switched off, have no name, are held by nobody and named by no setting."""
    if not users:                       # the reader answers [] for "could not read", too
        raise RuntimeError('the list of users could not be read')
    held = {r for u in users for r in u.get('roles') or []}
    off = [s for s in BUSINESS_SLOTS if not config[s]['active'] and not config[s]['label'] and s not in held]
    if not off:
        return []
    used = _mentions(folder, existing)
    return [s for s in off if s not in used]


# ---------------------------------------------------------------- what is written --

def names(roles, words, taken):
    """{key: name}; a name that is taken gets a number, as for tables."""
    used, out = {str(t).strip().lower() for t in taken}, {}
    for r in roles:
        base = name = words(r['label'])
        n = 2
        while name.lower() in used:
            name, n = f'{base} {n}', n + 1
        used.add(name.lower())
        out[r['key']] = name
    return out


def _who(roles, slots, test):
    """The slots a rule names; nobody = the owner. An empty list would mean everyone."""
    return [slots[r['key']] for r in roles if test(r)] or ['owner']


def field_rules(roles, slots, tk, fk):
    """{'roleAccess', 'editRoles'} of one field, only where it differs from the table."""
    with_table = [r for r in roles if access(r, tk)]
    if not with_table:                  # the table is the owner's, and so are its fields
        return {}
    seen = _who(with_table, slots, lambda r: fk not in access(r, tk)['hide'])
    edit = _who(with_table, slots, lambda r: may_edit(access(r, tk), fk) and fk not in access(r, tk)['hide'])
    out = {}
    if any(fk in access(r, tk)['hide'] for r in with_table):
        out['roleAccess'] = seen
    if len(edit) != len(with_table) or edit == ['owner']:
        out['editRoles'] = edit
    return out


def reverse_rules(roles, slots, tk, rk, of_table, of_field):
    """The rules of the link field `rk` of table `tk` that is the other side of `of_field` of
    `of_table` (rk None = the template does not name it). Writing it writes that link, so
    only a role that may edit that link may write it."""
    with_table = [r for r in roles if access(r, tk)]
    if not with_table:
        return {}

    def shown(r):
        return rk not in access(r, tk)['hide']

    def writes(r):
        other = access(r, of_table)
        return bool(shown(r) and other and may_edit(other, of_field) and of_field not in other['hide'])

    seen, edit = _who(with_table, slots, shown), _who(with_table, slots, writes)
    out = {}
    if not all(shown(r) for r in with_table):
        out['roleAccess'] = seen
    if len(edit) != len(with_table) or edit == ['owner']:
        out['editRoles'] = edit
    return out


def table_roles(roles, slots, tk):
    return _who(roles, slots, lambda r: access(r, tk))


def page_roles(roles, slots, pages):
    return _who(roles, slots, lambda r: any(sees(r, p) for p in pages))


def row_rules(roles, slots, compiler):
    """[(table key, slot, filter tree)]; `compiler` = template_pages' condition writer."""
    return [(tk, slots[r['key']], compiler.where(tk, access(r, tk)['rows']))
            for r in roles for tk in r.get('tables') or {} if access(r, tk)['rows']]


_ADDS = ('allowCreateRecord', 'allowAddRow')
_CHANGES = ('allowDrag', 'allowDragEdit')


def gate_page(cfg, roles, slots, table_ids):
    """The Add and drag switches of the lists follow the same table: a button that would only be
    refused is not offered. The rules above stay the lock."""
    by_id = {str(i): tk for tk, i in table_ids.items()}

    def walk(node, tk):
        if isinstance(node, dict):
            # a list keeps its table in "shared", every other widget in "config"
            homes = [node] + [node[k] for k in ('shared', 'config') if isinstance(node.get(k), dict)]
            tk = next((by_id[str(h['tableId'])] for h in homes if str(h.get('tableId')) in by_id), tk)
            if tk:
                for keys, test in ((_ADDS, lambda a: a['add']), (_CHANGES, lambda a: a['edit'])):
                    for k in keys:
                        if node.get(k) is True:
                            node[f'{k}Perms'] = {'visibleTo': _who(roles, slots, lambda r, t=test: access(r, tk) and t(access(r, tk)))}
            for v in list(node.values()):
                walk(v, tk)
        elif isinstance(node, list):
            for v in node:
                walk(v, tk)
    walk(cfg, None)
    return cfg


_NEW_ROWS = ('allowAddRow', 'allowCreateRecord', 'allowCopy', 'allowImport')


def gate_rows(cfg, roles, slots, table_ids):
    """Who adds and who deletes records through a list. The server takes a missing list of roles
    as "everybody", also when the page offers nothing, so a request with the id of the list
    would pass. Deleting needs the whole table, not some of its fields. In place."""
    by_id = {str(i): tk for tk, i in table_ids.items()}

    def walk(node):
        if isinstance(node, list):
            for v in node:
                walk(v)
        if not isinstance(node, dict):
            return
        conf = node['config'] if isinstance(node.get('config'), dict) else {}
        inner = conf['envelope'] if isinstance(conf.get('envelope'), dict) else node
        shared = inner['shared'] if isinstance(inner.get('shared'), dict) else {}
        tk = by_id.get(str(shared.get('tableId') or conf.get('tableId') or conf.get('sourceTableId')))
        if tk:
            here = [r for r in roles if access(r, tk)]
            views = [v.setdefault('typeConfig', {}) for v in inner.get('views') or [] if isinstance(v, dict)]
            for keys, test in ((_NEW_ROWS, lambda a: a['add']), (('allowDelete',), lambda a: a['edit'] is True)):
                if not all(test(access(r, tk)) for r in here):
                    for place in views or [conf]:
                        for k in keys:
                            place[f'{k}Perms'] = {'visibleTo': _who(here, slots, lambda r, t=test: t(access(r, tk)))}
        for v in node.values():
            walk(v)
    walk(cfg)
    return cfg


def gate_buttons(cfg, roles, slots, table_ids, field_ids, tk=None):
    """A button is offered to the roles that may do ALL it does: write every field it sets, in
    the record and in the linked ones, or add a record with its form. `field_ids` =
    {(table key, field key): id}; `tk` = the table of a record card, None on a page. In place."""
    tables = {str(i): k for k, i in table_ids.items()}
    fields = {f'field_{i}': key for key, i in field_ids.items()}

    def writes(r, ids):
        for i in ids:
            table, fk = fields.get(i, (None, None))
            a = access(r, table)
            if not a or not may_edit(a, fk) or fk in a['hide']:
                return False
        return True

    def may(r, action):
        if action.get('kind') == 'form':
            a = access(r, tables.get(str(action.get('tableId'))))
            return bool(a and a['add'])
        linked = [i for values in (action.get('alsoSet') or {}).values() for i in values]
        return writes(r, [*(action.get('values') or {}), *linked])

    def offered(button, action, home):
        here = [r for r in roles if home is None or access(r, home)]
        if not all(may(r, action) for r in here):
            button['roles'] = _who(here, slots, lambda r: may(r, action))

    def walk(node, home):
        if isinstance(node, dict):
            for quick in (node.get('cardActions') or {}).values() if isinstance(node.get('cardActions'), dict) else ():
                if isinstance(quick, dict) and quick.get('type') == 'form':
                    offered(quick, {'kind': 'form', 'tableId': quick.get('tableId')}, home)
            homes = [node] + [node[k] for k in ('shared', 'config') if isinstance(node.get(k), dict)]
            home = next((tables[str(h['tableId'])] for h in homes if str(h.get('tableId')) in tables), home)
            action = node.get('action')
            if isinstance(action, dict) and action.get('kind') in ('setValues', 'form') and 'roles' in node:
                offered(node, action, home)
                return
            for v in node.values():
                walk(v, home)
        elif isinstance(node, list):
            for v in node:
                walk(v, home)
    walk(cfg, tk)
    return cfg


def gate_tabs(cfg, roles, slots, field_ids):
    """T2713: a filter tab whose condition names a field some roles do not see is offered to
    the others only: the tab "Open balance" would say who owes money. In place."""
    fields = {f'field_{i}': key for key, i in field_ids.items()}

    def named(node):
        if isinstance(node, dict):
            return {node.get('field')} | {f for v in node.values() for f in named(v)}
        return {f for v in node for f in named(v)} if isinstance(node, list) else set()

    def walk(node):
        if isinstance(node, dict):
            for tab in node.get('userTabs') or []:
                asked = [fields[f] for f in named(tab.get('filters')) if f in fields]
                here = [r for r in roles if all(access(r, tk) for tk, _fk in asked)]

                def sees_all(r):
                    return all(fk not in access(r, tk)['hide'] for tk, fk in asked)
                if not all(sees_all(r) for r in here):
                    tab['visibleTo'] = _who(here, slots, sees_all)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(cfg)
    return cfg


class Install:
    """The roles of one apply. Without roles every method leaves things as they were."""

    def __init__(self, template, wanted, ops, tenant_id, words):
        self.roles = list(template.get('roles') or []) if wanted else []
        self.template, self.slots, self.names = template, {}, {}
        if self.roles:
            free = ops.free_role_slots(tenant_id)
            if len(free) < len(self.roles):
                raise NoFreeRoles(len(self.roles), len(free))
            self.slots = {r['key']: s for r, s in zip(self.roles, free)}
            self.names = names(self.roles, words, ops.role_names(tenant_id))

    def settings(self, table):
        """{field key: settings} of a planned table, with the rules of the roles."""
        out = {f['key']: dict(f['settings'] or {}) for f in table['fields']}
        for fk in [table['primary']['key'], *out] if self.roles else []:
            rules = field_rules(self.roles, self.slots, table['key'], fk)
            if rules:
                out[fk] = {**out.get(fk, {}), **rules}
        return {k: v for k, v in out.items() if v}

    def back_settings(self, tk, backs):
        """{field id: settings} of the reverse links of table `tk`.
        `backs` = [(table, field id, its key or None, table of the link, key of the link)]."""
        out = {}
        for on, field_id, rk, of_table, of_field in backs:
            if on == tk and self.roles:
                rules = reverse_rules(self.roles, self.slots, tk, rk, of_table, of_field)
                if rules:
                    out[field_id] = rules
        return out

    def page(self, cfg, table_ids, field_ids):
        if self.roles:
            gate_page(cfg, self.roles, self.slots, table_ids)
            gate_rows(cfg, self.roles, self.slots, table_ids)
            gate_buttons(cfg, self.roles, self.slots, table_ids, field_ids)
            gate_tabs(cfg, self.roles, self.slots, field_ids)
        return cfg

    def card(self, env, tk, table_ids, field_ids):
        if self.roles:
            gate_rows(env, self.roles, self.slots, table_ids)
            gate_buttons(env, self.roles, self.slots, table_ids, field_ids, tk)
            gate_tabs(env, self.roles, self.slots, field_ids)
        return env

    def sees(self, pages):
        """visibleTo of a page, or of a menu section with these pages."""
        return page_roles(self.roles, self.slots, pages) if self.roles else None

    def write(self, tenant_id, ops, journal, checkpoint, table_ids, compiler, actor):
        """Names, then rows, then the tables: a table opens when its rules are there."""
        if not self.roles:
            return
        rules = row_rules(self.roles, self.slots, compiler)
        journal['roles'] = {self.slots[k]: n for k, n in self.names.items()}
        journal['rowRules'] = [[table_ids[tk], slot] for tk, slot, _tree in rules]
        checkpoint()
        ops.add_roles(tenant_id, journal['roles'])
        for tk, slot, tree in rules:
            ops.set_row_rule(tenant_id, table_ids[tk], slot, tree)
        for tk, tid in table_ids.items():
            ops.open_table(tenant_id, tid, table_roles(self.roles, self.slots, tk), actor)


def undo(tenant_id, journal, ops):
    """Take back what write() did. Returns the leftovers. Runs before the tables are deleted."""
    left = []
    for tid, slot in journal.get('rowRules') or []:
        try:
            ops.set_row_rule(tenant_id, tid, slot, None)
        except Exception as e:      # noqa: BLE001 -- reported as a leftover
            left.append(f'row rule of table {tid} ({type(e).__name__})')
    if journal.get('roles'):
        try:
            ops.remove_roles(tenant_id, journal['roles'])
        except Exception as e:      # noqa: BLE001 -- reported as a leftover
            left.append(f'roles {sorted(journal["roles"].values())} ({type(e).__name__})')
    return left
