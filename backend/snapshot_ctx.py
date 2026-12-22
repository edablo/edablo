# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/snapshot_ctx.py
# Request-scoped active snapshot schema. Set by the snapshot middleware in
# main.py from the X-EDABLO-Snapshot header; read by pg.pg_connect() to redirect
# unqualified table references to the snapshot schema via SET search_path.
# Default None => normal (live, public schema) behaviour, zero overhead.
import contextvars

_snapshot_schema = contextvars.ContextVar("edablo_snapshot_schema", default=None)


def set_snapshot_schema(schema):
    """Set the active snapshot schema for this request; returns a reset token."""
    return _snapshot_schema.set(schema)


def get_snapshot_schema():
    """Active snapshot schema name, or None when browsing live data."""
    return _snapshot_schema.get()


def reset_snapshot_schema(token):
    """Restore the previous value after the request finishes."""
    try:
        _snapshot_schema.reset(token)
    except Exception:
        _snapshot_schema.set(None)
