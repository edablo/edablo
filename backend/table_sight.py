# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2561: which roles open a page and cannot see a table on it.

A new table is born "owner only" (T2060) and nobody was told: the owner built a
page for everyone and the team saw empty widgets. This answers it for the DRAFT,
before Publish, from files alone -- the draft menu, the draft pages and
table_access.json. No row is read and nothing is counted.

Read-only by design: only the owner changes the list, in "Who can see this table".
A page hidden in the menu (`hidden`) counts as open to the role, as everywhere in
table_reach. Each role is judged on its own; a person with two roles may see more."""
import os

from .roles_pool import active_slots
from .table_access import load as access_rules
from .table_reach import _load, blocked_pages, menu_page_ids, sidebar_config
from .tenant_paths import NS_DRAFT, NS_LIVE, page_configs_dir
from .tenant_settings import load_tenant_roles
from .widget_scope import _role_widgets
from .widget_tables import widget_tables


def _slots(tenant_id):
    cfg = load_tenant_roles(tenant_id)
    slots = [r for r in active_slots(cfg) if r != "owner"]
    return slots, {r: (cfg.get(r) or {}).get("label") or r for r in ["owner", *slots]}


def _open_to(page_id, slots, full):
    """The roles that can open the page; one that is not in the menu yet: all of them."""
    if page_id not in set(menu_page_ids(full)):
        return list(slots)
    return [r for r in slots if page_id not in blocked_pages({r}, full)]


def page_sight(tenant_id, page_id):
    """For the widget setup: the roles that open the page and every limited table of
    the workspace with the roles it is open to. The panel puts the two together,
    because the widget being edited is ahead of the saved page."""
    slots, labels = _slots(tenant_id)
    return {"pageRoles": _open_to(str(page_id), slots, sidebar_config(tenant_id, NS_DRAFT)),
            "tables": {str(t): roles for t, roles in access_rules(tenant_id).items()},
            "roleLabels": labels}


def _in_publish(tenant_id, page_id, slots, draft_full, live_full):
    """True when this Publish changes the page or who opens it."""
    def raw(ns):
        try:
            with open(os.path.join(page_configs_dir(tenant_id, ns), page_id + ".json"), "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None
    if raw(NS_DRAFT) != raw(NS_LIVE):
        return True
    live = _open_to(page_id, slots, live_full) if page_id in set(menu_page_ids(live_full)) else []
    return set(_open_to(page_id, slots, draft_full)) - set(live) != set()


def closed_in_draft(tenant_id, label_of, changed_only=True):
    """[{id, label, tables: [{id, allowed, missing}]}] over the menu pages this
    Publish touches (all of them with changed_only=False, T2562): a widget shows the table to `missing`, and the table is not
    open to them. [] when every role sees what its pages show."""
    rules = access_rules(tenant_id)
    if not rules:
        return []
    slots, _labels = _slots(tenant_id)
    full, live_full = sidebar_config(tenant_id, NS_DRAFT), sidebar_config(tenant_id, NS_LIVE)
    out = []
    for pid in menu_page_ids(full):
        cfg = _load(os.path.join(page_configs_dir(tenant_id, NS_DRAFT), pid + ".json"))
        if not isinstance(cfg, dict) or (changed_only and not _in_publish(tenant_id, pid, slots, full, live_full)):
            continue
        missing = {}
        for role in _open_to(pid, slots, full):
            for w in _role_widgets(cfg, {role}):
                for t in widget_tables(w):
                    if t in rules and role not in rules[t] and role not in missing.setdefault(t, []):
                        missing[t].append(role)
        tables = [{"id": t, "allowed": rules[t], "missing": m} for t, m in sorted(missing.items()) if m]
        if tables:
            out.append({"id": pid, "label": label_of(pid), "tables": tables})
    return out


def closed_for_publish(tenant_id):
    """closed_in_draft with page and table names, for the Publish window."""
    from .interface_versions import _label_fn, _page_label_map_from_sdir, table_names_for   # noqa: PLC0415
    from .tenant_paths import interface_dir   # noqa: PLC0415
    pages = closed_in_draft(tenant_id, _label_fn(
        _page_label_map_from_sdir(interface_dir(tenant_id, "sidebar_config", NS_DRAFT)), {}))
    ids = sorted({str(t["id"]) for p in pages for t in p["tables"]})
    names = table_names_for(tenant_id, [{"layouts": ids}])
    for p in pages:
        # A table that is gone has no name here; its widget is reported elsewhere.
        p["tables"] = [dict(t, name=names[str(t["id"])]) for t in p["tables"] if str(t["id"]) in names]
    return {"pages": [p for p in pages if p["tables"]], "roleLabels": _slots(tenant_id)[1]}
