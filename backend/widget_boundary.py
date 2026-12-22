# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/widget_boundary.py -- T2161 pt 1: the per-tenant SWITCH for the widget
boundary on PANEL reads.

WHY A SWITCH. T2147 made a widget's designer filter a boundary on every read
(widget_scope.panel_boundary), on by default. The same day a role x table
matrix computed on northwind's real configuration showed the rule, in that shape,
is wrong in both directions: a table no widget of the role shows stays open
(so the invoices a view filter hides are still read through a record card,
search or a link), while a stat tile on an overview page becomes the ONLY
boundary of its table for a role with no list of its own (Tasks -> overdue
only). The maintainer's decision of 2026-11-06, after the matrix: hold it back on northwind
and fix the rule (T2161 points 2-4). Until then no tenant may get the rule by
an ordinary Release -- so enforcement is OFF unless a tenant's owner turns it
on. The ASSISTANT's boundary (T2144, the Ask marker) is not behind this switch.

STORAGE: tenant_settings/widget_boundary.json, its own file beside
table_access.json and row_scope.json for the reason those two give -- a
security setting must not share a read-modify-write with role labels
(settings.json). Not draft/live namespaced: a data boundary applies from the
moment it is saved. Shape: {"version": 1, "panel": true}.

FAIL CLOSED. No file = OFF: that is the documented default, not a failure. A
file that EXISTS and will not read is different -- it may be the file that
says "on", and answering "off" would silently open every table the boundary
was cutting. The last good read is reused when there is one (stale beats
open); otherwise WidgetBoundaryUnreadable, which the gate turns into 503.
"""
import json
import os

from .atomic_json import write_json_atomic   # T2443
from .observability.swallow import swallow, swallowed
from .permissions_common import FieldMetaUnreadable
from .tenant_paths import tenant_settings_dir

FILENAME = "widget_boundary.json"
VERSION = 1
DEFAULT_PANEL = False

# tenant_id -> (mtime, bool)
_CACHE: dict = {}


class WidgetBoundaryUnreadable(FieldMetaUnreadable):
    """widget_boundary.json EXISTS but could not be read. A subclass of
    FieldMetaUnreadable so every gate that refuses (503) on an unreadable
    overlay refuses on this one with no new handler."""


def path_for(tenant_id) -> str:
    return os.path.join(tenant_settings_dir(tenant_id), FILENAME)


def panel_enforced(tenant_id) -> bool:
    """Is the widget boundary enforced on PANEL reads for this tenant?
    False when the file is absent. mtime cache: a save applies on the next
    request. Raises WidgetBoundaryUnreadable on a present-but-unreadable file
    with no earlier good read."""
    path = path_for(tenant_id)
    try:
        mtime = os.path.getmtime(path)
    except FileNotFoundError:
        _CACHE.pop(tenant_id, None)
        return DEFAULT_PANEL
    except OSError:
        mtime = -1               # T2444: there, but not even stat() works -- the open below refuses
    hit = _CACHE.get(tenant_id)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError("widget_boundary.json is not an object")
        on = raw.get("panel") is True      # anything but a literal true is OFF
    except (OSError, ValueError) as exc:
        if hit:
            return swallowed("widget_boundary.stale", hit[1],
                             tenant_id=str(tenant_id), error=type(exc).__name__)
        swallow("widget_boundary.unreadable", tenant_id=str(tenant_id), error=type(exc).__name__)
        raise WidgetBoundaryUnreadable(
            "widget_boundary.json for tenant %r exists but could not be read (%s)"
            % (tenant_id, type(exc).__name__)) from exc
    _CACHE[tenant_id] = (mtime, on)
    return on


def set_panel(tenant_id, enabled) -> bool:
    """Turn panel enforcement on or off for a tenant. Atomic (tmp + replace).
    Refuses (WidgetBoundaryUnreadable) to overwrite a file it cannot read: the
    caller must see that the current state is unknown before replacing it."""
    panel_enforced(tenant_id)              # raises when the stored state is unreadable
    path = path_for(tenant_id)
    write_json_atomic(path, {"version": VERSION, "panel": enabled is True}, ensure_ascii=False, indent=2)
    _CACHE.pop(tenant_id, None)
    return enabled is True
