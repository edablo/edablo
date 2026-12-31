# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1953: which tables a non-owner may read at all -- the REACHABLE set.

THE AUDIT (northwind, 2026-10-20). Every row-read endpoint answered 200 to any
logged-in role for any table: is_widget_accessible returns True when the
request names no page/widget, and when it does name one it never looked at the
sidebar gates. So Produkcja read 1272 Rozliczenia, 869 Rozliczenia pracownika
(amounts), 865/866 Offers (prices) and payroll-like tables with a bare
GET /data, and an owner-only page id (Prv, Offers) unlocked them too. Only
roleAccess-blocked fields were stripped.

THE MODEL (the maintainer's decision, 2026-10-20): not a per-request context check, but
a per-ROLE-SET answer the server computes itself, so a request cannot widen it
by what it sends:

  reachable = tables shown by widgets on the pages OF THIS ROLE SET'S MENU
              (sidebar section + entry gates: visibleTo / ownerOnly -- `hidden`
              is presentational; plus the page VIEW, SECTION and WIDGET
              allowlists). A page ABSENT from the sidebar contributes nothing
              -- T2147, see "FAIL CLOSED" below.
            + tables shown inside the record layouts of those tables
              (section header allowlists honoured)
            + ONE hop through every link field of those tables the role may
              see (field_meta.roleAccess) -- so a linked-record chip, a picker
              and a linked card keep working.

A table outside the set is refused for a non-owner. Owner and a designer who
is not previewing a role (they build the pages that define the set) are
unrestricted. A personal API token is NOT (T2229): it is judged by the roles of
the person it belongs to, so a worker's token reaches what that worker's menu
reaches -- the team connector sees what the panel shows them. An owner in
View-As is judged as the previewed roles (gate_roles, T1857), which is what
makes this testable without a second login.

Rows inside a reachable table are still narrowed by the row boundary
(row_scope) and fields by roleAccess, exactly as before -- this adds a gate in
front of them, it does not replace them.

FAIL CLOSED (T2147, audit 2026-11-04, S-18). Two ways this gate used to open:

  * full_config.json present but UNREADABLE (a partial write, a half-finished
    restore, a hand edit). _load answered None, blocked_pages(roles, None) is
    the empty set, and every owner-only / visibleTo page handed its tables to
    every role. row_scope and table_access refuse (503) on the same condition;
    this one read it as "nothing is restricted". Now: the last good read is
    reused when there is one (stale beats open), otherwise 503.
  * a page config with NO sidebar entry contributed its tables ("absent pages
    are not listed" as blocked). A non-designer cannot open such a page -- the
    client answers "This page doesn't exist" -- so nothing on it is something
    their role can see, while DOCS and widget_scope (T2144) already said so.
    Measured on production configs 2026-11-06 before the change: northwind 41 page
    files, all 41 on the menu -> reach unchanged for every role slot; sandbox
    85 files, 75 off the menu -> base 20 -> 8 tables (the x_t#### test pages).
    A tenant with no sidebar file has no menu, hence no reachable page.
"""
import json
import os
import threading

from fastapi import HTTPException

from .observability.swallow import swallow
from .observability.swallow import swallowed
from .permissions_common import (gate_roles, effective_roles, can_design, can_access_widget,
                                 _widget_perms, _iter_widgets_any, FieldMetaUnreadable,
                                 refuse_unreadable, gate_namespace)
from .tenant_paths import page_configs_dir, sidebar_config_dir, record_layouts_dir, NS_LIVE
from .scoped_cache import ScopedTTLCache, clear_named

_TABLE_KEYS = ('tableId', 'linkRowTableId', 'filterTableId', 'linkTableId')
_TTL = 30.0
# T2432: bounded, locked, snapshot-aware (ScopedTTLCache), and emptied the
# moment an access-shaping config is written (invalidate_access_caches) --
# a revoked page/table used to keep answering for up to 30 s.
_cache = ScopedTTLCache("table_reach", _TTL, maxsize=2000)


def invalidate_access_caches():
    """Forget every cached reach/boundary answer. Called after a write to page
    configs, the sidebar, record layouts, table access, and after Publish."""
    _cache.clear()
    from . import widget_scope   # noqa: PLC0415 -- import cycle otherwise
    widget_scope._cache.clear()
    # T2494: the Auto-run list of AI Extract is read from the same pages. A file
    # uploaded within 45 s of publishing Auto-run was not read at all.
    clear_named('ai_fill_view_specs')
    clear_named('card scope')


def unrestricted(current):
    """Owner, or a designer viewing as themselves.

    T2229: a personal API token is NOT exempt any more. A token is the person's
    role with another transport (the maintainer 2026-11-05, widget_scope.role_unrestricted
    already says so): the team connector (edablo-team, one token per worker)
    must reach exactly the tables the worker's menu reaches, like the in-panel
    assistant. The owner's own token stays unrestricted through 'owner' below,
    a designer's through can_design (a token session has view_as=None)."""
    roles = gate_roles(current)
    if 'owner' in roles:
        return True
    return bool(can_design(current)) and roles == effective_roles(current)


_BUTTON_KEYS = ('buttons', 'recordButtons')


def _level_chain(chain, parent, out, current):
    """T2692: the levels of a tree list, top down. A level is reached through a
    link field of the level above it, so the walk ends at the first one the role
    may not see -- nothing below it is ever shown."""
    from .permissions_fields import field_role_blocked_cols
    for level in chain:
        if not isinstance(level, dict):
            continue
        link = str(level.get('linkFieldId') or '')
        if link and parent is not None and (link if link.startswith('field_') else 'field_' + link) in \
                field_role_blocked_cols(parent, gate_roles(current), (current or {}).get('tenant_id')):
            return
        _ids_in(level, out, current, parent)
        parent = level.get('tableId')


def _ids_in(obj, out, current=None, host=None):
    """Every table id a widget/layout config names, under the keys the panel
    writes (measured on northwind: tableId, linkRowTableId, filterTableId).
    T2444: with `current`, a button that caller may not press names nothing."""
    if isinstance(obj, dict):
        shared = obj.get('shared') if isinstance(obj.get('shared'), dict) else {}
        host = obj.get('tableId') or shared.get('tableId') or host     # whose link fields a tree starts from
        for k, v in obj.items():
            if current is not None and k == 'chain' and isinstance(v, list) and any(
                    isinstance(x, dict) and x.get('linkFieldId') for x in v):
                _level_chain(v, host, out, current)
            elif k == 'userDropdowns' and isinstance(v, list):
                # T2692: a dropdown offers the values of a link field. The field
                # itself leads to its table (the one hop, if the role sees it);
                # the dropdown opens nothing of its own.
                _ids_in([{n: x for n, x in d.items() if n != 'linkRowTableId'} for d in v
                         if isinstance(d, dict)], out, current, host)
            elif current is not None and k in _BUTTON_KEYS and isinstance(v, list):
                from .permissions import button_pressable   # call time: permissions imports this module
                _ids_in([b for b in v if button_pressable(b, current)], out, current, host)
            elif k in _TABLE_KEYS:
                try:
                    out.add(int(v))
                except (TypeError, ValueError):
                    pass
            elif isinstance(v, (dict, list)):
                _ids_in(v, out, current, host)
    elif isinstance(obj, list):
        for v in obj:
            _ids_in(v, out, current, host)


def _load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        swallow('table_reach._load', path=path)   # a broken file reaches nothing
        return None                              # deny-ok: the page or card adds no table to the reach


class TableReachUnreadable(FieldMetaUnreadable):
    """full_config.json EXISTS but could not be read. A subclass of
    FieldMetaUnreadable for the reason table_access gives: a gate that already
    refuses on an unreadable overlay refuses on this one too."""


# tenant_id -> (mtime, full_config dict)
_SIDEBAR = {}


def sidebar_config(tenant_id, ns=NS_LIVE):
    """The sidebar (full_config.json) of a tenant -- LIVE unless `ns` says
    otherwise (T2232: gate_namespace); None when the file is ABSENT. mtime
    cache, so a save applies on the next request.

    Present but unreadable: the last good read when there is one (stale beats
    open), otherwise TableReachUnreadable. NEVER None -- None means "this
    tenant has no menu", and the callers act on it."""
    path = os.path.join(sidebar_config_dir(tenant_id, ns), 'full_config.json')
    skey = tenant_id if ns == NS_LIVE else (tenant_id, ns)
    try:
        mtime = os.path.getmtime(path)
    except FileNotFoundError:
        _SIDEBAR.pop(skey, None)
        return None
    except OSError:
        mtime = -1               # T2444: there, but not even stat() works -- the open below refuses
    hit = _SIDEBAR.get(skey)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, encoding='utf-8') as f:
            full = json.load(f)
        if not isinstance(full, dict):
            raise ValueError('full_config.json is not an object')
    except (OSError, ValueError) as exc:
        if hit:
            return swallowed('table_reach.sidebar_stale', hit[1],
                             tenant_id=str(tenant_id), error=type(exc).__name__)
        swallow('table_reach.sidebar_unreadable', tenant_id=str(tenant_id), error=type(exc).__name__)
        raise TableReachUnreadable(
            'full_config.json for tenant %r exists but could not be read (%s)'
            % (tenant_id, type(exc).__name__)) from exc
    _SIDEBAR[skey] = (mtime, full)
    return full


def _sidebar_or_503(tenant_id, ns=NS_LIVE):
    """sidebar_config for a GATE: an unreadable menu refuses the request (503,
    T1422) instead of reaching the caller as "no page is restricted"."""
    try:
        return sidebar_config(tenant_id, ns)
    except TableReachUnreadable:
        refuse_unreadable('table_reach.sidebar', tenant_id=str(tenant_id))


def menu_page_ids(full):
    """Page ids the sidebar links to, in menu order, each once."""
    order = []
    for sec in (full or {}).get('sections') or []:
        for sub in (sec.get('subs') or []) if isinstance(sec, dict) else []:
            if isinstance(sub, dict):
                order.append(_page_id_of(sub))
    return list(dict.fromkeys(order))


def _page_id_of(sub):
    u = sub.get('url') or (f"/{sub.get('id')}" if sub.get('id') else '')
    if u.startswith('/panel'):
        u = u[6:] or '/'
    return _clean_page_id(u.lstrip('/').replace('/', '-')) or 'home'


def _clean_page_id(page_id):
    """The characters a page file name keeps (permissions_common._page_path,
    router_pageconfig._safe_page_id): a gate compares what will be opened."""
    return ''.join(c for c in str(page_id) if c.isalnum() or c in '-_')


def blocked_pages(roles, full):
    """Page ids present in the sidebar whose EVERY entry the role set fails
    (section and entry visibleTo / ownerOnly). A page absent from the sidebar
    is not LISTED here -- which is not "allowed": the reachable set is built
    from menu_page_ids, so an absent page never enters it (T2147)."""
    seen, ok = set(), set()
    for sec in (full or {}).get('sections') or []:
        if not isinstance(sec, dict):
            continue
        sec_ok = can_access_widget(roles, {'visibleTo': sec.get('visibleTo'), 'ownerOnly': bool(sec.get('ownerOnly'))})
        for sub in sec.get('subs') or []:
            if not isinstance(sub, dict):
                continue
            pid = _page_id_of(sub)
            seen.add(pid)
            if sec_ok and can_access_widget(roles, {'visibleTo': sub.get('visibleTo'), 'ownerOnly': bool(sub.get('ownerOnly'))}):
                ok.add(pid)
    return seen - ok


def _own_role_list(cfg):
    """The role lists a page carries ITSELF: a top-level visibleTo or one per view.
    -> [] when it names none (then nobody but owner/designer may read it unlinked)."""
    lists = []
    if isinstance(cfg, dict):
        if isinstance(cfg.get('visibleTo'), list) and cfg['visibleTo']:
            lists.append(cfg['visibleTo'])
        for v in cfg.get('views') or []:
            if isinstance(v, dict):
                vt = v.get('visibleTo') if isinstance(v.get('visibleTo'), list) else v.get('roles')
                if isinstance(vt, list) and vt:
                    lists.append(vt)
    return lists


def _unlinked_page_blocked(current, page_id, roles):
    """T2426 p.1 (the maintainer's decision 2026-12-17): a page with NO menu entry is readable
    only by owner and designer -- unless the page carries its own role list, which
    then decides. A page that exists in no namespace is not "unlinked", it is
    missing: the old answer (not blocked, the reader gets the empty default) stays.
    Built-in pages (home, default) are synthesised and never blocked."""
    from .tenant_paths import BUILTIN_PAGE_LABELS
    from .permissions_common import _load_page_config
    if page_id in BUILTIN_PAGE_LABELS:
        return False
    tenant = (current or {}).get('tenant_id')
    cfg = _load_page_config(page_id, tenant, gate_namespace(current))
    if cfg is None:
        return False
    lists = _own_role_list(cfg)
    if not lists:
        return True
    return not any(can_access_widget(roles, {'visibleTo': lst}) for lst in lists)


def nav_page_blocked(current, page_id, unlinked_blocks=True):
    """True when a non-unrestricted caller names a page the sidebar shuts them
    out of. Used by is_widget_accessible, so an owner-only page id no longer
    unlocks a data read.

    `unlinked_blocks` (T2426 p.1) -- a page that hangs off no menu entry is shut
    too, see _unlinked_page_blocked. T2455 (R2-09): ON by default, for the widget
    gates as well as for the read of the page itself. It used to be off for
    is_widget_accessible ("the reachable set already shuts the data"), and that
    was true only of a table NO menu page shows: for a table the role does reach,
    a widget left behind on an unlinked page answered with ITS switches and ITS
    column rules -- Delete, Import, Export and hidden columns of the real page
    were one page id away. A sentinel page id still means "no page": a page that
    exists in no namespace is not unlinked, it is missing."""
    if not page_id or unrestricted(current):
        return False
    full = _sidebar_or_503((current or {}).get('tenant_id'), gate_namespace(current))   # T2147: unreadable -> 503, not "not blocked"; T2232: draft in View-As
    roles = gate_roles(current)
    pid = _clean_page_id(page_id) or str(page_id)
    if pid in blocked_pages(roles, full):
        return True
    if unlinked_blocks and pid not in set(menu_page_ids(full)):
        return _unlinked_page_blocked(current, pid, roles)
    return False


def _page_tables(cfg, roles, out, current=None):
    for view in (cfg.get('views') or []):
        if not isinstance(view, dict):
            continue
        vt = view.get('visibleTo') if isinstance(view.get('visibleTo'), list) else view.get('roles')
        if not can_access_widget(roles, {'visibleTo': vt if isinstance(vt, list) else None, 'ownerOnly': bool(view.get('ownerOnly'))}):
            continue
        parts = view.get('sections') if isinstance(view.get('sections'), list) else None
        probes = ([{'_v': cfg.get('_v'), 'views': [{'sections': [s]}]} for s in parts
                   if isinstance(s, dict) and can_access_widget(roles, s.get('header') or {})]
                  if parts is not None else [{'_v': cfg.get('_v'), 'views': [view]}])
        for probe in probes:
            for w in _iter_widgets_any(probe):
                if isinstance(w, dict) and can_access_widget(roles, _widget_perms(w)):
                    _ids_in(w, out, current)


def _layout_tables(env, host, current, out):
    """Tables the record card of table `host` shows THIS caller. T2444: judged on
    the card as it is delivered to them (strip_record_layouts_for_role, as
    card_scope does) -- an owner-only list on a card used to make its table
    readable for everyone who could open the card."""
    from .recordlayout_perms import strip_record_layouts_for_role
    from .recordlayout_schema import normalize_record_layouts
    if not isinstance(env, dict):
        return
    try:
        env = strip_record_layouts_for_role(normalize_record_layouts(env, host), current)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        swallow('table_reach._layout_tables', table_id=str(host), error=type(exc).__name__)
        return                       # deny-ok: a card nobody can read reaches nothing
    for lay in env.get('layouts') or []:
        if not isinstance(lay, dict):
            continue
        for zone in (lay.get('headerWidgets'), lay.get('widgets')):
            _ids_in(_shown_on_card(zone, host, current), out, current, host)
        for s in lay.get('sections') or []:
            body = s.get('body') if isinstance(s, dict) else None
            if isinstance(body, dict) and 'widgets' in body:
                body = dict(body, widgets=_shown_on_card(body['widgets'], host, current))
            _ids_in(body, out, current, host)


def _shown_on_card(zone, host, current):
    """T2692: `zone` without the widgets built on a field of `host` that is hidden
    from the role -- the card does not show them (card_scope asks the same)."""
    from .permissions_fields import field_role_blocked_cols
    pairs = list(zone.items()) if isinstance(zone, dict) else list(enumerate(zone or []))
    fields = {}
    for key, w in pairs:
        cfg = w.get('config') if isinstance(w, dict) else None
        fid = str((cfg or {}).get('fieldId') or '') if isinstance(cfg, dict) else ''
        if fid:
            fields[key] = fid if fid.startswith('field_') else 'field_' + fid
    if not fields:
        return zone
    blocked = field_role_blocked_cols(host, gate_roles(current), (current or {}).get('tenant_id'))
    kept = [(k, w) for k, w in pairs if fields.get(k) not in blocked]
    return dict(kept) if isinstance(zone, dict) else [w for _k, w in kept]


def _link_hop(base, roles, tenant_id):
    """Targets of every link field of `base` the role set may see."""
    from .permissions_fields import field_role_blocked_cols
    from .schema_lookup import field_catalog, link_meta_many
    from .pg import pg_connect
    out = set()
    # T2269: the blocked sets FIRST, with no connection held. field_role_blocked_cols
    # opens connections of its own on a cold cache (_dependency_graph, the
    # table-access catalogue), and calling it inside the loop below held this
    # request's connection while it took a second one -- two pool slots per
    # request. 2026-11-22 11:15 UTC on beta: a record page fired ~25 parallel
    # reads, each computed this walk cold, and the pool (20) ran dry (#334, #335).
    blocked_by_tid = {tid: field_role_blocked_cols(tid, roles, tenant_id) for tid in base}
    conn = pg_connect()
    try:
        cur = conn.cursor()
        for tid in base:
            blocked = blocked_by_tid[tid]
            fids = [fid for fid, _n, model in field_catalog(cur, tid)
                    if model == 'linkrowfield' and f'field_{fid}' not in blocked]
            for meta in link_meta_many(cur, fids).values():
                if meta and meta[0] is not None:
                    out.add(int(meta[0]))
    finally:
        conn.close()
    return out


def _key(current):
    # T2232: the namespace too -- a View-As read of the draft and a live read of
    # the same role set reach different tables.
    return ((current or {}).get('tenant_id'), frozenset(gate_roles(current)), gate_namespace(current))


def _base_tables(current):
    """Pages + their record layouts. Files only -- no database."""
    key = ('base',) + _key(current)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    tenant_id, roles = (current or {}).get('tenant_id'), gate_roles(current)
    ns = gate_namespace(current)          # T2232: the draft in View-As, live otherwise
    full = _sidebar_or_503(tenant_id, ns)     # T2147: unreadable -> 503
    shut = blocked_pages(roles, full)
    base = set()
    pdir = page_configs_dir(tenant_id, ns)
    # T2147: the pages of the MENU, not every file in the directory. A page no
    # sidebar entry links to cannot be opened by a non-designer, so it shows
    # them nothing -- and it used to hand them its tables.
    for pid in menu_page_ids(full):
        if pid in shut:
            continue
        cfg = _load(os.path.join(pdir, pid + '.json'))
        if isinstance(cfg, dict):
            _page_tables(cfg, roles, base, current)
    ldir = record_layouts_dir(tenant_id, ns)
    for tid in list(base):
        _layout_tables(_load(os.path.join(ldir, f'{tid}.json')), tid, current, base)
    _cache.put(key, base)
    return base


def _hop_tables(current, base):
    """One hop through the role-visible link fields of `base` (needs the DB),
    computed only when a table is not already reached by a page or a card."""
    key = ('hop',) + _key(current)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    # T2269: single-flight per key. Without it N parallel requests that find the
    # cache cold each run the walk (one pool connection apiece, for the whole
    # walk), which is exactly the burst a page opening ~25 widgets produces. The
    # first computes; the rest wait on its lock and read what it stored.
    with _hop_lock(key):
        hit = _cache.get(key)
        if hit is not None:
            return hit
        hop = _link_hop(base, gate_roles(current), (current or {}).get('tenant_id'))
        _cache.put(key, hop)
        return hop


_HOP_LOCKS = {}
_HOP_LOCKS_GUARD = threading.Lock()


def _hop_lock(key):
    """One lock per cache key (tenant, role set, namespace) -- a small, bounded set."""
    with _HOP_LOCKS_GUARD:
        lk = _HOP_LOCKS.get(key)
        if lk is None:
            lk = _HOP_LOCKS[key] = threading.Lock()
        return lk


def hidden_for(current):
    """T2139: tables the caller's role set is shut out of by the TABLE-level
    setting (table_access.json). Owner (and an owner not in View-As) -> empty.
    Judged by gate_roles, so an owner previewing a role sees what it sees."""
    from .table_access import hidden_tables
    roles = gate_roles(current)
    if 'owner' in roles:
        return set()
    return hidden_tables(roles, (current or {}).get('tenant_id'))


def reachable_tables(current):
    """Set of table ids the caller may read, or None for unrestricted.

    T2139: a table hidden by the table-level setting is never in the set, and
    the one-hop link walk does not pass through it either (its links are
    blocked fields, see permissions_fields). A designer viewing as themselves
    stays None here -- callers read None as "every table" -- and is held back
    by require_table_reachable and the field gate instead."""
    if unrestricted(current):
        return None
    base = _base_tables(current)
    hidden = hidden_for(current)
    return (base | _hop_tables(current, base)) - hidden


def require_table_reachable(current, table_id):
    """403 for a non-owner reading a table no visible page/card leads to, or a
    table the table-level setting hides from their roles (T2139)."""
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        if unrestricted(current):
            return   # unchanged: an unrestricted caller was never parsed here
        raise HTTPException(status_code=404, detail="Table not found")
    if tid in hidden_for(current):
        raise HTTPException(status_code=403, detail="This table is not available for your role")
    if unrestricted(current):
        return
    base = _base_tables(current)
    if tid in base or tid in _hop_tables(current, base):
        return
    raise HTTPException(status_code=403, detail="This table is not available for your role")
