# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_record_link.py -- T2153: the record card's deep link in THIS panel (T1940
# shape), carved out of ai_data_tools.py. Moved verbatim; ai_data_tools re-exports the
# names (tests patch dt.record_link / dt.menu_pages_for_table and clear dt._link_cache,
# which is the same dict object).
import os

from .scoped_cache import ScopedTTLCache   # T2448 p5: bounded, locked, snapshot-aware

_LINK_TTL = 30.0
_link_cache = ScopedTTLCache('ai_record_link', _LINK_TTL, maxsize=2000)   # key: (tenant, gate roles, table)
_LEGACY = object()   # record_link: "the first menu page showing the table" (unrestricted callers)

# ---------------------------------------------------------------- the record link (T1940 shape)
def _page_for_table(current, tid):
    """A page id THIS role may open that shows `tid`: a page IN THE ROLE'S MENU
    (sidebar order), a widget bound to the table directly preferred over one that
    only links to it. None when no such page exists.

    Menu pages ONLY, and the reason is the frontend, not taste (Verify T2133 pt 3,
    measured on beta as a Technician): InterfacePage derives validPages from the
    role's MENU, and a page off that menu renders "This page doesn't exist" for
    anyone who cannot design -- the designer-gated "pages not in the menu" lookup
    is the one exception, and it is not this user. The same goes for the root
    path: /r/... resolves to pageId 'home', which is valid only when the menu has
    an entry at '/'. So a page the role could technically read (T1953 counts
    unlinked pages as reachable) still yields no usable link, and the caller
    says so instead of handing out a path that opens nothing."""
    linked = None
    for pid, direct in menu_pages_for_table(current, tid):
        if direct:
            return pid
        linked = linked or pid
    return linked


def menu_pages_for_table(current, tid):
    """Yield (page id, [widgets bound to `tid` directly]) for every page of THIS
    role's menu (sidebar order, pages the nav shuts excluded) that shows `tid` --
    directly or only through a link. _page_for_table picks the link page from it;
    ai_data_write (T2135) looks among the direct widgets for one the role may add
    records through."""
    from .permissions_common import gate_roles
    from .pageconfig_schema import iter_widgets
    from .permissions import _widget_table_id
    from .tenant_paths import page_configs_dir, NS_LIVE
    from . import table_reach as tr
    tenant = (current or {}).get("tenant_id")
    roles = gate_roles(current)
    full = tr._sidebar_or_503(tenant)   # T2147: one reader of the menu; unreadable -> 503
    shut = tr.blocked_pages(roles, full)
    pdir = page_configs_dir(tenant, NS_LIVE)
    names = [n[:-5] for n in os.listdir(pdir) if n.endswith(".json")] if os.path.isdir(pdir) else []
    cands = [p for p in tr.menu_page_ids(full) if p in names and p not in shut]
    for pid in cands:
        cfg = tr._load(os.path.join(pdir, pid + ".json"))
        if not isinstance(cfg, dict):
            continue
        out = set()
        tr._page_tables(cfg, roles, out, current)
        if tid not in out:
            continue
        # The widget's table wherever its shape keeps it -- the v2 envelope's
        # shared.tableId above all (a modern table widget has NO config.tableId:
        # measured on the sandbox 2026-11-03, T2135) -- by the permission layer's
        # own reader, so this cannot drift from what the gates resolve.
        direct = [w for w in iter_widgets(cfg)
                  if isinstance(w, dict) and str(_widget_table_id(w)) == str(tid)]
        yield pid, direct


def _layout_for_table(current, tid):
    """The layout id a pasted link needs (T1940): the table's row-click pin, else
    its default layout, else the first one. None = the table has no record layout."""
    from .tenant_paths import record_layouts_dir, NS_LIVE
    from .recordlayout_schema import normalize_record_layouts, CLICK_LAYOUT_KEY
    from . import table_reach as tr
    env = tr._load(os.path.join(record_layouts_dir((current or {}).get("tenant_id"), NS_LIVE), "%d.json" % tid))
    if not isinstance(env, dict):
        return None
    cfg = normalize_record_layouts(env, tid)
    lays = [l for l in (cfg.get("layouts") or []) if isinstance(l, dict) and l.get("layoutId")]
    if not lays:
        return None
    pin = cfg.get(CLICK_LAYOUT_KEY)
    if pin and any(l["layoutId"] == pin for l in lays):
        return pin
    for l in lays:
        if l.get("default"):
            return l["layoutId"]
    return lays[0]["layoutId"]


def _link_base(current, tid):
    """(page id or '', layout id or None) for `tid`, cached briefly per user/role set."""
    from .permissions_common import gate_roles
    key = ((current or {}).get("tenant_id"), frozenset(gate_roles(current)), int(tid))
    hit = _link_cache.get(key)
    if hit is not None:
        return hit
    pid = _page_for_table(current, int(tid))
    val = (None if pid is None else ("" if pid == "home" else pid), _layout_for_table(current, int(tid)))
    return _link_cache.put(key, val)


def record_link(current, tid, rid, page=_LEGACY):
    """The record card's deep link in this panel -- the exact path the card's
    copy-link button writes (frontend utils/recordStackPath.js buildPath):
    /<pageId>/r/<tableId>/<rowId>/<layoutId>. Relative on purpose: the user is
    already on the right host (acme.example.com, or the same host on the beta
    channel), and the backend's `current` carries no host. None when no page in
    this role's menu shows the table -- a path that opens "doesn't exist" is
    worse than no path (see _page_for_table).

    `page` (T2144): the page id whose widget admits THIS row, as
    widget_scope.page_for_rows answered (None = no such page -> no link);
    left out, the first menu page showing the table is used, which is right
    only for a caller the widget boundary does not apply to."""
    pid, lay = _link_base(current, tid)
    if page is not _LEGACY:
        pid = None if page is None else ("" if page == "home" else page)
    if pid is None:
        return None
    path = ("/" + pid if pid else "") + "/r/%d/%d" % (int(tid), int(rid))
    return path + ("/" + lay if lay else "")


def _no_link_note(title):
    return ("No page in this user's menu shows table '%s', so its records cannot be opened by link "
            "-- name them by their primary field instead." % title)
