# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_menu.py — endpointy menu i konfiguracji
# GET /api/config/menu  → menu przefiltrowane wg roli + widoczne_sekcje z JSON

import os, json
from fastapi import APIRouter, Depends, Query
from .deps import get_current_user
from .tenant_paths import sidebar_config_dir
from .permissions import interface_namespace, can_access_widget, gate_roles, can_design   # T2426: can_design
from .roles_pool import is_pool_role   # T65: opaque slot detection for the legacy section gate

router = APIRouter()

# Sidebar config dir resolved per-tenant inside get_menu()
# via tenant_paths.sidebar_config_dir -> <data-root>/<tenant_id>/<draft|live>/
# sidebar_config; never a directory inside the repo (T58-S3, T914).


def _read(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


@router.get("/config/menu")
def get_menu(all: bool = Query(False), draft: int = 0, current=Depends(get_current_user)):
    """
    Zwraca menu przefiltrowane wg roli uzytkownika.
    URLe bez prefiksu /panel — React Router uzywa basename=/panel.
    """
    # T58: owner edit/preview-draft -> draft namespace; everyone else -> live
    # (interface_namespace forbids non-owner draft access regardless of ?draft).
    ns = interface_namespace(current, draft)
    # T2426: ?all=1 switches hidden / visibleTo / ownerOnly filtering OFF -- the designer's
    # setup view. For anyone else it is ignored (they get their own menu).
    all = bool(all) and can_design(current)
    _DIR = sidebar_config_dir(current.get("tenant_id"), ns)
    _FULL = os.path.join(_DIR, "full_config.json")
    _full = _read(_FULL, None)

    def _logo_url():
        for _e in ("png", "svg", "webp", "jpg", "jpeg"):
            if os.path.exists(os.path.join(_DIR, f"logo.{_e}")):
                return "/api/sidebar/logo"
        return None

    def _logo_dark_url():   # T2186
        for _e in ("png", "svg", "webp", "jpg", "jpeg"):
            if os.path.exists(os.path.join(_DIR, f"logo_dark.{_e}")):
                return "/api/sidebar/logo?variant=dark"
        return None

    if isinstance(_full, dict) and isinstance(_full.get("sections"), list):
        from config import MENU, can_see_section
        role      = current["role"]
        cfg_ids = {sx["id"] for sx in MENU}
        # T918: the same {visibleTo, ownerOnly} predicate the frontend (canSeeByPerms)
        # and every widget gate use. Also fixes the single-role comparison this used
        # to do -- a multi-role user is now matched on the SET, like everywhere else.
        _roles = gate_roles(current)   # T1857
        def _vis(it):
            return can_access_widget(_roles, {"visibleTo": it.get("visibleTo"),
                                              "ownerOnly": bool(it.get("ownerOnly"))})
        _out = []
        for sec in _full["sections"]:
            sid = sec.get("id")
            if not all:
                if sec.get("hidden"):
                    continue
                if not _vis(sec):
                    continue
                # T65: the legacy ROLE_SECTIONS map (can_see_section) is keyed by
                # the frozen legacy role NAMES and has no notion of opaque slots —
                # for a slot role (role1..role20) it returns [] and would hide
                # every system-id section. Slot roles' section visibility rides on
                # the per-tenant visibleTo (+ hidden) above; only legacy-named
                # roles still consult the legacy section map.
                if sid in cfg_ids and not is_pool_role(role) and not can_see_section(role, sid):
                    continue
            _subs = []
            for sub in sec.get("subs", []):
                if not all and (sub.get("hidden") or not _vis(sub)):
                    continue
                _subs.append({
                    "id":        sub.get("id"),
                    "label":     sub.get("label", ""),
                    "url":       sub.get("url") or f"/{sub.get('id')}",
                    "icon":      sub.get("icon", "") or "",
                    "color":     sub.get("color"),
                    "visibleTo": sub.get("visibleTo"),
                    "ownerOnly": bool(sub.get("ownerOnly")),
                    "hidden":    bool(sub.get("hidden")),
                    # T1534: the phone's bottom bar reads this. It is projected
                    # explicitly for the same reason every key above is -- this
                    # dict is a whitelist, so a flag the nav editor saves but
                    # nobody lists here reaches the client as if it were never
                    # set. Held against the client normaliser by
                    # backend/scripts/test_sidebar_sub_keys.py.
                    "thumbBar":  bool(sub.get("thumbBar")),
                })
            _out.append({
                "id":          sid,
                "label":       sec.get("label", ""),
                "icon":        sec.get("icon", "") or "",
                "color":       sec.get("color"),
                "visibleTo":   sec.get("visibleTo"),
                "ownerOnly":   bool(sec.get("ownerOnly")),
                "hidden":      bool(sec.get("hidden")),
                "system":      bool(sec.get("system")),
                "subsections": _subs,
            })
        return {
            "menu":    _out,
            "env":     os.environ.get("PANEL_ENV", "live"),
            "color":   _full.get("globalColor"),
            # T938: optional accent override; null/absent -> the client derives
            # the accent from `color` exactly as before. The legacy (config.py
            # MENU) branch below has no storage for it and intentionally omits it.
            "accentColor": _full.get("accentColor"),
            # T952: sidebar tone ('tint' | 'dark'). Absent/anything-else means the
            # pastel tint, i.e. every existing tenant keeps the sidebar it has.
            "sidebarTone": "dark" if _full.get("sidebarTone") == "dark" else None,
            "logoUrl": _logo_url(), "logoDarkUrl": _logo_dark_url(),
            "hideLogo": bool(_full.get("hideLogo")),
            # T1923: the tenant's corner roundness (0..100) and UI font id. Absent
            # -> null, and the client applies its defaults (50, Inter). Projected
            # raw on purpose: the client normalises both against its own clamps
            # and font registry, which the server has no copy of.
            "radius":  _full.get("radius"),
            "font":    _full.get("font"),
        }

    from config import MENU, can_see_section

    role      = current["role"]

    # Custom etykiety
    custom = _read(os.path.join(_DIR, "labels.json"), {})

    sub_icons_map = _read(os.path.join(_DIR, "sub_icons.json"), {})

    filtered = []
    for sec in MENU:
        # T65: opaque slot roles bypass the legacy ROLE_SECTIONS gate (keyed by
        # frozen legacy names; returns [] for a slot id, hiding everything). This
        # fallback path has no per-tenant visibleTo, so a slot role sees the full
        # MENU here; real per-tenant filtering lives in the full_config branch.
        if not is_pool_role(role) and not can_see_section(role, sec["id"]):
            continue
        subs = [
            {
                "id":    sub["id"],
                "label": custom.get(sub["id"], sub["label"]),
                "url":   f"/{sub['id']}",
                "icon":  sub_icons_map.get(sub["id"], ""),
            }
            for sub in sec.get("subsections", [])
        ]
        filtered.append({
            "id":          sec["id"],
            "label":       custom.get(sec["id"], sec["label"]),
            "icon":        sec.get("icon", ""),
            "subsections": subs,
        })

    hidden_ids = set(_read(os.path.join(_DIR, "hidden.json"), []))
    if hidden_ids and not all:
        filtered = [s for s in filtered if s["id"] not in hidden_ids]
        for sec in filtered:
            sec["subsections"] = [sub for sub in sec["subsections"] if sub["id"] not in hidden_ids]

    extra_items = _read(os.path.join(_DIR, "extra.json"), [])
    for item in extra_items:
        if not all and item.get("id") in hidden_ids:
            continue
        if item.get("type") == "section":
            filtered.append({
                "id": item["id"],
                "label": custom.get(item["id"], item.get("label", "?")),
                "icon": item.get("icon", ""),
                "subsections": [],
            })
        elif item.get("type") == "subsection":
            pid = item.get("parentId")
            for sec in filtered:
                if sec["id"] == pid:
                    sec["subsections"].append({
                        "id": item["id"],
                        "label": custom.get(item["id"], item.get("label", "?")),
                        "url": f"/{item['id']}",
                    })
                    break

    order_path = os.path.join(_DIR, "order.json")
    custom_order = _read(order_path, [])
    if custom_order:
        if isinstance(custom_order[0], str):
            order_map = {sid: i for i, sid in enumerate(custom_order)}
            filtered.sort(key=lambda s: order_map.get(s["id"], 999))
        elif isinstance(custom_order[0], dict):
            order_map = {item["id"]: i for i, item in enumerate(custom_order)}
            filtered.sort(key=lambda s: order_map.get(s["id"], 999))
            subs_order = {item["id"]: item.get("subs", []) for item in custom_order}
            icons_order = {item["id"]: item["icon"] for item in custom_order if item.get("icon")}
            for sec in filtered:
                if sec["id"] in icons_order:
                    sec["icon"] = icons_order[sec["id"]]
            for sec in filtered:
                if sec["id"] in subs_order:
                    sub_list = subs_order[sec["id"]]
                    sub_map = {sid: i for i, sid in enumerate(sub_list)}
                    sec["subsections"].sort(key=lambda s: sub_map.get(s["id"], 999))

    sub_icons_map2 = {}
    if os.path.exists(order_path):
        _ord = _read(order_path, [])
        if isinstance(_ord, list):
            for item in _ord:
                for sid, ico in (item.get("sub_icons") or {}).items():
                    if ico:
                        sub_icons_map2[sid] = ico
    if sub_icons_map2:
        for sec in filtered:
            for sub in sec["subsections"]:
                if sub["id"] in sub_icons_map2:
                    sub["icon"] = sub_icons_map2[sub["id"]]

    color = _read(os.path.join(_DIR, "color.json"), None)
    return {
        "menu":    filtered,
        "env":     os.environ.get("PANEL_ENV", "live"),
        "color":   color,
        "logoUrl": _logo_url(), "logoDarkUrl": _logo_dark_url(),
        "hideLogo": False,
    }
