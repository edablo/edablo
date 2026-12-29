# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/snapshot_manager.py
# On-demand, read-only data snapshots for a tenant's Baserow application.
#
# A snapshot is a frozen, self-consistent copy of the tenant's data living in a
# dedicated PostgreSQL schema (snap_<tenant>_<ts>) inside the same
# postgres_baserow database. It copies:
#   - every data table  database_table_{id}      (row data)
#   - link junction      database_relation_{rel}  (links, best-effort)
#   - multi-select junction database_multipleselect_{field} (T1748, best-effort)
#   - collaborator junction  database_multiplecollaborators_{field} (T2436)
#   - pages, layouts, menu, settings   edablo_files (T2436, copy_freeze.py)
#   - metadata           database_table / database_field / database_selectoption
#                        + the per-type field parameter tables (T1069-S1)
# Copying the metadata makes the snapshot immune to later schema drift: when the
# panel browses a snapshot (search_path = snap_X, public) it reads the FROZEN
# field definitions, so a column added to live afterwards can never break a read.
#
# Browsing is wired in pg.pg_connect via snapshot_ctx (SET search_path). Writes
# are blocked by the middleware in main.py -> snapshots are strictly read-only.
#
# Registry: panel.snapshots (same schema as panel.audit_log, in the nightly dump).
import re
import secrets
import time
import threading
from contextlib import contextmanager

from psycopg2 import sql

from .public_errors import public_text   # T2513
from .pg import pg_connect, PgError
from . import sql_ident as _sid
from .observability.swallow import swallow   # T1125: a fallback may be broad, never silent
from fastapi import HTTPException   # T1300: pg_connect raises it on an exhausted pool

_META_TABLES = ("database_table", "database_field", "database_selectoption")

# T1069-S1: database_field holds a field's identity (id, name, table, type
# pointer) but none of its PARAMETERS — those live in one subtype table per
# field type (database_numberfield.number_decimal_places, database_formulafield
# .formula, database_linkrowfield.link_row_table_id, ...). A snapshot that
# freezes only _META_TABLES can therefore say "this field's type changed" but
# not to WHAT, and can restore neither precision, nor a formula, nor a link
# target. Freezing the subtype tables closes that gap for ~2.5 MB per snapshot
# (measured on the live instance, against 142 MB of data on northwind).
#
# The list is DISCOVERED, not hardcoded: Baserow gains field types across
# versions, and a hardcoded list would silently stop covering the newest one —
# exactly the kind of drift a snapshot must not have. Django models a field
# subtype as multi-table inheritance, so every subtype table carries a pointer
# column back to its parent: field_ptr_id for a direct subclass of Field, and
# formulafield_ptr_id for the ones that descend from FormulaField (count,
# rollup, lookup). Those two column names ARE the discovery rule.
_SUBTYPE_PTR_COLS = ("field_ptr_id", "formulafield_ptr_id")


SNAPSHOT_SCHEMA_RE = re.compile(r"^snap_[a-z0-9_]+$")


class SnapshotBusy(ValueError):
    """T2429: a snapshot of this tenant is already being created. A ValueError,
    so callers that already map ValueError to a readable 4xx keep working."""


def field_subtype_tables(cur):
    """Public tables holding per-type field parameters (see _SUBTYPE_PTR_COLS)."""
    cur.execute(
        "SELECT c.relname FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "JOIN pg_attribute a ON a.attrelid = c.oid AND NOT a.attisdropped "
        "WHERE n.nspname = 'public' AND c.relkind = 'r' "
        "AND a.attname = ANY(%s) GROUP BY c.relname ORDER BY c.relname",
        (list(_SUBTYPE_PTR_COLS),),
    )
    return [r[0] for r in cur.fetchall()]


def field_params_frozen(cur, schema):
    """True when SCHEMA carries the field-parameter tables — i.e. it was taken
    after T1069-S1. A snapshot older than that is a PARTIAL point: its rows and
    its field identities are intact, so it still browses and still restores
    data, but a structure diff over it cannot see field parameters. Callers
    surface that as a flag; they must not treat it as an error, because the
    snapshot the owner is looking at may be the only copy they have.

    Emptiness of the INTERSECTION is the test, not completeness of it: a field
    type Baserow added after the snapshot is missing from it by definition, and
    the snapshot holds no fields of that type either, so that absence says
    nothing about the point's quality."""
    live = set(field_subtype_tables(cur))
    if not live:
        return False
    cur.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = %s",
        (schema,),
    )
    return bool(live & {r[0] for r in cur.fetchall()})

_VALID_CACHE = {"ts": 0.0, "schemas": {}}
_VALID_TTL = 30.0
_LOCK = threading.Lock()


def _conn():
    """Raw connection that NEVER inherits a snapshot search_path (admin/DDL)."""
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


# T1046: how long a 'creating' row may live before it is presumed dead. Well
# past any real copy (northwind's 142 MB runs in under a minute) but short enough
# that a deploy mid-copy does not leave a spinner up for the rest of the day.
_STALE_CREATING_MIN = 30
# T2636: a snapshot made in the background holds one of MAX_PARALLEL_COPIES places for all
# companies, so it ends by itself well before that: seconds for the whole job, and in it for
# the automations (then the snapshot is made without them, as when Baserow does not answer).
JOB_LIMIT = 20 * 60
JOB_READ_LIMIT = 10 * 60


_REGISTRY_READY = False
_REGISTRY_LOCK = threading.Lock()


def _ensure_registry(cur=None):
    """Idempotent DDL for panel.snapshots. T2429: runs ONCE per process -- it
    used to run on every valid_snapshot_schema refresh (every 30 s) and on
    every list/create, taking DDL locks on a hot path. It runs on its own
    connection and commits there, so a caller's later rollback cannot undo it
    behind the flag; a failed run leaves the flag down and the next call
    retries. `cur` is accepted for the existing call sites and not used."""
    global _REGISTRY_READY
    if _REGISTRY_READY:
        return
    with _REGISTRY_LOCK:
        if _REGISTRY_READY:
            return
        conn = _conn()
        try:
            with conn, conn.cursor() as c:
                _ensure_registry_ddl(c)
        finally:
            conn.close()
        _REGISTRY_READY = True


def _ensure_registry_ddl(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.snapshots (
            id           bigserial PRIMARY KEY,
            tenant_id    text        NOT NULL DEFAULT 'main',
            schema_name  text        NOT NULL UNIQUE,
            label        text        NOT NULL DEFAULT '',
            created_at   timestamptz NOT NULL DEFAULT now(),
            created_by   text        NOT NULL DEFAULT '',
            app_id       integer,
            table_count  integer     NOT NULL DEFAULT 0,
            size_bytes   bigint      NOT NULL DEFAULT 0,
            status       text        NOT NULL DEFAULT 'ready'
        )
    """)
    # T71: distinguish owner-made snapshots ('snapshot') from recovery sandboxes
    # ('recovery') so the latter show only in the Recovery tab, not Snapshots.
    cur.execute(
        "ALTER TABLE panel.snapshots ADD COLUMN IF NOT EXISTS "
        "kind text NOT NULL DEFAULT 'snapshot'"
    )    # T31.2: distinguish scheduler-made snapshots (auto=true) from manual ones —
    # retention prunes ONLY auto snapshots, a manual snapshot is never deleted
    # by the sweep. Idempotent (ADD COLUMN IF NOT EXISTS), default false keeps
    # every existing row and every manual create untouched.
    cur.execute(
        "ALTER TABLE panel.snapshots ADD COLUMN IF NOT EXISTS "
        "auto boolean NOT NULL DEFAULT false"
    )
    # T1748 deliberately adds NO "what did this copy freeze" column here, and
    # the reason is a measurement rather than a preference. A written marker
    # would have to default to "no multi-select" for every existing row -- and
    # that default is WRONG for the recovery sandboxes, which are built by the
    # external PITR helper restoring the whole cluster, not by the copy above,
    # so they hold every junction and always did. Labelling them "old point"
    # would refuse to restore values that are sitting right there. The restore
    # asks the SCHEMA instead (recovery_restore._junction_sources): the presence
    # of the junction table is the fact, and it is true for a new snapshot, a
    # PITR sandbox and a junction whose copy failed alike.


def register_recovery(tenant_id, schema, label):
    """Idempotently register an already-built recovery sandbox schema in
    panel.snapshots (kind='recovery', status='ready') so the existing read-only
    browser (valid_snapshot_schema + enterSnapshot) accepts it. Recomputes
    table_count/size from the live schema. No-op if the schema is gone."""
    if not schema or not re.match(r"^snap_[a-z0-9_]+$", schema):
        return None
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            cur.execute("SELECT 1 FROM panel.snapshots WHERE schema_name=%s", (schema,))
            if cur.fetchone():
                return schema
            cur.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema=%s AND table_name LIKE 'database_table\\_%%'",
                (schema,),
            )
            tcount = int(cur.fetchone()[0] or 0)
            size = _schema_size_bytes(cur, schema)
            cur.execute(
                "INSERT INTO panel.snapshots "
                "(tenant_id, schema_name, label, created_by, app_id, table_count, size_bytes, status, kind) "
                "VALUES (%s,%s,%s,'',NULL,%s,%s,'ready','recovery') "
                "ON CONFLICT (schema_name) DO NOTHING",
                (tenant_id, schema, (label or "").strip(), tcount, size),
            )
        _invalidate_valid_cache()
        return schema
    finally:
        conn.close()


def _safe_tenant(tenant_id):
    s = re.sub(r"[^a-z0-9]", "", (tenant_id or "").lower())
    return s[:24] or "t"


BEFORE_COPY = "Before restoring a copy"
_OLD_BEFORE_COPY = "Before uploading a copy"


def shown_label(label):
    """T2654: snapshots taken before that ticket carry the old name in the database. The rows stay
    as they are (LIVE and beta share them); every reader shows the present name. A failed one
    has its reason behind the name."""
    label = label or ""
    if label == _OLD_BEFORE_COPY or label.startswith(_OLD_BEFORE_COPY + " — "):
        return BEFORE_COPY + label[len(_OLD_BEFORE_COPY):]
    return label


def _row_to_dict(r):
    return {
        "id": r[0], "tenant_id": r[1], "schema_name": r[2], "label": shown_label(r[3]),
        "created_at": r[4].isoformat() if r[4] else None,
        "created_by": r[5], "app_id": r[6],
        "table_count": r[7], "size_bytes": r[8], "status": r[9],
        "auto": bool(r[10]) if len(r) > 10 else False,
    }


def list_snapshots(tenant_id):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            _sweep_stale_creating(cur)   # T1046: no immortal "Creating…" rows
            cur.execute(
                "SELECT id, tenant_id, schema_name, label, created_at, created_by, "
                "app_id, table_count, size_bytes, status, auto "
                "FROM panel.snapshots WHERE tenant_id = %s AND kind = 'snapshot' "
                "ORDER BY created_at DESC",
                (tenant_id,),
            )
            return [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _schema_size_bytes(cur, schema):
    cur.execute(
        "SELECT COALESCE(SUM(pg_total_relation_size(c.oid)),0) "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = %s AND c.relkind = 'r'",
        (schema,),
    )
    return int(cur.fetchone()[0] or 0)


def _copy_tenant_metadata(cur, schema, app_ids):
    """Copy database_table / database_field / database_selectoption and the
    per-type field parameter tables into `schema`, restricted to the tenant's
    bases (all of their tables, trashed included, exactly as the wholesale copy
    had them for this tenant). Each table keeps its full column set, so every
    reader of a snapshot schema sees the same shape as before."""
    S = sql.Identifier(schema)
    cur.execute(sql.SQL("CREATE TABLE {}.database_table AS SELECT * FROM public.database_table "
                        "WHERE database_id = ANY(%s)").format(S), (list(app_ids),))
    cur.execute(sql.SQL("CREATE TABLE {s}.database_field AS SELECT * FROM public.database_field "
                        "WHERE table_id IN (SELECT id FROM {s}.database_table)").format(s=S))
    cur.execute(sql.SQL("CREATE TABLE {s}.database_selectoption AS SELECT * FROM public.database_selectoption "
                        "WHERE field_id IN (SELECT id FROM {s}.database_field)").format(s=S))
    for mt in field_subtype_tables(cur):
        cur.execute(
            "SELECT a.attname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relname = %s AND NOT a.attisdropped "
            "AND a.attname = ANY(%s) ORDER BY a.attname DESC",
            (mt, list(_SUBTYPE_PTR_COLS)))
        col = cur.fetchone()[0]   # field_ptr_id before formulafield_ptr_id
        cur.execute(sql.SQL("CREATE TABLE {s}.{t} AS SELECT * FROM public.{t} "
                            "WHERE {c} IN (SELECT id FROM {s}.database_field)").format(
            s=S, t=sql.Identifier(mt), c=sql.Identifier(col)))


class _Savepoint:
    """`with _Savepoint(cur):` around a best-effort statement inside the copy's
    ONE transaction (T2432). Without it a failed statement put the whole
    transaction into InFailedSqlTransaction: the `except` below swallowed the
    error, and the very next statement (the next junction, the registry insert)
    failed with "current transaction is aborted" -- so ONE missing junction lost
    the whole snapshot instead of one link field. On error the savepoint is
    rolled back to and the exception still propagates to the caller's except."""
    _n = 0

    def __init__(self, cur):
        _Savepoint._n += 1
        self.cur, self.name = cur, "snap_sp_%d" % _Savepoint._n

    def __enter__(self):
        self.cur.execute("SAVEPOINT " + self.name)
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.cur.execute("RELEASE SAVEPOINT " + self.name)
        else:
            self.cur.execute("ROLLBACK TO SAVEPOINT " + self.name)
            self.cur.execute("RELEASE SAVEPOINT " + self.name)
        return False


def _copy_tenant_into_schema(cur, tenant_id, app_ids, schema, data_root=None, whole=False,
                             flows=None):
    """Freeze every table the tenant owns into `schema`. Caller owns the
    transaction — the whole copy must be one, so cross-base state stays
    self-consistent (T38-S6, T31 wątek 1). Returns (tables_copied, size_bytes).
    `flows`: the automations, read by the caller before the transaction (T2636) --
    nothing in here may wait for another server.

    Single source of the copy logic for both entry points: the synchronous
    create_snapshot (scheduler, no HTTP client waiting) and the threaded job
    behind start_snapshot (T1046 S2)."""
    # 1. discover data tables across ALL of the tenant's bases (T38-S6)
    cur.execute(
        "SELECT id FROM database_table WHERE database_id = ANY(%s) AND trashed = false",
        (app_ids,),
    )
    data_ids = [r[0] for r in cur.fetchall()]
    # T54-S2a: never snapshot the tenant's identity table (password
    # hashes, invite tokens). Identity is always read live, never from a
    # frozen snapshot schema.
    # T723 S0: nor the management tenant's private control-plane tables
    # (token ciphertexts, operator identity, backlog).
    from .platform_tables import hidden_table_ids
    _hidden = hidden_table_ids(tenant_id)
    data_ids = [t for t in data_ids if int(t) not in _hidden]
    if not data_ids:
        raise ValueError("Tenant has no tables to snapshot")
    # 2. discover link junction tables (best-effort)
    rel_ids = []
    try:
        with _Savepoint(cur):
            cur.execute(
                "SELECT DISTINCT lrf.link_row_relation_id "
                "FROM database_linkrowfield lrf "
                "JOIN database_field f ON f.id = lrf.field_ptr_id "
                "WHERE f.table_id = ANY(%s) AND f.trashed = false "
                "AND lrf.link_row_relation_id IS NOT NULL",
                (data_ids,),
            )
            rel_ids = [r[0] for r in cur.fetchall()]
    except Exception:
        rel_ids = []
    # 2b. discover multiple-select junctions (T1748). Same best-effort shape as
    # the relations above and for the same reason: a tenant whose junction we
    # cannot read must still get a snapshot, but the gap has to be visible
    # rather than inferred from an empty column later.
    msel = []
    try:
        with _Savepoint(cur):
            cur.execute(
                "SELECT f.id, f.table_id, ct.model FROM database_field f "
                "JOIN django_content_type ct ON ct.id = f.content_type_id "
                "WHERE f.table_id = ANY(%s) AND f.trashed = false "
                "AND ct.model IN ('multipleselectfield', 'multiplecollaboratorsfield')",
                (data_ids,),
            )
            msel = [(int(r[0]), int(r[1]), r[2]) for r in cur.fetchall()]
    except Exception:
        msel = []
    # 3. create the schema
    cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    # 4. copy metadata tables wholesale (small; freezes the schema view).
    #    T1069-S1: the per-type parameter tables ride along, so the frozen view
    #    describes each field completely (type AND settings), not just by name.
    #    T2429: ONLY the tenant's own metadata. These used to be wholesale
    #    copies of public, so a snapshot schema carried the table and field
    #    names (and select options) of EVERY tenant on the server.
    _copy_tenant_metadata(cur, schema, app_ids)
    # 5. copy each data table
    copied = 0
    for tid in data_ids:
        t = _sid.tbl(tid)
        cur.execute(sql.SQL("CREATE TABLE {}.{} AS TABLE public.{}").format(
            sql.Identifier(schema), sql.Identifier(t), sql.Identifier(t)))
        copied += 1
    # 6. copy link junctions (best-effort, skip if missing)
    for rid in rel_ids:
        rt = _sid.rel(rid)
        try:
            with _Savepoint(cur):
                cur.execute(sql.SQL("CREATE TABLE {}.{} AS TABLE public.{}").format(
                    sql.Identifier(schema), sql.Identifier(rt), sql.Identifier(rt)))
        except Exception:
            # T1125: a junction that fails to copy is a LINK FIELD that will be
            # empty inside the snapshot. The snapshot still reaches 'ready' and
            # reports its table count, so the owner sees a healthy backup whose
            # relations are quietly gone -- the T944 shape exactly.
            swallow("snapshot_manager._copy_tenant_into_schema.junction",
                    schema=schema, rel_id=rid)
    # 7. copy multiple-select junctions (T1748). Until this ticket these were
    # not copied AT ALL, so the chosen options of every multi-select field were
    # absent from every point -- and a restore could not tell that from "the
    # row had none". schema_restore.py said so in a comment and treated it as a
    # fact of life; it is a gap, and this is where it closes.
    # T2436: the collaborator junctions have the same shape and the same gap.
    for fid, tid, model in msel:
        mt = _sid.mselect(fid) if model == "multipleselectfield" else _sid.mcollab(fid)
        try:
            with _Savepoint(cur):
                cur.execute(sql.SQL("CREATE TABLE {}.{} AS TABLE public.{}").format(
                    sql.Identifier(schema), sql.Identifier(mt), sql.Identifier(mt)))
        except Exception:
            swallow("snapshot_manager._copy_tenant_into_schema.mselect",
                    schema=schema, field_id=fid, table_id=tid)
    # 8. pages, record layouts, menu, settings, comments (T2436). A snapshot protects the
    # rows before a restore, so it is made also when this step fails: without the table
    # edablo_files (has_files() says no) and with an alert. `whole` = the source of a copy
    # to download, which promises everything: there the failure stops it.
    from . import copy_freeze
    try:
        with _Savepoint(cur):
            copy_freeze.freeze(cur, schema, tenant_id, data_root, flows)
    except Exception as e:
        swallow("snapshot_manager.copy_freeze", tenant=tenant_id, schema=schema, whole=whole)
        if whole:
            from .copy_package import CopyError
            raise CopyError("The pages and settings could not be read, so no copy was made. Try again later.") from e
    if whole and not copy_freeze.has_automations(cur, schema):      # T2632: a copy promises them too
        raise _no_automations()
    return copied, _schema_size_bytes(cur, schema)


def _no_automations(which=""):
    """T2636: one automation that cannot be read stops every copy, so the owner is told which."""
    from .copy_package import CopyError
    if which:
        return CopyError("The automation %s could not be read, so no copy was made. Try again later. If it happens "
                         "again, open this automation in Workspace > Automations and repair or delete it." % which)
    return CopyError("The automations could not be read, so no copy was made. Try again later.")


def _plan_snapshot(tenant_id):
    """Resolve the tenant's bases and pick a schema name. Raises the same
    ValueError the caller used to get, so a tenant with no app still fails in
    the request rather than silently in a thread."""
    from .tenant_manager import tenant_app_ids
    app_ids = [int(a) for a in (tenant_app_ids(tenant_id) or [])]
    if not app_ids:
        raise ValueError("No application bound to this tenant")
    ts = time.strftime("%Y%m%d_%H%M%S")
    # T2429/T2432: a random suffix -- two snapshots in the same second used to
    # collide on the UNIQUE schema_name and answer 500. Still matches the
    # ^snap_[a-z0-9_]+$ guard of valid_snapshot_schema.
    return app_ids, "snap_{}_{}_{}".format(_safe_tenant(tenant_id), ts, secrets.token_hex(3))


def create_snapshot(tenant_id, label, actor, auto=False, kind="snapshot", data_root=None):
    """Synchronous create: the caller waits for the whole copy. Kept for the
    scheduler and for pre-restore snapshots, where nothing is holding an HTTP
    request open. Interactive creates go through start_snapshot instead.
    T31.2: auto=True marks a scheduler-made snapshot (retention prunes only
    these); every existing caller passes positionally, so the default keeps
    manual creates unchanged. T2436: kind='copy' is the short-lived source of a
    copy to download: not listed, not browsable, not pruned, deleted by its job."""
    app_ids, schema = _plan_snapshot(tenant_id)
    app_id = app_ids[0]
    from . import copy_freeze
    # T2636: over HTTP, so before the transaction. A copy promises all of them and may take its time.
    flows, unread = copy_freeze.read_automations(tenant_id, None if kind == "copy" else copy_freeze.READ_LIMIT)
    if flows is None and kind == "copy":
        raise _no_automations(unread)

    conn = _conn()
    try:
        conn.autocommit = False
        with conn.cursor() as cur:
            _ensure_registry(cur)
            if not auto and kind == "snapshot":
                _require_kept_room(cur, tenant_id)
            copied, size = _copy_tenant_into_schema(cur, tenant_id, app_ids, schema, data_root,
                                                    whole=kind == "copy", flows=flows)
            cur.execute(
                "INSERT INTO panel.snapshots "
                "(tenant_id, schema_name, label, created_by, app_id, table_count, size_bytes, status, auto, kind) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,'ready',%s,%s) "
                "RETURNING id, tenant_id, schema_name, label, created_at, created_by, "
                "app_id, table_count, size_bytes, status, auto",
                (tenant_id, schema, (label or "").strip(), actor or "", app_id, copied, size, bool(auto), kind),
            )
            row = cur.fetchone()
        conn.commit()
        _invalidate_valid_cache()
        return _row_to_dict(row)
    except Exception:
        conn.rollback()
        # best-effort cleanup of a half-created schema
        try:
            with conn.cursor() as cur2:
                cur2.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)))
            conn.commit()
        except Exception:
            conn.rollback()
        raise
    finally:
        conn.close()


MAX_PARALLEL_COPIES = 2
MAX_MANUAL_SNAPSHOTS = 50
# T2704: the copies made before a restore, an Undo or a field conversion are kept like
# manual ones, so all of them together have a ceiling too (in one shared database)
MAX_KEPT_SNAPSHOTS = 100
MAX_KEPT_BYTES = 20 * 1024 ** 3


class SnapshotsFull(HTTPException):
    def __init__(self):
        super().__init__(409, "This workspace keeps too many snapshots, counting those made before "
                              "restores. Delete old ones in Settings > Snapshots and try again.")


def _require_kept_room(cur, tenant_id):
    cur.execute("SELECT count(*), coalesce(sum(size_bytes), 0) FROM panel.snapshots WHERE tenant_id = %s "
                "AND kind = 'snapshot' AND NOT auto AND status <> 'failed'", (tenant_id,))
    count, size = cur.fetchone()
    if count >= MAX_KEPT_SNAPSHOTS or size >= MAX_KEPT_BYTES:
        raise SnapshotsFull()


def start_snapshot(tenant_id, label, actor):
    """Register the snapshot as 'creating' and do the copy in a thread (T1046).

    The copy is one long transaction — 26 tables and 142 MB on northwind — and it
    used to run inside the request, so the browser aborted at its own timeout
    while Postgres carried on: an error message over a snapshot that in fact
    existed. Returning the row immediately means the UI has something true to
    show from the first second, and the deadline stops being the client's.

    The registry row is committed BEFORE the copy starts, so row and schema are
    no longer atomic. That is the deliberate trade: an interrupted job leaves a
    'creating' row, which _sweep_stale_creating turns into 'failed' — visible
    and deletable — whereas the old shape could leave an orphan schema nobody
    could see. valid_snapshot_schema only accepts 'ready', so a half-copied
    schema is never browsable."""
    app_ids, schema = _plan_snapshot(tenant_id)
    app_id = app_ids[0]
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            # T2429: one copy per tenant at a time. Every click started another
            # full copy of the tenant in parallel. The advisory lock serialises
            # the check-and-insert across workers; the 'creating' row is the
            # lock that outlives this transaction.
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                        ("edablo.snapshot." + str(tenant_id),))
            _sweep_stale_creating(cur)
            cur.execute("SELECT 1 FROM panel.snapshots WHERE tenant_id = %s "
                        "AND status = 'creating' LIMIT 1", (tenant_id,))
            if cur.fetchone():
                raise SnapshotBusy("A snapshot of this workspace is already being created")
            # T2404: a copy reads the whole workspace and the copies share one database.
            # Across all workspaces at most MAX_PARALLEL_COPIES run; a person can hold
            # MAX_MANUAL_SNAPSHOTS manual ones (LIVE today: 9 at most, 170 MB the largest).
            cur.execute("SELECT count(*) FROM panel.snapshots WHERE status = 'creating'")
            if cur.fetchone()[0] >= MAX_PARALLEL_COPIES:
                raise SnapshotBusy("Other snapshots are being created right now. Try again in a minute.")
            cur.execute("SELECT count(*) FROM panel.snapshots WHERE tenant_id = %s AND kind = 'snapshot' "
                        "AND NOT auto AND status <> 'failed'", (tenant_id,))   # T2448: a failed copy is not a snapshot
            if cur.fetchone()[0] >= MAX_MANUAL_SNAPSHOTS:
                raise SnapshotBusy("This workspace already has %d manual snapshots. Delete one before creating another." % MAX_MANUAL_SNAPSHOTS)
            cur.execute(
                "INSERT INTO panel.snapshots "
                "(tenant_id, schema_name, label, created_by, app_id, table_count, size_bytes, status, auto) "
                "VALUES (%s,%s,%s,%s,%s,0,0,'creating',false) "
                "RETURNING id, tenant_id, schema_name, label, created_at, created_by, "
                "app_id, table_count, size_bytes, status, auto",
                (tenant_id, schema, (label or "").strip(), actor or "", app_id),
            )
            row = cur.fetchone()
    finally:
        conn.close()

    snap_id = row[0]
    # T2436: resolved HERE -- the thread does not see the request's beta channel.
    from .tenant_paths import tenant_data_root
    threading.Thread(target=_run_snapshot_job, daemon=True,
                     args=(snap_id, tenant_id, app_ids, schema,
                           tenant_data_root(tenant_id))).start()
    return _row_to_dict(row)


@contextmanager
def _deadline(conn, seconds):
    """Cancels what `conn` is running once `seconds` are over; yields a list that is not empty
    then. Again every 5 s: a cancel that falls between two statements does nothing."""
    done, over = threading.Event(), []

    def watch():
        if done.wait(max(0.01, seconds)):
            return
        over.append(True)
        while True:
            try:
                conn.cancel()
            except Exception:
                swallow("snapshot_manager._deadline.cancel")
            if done.wait(5):
                return
    t = threading.Thread(target=watch, daemon=True)
    t.start()
    try:
        yield over
    finally:
        done.set()
        t.join()            # nothing may cancel the clean-up that follows on the same connection


def _run_snapshot_job(snap_id, tenant_id, app_ids, schema, data_root=None):
    """Thread body for start_snapshot. Never raises into the caller: the
    outcome is written to the registry row, which is the only thing the UI
    watches."""
    from . import copy_freeze
    start, over = time.monotonic(), []
    flows, _unread = copy_freeze.read_automations(tenant_id, JOB_READ_LIMIT)     # T2636: over HTTP, so before the transaction
    conn = _conn()
    try:
        conn.autocommit = False
        with _deadline(conn, JOB_LIMIT - (time.monotonic() - start)) as over, conn.cursor() as cur:
            copied, size = _copy_tenant_into_schema(cur, tenant_id, app_ids, schema, data_root, flows=flows)
            cur.execute(
                "UPDATE panel.snapshots SET status='ready', table_count=%s, size_bytes=%s "
                "WHERE id=%s",
                (copied, size, snap_id),
            )
        conn.commit()
        _invalidate_valid_cache()
    except Exception as e:
        try:
            conn.rollback()
        # T1125: the error worth reporting is `e`, and the three steps below say
        # what became of it.
        # silent-ok: rolling back an already-failed connection is cleanup of a thing that is gone
        except Exception:
            pass
        # T2513: the label is shown in Settings -- our own sentence, or a general one.
        from .copy_package import CopyError   # lazy, as above: it imports this module's callers
        if over:
            e = CopyError("Stopped after %d minutes" % (JOB_LIMIT // 60))
        why = public_text(e, "Snapshot failed", "snapshot_manager._run_snapshot_job", own=(CopyError,))[:120]
        # The schema and the row are cleaned in separate transactions: a failed
        # DROP must not also lose the row that tells the owner what happened.
        try:
            with conn, conn.cursor() as cur2:
                cur2.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)))
        except Exception:
            # T1125: the half-copied schema stays on disk, counted by nothing and
            # owned by no registry row. Nobody goes looking for a schema whose
            # snapshot is marked failed, so this is how the database fills up
            # quietly over months.
            swallow("snapshot_manager._run_snapshot_job.drop_schema",
                    schema=schema, snapshot_id=snap_id)
        try:
            with conn, conn.cursor() as cur3:
                cur3.execute(
                    "UPDATE panel.snapshots SET status='failed', label = "
                    "CASE WHEN label = '' THEN %s ELSE label || ' — ' || %s END "
                    "WHERE id=%s",
                    (why, why, snap_id),
                )
        except Exception:
            # T1125: the worst of the five. The row stays at 'creating', which is
            # the one state the UI treats as LIVE -- so a job that died minutes
            # ago spins in the owner's face until _sweep_stale_creating gets to
            # it, and the reason it died is never written down anywhere.
            swallow("snapshot_manager._run_snapshot_job.mark_failed",
                    snapshot_id=snap_id, schema=schema)
    finally:
        try:
            conn.close()
        # T1125: every outcome worth reporting has been written to the registry
        # row above; reporting this would only bury that.
        # silent-ok: a connection that refuses to close is already broken
        except Exception:
            pass


def _sweep_stale_creating(cur):
    """A deploy (or a crash) mid-copy kills the thread but leaves the row at
    'creating', where it would spin in the UI forever. Anything past the cutoff
    is marked failed so the owner sees a dead job instead of a live one; the
    schema, if any, is dropped by the delete that follows from the UI."""
    cur.execute(
        "UPDATE panel.snapshots SET status='failed' "
        "WHERE status='creating' AND created_at < now() - interval '%s minutes'"
        % int(_STALE_CREATING_MIN)
    )


def delete_snapshot(tenant_id, snap_id):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            cur.execute(
                "SELECT schema_name, status FROM panel.snapshots WHERE id = %s AND tenant_id = %s",
                (snap_id, tenant_id),
            )
            r = cur.fetchone()
            if not r:
                return False
            # Dropping the schema out from under a running copy would fail the
            # job in a confusing way; a stale row is failed by the sweep first.
            if r[1] == 'creating':
                raise ValueError("This snapshot is still being created")
            schema = r[0]
            cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(schema)))
            cur.execute("DELETE FROM panel.snapshots WHERE id = %s AND tenant_id = %s",
                        (snap_id, tenant_id))
        _invalidate_valid_cache()
        return True
    finally:
        conn.close()


def _invalidate_valid_cache():
    with _LOCK:
        _VALID_CACHE["ts"] = 0.0
        _VALID_CACHE["schemas"] = {}


def _snapshot_registry():
    """{schema_name: (tenant_id, kind)} of every READY snapshot. Cached (30 s)
    for the per-request middleware check."""
    now = time.time()
    with _LOCK:
        fresh = (now - _VALID_CACHE["ts"]) < _VALID_TTL
        cached = _VALID_CACHE["schemas"]
    if fresh:
        return cached
    try:
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                _ensure_registry(cur)
                cur.execute("SELECT schema_name, tenant_id, kind FROM panel.snapshots "
                            "WHERE status = 'ready' AND kind <> 'copy'")   # T2436
                schemas = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
        finally:
            conn.close()
    except (PgError, HTTPException, RuntimeError, OSError):
        # T1300: registry unreachable -> answer from the last good list. Counted,
        # because "still valid" is exactly what a stale answer looks like.
        swallow("snapshot_manager.valid_snapshot_schema")
        return cached
    with _LOCK:
        _VALID_CACHE["ts"] = now
        _VALID_CACHE["schemas"] = schemas
    return schemas


def snapshot_info(schema, tenant_id):
    """T2429: {"kind": ...} if `schema` is a ready snapshot OF `tenant_id`, else
    None. A snapshot of another tenant answers exactly like one that does not
    exist -- no oracle. Format-guarded before any DB hit."""
    if not schema or not tenant_id or not SNAPSHOT_SCHEMA_RE.match(schema):
        return None
    hit = _snapshot_registry().get(schema)
    if not hit or hit[0] != tenant_id:
        return None
    return {"kind": hit[1] or "snapshot"}


def valid_snapshot_schema(schema, tenant_id):
    """True if `schema` is a known, ready snapshot of `tenant_id`. T2429: the
    tenant is REQUIRED -- the old global form let any tenant's session browse
    any other tenant's snapshot by name."""
    return snapshot_info(schema, tenant_id) is not None
