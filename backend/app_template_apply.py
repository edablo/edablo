# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/app_template_apply.py -- T2294: execute an app-template plan, or undo it.
#
# ALL OR NOTHING (decision 5). Apply creates tables, fields, sample rows, page
# configs and one menu section; if any step fails, everything THIS apply made is
# removed again and the tenant is left as it was. Three rules make that true:
#
#   1. JOURNAL BEFORE EFFECT IS KNOWN, ids only. Every created thing is written
#      to a journal file the moment its id exists. Rollback walks the journal --
#      it deletes ids this apply recorded and nothing else. Never by name, never
#      "the newest table", never anything that existed before.
#   2. THE JOURNAL IS ON DISK, not in the request. A deploy restarts the service
#      (KL-347: SIGKILL after 5 s), so an apply can die between two steps with
#      no `except` ever running. The next apply on that tenant finds the
#      in-progress journal and rolls IT back first.
#   3. AN AMBIGUOUS CREATE IS CLAIMED BY FLOOR + NAME. `_br_j` answers a timed-out
#      write with "may still be applied", i.e. a table may exist whose id we
#      never saw. The journal therefore records, before each create, the name
#      about to be used and the highest table id that existed; rollback adopts a
#      table only when it is ABOVE that floor AND carries exactly that name --
#      and that name was chosen because no table had it (unique_name).
#
# Baserow's delete is a TRASH delete (restorable for BASEROW_TRASH_HOURS), so
# even the undo is undoable from Workspace > Recovery.
#
# The Baserow calls go through an `ops` object so the whole engine -- including
# a failure injected after every single step -- is tested against an in-memory
# fake (test_app_template_apply.py) with no server and no tenant.

import datetime
import json
import os
import secrets
import time

from . import access_audit
from . import app_templates as at
from . import template_compute as tc
from . import template_files as tplfiles
from . import template_layouts as tl
from . import template_automations, template_look, template_pages, template_roles
from .atomic_json import write_json_atomic
from .field_meta_schema import normalize_field_meta, validate_field_meta
from .history_names import reserve_snapshot
from .observability.swallow import swallow
from .pageconfig_schema import validate_page_config, stamp_page_rev, GRID_RES
from .tenant_paths import (field_meta_dir, page_configs_dir, record_forms_dir, record_layouts_dir, sidebar_config_dir, tenant_settings_dir,
                           NS_DRAFT)

STEPS = ('tables', 'fields', 'files', 'rows', 'computed', 'settings', 'cards', 'pages', 'menu', 'people', 'automations', 'roles')

class ApplyFailed(Exception):
    """Apply did not complete. `rolled_back` says whether the tenant is clean;
    `leftovers` names what could not be removed (ids), so a human is never left
    guessing what a half-undone apply left behind."""

    def __init__(self, message, step=None, rolled_back=True, leftovers=None, status=500):
        super().__init__(message)
        self.step = step
        self.rolled_back = rolled_back
        self.leftovers = leftovers or []
        self.status = status


class InjectedFailure(Exception):
    """The test hook: raised right after the named step has done its work."""


# ------------------------------------------------------------------- state --

def state_path(tenant_id):
    """Applied templates + the in-progress journal. In tenant_settings (flat,
    never published): KL-1125 -- state that must not travel with Publish cannot
    live inside a draft/live-namespaced subdir."""
    return os.path.join(tenant_settings_dir(tenant_id), 'app_templates.json')


def load_state(tenant_id):
    path = state_path(tenant_id)
    if not os.path.exists(path):
        return {'applied': [], 'inProgress': None}
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    doc.setdefault('applied', [])
    doc.setdefault('inProgress', None)
    return doc


def save_state(tenant_id, doc):
    write_json_atomic(state_path(tenant_id), doc, ensure_ascii=False, indent=2)


def new_id(prefix='x_'):
    """Same shape as the client's sidebarDraft.genId ('x_' + base36)."""
    return prefix + secrets.token_hex(5)


# ------------------------------------------------------------------- files --

def _page_path(tenant_id, page_id):
    return os.path.join(page_configs_dir(tenant_id, NS_DRAFT), f'{page_id}.json')


def _sidebar_path(tenant_id):
    return os.path.join(sidebar_config_dir(tenant_id, NS_DRAFT), 'full_config.json')


def _field_meta_path(tenant_id, table_id):
    return os.path.join(field_meta_dir(tenant_id), f'{int(table_id)}.json')


def _read_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _write_sidebar(tenant_id, doc, stored):
    """One sidebar write: stamp the next revision (so an open Designer tab's
    stale save is REFUSED by the T1782 guard instead of erasing the section we
    just added), keep a rotational pre-write copy, write atomically."""
    path = _sidebar_path(tenant_id)
    doc = stamp_page_rev(doc, stored)
    if stored is not None:
        hist = os.path.join(os.path.dirname(path), '.history')
        os.makedirs(hist, exist_ok=True)
        write_json_atomic(reserve_snapshot(hist), stored,   # T2446: first free ms
                          ensure_ascii=False, indent=2)
    write_json_atomic(path, doc, ensure_ascii=False, indent=2)
    return doc


def add_page_to_menu(tenant_id, page_id, label, icon=None):
    """Put ONE page into the draft menu (the page-template flow, T1542/T1740):
    into the first non-system section, or -- on a tenant that has none -- into a
    new section named after the template and wearing its icon. Never into a
    system section: those are rebuilt from code on every render, so the entry
    would vanish again. Returns {sectionId, sectionLabel, created}.

    Server-side since T2294 so the gallery is the ONE place that applies a
    template: the entry no longer depends on an open Sidebar Setup draft."""
    stored = _read_json(_sidebar_path(tenant_id), None)
    doc = dict(stored) if isinstance(stored, dict) else {'sections': []}
    sections = [dict(s) if isinstance(s, dict) else s for s in doc.get('sections') or []]
    sub = {'id': page_id, 'label': label, 'url': '', 'visibleTo': None, 'hidden': False}
    target = next((s for s in sections if isinstance(s, dict) and not s.get('system')), None)
    created = target is None
    if created:
        target = {'id': new_id(), 'label': label, 'icon': icon or None, 'color': None,
                  'visibleTo': None, 'hidden': False, 'system': False, 'subs': []}
        sections.append(target)
    target['subs'] = list(target.get('subs') or []) + [sub]
    doc['sections'] = sections
    _write_sidebar(tenant_id, doc, stored if isinstance(stored, dict) else None)
    return {'sectionId': target['id'], 'sectionLabel': target.get('label') or '', 'created': created}


# ---------------------------------------------------------------- rollback --

def rollback(tenant_id, journal, ops):
    """Undo exactly what `journal` records. Returns the list of leftovers
    (strings naming an id that could not be removed); [] = clean. Each kind is
    attempted even when an earlier one failed -- a failed table delete must not
    also strand the menu section."""
    leftovers = []

    # menu: remove OUR section by id from whatever the draft menu is now.
    sids = set(journal.get('sectionIds') or [journal.get('sectionId')]) - {None}
    if sids:
        try:
            stored = _read_json(_sidebar_path(tenant_id), None)
            if isinstance(stored, dict) and any(
                    isinstance(s, dict) and s.get('id') in sids for s in stored.get('sections') or []):
                doc = dict(stored)
                doc['sections'] = [s for s in stored.get('sections') or []
                                   if not (isinstance(s, dict) and s.get('id') in sids)]
                template_look.take_off(doc, journal.get('look'))
                _write_sidebar(tenant_id, doc, stored)
        except (OSError, ValueError) as e:
            leftovers.append(f'menu sections {sorted(sids)} ({type(e).__name__})')

    # pages: only files this apply created (ids it minted).
    for pid in journal.get('pages') or []:
        try:
            p = _page_path(tenant_id, pid)
            if os.path.exists(p):
                os.remove(p)
        except OSError as e:
            leftovers.append(f'page {pid} ({type(e).__name__})')

    # field settings: one file per table this apply created.
    for tid in journal.get('fieldMeta') or []:
        try:
            p = _field_meta_path(tenant_id, tid)
            if os.path.exists(p):
                os.remove(p)
        except OSError as e:
            leftovers.append(f'field settings of table {tid} ({type(e).__name__})')

    # record cards and forms: one file per table this apply created.
    for kind, folder in (('cards', record_layouts_dir), ('forms', record_forms_dir)):
        for tid in journal.get(kind) or []:
            try:
                p = os.path.join(folder(tenant_id, NS_DRAFT), f'{int(tid)}.json')
                if os.path.exists(p):
                    os.remove(p)
            except OSError as e:
                leftovers.append(f'{kind} of table {tid} ({type(e).__name__})')

    leftovers += template_automations.undo(tenant_id, journal, ops)     # before the tables they read
    leftovers += template_roles.undo(tenant_id, journal, ops)

    # people mapping: clear it only if this apply set it AND it still points
    # at our table (somebody may have re-pointed it since).
    if journal.get('peopleSet'):
        try:
            ops.clear_people_map(tenant_id, journal['peopleSet'])
        except Exception as e:      # noqa: BLE001 -- reported as a leftover below
            leftovers.append(f'people mapping -> table {journal["peopleSet"]} ({type(e).__name__})')

    # tables (their fields and rows go with them). An ambiguous create first.
    tables = list(journal.get('tables') or [])
    pending = journal.get('pendingTable')
    if pending:
        try:
            for t in ops.list_tables(pending['appId']):
                if (int(t['id']) > int(pending['floor']) and t['name'] == pending['name']
                        and int(t['id']) not in tables):
                    tables.append(int(t['id']))
        except Exception as e:      # noqa: BLE001 -- reported as a leftover below
            leftovers.append(f'a table named "{pending["name"]}" may exist ({type(e).__name__})')
    for tid in reversed(tables):
        try:
            ops.delete_table(tid)
        except Exception as e:      # noqa: BLE001 -- reported as a leftover below
            leftovers.append(f'table {tid} ({type(e).__name__})')
            continue
        try:
            ops.forget_table_access(tenant_id, tid, journal.get('by'))
        except Exception:           # noqa: BLE001 -- an orphan entry for a trashed table
            swallow('app_template_apply.rollback.table_access', table=tid)
    return leftovers


def recover(tenant_id, ops):
    """Roll back an apply that died mid-way (process killed). Called under the
    tenant lock before a new apply. Returns True when something was recovered."""
    state = load_state(tenant_id)
    journal = state.get('inProgress')
    if not journal:
        return False
    leftovers = rollback(tenant_id, journal, ops)
    if leftovers:
        journal['leftovers'] = leftovers
        save_state(tenant_id, state)
        raise ApplyFailed(
            'An earlier template apply was interrupted and could not be fully undone: '
            + '; '.join(leftovers), rolled_back=False, leftovers=leftovers, status=409)
    state['inProgress'] = None
    save_state(tenant_id, state)
    return True


# ------------------------------------------------------------------- apply --

def _size(plan, sample_rows):
    """The work of a plan in units of about one server call, for the progress bar."""
    fields = sum(len(t['fields']) for t in plan['tables'])
    rows = sum(_row_units(t) for t in plan['tables']) if sample_rows else 0
    return 4 * len(plan['tables']) + fields + len(plan['files']) + rows + len(plan['computed']) + len(plan['pages'])


def _row_units(t):
    return (len(t['rows']) + 9) // 10


def _fill_order(tables):
    """The tables with a link's target before the table that links to it, as far as there
    is no circle: such a link goes in with its row, one write instead of two."""
    left, out, done = list(tables), [], set()
    while left:
        t = next((t for t in left if all(f['to'] in done or f['to'] == t['key'] for f in t['fields']
                                         if f['type'] == 'link_row')), left[0])
        left.remove(t)
        done.add(t['key'])
        out.append(t)
    return out


def _row_payload(table, row, field_ids, option_ids, row_ids, stored=None):
    """One sample row as a Baserow body keyed by field_<id>. `stored` = the uploaded
    files by the name the template gives them; one that is not there is left out."""
    by_key = {f['key']: f for f in table['fields']}
    out = {}
    for fk, v in row.items():
        col = f'field_{field_ids[(table["key"], fk)]}'
        spec = by_key.get(fk)
        if spec is None:
            out[col] = v
        elif spec['type'] == 'single_select':
            out[col] = option_ids[(table['key'], fk)][v]
        elif spec['type'] == 'multiple_select':
            out[col] = [option_ids[(table['key'], fk)][x] for x in v]
        elif spec['type'] == 'link_row':
            out[col] = [row_ids[spec['to']][i] for i in v]
        elif spec['type'] == 'number':
            out[col] = str(v)
        elif spec['type'] == 'file':
            out[col] = [{'name': stored[n], 'visible_name': n} for n in tplfiles.names(v) if (stored or {}).get(n)]
        else:
            out[col] = v
    return out


def _link_target(plan, tk, link_key):
    """The table a link of `tk` leads to -- a link field, or a reverse link by its key."""
    t = next(x for x in plan['tables'] if x['key'] == tk)
    own = next((f['to'] for f in t['fields'] if f['key'] == link_key), None)
    return own or next(r['of'][0] for r in t['reverse'] if r['key'] == link_key)


def _computed_body(plan, tk, f, field_ids):
    """The request body of a computed field, with the ids that exist by now."""
    body = {**f['body'], 'name': f['name']}
    if f['type'] in ('lookup', 'count'):
        body['through_field_id'] = field_ids[(tk, f['through'])]
    if f['type'] == 'lookup':
        body['target_field_id'] = field_ids[(_link_target(plan, tk, f['through']), f['target'])]
    return body


def apply(tenant_id, app_id, template, ops, *, lang='en', sample_rows=True, me=None,
          actor=None, fail_after=None, today=None, tz=None, job=None, with_roles=False):
    """Create everything `template` describes in the tenant, or nothing.

    Returns the applied record ({id, templateId, tables, pages, sectionId,
    sampleRows, ...}). Raises ApplyFailed after rolling back. The caller holds
    app_template_job.TenantLock(tenant_id) and has called recover()."""
    if fail_after is not None and fail_after not in STEPS:
        raise ApplyFailed(f'Unknown test step "{fail_after}"', status=400)

    from . import template_dates        # it reads this module's state functions
    today = today or datetime.datetime.now(tz).date()
    taken = ops.table_names(tenant_id)
    plan = at.plan(template, lang=lang, taken_names=taken, today=today, me=me,
                   with_rows=sample_rows, tz=tz)
    try:
        roles = template_roles.Install(template, with_roles, ops, tenant_id, lambda v: at.tr(v, lang))
    except template_roles.NoFreeRoles as e:
        raise ApplyFailed(str(e), status=409) from e

    state = load_state(tenant_id)
    journal = {'id': new_id('a_'), 'templateId': template['id'], 'startedAt': int(time.time()),
               'by': actor, 'appId': int(app_id), 'tables': [], 'tableKeys': {},
               'pages': [], 'sectionId': None, 'sampleRows': {}, 'peopleSet': None,
               'pendingTable': None, 'fieldMeta': [], 'sectionIds': [],
               'cards': [], 'forms': [], 'job': job, 'roles': {}, 'rowRules': [], 'automations': [],
               'progress': {'step': 'tables', 'done': 0, 'total': _size(plan, sample_rows)}}
    state['inProgress'] = journal

    def checkpoint():
        save_state(tenant_id, state)

    def tick(at, units=1):
        """Progress for the window, saved at most twice a second."""
        nonlocal saved_at
        journal['progress'].update(step=at, done=journal['progress']['done'] + units)
        if time.monotonic() - saved_at > 0.5:
            saved_at = time.monotonic()
            checkpoint()

    saved_at = 0.0

    def hook(step):
        if fail_after == step:
            raise InjectedFailure(f'injected failure after step "{step}"')

    step = 'tables'
    try:
        checkpoint()
        table_ids, field_ids, option_ids = {}, {}, {}
        backs = []                      # the reverse side of every link between two tables

        # 1. tables (each with its primary field renamed, seed columns/rows gone)
        for t in plan['tables']:
            journal['pendingTable'] = {'appId': int(app_id), 'name': t['name'],
                                       'floor': ops.max_table_id(app_id)}
            checkpoint()
            try:
                tid, primary_fid = ops.create_table(app_id, t['name'], t['primary']['name'])
            except Exception as half:      # noqa: BLE001 -- re-raised; only the id is taken
                # a table that exists but could not be prepared still belongs
                # to this apply: record its id so rollback removes it by ID
                if getattr(half, 'table_id', None):
                    journal['tables'].append(int(half.table_id))
                    journal['pendingTable'] = None
                    checkpoint()
                raise
            journal['tables'].append(int(tid))
            journal['tableKeys'][t['key']] = int(tid)
            journal['pendingTable'] = None
            checkpoint()
            ops.restrict_table(tenant_id, tid, actor)
            table_ids[t['key']] = int(tid)
            field_ids[(t['key'], t['primary']['key'])] = int(primary_fid)
            tick('tables', 4)
        hook('tables')

        # 2. fields -- plain ones first, links once every table exists
        step = 'fields'
        for links in (False, True):
            for t in plan['tables']:
                for f in t['fields']:
                    if f['type'] in tc.COMPUTED or (f['type'] == 'link_row') != links:
                        continue
                    body = dict(f['body'])
                    body['name'] = f['name']
                    if links:
                        body['link_row_table_id'] = table_ids[f['to']]
                        if f['to'] != t['key']:
                            body['has_related_field'] = True
                    made = ops.create_field(table_ids[t['key']], body)
                    field_ids[(t['key'], f['key'])] = int(made['id'])
                    tick('fields')
                    if f['options']:
                        by_value = {o['value']: o['id'] for o in made.get('select_options') or []}
                        option_ids[(t['key'], f['key'])] = {
                            o['id']: by_value[o['value']] for o in f['options']}
                        if f['default']:
                            ops.set_select_default(int(made['id']), option_ids[(t['key'], f['key'])][f['default']])
                    if links and f['to'] != t['key'] and made.get('link_row_related_field_id'):
                        back = next((r for x in plan['tables'] if x['key'] == f['to']
                                     for r in x['reverse'] if r['of'] == [t['key'], f['key']]), None)
                        backs.append((f['to'], int(made['link_row_related_field_id']),
                                      back and back['key'], t['key'], f['key']))
                        if back:
                            field_ids[(f['to'], back['key'])] = int(made['link_row_related_field_id'])
                        ops.rename_field(made['link_row_related_field_id'],
                                         back['name'] if back else f'{t["name"]} - {f["name"]}')
        hook('fields')

        # 3. pictures and documents, each uploaded once. Undo takes them out with the rows
        # and pages; the bytes stay in Baserow's file store, one copy for every install.
        step = 'files'
        stored = dict.fromkeys(plan['files'], '')
        for name in plan['files']:
            path = tplfiles.path(template['id'], name)
            if path:
                stored[name] = ops.upload_file(tenant_id, path, name)
            tick('files')
        hook('files')

        # 4. sample rows, a link's target before the table that links to it
        step = 'rows'
        row_ids = {}
        if sample_rows:
            pending_links = []
            for t in _fill_order(plan['tables']):
                # a link to rows that exist already goes in with the row (T2593): one write, not two
                link_keys = {f['key'] for f in t['fields']
                             if f['type'] == 'link_row' and f['to'] not in row_ids}
                plain = [{k: v for k, v in r.items() if k not in link_keys} for r in t['rows']]
                items = [_row_payload(t, r, field_ids, option_ids, row_ids, stored) for r in plain]
                ids = ops.create_rows(table_ids[t['key']], items) if items else []
                if len(ids) != len(items):
                    raise RuntimeError(f'{len(items)} sample rows sent, {len(ids)} created')
                row_ids[t['key']] = [int(i) for i in ids]
                if ids:
                    journal['sampleRows'][str(table_ids[t['key']])] = row_ids[t['key']]
                    checkpoint()
                pending_links.append((t, link_keys))
                tick('rows', _row_units(t))
            # the other links second: every target row exists now, whatever the table order
            for t, link_keys in pending_links:
                patches = []
                for i, r in enumerate(t['rows']):
                    links = {k: v for k, v in r.items() if k in link_keys and v}
                    if links:
                        body = _row_payload(t, links, field_ids, option_ids, row_ids)
                        body['id'] = row_ids[t['key']][i]
                        patches.append(body)
                if patches:
                    ops.update_rows(table_ids[t['key']], patches)
        hook('rows')

        # 5. computed fields, after the rows: Baserow fills each one once for all rows,
        # instead of again with every batch, and a running number follows the row order.
        step = 'computed'
        fields_by_key = {(t['key'], f['key']): f for t in plan['tables'] for f in t['fields']}
        for tk, fk in plan['computed']:
            f = fields_by_key[(tk, fk)]
            made = ops.create_field(table_ids[tk], _computed_body(plan, tk, f, field_ids))
            field_ids[(tk, fk)] = int(made['id'])
            if made.get('error'):
                raise RuntimeError(f'the formula "{f["name"]}" was refused: {made["error"]}')
            tick('computed', 2)
        hook('computed')

        # 6. the panel's own settings of these fields (allowed steps, required, colours)
        step = 'settings'
        for t in plan['tables']:
            tid = table_ids[t['key']]
            entries = {f'field_{field_ids[(t["key"], fk)]}': s for fk, s in roles.settings(t).items()}
            for bid, rules in roles.back_settings(t['key'], backs).items():
                entries[f'field_{bid}'] = {**entries.get(f'field_{bid}', {}), **rules}
            if entries:
                doc = normalize_field_meta({'fields': entries}, tid)
                errs = validate_field_meta(doc)
                if errs:
                    raise RuntimeError(f'the field settings of "{t["name"]}" are not valid: {errs[:3]}')
                journal['fieldMeta'].append(tid)
                checkpoint()
                access_audit.write_field_meta(_field_meta_path(tenant_id, tid), doc, tenant_id, tid, actor)
                ops.schema_changed(tid)
        hook('settings')

        # 7. record cards and create forms (draft). Page ids are chosen first: a card or a
        # page may name another page.
        step = 'cards'
        page_ids = []
        for _ in plan['pages']:
            page_id = new_id()
            while page_id in page_ids or os.path.exists(_page_path(tenant_id, page_id)):
                page_id = new_id()
            page_ids.append(page_id)
        ids = tl.Ids(at._field_index(template), lang, table_ids, field_ids,
                     {(tk, fk, o): i for (tk, fk), by in option_ids.items() for o, i in by.items()},
                     {pg['key']: page_ids[i] for i, pg in enumerate(plan['pages']) if pg.get('key')}, stored)
        for kind, folder in (('cards', record_layouts_dir), ('forms', record_forms_dir)):
            for tk, env in tl.envelopes(template, ids, kind).items():
                journal[kind].append(table_ids[tk])
                checkpoint()
                write_json_atomic(os.path.join(folder(tenant_id, NS_DRAFT), f'{table_ids[tk]}.json'),
                                  roles.card(env, tk, table_ids, field_ids), ensure_ascii=False, indent=2)
        hook('cards')

        # 8. pages (draft). New ids only -- an existing page is never written over.
        step = 'pages'
        subs = {m['key']: [] for m in plan['menus']}
        for i, pg in enumerate(plan['pages']):
            page_id = page_ids[i]
            cfg = roles.page(at.build_page_config(template, template['pages'][i], ids, f'{journal["id"]}_{i}'), table_ids, field_ids)
            cfg['pageId'] = page_id
            cfg['_gridRes'] = GRID_RES
            errs = validate_page_config(cfg)
            if errs:
                raise RuntimeError(f'page "{pg["label"]}" is not a valid page config: {errs[:3]}')
            journal['pages'].append(page_id)
            checkpoint()
            write_json_atomic(_page_path(tenant_id, page_id), cfg, ensure_ascii=False, indent=2)
            subs[pg['menu']].append({'id': page_id, 'label': pg['label'], 'icon': pg.get('icon') or None,
                         'url': '', 'visibleTo': roles.sees([template['pages'][i]]), 'hidden': False})
            tick('pages')
        hook('pages')

        # 9. the menu sections in the DRAFT menu (decision 7: the tenant publishes)
        step = 'menu'
        stored = _read_json(_sidebar_path(tenant_id), None)
        doc = dict(stored) if isinstance(stored, dict) else {'sections': []}
        sections = [{'id': new_id(), 'label': m['label'], 'icon': m['icon'], 'color': None,
                     'visibleTo': roles.sees([p for p, pg in zip(template['pages'], plan['pages']) if pg['menu'] == m['key']]),
                     'hidden': False, 'system': False, 'subs': subs[m['key']]}
                    for m in plan['menus'] if subs[m['key']]]
        journal['sectionIds'] = [x['id'] for x in sections]
        journal['sectionId'] = journal['sectionIds'][0]
        journal['look'] = template_look.put_on(doc, template.get('look'))
        checkpoint()
        doc['sections'] = list(doc.get('sections') or []) + sections
        _write_sidebar(tenant_id, doc, stored if isinstance(stored, dict) else None)
        hook('menu')

        # 10. the people mapping, only when the tenant has none (see the router)
        step = 'people'
        people = plan.get('people')
        if people and not ops.has_people_map(tenant_id):
            ptid = table_ids[people['table']]
            journal['peopleSet'] = ptid
            checkpoint()
            ops.set_people_map(tenant_id, ptid,
                               f'field_{field_ids[(people["table"], people["emailField"])]}')
        hook('people')

        # 11. the automations, switched off
        step = 'automations'
        template_automations.install(template, tenant_id, ops, ids, journal, checkpoint, getattr(tz, 'key', None))
        hook('automations')

        # 12. the roles, last: only now does anybody but the owner get in
        step = 'roles'
        roles.write(tenant_id, ops, journal, checkpoint, table_ids, template_pages.Page(template, ids, journal['id']), actor)
        hook('roles')

        record = {'id': journal['id'], 'templateId': template['id'], 'label': plan['label'],
                  'at': int(time.time()), 'by': actor, 'reverseRules': True,   # T2697: nothing to repair
                  'tables': journal['tableKeys'], 'tableNames': {t['key']: t['name'] for t in plan['tables']},
                  'pages': journal['pages'], 'sectionId': journal['sectionId'],
                  'sectionIds': journal['sectionIds'], 'cards': journal['cards'], 'forms': journal['forms'],
                  'sampleRows': journal['sampleRows'], 'peopleSet': journal['peopleSet'],
                  'roles': journal['roles'], 'automations': journal['automations'],
                  'anchor': today.isoformat(), 'tz': getattr(tz, 'key', None),
                  'dateFields': template_dates.date_fields(plan, table_ids, field_ids)}
        state['applied'].append(record)
        state['inProgress'] = None
        checkpoint()
        return record
    except Exception as e:          # noqa: BLE001 -- every failure rolls back, then re-raises as ApplyFailed
        leftovers = rollback(tenant_id, journal, ops)
        if leftovers:
            journal['leftovers'] = leftovers
            state['inProgress'] = journal
        else:
            state['inProgress'] = None
        # the applied list may have been appended in the last lines above
        state['applied'] = [a for a in state['applied'] if a.get('id') != journal['id']]
        save_state(tenant_id, state)
        if isinstance(e, ApplyFailed):
            raise
        detail = getattr(e, 'detail', None)
        msg = str(detail if detail else e) or type(e).__name__
        raise ApplyFailed(msg, step=step, rolled_back=not leftovers, leftovers=leftovers,
                          status=500 if not isinstance(e, InjectedFailure) else 418) from e


# ------------------------------------------------------------- sample data --

def sample_summary(tenant_id):
    from . import template_dates
    """[{applyId, templateId, label, rows}] for applies that still hold sample rows."""
    out = []
    for a in load_state(tenant_id).get('applied') or []:
        n = sum(len(v) for v in (a.get('sampleRows') or {}).values())
        if n:
            out.append({'applyId': a['id'], 'templateId': a.get('templateId'),
                        'label': a.get('label'), 'rows': n, 'weeksBehind': template_dates.weeks_behind(a)})
    return out


def remove_sample_rows(tenant_id, ops, apply_id=None):
    """Delete exactly the rows apply recorded as sample (decision 6) -- by id,
    so a row somebody added by hand afterwards cannot be touched. A table that
    no longer exists is skipped (its rows went with it). Returns the number of
    rows asked to be deleted."""
    state = load_state(tenant_id)
    removed = 0
    for a in state.get('applied') or []:
        if apply_id and a.get('id') != apply_id:
            continue
        remaining = {}
        for tid, ids in (a.get('sampleRows') or {}).items():
            if not ids:
                continue
            if not ops.table_alive(tenant_id, int(tid)):
                continue
            try:
                ops.delete_rows(int(tid), [int(i) for i in ids])
                removed += len(ids)
            except Exception:       # noqa: BLE001 -- kept in the record so a retry can finish
                swallow('app_template_apply.remove_sample_rows', table=tid)
                remaining[tid] = ids
        a['sampleRows'] = remaining
    save_state(tenant_id, state)
    return removed
