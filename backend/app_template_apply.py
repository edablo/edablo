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

import json
import os
import secrets
import threading
import time

from . import app_templates as at
from .atomic_json import write_json_atomic
from .history_names import reserve_snapshot
from .observability.swallow import swallow
from .pageconfig_schema import validate_page_config, stamp_page_rev, GRID_RES
from .tenant_paths import (page_configs_dir, sidebar_config_dir, tenant_settings_dir,
                           NS_DRAFT)

STEPS = ('tables', 'fields', 'rows', 'pages', 'menu', 'people')

_locks = {}
_locks_guard = threading.Lock()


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


def tenant_lock(tenant_id):
    with _locks_guard:
        return _locks.setdefault(str(tenant_id), threading.Lock())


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
    sid = journal.get('sectionId')
    if sid:
        try:
            stored = _read_json(_sidebar_path(tenant_id), None)
            if isinstance(stored, dict) and any(
                    isinstance(s, dict) and s.get('id') == sid for s in stored.get('sections') or []):
                doc = dict(stored)
                doc['sections'] = [s for s in stored.get('sections') or []
                                   if not (isinstance(s, dict) and s.get('id') == sid)]
                _write_sidebar(tenant_id, doc, stored)
        except (OSError, ValueError) as e:
            leftovers.append(f'menu section {sid} ({type(e).__name__})')

    # pages: only files this apply created (ids it minted).
    for pid in journal.get('pages') or []:
        try:
            p = _page_path(tenant_id, pid)
            if os.path.exists(p):
                os.remove(p)
        except OSError as e:
            leftovers.append(f'page {pid} ({type(e).__name__})')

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

def _row_payload(table, row, field_ids, option_ids, row_ids):
    """One sample row as a Baserow body keyed by field_<id>."""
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
        else:
            out[col] = v
    return out


def apply(tenant_id, app_id, template, ops, *, lang='en', sample_rows=True, me=None,
          actor=None, fail_after=None, today=None):
    """Create everything `template` describes in the tenant, or nothing.

    Returns the applied record ({id, templateId, tables, pages, sectionId,
    sampleRows, ...}). Raises ApplyFailed after rolling back. The caller holds
    tenant_lock(tenant_id) and has called recover()."""
    if fail_after is not None and fail_after not in STEPS:
        raise ApplyFailed(f'Unknown test step "{fail_after}"', status=400)

    taken = ops.table_names(tenant_id)
    plan = at.plan(template, lang=lang, taken_names=taken, today=today, me=me,
                   with_rows=sample_rows)

    state = load_state(tenant_id)
    journal = {'id': new_id('a_'), 'templateId': template['id'], 'startedAt': int(time.time()),
               'by': actor, 'appId': int(app_id), 'tables': [], 'tableKeys': {},
               'pages': [], 'sectionId': None, 'sampleRows': {}, 'peopleSet': None,
               'pendingTable': None}
    state['inProgress'] = journal

    def checkpoint():
        save_state(tenant_id, state)

    def hook(step):
        if fail_after == step:
            raise InjectedFailure(f'injected failure after step "{step}"')

    step = 'tables'
    try:
        checkpoint()
        table_ids, field_ids, option_ids = {}, {}, {}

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
        hook('tables')

        # 2. fields -- plain ones first, links once every table exists
        step = 'fields'
        for links in (False, True):
            for t in plan['tables']:
                for f in t['fields']:
                    if (f['type'] == 'link_row') != links:
                        continue
                    body = dict(f['body'])
                    body['name'] = f['name']
                    if links:
                        body['link_row_table_id'] = table_ids[f['to']]
                        if f['to'] != t['key']:
                            body['has_related_field'] = True
                    made = ops.create_field(table_ids[t['key']], body)
                    field_ids[(t['key'], f['key'])] = int(made['id'])
                    if f['options']:
                        by_value = {o['value']: o['id'] for o in made.get('select_options') or []}
                        option_ids[(t['key'], f['key'])] = {
                            o['id']: by_value[o['value']] for o in f['options']}
                    if links and f['to'] != t['key'] and made.get('link_row_related_field_id'):
                        ops.rename_field(made['link_row_related_field_id'],
                                         f'{t["name"]} - {f["name"]}')
        hook('fields')

        # 3. sample rows, in declaration order so a link can name earlier rows
        step = 'rows'
        row_ids = {}
        if sample_rows:
            pending_links = []
            for t in plan['tables']:
                link_keys = {f['key'] for f in t['fields'] if f['type'] == 'link_row'}
                plain = [{k: v for k, v in r.items() if k not in link_keys} for r in t['rows']]
                items = [_row_payload(t, r, field_ids, option_ids, row_ids) for r in plain]
                ids = ops.create_rows(table_ids[t['key']], items) if items else []
                if len(ids) != len(items):
                    raise RuntimeError(f'{len(items)} sample rows sent, {len(ids)} created')
                row_ids[t['key']] = [int(i) for i in ids]
                if ids:
                    journal['sampleRows'][str(table_ids[t['key']])] = row_ids[t['key']]
                    checkpoint()
                pending_links.append((t, link_keys))
            # links second: every target row exists now, whatever the table order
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

        # 4. pages (draft). New ids only -- an existing page is never written over.
        step = 'pages'
        fids_for_pages = dict(field_ids)
        subs = []
        for i, pg in enumerate(plan['pages']):
            page_id = new_id()
            while os.path.exists(_page_path(tenant_id, page_id)):
                page_id = new_id()
            cfg = at.build_page_config(template, pg, table_ids, fids_for_pages, f'{journal["id"]}_{i}', lang)
            cfg['pageId'] = page_id
            cfg['_gridRes'] = GRID_RES
            errs = validate_page_config(cfg)
            if errs:
                raise RuntimeError(f'page "{pg["label"]}" is not a valid page config: {errs[:3]}')
            journal['pages'].append(page_id)
            checkpoint()
            write_json_atomic(_page_path(tenant_id, page_id), cfg, ensure_ascii=False, indent=2)
            subs.append({'id': page_id, 'label': pg['label'], 'icon': pg.get('icon') or None,
                         'url': '', 'visibleTo': None, 'hidden': False})
        hook('pages')

        # 5. one menu section in the DRAFT menu (decision 7: the tenant publishes)
        step = 'menu'
        stored = _read_json(_sidebar_path(tenant_id), None)
        doc = dict(stored) if isinstance(stored, dict) else {'sections': []}
        section_id = new_id()
        journal['sectionId'] = section_id
        checkpoint()
        doc['sections'] = list(doc.get('sections') or []) + [{
            'id': section_id, 'label': plan['menu']['label'], 'icon': plan['menu']['icon'],
            'color': None, 'visibleTo': None, 'hidden': False, 'system': False, 'subs': subs}]
        _write_sidebar(tenant_id, doc, stored if isinstance(stored, dict) else None)
        hook('menu')

        # 6. the people mapping, only when the tenant has none (see the router)
        step = 'people'
        people = plan.get('people')
        if people and not ops.has_people_map(tenant_id):
            ptid = table_ids[people['table']]
            journal['peopleSet'] = ptid
            checkpoint()
            ops.set_people_map(tenant_id, ptid,
                               f'field_{field_ids[(people["table"], people["emailField"])]}')
        hook('people')

        record = {'id': journal['id'], 'templateId': template['id'], 'label': plan['label'],
                  'at': int(time.time()), 'by': actor,
                  'tables': journal['tableKeys'], 'tableNames': {t['key']: t['name'] for t in plan['tables']},
                  'pages': journal['pages'], 'sectionId': section_id,
                  'sampleRows': journal['sampleRows'], 'peopleSet': journal['peopleSet']}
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
    """[{applyId, templateId, label, rows}] for applies that still hold sample rows."""
    out = []
    for a in load_state(tenant_id).get('applied') or []:
        n = sum(len(v) for v in (a.get('sampleRows') or {}).values())
        if n:
            out.append({'applyId': a['id'], 'templateId': a.get('templateId'),
                        'label': a.get('label'), 'rows': n})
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
