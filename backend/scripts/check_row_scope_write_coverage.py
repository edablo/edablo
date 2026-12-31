#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1757 -- every write endpoint that ADDRESSES AN EXISTING ROW must ask the row
boundary first.

WHY A GATE AND NOT A CODE REVIEW. T1744 put the boundary on every READ, and the
write side did not know it existed: a row id is not a secret (pagination, a link,
an export taken before the rule, an error message all hand one out), so a PATCH or
a DELETE naming one reached straight past the rule that hides it. Closing that is
seven call sites today. The eighth -- the endpoint somebody adds next month -- is
the one this file exists for, because nothing about writing a new handler reminds
you that a row id needs permission to be MENTIONED.

WHAT COUNTS AS ADDRESSING A ROW, measured rather than guessed:
  * a path/handler parameter named `row_id`, or
  * a body that reads `ids` or `items` (the bulk shapes this router uses).
Both are matched on the AST, not on text, so a comment mentioning row_id does not
satisfy the gate and a renamed helper does not silently pass it.

⚠ WHAT THIS GATE CANNOT DO, said because a gate that oversells itself is worse
than none. It proves the CALL is there, not that it is EARLY enough, not that the
id list it is handed is the complete one, and not that some other module reaches a
row behind this router's back (`upsert.py` does exactly that -- it matches on a
KEY and never names an id, which is why it is tracked as a hole in
check_row_scope_coverage.py rather than caught here). A call in the wrong place
passes this and fails the behavioural test beside it; both exist for that reason.

T2371: two passes.
  1. TARGETS -- row writes, link routes, comment routes: the helper must be named
     in the handler itself, and the row writes also ask the TABLE boundary.
  2. EVERY OTHER backend module with routes, found by walking the directory, not
     by a list. A list was the whole hole twice: the gate stood green next to
     router_links.py, and then next to an AI fill that read any row of any table
     by id. A new router is scanned the day it appears. Here the helper may sit
     in a function of the SAME file the handler calls (one route often wraps
     another); a route that is safe for another reason says so in EXEMPT.

Exit: 0 = every row-addressing endpoint calls the helper, 1 = one does not,
2 = the gate could not read a router (a refusal, never "clean").
"""
import ast
import glob
import os
import sys

HELPER = '_require_rows_in_scope'

# T2371: ONE FILE WAS THE WHOLE GATE, and the hole was next door. The link routes
# (router_links.py) PATCH a row named in the URL and echo it back; the comment
# routes (router_comments.py) read and write the thread of a row. Neither file
# was scanned, so neither was ever asked -- measured on the sandbox 2026-12-14:
# a role with a row rule linked, unlinked and commented on rows the rule hides.
#
# Per file:
#   row    -- helper names, one of which every ROW-ADDRESSING endpoint must
#             reference (the row boundary);
#   table  -- helper names, one of which EVERY endpoint of the file must
#             reference (the table boundary: a way to the table for the role).
#             None = not asked of this file.
#   every  -- True: every endpoint of the file addresses a row, whatever its
#             arguments are called (a comment id IS a row address, one lookup away).
TARGETS = {
    'backend/router_baserow_write.py': {
        'row': {HELPER},
        'table': {'_require_table_reach', '_require_write_table'},
        'every': False,
    },
    'backend/router_links.py': {
        'row': {HELPER, '_parent_scope'},
        'table': None,       # reads here call require_table_reachable; check_row_scope_coverage owns the read side
        'every': False,
    },
    'backend/router_comments.py': {
        'row': {'_require_comment_row'},
        'table': None,       # _require_comment_row asks the table first
        'every': True,
    },
    'backend/router_comment_send.py': {   # T2585: the two routes of a personal token
        'row': {'_require_comment_row'},
        'table': None,       # as above
        'every': True,
    },
}
TARGET = 'backend/router_baserow_write.py'   # kept: the first file, named in messages and tests

# An endpoint may be exempt only WITH A REASON, and the reason has to say why the
# row it touches needs no boundary. Keyed (file, endpoint).
_VIA_READ = ('reads the row through get_table_data / get_table_record -- the scoped read '
             '(table reach + row rule), so a hidden row is not found')
EXEMPT = {
    ('backend/router_baserow.py', 'GET /api/baserow/tables/{table_id}/data'):
        'IS the scoped read: require_table_reachable + _scoped_where_or_422 on every query',
    ('backend/router_baserow.py', 'GET /api/baserow/tables/{table_id}/data/{row_id}'): _VIA_READ,
    ('backend/router_baserow.py', 'GET /api/baserow/tables/{table_id}/ancestors'): _VIA_READ,
    ('backend/router_timeline.py', 'POST /api/baserow/tables/{table_id}/timeline-shift'):
        _VIA_READ + '; only rows of that read are written, all through row_batch, put back through update_row_core',
    ('backend/router_pdf.py', 'POST /api/pdf/record'): _VIA_READ,
    ('backend/router_actions.py', 'POST /api/actions/run'):
        _VIA_READ + '; what the server writes itself for a button (T2700) asks reach and row rule for every record '
        'first, in button_press.seen; delete and the older set-values are run by the client over the row routes',
    ('backend/native_button.py', 'POST /api/actions/press-field'):
        _VIA_READ + ', then edit of the table and of the field for the role (_may_press); the actions run in Baserow (T2733)',
    ('backend/router_trash_api.py', 'POST /api/trash/restore'):
        'owner or designer, or the person whose OWN delete is undone within 24 h; the table reach, the delete '
        'right and the row rule are asked of the trashed row BEFORE the restore (deleted_rows.judge, T2412, T2462, T2629)',
    ('backend/router_trash_api.py', 'POST /api/trash/restore-rows'):
        'the same rule for several rows at once (deleted_rows.judge, T2629): only a row that passes it is restored',
    ('backend/router_automation_keys.py', 'POST /api/automation/public-links'):
        'an automation key, not a person: it has no role and no row rule (T852)',
    ('backend/router_public_form.py', 'GET /api/public-form/{token}'):
        'the row is pinned in the stored link, judged when the link was made (T2370)',
}

# `row_id` that is not a data row at all, or a surface only the owner opens (the
# owner is never row-scoped). Route by route, not file by file: a new route in
# one of these files must still be looked at.
for _why, _rel, _eps in (
        ("the account row of the invited person, taken from the invite token", 'backend/router_auth.py',
         ('POST /invite/{token}',)),
        ("the account row of a customer's owner; EDABLO owner only", 'backend/router_customers.py',
         ('POST /api/customers/send-reset',)),
        ("an account row in the workspace's users table; owner only", 'backend/router_provision.py',
         ('GET /users', 'PATCH /user/role', 'PATCH /user/capabilities', 'PATCH /user/email',
          'PATCH /user/active', 'PATCH /user/name', 'POST /user/avatar', 'DELETE /user/avatar',
          'POST /user/new-invite', 'POST /user/2fa-reset', 'DELETE /user')),
        ("a row of the token registry; owner only", 'backend/router_tokens.py',
         ('PATCH /api/tokens/{row_id}/permissions', 'GET /api/tokens/{row_id}/reveal',
          'DELETE /api/tokens/{row_id}', 'POST /api/tokens/{row_id}/regenerate')),
        ("Recovery is owner only, and the owner is never row-scoped", 'backend/router_recovery.py',
         ('POST /restore-rows', 'POST /sandbox/edit', 'POST /sandbox/delete-rows'))):
    EXEMPT.update({(_rel, _ep): _why for _ep in _eps})

_ROW_ARGS = ('row_id', 'row_ids')
# Pass 2. Wider than pass 1 (any dict, any request model, the host record of a
# tile); `ids` / `items` / `rows` stay out -- outside the row routers they name
# other things far more often than rows.
_ANY_ROW_KEYS = {'row_id', 'row_ids', 'rowId', 'rowIds', 'hostRow', 'host_row', 'recordId', 'record_id'}
_ANY_HELPERS = {HELPER, 'require_row_access', 'require_host_row', 'require_fill_access',
                'require_parent_row'}   # T2439 p.2: record-form parentCtx.rowId (reach + row scope)
_HTTP = {'get', 'post', 'put', 'patch', 'delete', 'api_route', 'websocket'}
_ROW_BODY_KEYS = ('ids', 'items', 'rowId', 'rowIds')


def _root():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(here))


def _is_endpoint(node):
    for d in getattr(node, 'decorator_list', []):
        f = d.func if isinstance(d, ast.Call) else d
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == 'router':
            if isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant):
                return f'{f.attr.upper()} {d.args[0].value}'
            return f'{f.attr.upper()} ?'
    return None


def _addresses_row(fn):
    """True when this handler names an existing row: a `row_id` / `row_ids`
    argument, or a body read of `ids` / `items` / `rowId` / `rowIds`."""
    args = [a.arg for a in fn.args.args] + [a.arg for a in fn.args.kwonlyargs]
    for a in _ROW_ARGS:
        if a in args:
            return f'{a} argument'
    for n in ast.walk(fn):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == 'get' and n.args and isinstance(n.args[0], ast.Constant)
                and n.args[0].value in _ROW_BODY_KEYS
                and isinstance(n.func.value, ast.Name) and n.func.value.id == 'body'):
            return f'body.get("{n.args[0].value}")'
    return None


def _names(fn):
    """Every bare name the handler REFERENCES (calls it, or hands it to
    run_in_threadpool -- the async stream does the latter). AST, so a comment
    or a string mentioning the helper does not count."""
    return {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}


def _route_of(node):
    """'POST /path' for a handler on ANY router/app object, else None."""
    for d in getattr(node, 'decorator_list', []):
        if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in _HTTP
                and isinstance(d.func.value, ast.Name) and d.args and isinstance(d.args[0], ast.Constant)):
            return f'{d.func.attr.upper()} {d.args[0].value}'
    return None


def _row_evidence(fn, models):
    """How this function takes a row id from the request, or None."""
    for a in fn.args.args + fn.args.kwonlyargs:
        if a.arg in _ANY_ROW_KEYS:
            return f'{a.arg} argument'
        for n in ast.walk(a.annotation) if a.annotation else ():
            if isinstance(n, ast.Name) and n.id in models:
                return f'{n.id}.{models[n.id]}'
    for n in ast.walk(fn):
        key = None
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'get' and n.args:
            key = n.args[0]
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load):
            key = n.slice
        if isinstance(key, ast.Constant) and key.value in _ANY_ROW_KEYS:
            return f'reads "{key.value}"'
    return None


def scan_rest(root):
    """Pass 2 -> (checked, missing, unreadable, stale). `stale` = EXEMPT entries
    no scanned route answers to: an exemption outlives its route silently."""
    checked, missing, unreadable, used = 0, [], [], set()
    for path in sorted(glob.glob(os.path.join(root, 'backend', '*.py'))):
        rel = 'backend/' + os.path.basename(path)
        if rel in TARGETS:
            continue
        try:
            with open(path, encoding='utf-8') as f:
                tree = ast.parse(f.read(), filename=rel)
        except Exception as exc:
            unreadable.append((rel, f'{type(exc).__name__}: {exc}'))
            continue
        funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        models = {}
        for c in tree.body:
            if isinstance(c, ast.ClassDef):
                for s in c.body:
                    if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.target.id in _ANY_ROW_KEYS:
                        models[c.name] = s.target.id
        for fn in funcs.values():
            ep = _route_of(fn)
            if not ep:
                continue
            group, todo = {}, [fn]          # the handler + same-file functions it reaches
            while todo:
                cur = todo.pop()
                if cur.name in group:
                    continue
                group[cur.name] = cur
                todo += [funcs[x] for x in _names(cur) if x in funcs]
            # T2700: a handler that hands its whole body to a function of this file takes what that one reads
            split = [funcs[n.func.id] for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                     and n.func.id in funcs and any(isinstance(a, ast.Name) and a.id == 'body' for a in n.args)]
            why = next(filter(None, (_row_evidence(g, models) for g in [fn, *split])), None)
            if not why:
                continue
            if (rel, ep) in EXEMPT:
                used.add((rel, ep))
                continue
            checked += 1
            if not any(_names(g) & _ANY_HELPERS for g in group.values()):
                missing.append((rel, ep, why, sorted(_ANY_HELPERS)))
    return checked, missing, unreadable, sorted(set(EXEMPT) - used)


def scan(root, targets=None):
    """-> (checked, missing, unreadable). `missing` = [(file, endpoint, why, need)]."""
    checked, missing, unreadable = 0, [], []
    for rel, spec in (targets or TARGETS).items():
        try:
            with open(os.path.join(root, rel), encoding='utf-8') as f:
                tree = ast.parse(f.read(), filename=rel)
        except Exception as exc:
            unreadable.append((rel, f'{type(exc).__name__}: {exc}'))
            continue
        found_here = 0
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            ep = _is_endpoint(node)
            if not ep:
                continue
            if (rel, ep) in EXEMPT:
                continue
            names = _names(node)
            if spec.get('table') and not (names & spec['table']):
                missing.append((rel, ep, 'writes to the table in its URL', sorted(spec['table'])))
            why = 'every endpoint of this file addresses a row' if spec.get('every') else _addresses_row(node)
            if not why:
                continue
            checked += 1
            found_here += 1
            if not (names & spec['row']):
                missing.append((rel, ep, why, sorted(spec['row'])))
        if found_here == 0:
            unreadable.append((rel, 'found NO row-addressing endpoints -- the scan matched nothing, '
                                    'which means it is broken, not that the router is clean'))
    return checked, missing, unreadable


def main():
    checked, missing, unreadable = scan(_root())
    n, miss, unread, stale = scan_rest(_root())
    checked, missing, unreadable = checked + n, missing + miss, unreadable + unread
    if n == 0:
        unreadable.append(('backend/*.py', 'found NO route taking a row id -- the scan is broken'))
    if stale:
        for rel, ep in stale:
            print(f'check_row_scope_write_coverage: EXEMPT names a route that is gone or takes no row id: {rel}: {ep}')
        return 1
    if unreadable:
        for rel, why in unreadable:
            print(f'check_row_scope_write_coverage: CANNOT READ {rel}: {why}')
        print('  A gate that could not read its subject has not found zero problems in it.')
        return 2

    if missing:
        print(f'check_row_scope_write_coverage: {len(missing)} endpoint(s) reach a row or a table '
              f'without asking its boundary:')
        for rel, ep, why, need in missing:
            print(f'    {rel}: {ep}   ({why}) -- call one of: {", ".join(need)}')
        print(f'\n  Row boundary: {HELPER}(current, tid, <the ids>) before the row is read or written.')
        print('  404, not 403: the read side answers 404 for a row outside the boundary, and a')
        print('  403 here would confirm the row exists -- which turns the write endpoint into a')
        print('  probe for exactly the rows the boundary hides.')
        print('  Table boundary: _require_table_reach (an existing row) or _require_write_table (a create).')
        print('  If an endpoint genuinely needs no boundary, add it to EXEMPT with a reason')
        print('  saying why -- an exemption nobody wrote down is indistinguishable from a miss.')
        return 1

    print(f'check_row_scope_write_coverage: OK ({checked} row-addressing endpoint(s) in '
          f'all backend routers ask the boundary, {len(EXEMPT)} exempt with a reason)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
