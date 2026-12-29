# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/rawdata_common.py -- T81-S1: shared guards + cache/audit helpers for
# the /api/raw family, extracted verbatim from router_rawdata.py. Imported by
# router_rawdata (core) and the router_rawdata_fields/views/deps sub-routers.
# This module must NOT import any router_rawdata* module (it sits below them
# in the import graph). The split originally copied the monolith's whole import
# header verbatim, unused entries and all; T1181 removed the ones nothing here
# touches, so what is left is what this module actually uses. Nothing is
# re-exported from here -- the sub-routers import their own dependencies -- so
# an import that stops being used should be deleted, not marked.

import json

from fastapi import HTTPException
from .permissions_fields import forget_dependency_graph
from .pg import pg_connect
from .tenant_settings import can_browse_raw, can_edit_schema
from .audit import _actor, _tenant
from .observability.swallow import swallow   # T1511
from . import scoped_cache   # T2443
from .tenant_ids import require_field_in_table   # T2443



def _num(v):
    """JSON-safe numeric: Baserow "order" columns are NUMERIC -> psycopg2
    returns Decimal, which json.dumps cannot serialize. None stays None."""
    return float(v) if v is not None else None


def _require_raw_browse(current):
    """403 unless the caller may browse Raw Data: owner or the `designer`
    capability (T1151).

    The warning that stood here between T1149 and T1151 -- that this was NOT the
    designer capability, contrary to what the client believed -- is now obsolete,
    because the divergence it described has been closed rather than documented
    again. Since T1568 the sentence is finally the WHOLE truth: the legacy role
    list that used to sit additively in that OR is gone, so owner-or-designer is
    the entire bar and no tenant file can widen it.

    Enforced on real identity -- View-As is a UI preview, not an identity."""
    if not can_browse_raw(current):
        raise HTTPException(403, "Raw Data access required")


def _require_schema_edit(current):
    """403 unless the caller may edit the schema: owner or the `designer`
    capability (T1151).

    Since T1151 this covers the DESTRUCTIVE operations too (delete field, delete
    table, and their restores) -- the maintainer's call, 2026-08-26. The interlocks that
    make those recoverable are untouched and live at the call sites, not here:
    deleting a table refuses without a recent snapshot, deleting a field goes
    through Baserow's trash. Do not fold those into a permission check -- they
    answer a different question."""
    if not can_edit_schema(current):
        raise HTTPException(403, "Schema edit access required")



# T2443: the check lives in tenant_ids; the old name stays for the raw-data routers.
_require_field_in_table = require_field_in_table


def _require_field_has_column(cur, table_id: int, field_id: int):
    """422 unless the field is a physical column (T2204). Link, multiple select
    and collaborator fields live in junction tables; set-primary-field writes the
    flag straight into PG, past Baserow's rule, and such a primary broke every
    table linking to it (trial1, 12.11, GlitchTip EDABLO-BACKEND-6I)."""
    from .schema_lookup import field_has_column
    if not field_has_column(cur, table_id, field_id):
        raise HTTPException(422, {"code": 'primary_field_type_not_allowed', "params": {"message": 'This field type cannot be the primary field (link, multiple select and collaborator fields have no single value to show).'}})


def invalidate_schema_cache(table_id: int, field_id: int = None):
    """Drop per-table schema caches after a field mutation so the very next
    request re-reads live PG. Fail-open per cache (a pop must never block the
    mutation). Touches: router_baserow._FIELD_CACHE (5 s TTL),
    router_stat._META (300 s) + _ROW_CACHE, router_ai._schema_cache (300 s).
    filters_sql's link cache is NOT reachable from here: `_link_cache` is a
    local of one function there, so the `from .filters_sql import _link_cache`
    this used to attempt raised ImportError on every call from 2026-07-02 and
    was swallowed by the fail-open except (T1348). `field_id` is kept for the
    callers' sake; nothing reads it yet."""
    tid = int(table_id)
    try:
        from .router_baserow import _FIELD_CACHE
        _FIELD_CACHE.pop(tid)
    except Exception:
        # T1511: a cache that was NOT invalidated serves a stale schema, and the
        # symptom lands far away -- a column that "does not exist" for one
        # request in a hundred. Counted, so the far-away symptom has a number.
        swallow('rawdata_common.invalidate_schema_cache.fields', table_id=tid)
    try:
        from .router_stat import _META, _ROW_CACHE
        _META.pop(tid, None)
        _ROW_CACHE.pop(str(tid))
    except Exception:
        swallow('rawdata_common.invalidate_schema_cache.stat', table_id=tid)
    try:
        from .router_ai import _schema_cache
        _schema_cache.pop(tid)
        _schema_cache.pop(str(tid))
    except Exception:
        swallow('rawdata_common.invalidate_schema_cache.ai', table_id=tid)
    scoped_cache.clear_all()   # T2443: search tables, labels, access fields, tab counts
    forget_dependency_graph()  # T2694: a new formula or lookup inherits its source's roles at once
    # T1149: the tenant health memo too. Dropped WHOLESALE rather than per
    # tenant, because this function is handed a table id and resolving it back
    # to a tenant would be a query in the mutation path to save a 0.7 ms
    # aggregate later -- the memo is a stampede guard, not a source of truth,
    # so throwing all of it away is both cheap and always correct. Without this
    # the freshness of the Health pill rested ENTIRELY on clients remembering to
    # pass refresh=1; every one of them does today, which is exactly the kind of
    # invariant that holds until the next consumer is written.
    try:
        from . import health_scan
        health_scan.invalidate()
    # Worst case here is one stale read for up to 30 s; letting it raise would
    # fail the SCHEMA MUTATION that already succeeded, turning a diagnostics
    # nicety into data-path breakage. Same contract as the four pops above.
    # silent-ok: best-effort cache drop, never load-bearing
    except Exception:
        pass


def _schema_audit(action, table_id, field_id, detail, current):
    """Append one row to panel.schema_audit (D3: every schema mutation is
    audited; DDL in backend/scripts/sql/schema_audit.sql). Fail-open — a
    logging error must never block the mutation (mirrors audit.log_change)."""
    try:
        # T2071: a schema write made for an AI proposal carries its provenance
        # (origin/feature/instance/promptHash) under `__origin__` in `detail`,
        # same arrangement as audit.log_change. No header -> detail untouched.
        from .provenance import stamp as _stamp_provenance
        detail = _stamp_provenance(detail)
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO panel.schema_audit (actor, tenant_id, action, table_id, field_id, detail) "
                    "VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
                    (
                        _actor(current),
                        _tenant(current),
                        action,
                        int(table_id) if table_id is not None else None,
                        int(field_id) if field_id is not None else None,
                        json.dumps(detail, default=str, ensure_ascii=False),
                    ),
                )
        finally:
            conn.close()
    except Exception as exc:
        print(f"[SCHEMA-AUDIT] log failed: {exc}")
