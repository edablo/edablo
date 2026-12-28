#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1953: the REACHABLE-tables gate.

the maintainer's model (2026-10-20): a non-owner reads a table only when a page they can
open shows it (sidebar section/entry visibleTo + ownerOnly; page view, section
and widget allowlists), when a record layout of such a table shows it, or one
hop through a link field of those tables they may see. Owner and a designer not
previewing a role are unrestricted; a personal API token is NOT (T2229) -- it
is judged by the roles of the person it belongs to. An owner in
View-As is judged as the previewed roles.

Built on a throwaway data dir (sidebar, page configs, record layouts); the
schema lookups of the link hop are replaced, so no database is needed.

  python3 backend/scripts/test_table_reach.py
"""
import ast, json, os, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
PASS, FAIL = 0, []


def ok(label, cond, extra=""):
    global PASS
    if cond:
        PASS += 1; print("PASS  " + label)
    else:
        FAIL.append(label); print("FAIL  " + label + ("  => " + str(extra) if extra else ""))


tmp = tempfile.mkdtemp()
live = os.path.join(tmp, 'live'); os.makedirs(os.path.join(live, 'page_configs')); os.makedirs(os.path.join(live, 'record_layouts')); os.makedirs(os.path.join(live, 'sidebar_config'))
def dump(rel, obj):
    with open(os.path.join(live, rel), 'w') as f:
        json.dump(obj, f)

# Sidebar: Shop (everyone), Prv (owner only), Office (role2 only)
dump('sidebar_config/full_config.json', {'sections': [
    {'id': 's1', 'label': 'Shop', 'subs': [{'id': 'pg_shop', 'url': '/pg_shop'}]},
    {'id': 's2', 'label': 'Prv', 'ownerOnly': True, 'subs': [{'id': 'pg_prv', 'url': '/pg_prv'}]},
    {'id': 's3', 'label': 'Office', 'visibleTo': ['role2'], 'subs': [{'id': 'pg_off', 'url': '/pg_off'}]},
    # T2147: on the menu, so the VIEW and SECTION allowlists below are what keeps
    # their tables out -- not the page being off the menu (pg_loose covers that).
    {'id': 's4', 'label': 'Gates', 'subs': [{'id': 'pg_view', 'url': '/pg_view'}, {'id': 'pg_sec', 'url': '/pg_sec'}]},
]})
SIDEBAR_GOOD = open(os.path.join(live, 'sidebar_config', 'full_config.json')).read()
def page(pid, widgets, view_perms=None, sec_header=None):
    v = {'id': 'v1', 'sections': [{'id': 'sec', 'header': sec_header or {}, 'body': {'kind': 'composer', 'layout': widgets}}]}
    if view_perms: v.update(view_perms)
    dump(f'page_configs/{pid}.json', {'pageId': pid, '_v': 3, 'views': [v]})
page('pg_shop', [{'id': 'w1', 'type': 'data', 'config': {'tableId': 10}},
                 {'id': 'w2', 'type': 'data', 'config': {'tableId': 11, 'visibleTo': ['role2']}},   # widget gate
                 {'id': 'w3', 'type': 'stat', 'config': {'sources': {'a': {'tableId': 12}}}}])       # nested key
page('pg_prv', [{'id': 'w9', 'type': 'data', 'config': {'tableId': 90}}])                          # owner-only page
page('pg_off', [{'id': 'w8', 'type': 'data', 'config': {'tableId': 80}}])                          # role2 only
page('pg_loose', [{'id': 'w7', 'type': 'data', 'config': {'tableId': 70}}])                        # not in the sidebar
page('pg_view', [{'id': 'w6', 'type': 'data', 'config': {'tableId': 60}}], view_perms={'visibleTo': ['role9']})
page('pg_sec', [{'id': 'w5', 'type': 'data', 'config': {'tableId': 50}}], sec_header={'ownerOnly': True})
dump('record_layouts/10.json', {'layouts': [{'layoutId': 'rl_default', 'sections': [
    {'id': 'a', 'header': {}, 'body': {'widgets': {'x': {'type': 'linked', 'config': {'linkRowTableId': 20}}}}},
    {'id': 'b', 'header': {'ownerOnly': True}, 'body': {'widgets': {'y': {'type': 'linked', 'config': {'linkRowTableId': 21}}}}},
]}]})

from backend import table_reach as tr
tr.page_configs_dir = lambda t, ns=None: os.path.join(live, 'page_configs')
tr.sidebar_config_dir = lambda t, ns=None: os.path.join(live, 'sidebar_config')
tr.record_layouts_dir = lambda t, ns=None: os.path.join(live, 'record_layouts')
HOP = {10: {30}, 20: {31}}            # link targets per table (as if the role may see the fields)
tr._link_hop = lambda base, roles, tenant: set().union(*[HOP.get(t, set()) for t in base]) if base else set()
caps = {}
tr.can_design = lambda cur: bool(caps.get('designer'))

def user(roles, view_as=None, pat=False):
    tr._cache.clear()
    sess = {}
    if view_as: sess['view_as'] = view_as
    if pat: sess['pat'] = 'tok'
    return {'tenant_id': 't', 'user': {'roles': roles}, 'session': sess}

r = tr.reachable_tables(user(['role1']))
print('role1 reach:', sorted(r))
ok('a table on a visible page is reachable', 10 in r)
ok('a widget the role may not see does not count', 11 not in r)
ok('a table named deep inside a widget config counts (stat sources)', 12 in r)
ok('owner-only page does not count', 90 not in r)
ok('page of another role does not count', 80 not in r)
ok('T2147: a page ABSENT from the sidebar contributes nothing (was: still counts)', 70 not in r)
ok('page VIEW allowlist applies', 60 not in r)
ok('section header allowlist applies', 50 not in r)
ok('record layout of a reachable table adds its tables', 20 in r)
ok('...but not from a section the role may not open', 21 not in r)
ok('one hop through link fields of the reached tables', 30 in r and 31 in r)
r2 = tr.reachable_tables(user(['role2']))
ok('role2 also reaches its own Office page and widget', 80 in r2 and 11 in r2)
ok('owner is unrestricted', tr.reachable_tables(user(['owner'])) is None)
r_pat = tr.reachable_tables(user(['role1'], pat=True))
ok('T2229: a personal API token of role1 reaches what role1 reaches (was: unrestricted)', r_pat == r, r_pat)
ok("T2229: the owner's own token stays unrestricted", tr.reachable_tables(user(['owner'], pat=True)) is None)
caps['designer'] = True
ok('designer not previewing is unrestricted', tr.reachable_tables(user(['role1'])) is None)
ok("T2229: a designer's own token stays unrestricted (the person is, not the token)",
   tr.reachable_tables(user(['role1'], pat=True)) is None)
caps['designer'] = False

from fastapi import HTTPException
try:
    tr.require_table_reachable(user(['role1']), 90); ok('unreachable table -> 403', False, 'no exception')
except HTTPException as e:
    ok('unreachable table -> 403', e.status_code == 403, e.status_code)
try:
    tr.require_table_reachable(user(['role1']), 10); ok('reachable table passes', True)
except HTTPException as e:
    ok('reachable table passes', False, e.status_code)
try:
    tr.require_table_reachable(user(['role1'], pat=True), 90)
    ok('NEG T2229: a role1 token reading the owner-only table -> 403 (was: 200)', False, 'no exception')
except HTTPException as e:
    ok('NEG T2229: a role1 token reading the owner-only table -> 403 (was: 200)', e.status_code == 403, e.status_code)
try:
    tr.require_table_reachable(user(['role1'], pat=True), 10); ok('CONTROL T2229: ...and its own table passes', True)
except HTTPException as e:
    ok('CONTROL T2229: ...and its own table passes', False, e.status_code)
ok('T2229: a role1 token is held by the sidebar gate like role1', tr.nav_page_blocked(user(['role1'], pat=True), 'pg_prv') is True)
ok('nav: owner-only page blocked for role1', tr.nav_page_blocked(user(['role1']), 'pg_prv') is True)
ok('nav: open page not blocked', tr.nav_page_blocked(user(['role1']), 'pg_shop') is False)
ok('nav: page absent from sidebar not blocked', tr.nav_page_blocked(user(['role1']), 'pg_loose') is False)
ok('nav: owner never blocked', tr.nav_page_blocked(user(['owner']), 'pg_prv') is False)

# ── T2147 (audit 2026-11-04, S-18): fail CLOSED ─────────────────────────────
print('\n== T2147: an unreadable sidebar refuses, it does not open ==')
SB = os.path.join(live, 'sidebar_config', 'full_config.json')


def status(fn):
    try:
        return fn()
    except HTTPException as e:
        return e.status_code


def write_sidebar(text, bump):
    with open(SB, 'w') as f:
        f.write(text)
    os.utime(SB, (bump, bump))        # a NEW mtime, so the cache cannot answer for it


tr._SIDEBAR.clear()
write_sidebar('{"sections": [', 1000)                      # truncated mid-write
ok('NEG: unreadable sidebar, no earlier good read -> reachable_tables 503',
   status(lambda: tr.reachable_tables(user(['role1']))) == 503)
ok('NEG: ...require_table_reachable 503 (was: 90, the owner-only table, became reachable)',
   status(lambda: tr.require_table_reachable(user(['role1']), 90)) == 503)
ok('NEG: ...nav_page_blocked 503 (was: False -- the owner-only page id unlocked a read)',
   status(lambda: tr.nav_page_blocked(user(['role1']), 'pg_prv')) == 503)
ok('owner is not held up by it (unrestricted never reads the sidebar)',
   status(lambda: tr.require_table_reachable(user(['owner']), 90)) is None)
write_sidebar('[1, 2]', 1001)
ok('NEG: a sidebar that parses but is not an object -> 503 as well',
   status(lambda: tr.reachable_tables(user(['role1']))) == 503)

write_sidebar(SIDEBAR_GOOD, 1002)
r_ok = status(lambda: tr.reachable_tables(user(['role1'])))
ok('CONTROL: the file restored -> the same reach as before', isinstance(r_ok, set) and 10 in r_ok and 90 not in r_ok, r_ok)

write_sidebar('{"sections": [', 1003)                      # broken AGAIN, after a good read
r_stale = status(lambda: tr.reachable_tables(user(['role1'])))
ok('stale beats open: a good read is reused when the file breaks afterwards',
   isinstance(r_stale, set) and r_stale == r_ok, r_stale)
ok('...and the owner-only page stays shut on the stale copy',
   status(lambda: tr.nav_page_blocked(user(['role1']), 'pg_prv')) is True)

os.remove(SB)
r_none = status(lambda: tr.reachable_tables(user(['role1'])))
ok('NEG: NO sidebar file = no menu -> nothing reachable (was: every page counted)', r_none == set(), r_none)
ok('...and a read is refused with 403', status(lambda: tr.require_table_reachable(user(['role1']), 10)) == 403)
ok('...while the owner is unaffected', tr.reachable_tables(user(['owner'])) is None)
write_sidebar(SIDEBAR_GOOD, 1004)
ok('CONTROL: the file back -> reachable again', status(lambda: tr.require_table_reachable(user(['role1']), 10)) is None)
ok('menu_page_ids: sidebar order, each page once',
   tr.menu_page_ids(json.loads(SIDEBAR_GOOD)) == ['pg_shop', 'pg_prv', 'pg_off', 'pg_view', 'pg_sec'])

print('\n== wiring ==')
def calls_in(path, fname, func):
    tree = ast.parse(open(os.path.join(ROOT, 'backend', path)).read())
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == func:
            return any(isinstance(c, ast.Call) and (getattr(c.func, 'id', '') == fname or getattr(getattr(c, 'args', [None])[0] if c.args else None, 'id', '') == fname) for c in ast.walk(n))
    return None
for path, func in [('router_baserow.py', 'get_table_data'), ('router_links.py', 'search_link_options'),
                   ('router_links.py', 'search_row_options'), ('router_links.py', 'link_children'),
                   ('router_links.py', 'link_children_count'), ('router_aggregate.py', 'aggregate_table'),
                   ('router_aggregate.py', 'tab_counts'),   # T2252
                   ('router_chart.py', '_chart_aggregate'), ('router_pivot.py', '_pivot_aggregate'),
                   ('router_stat.py', 'get_stat'), ('router_stat.py', 'get_stat_multi'),
                   ('router_audit.py', 'get_record_history'), ('router_audit.py', 'get_tables_activity'),
                   ('router_comments.py', '_require_comment_row'),   # T2371: the one gate every comment route calls
                   ]:
    ok(f'{path}:{func} gates on reachability',
       True in (calls_in(path, 'require_table_reachable', func), calls_in(path, 'require_table_read', func)))
ok('row_access.py:require_table_read gates on reachability',   # T2443
   calls_in('row_access.py', 'require_table_reachable', 'require_table_read') is True)
# T2371: one call asks for the table AND the row (row_access -> _require_table_reach)
ok('router_rawdata_convert.py:lookup_link_target_rows gates on reachability and the row',
   calls_in('router_rawdata_convert.py', 'require_row_access', 'lookup_link_target_rows') is True
   and calls_in('row_access.py', '_require_table_reach', 'require_row_access') is True
   and '_tr.require_table_reachable(current, tid)' in open(os.path.join(ROOT, 'backend', 'baserow_rows_common.py')).read())
# T2371: the comment routes ask through _require_comment_row (tenant, reach,
# row boundary) -- all six, including edit / resolve / delete, which asked nothing.
for func in ('list_comments', 'add_comment', 'edit_comment', 'resolve_comment', 'delete_comment', 'stream'):
    ok(f'router_comments.py:{func} gates on reachability and the row',
       calls_in('router_comments.py', '_require_comment_row', func) is True)
src = open(os.path.join(ROOT, 'backend', 'router_search.py')).read()
ok('global search skips unreachable tables', "if _reach is not None and int(entry['table_id']) not in _reach:" in src)
schema_src = open(os.path.join(ROOT, 'backend', 'router_baserow_schema.py')).read()
ok('T2229: the table list a personal token gets is cut to its reachable set',
   'tables = [t for t in tables if int(t["id"]) in _reach]' in schema_src
   and '_reach = reachable_tables(current)' in schema_src)
perm = open(os.path.join(ROOT, 'backend', 'permissions.py')).read()
ok('is_widget_accessible applies the sidebar gate', 'if nav_page_blocked(current, page_id):\n        return False' in perm)

# T2168: a section link dropdown may name OTHER tables it filters (alsoTables).
# That mapping must not make a table reachable: its key is `table`, and only the
# keys in _TABLE_KEYS count. A `tableId` there WOULD count -- which is why the
# page save refuses that spelling (pageconfig_schema._also_tables_errors).
from backend import table_reach as _tr_mod   # noqa: E402
_hdr = {'filterTableId': 10, 'userDropdowns': [{'id': 'd', 'fieldId': 'field_1', 'linkRowTableId': 20,
        'alsoTables': [{'table': '77', 'fieldId': 'field_9'}]}]}
_got = set(); _tr_mod._ids_in(_hdr, _got)
ok('T2168/T2692: neither the dropdown nor alsoTables adds a table to the reach (10 only)', _got == {10}, _got)
_got = set(); _tr_mod._ids_in({'alsoTables': [{'tableId': '77'}]}, _got)
ok('T2168 control: the refused spelling `tableId` would have counted', _got == {77}, _got)

print(f"\n{PASS} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
