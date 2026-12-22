# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/channel_ctx.py
# Request-scoped per-tenant data-root override (T84-S5).
#
# On the BETA build (PANEL_ENV=dev) serving a REAL tenant host (e.g.
# acme.example.com reached via the beta cookie), per-tenant CONFIG must come from
# the LIVE data root, not the dev-serving tree's own copy — so beta is a faithful
# mirror of LIVE's interface layouts (page_configs, sidebar, record layouts/forms,
# field_meta, raw_views, tenant_settings, avatars) with only the code engine
# differing. The beta middleware in main.py sets this override; tenant_paths
# (_active_data_root) reads it.
#
# Default None => normal per-tree DATA_ROOT, zero overhead. Pure contextvar so it
# propagates to the sync threadpool that runs endpoints (same reason snapshot_ctx
# is a contextvar set by pure-ASGI middleware).
import contextvars

_data_root_override = contextvars.ContextVar("edablo_data_root_override", default=None)


def set_data_root_override(root):
    """Point per-tenant config resolution at `root` for this request; returns a
    reset token. Used by the beta middleware to redirect a beta request's config
    reads/writes to the LIVE data root."""
    return _data_root_override.set(root)


def get_data_root_override():
    """Active data-root override, or None for the normal per-tree DATA_ROOT."""
    return _data_root_override.get()


def reset_data_root_override(token):
    """Restore the previous value after the request finishes."""
    try:
        _data_root_override.reset(token)
    except Exception:
        _data_root_override.set(None)
