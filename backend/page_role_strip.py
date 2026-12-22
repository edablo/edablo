# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2426 -- what a page config SERVED to a role may still contain.

get_page_config used to strip only hidden COLUMNS. A view, a section or a widget
marked ownerOnly / visibleTo came down whole -- titles, text widgets, filter
rules, signed file names -- and the client merely did not draw it. The server is
the boundary, so the pieces a role may not see are removed here, with the same
predicate (can_access_widget over {visibleTo, ownerOnly}) every other gate uses.

Unrestricted callers (owner; a designer not previewing a role) keep everything:
they are the people who edit it. An owner in View-As is judged as the previewed
roles, like everywhere else (gate_roles, T1857).
"""
from fastapi import HTTPException

from .pageconfig_schema import is_v3
from .permissions_common import can_access_widget, _widget_perms


def _section_perms(sec):
    hdr = sec.get("header") if isinstance(sec.get("header"), dict) else {}
    return {"visibleTo": hdr.get("visibleTo"), "ownerOnly": bool(hdr.get("ownerOnly"))}


def strip_blocked_pieces(cfg, roles):
    """Mutates and returns cfg. Raises 403 when every view of the page is shut."""
    if not isinstance(cfg, dict) or not is_v3(cfg):
        return cfg
    from .permissions import _view_perms
    views = [v for v in (cfg.get("views") or []) if isinstance(v, dict)]
    if not views:
        return cfg
    keep = [v for v in views if can_access_widget(roles, _view_perms(v))]
    if not keep:
        raise HTTPException(status_code=403, detail="This page is not available for your role")
    cfg["views"] = keep
    for v in keep:
        secs = []
        for sec in v.get("sections") or []:
            if not isinstance(sec, dict):
                secs.append(sec)
                continue
            if not can_access_widget(roles, _section_perms(sec)):
                continue
            body = sec.get("body")
            if isinstance(body, dict):
                if body.get("kind") == "full_bleed":
                    w = body.get("widget")
                    if isinstance(w, dict) and not can_access_widget(roles, _widget_perms(w)):
                        body["widget"] = None
                elif isinstance(body.get("layout"), list):
                    body["layout"] = [w for w in body["layout"]
                                      if not isinstance(w, dict) or can_access_widget(roles, _widget_perms(w))]
            secs.append(sec)
        v["sections"] = secs
    return cfg
