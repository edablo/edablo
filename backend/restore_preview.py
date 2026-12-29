# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/restore_preview.py  (T2417)
# What a snapshot restore WILL do, before it does anything. Read-only.
#
# The screen used to show the structure diff and then say "Rows are not rewound
# here" while restore_schema rewound every row of every table. This module is
# the one place that answers, in numbers the screen turns into words:
#   * what changes   -- per field (the structure diff of schema_restore)
#   * what is lost   -- per field that disappears or converts: how many rows
#                       hold a value, and where that value goes
#   * what stays     -- rows (structure-only restore), options added since,
#                       tables created after the point
#   * with_data      -- per table: rows that come back, go back, are removed
#   * who may do it  -- the data rewind is the REAL owner outside View-As
# It never writes: the one connection it opens is set READ ONLY, so a bug here
# can only fail, not change anything.
from psycopg2 import sql

from .pg import pg_connect
from . import sql_ident as _sid
from . import schema_restore as sr
from .permissions_common import gate_roles
from .snapshot_manager import shown_label
from .tenant_manager import get_tenant

# Types Baserow computes: nothing is LOST when such a field goes, it is derived
# from other fields and comes back the moment the field is recreated.
COMPUTED_TYPES = {"formula", "count", "rollup", "lookup", "created_on", "created_by",
                  "last_modified", "last_modified_by", "autonumber", "uuid"}


def _conn():
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def trash_hours():
    """How long Baserow keeps a deleted field restorable (one source: the Raw
    Data trash screen reads the same constant)."""
    try:
        from .router_rawdata_fields import _TRASH_HOURS
        return int(_TRASH_HOURS)
    except (ImportError, ValueError, TypeError):
        return 72


def may_rewind_data(current):
    """(allowed, reason). Judged on the server: the REAL owner, and not while an
    owner is browsing as another role (gate_roles narrows to the previewed set,
    which never contains 'owner')."""
    from .permissions_common import effective_roles
    if "owner" not in effective_roles(current):
        return False, "owner_only"
    if "owner" not in gate_roles(current):
        return False, "view_as"
    return True, None


def tenant_name(tenant_id):
    t = get_tenant(tenant_id) or {}
    return (t.get("name") or tenant_id or "").strip()


def name_matches(tenant_id, typed):
    """Typed confirmation: the company name, case and outer spaces ignored."""
    want = tenant_name(tenant_id).casefold()
    return bool(want) and (typed or "").strip().casefold() == want


# --------------------------------------------------------------------------- #
# counting
# --------------------------------------------------------------------------- #
def _has_table(cur, schema, table):
    cur.execute("SELECT 1 FROM information_schema.tables "
                "WHERE table_schema=%s AND table_name=%s", (schema, table))
    return cur.fetchone() is not None


def _has_column(cur, schema, table, column):
    cur.execute("SELECT 1 FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s AND column_name=%s",
                (schema, table, column))
    return cur.fetchone() is not None


def rows_with_value(cur, schema, table_id, field_id, ftype):
    """Rows (not in the row trash) of one field that hold a value in SCHEMA, or
    None when it cannot be known (computed type, junction not in the point).
    Link and multi-select values live in junctions, not in the row."""
    if ftype in COMPUTED_TYPES:
        return None
    table = _sid.tbl(table_id)
    if not _has_table(cur, schema, table):
        return None
    S, T = sql.Identifier(schema), sql.Identifier(table)
    if ftype == "multiple_select":
        j = _sid.mselect(field_id)
        rc, _oc = _sid.mselect_cols(field_id, table_id)
        if not _has_table(cur, schema, j):
            return None
        cur.execute(sql.SQL(
            "SELECT count(DISTINCT j.{rc}) FROM {S}.{j} j JOIN {S}.{T} r ON r.id = j.{rc} "
            "WHERE NOT r.trashed").format(S=S, j=sql.Identifier(j), T=T,
                                          rc=sql.Identifier(rc)))
        return int(cur.fetchone()[0] or 0)
    if ftype == "link_row":
        if not _has_table(cur, schema, "database_linkrowfield"):
            return None
        cur.execute(sql.SQL(
            "SELECT link_row_relation_id, link_row_table_id, link_row_related_field_id "
            "FROM {S}.database_linkrowfield WHERE field_ptr_id = %s").format(S=S),
            (int(field_id),))
        r = cur.fetchone()
        if not r or not r[0]:
            return None
        rid, rtid, rfid = r
        j = _sid.rel(rid)
        if not _has_table(cur, schema, j):
            return None
        src, _tgt = _sid.link_relation_cols(table_id, rtid, field_id, rfid)
        cur.execute(sql.SQL(
            "SELECT count(DISTINCT j.{src}) FROM {S}.{j} j JOIN {S}.{T} r ON r.id = j.{src} "
            "WHERE NOT r.trashed").format(S=S, j=sql.Identifier(j), T=T,
                                          src=sql.Identifier(src)))
        return int(cur.fetchone()[0] or 0)
    col = _sid.col(field_id)
    if not _has_column(cur, schema, table, col):
        return None
    C = sql.Identifier(col)
    if ftype == "boolean":
        pred = sql.SQL("r.{c} IS TRUE").format(c=C)
    else:
        # text '' , an empty file list '[]' and an empty json '{}' are "no value"
        pred = sql.SQL("r.{c} IS NOT NULL AND r.{c}::text NOT IN ('', '[]', '{{}}')").format(c=C)
    cur.execute(sql.SQL("SELECT count(*) FROM {S}.{T} r WHERE NOT r.trashed AND {p}")
                .format(S=S, T=T, p=pred))
    return int(cur.fetchone()[0] or 0)


def table_row_changes(cur, snap_schema, table_id):
    """{back, revert, remove, live_total, point_total} for a data rewind of one
    table: rows deleted since that come back, rows edited since that go back,
    rows created since that are removed. Same columns the rewind compares.

    A row deleted in the panel is NOT gone: Baserow sets `trashed` and keeps it.
    So "deleted since" = visible at the point and missing or trashed live, and
    the trashed flag itself is not an edit (beta 2026-12-17: 500 deleted rows
    were counted as "go back" and none as "come back")."""
    from .recovery_restore import _compare_cols
    table = _sid.tbl(table_id)
    s, t = sql.Identifier(snap_schema), sql.Identifier(table)
    cur.execute(sql.SQL("SELECT count(*) FROM {s}.{t} s LEFT JOIN public.{t} l ON l.id=s.id "
                        "WHERE NOT s.trashed AND (l.id IS NULL OR l.trashed)").format(s=s, t=t))
    back = int(cur.fetchone()[0] or 0)
    cur.execute(sql.SQL("SELECT count(*) FROM public.{t} l LEFT JOIN {s}.{t} s ON s.id=l.id "
                        "WHERE NOT l.trashed AND (s.id IS NULL OR s.trashed)").format(s=s, t=t))
    remove = int(cur.fetchone()[0] or 0)
    # The preview runs BEFORE the structure is put back, so a column whose type
    # changed since the point (number -> text) holds two types: compare as text,
    # or Postgres refuses the comparison (numeric = text). The rewind itself
    # compares after the structure restore, when the types agree again.
    cols = [c for c in _compare_cols(cur, snap_schema, table) if c != "trashed"]
    if cols:
        pred = sql.SQL("ROW({}) IS DISTINCT FROM ROW({})").format(
            sql.SQL(", ").join(sql.SQL("s.{}::text").format(sql.Identifier(c)) for c in cols),
            sql.SQL(", ").join(sql.SQL("l.{}::text").format(sql.Identifier(c)) for c in cols))
    else:
        pred = sql.SQL("false")
    cur.execute(sql.SQL("SELECT count(*) FROM {s}.{t} s JOIN public.{t} l ON l.id=s.id "
                        "WHERE NOT s.trashed AND NOT l.trashed AND {p}").format(s=s, t=t, p=pred))
    revert = int(cur.fetchone()[0] or 0)
    cur.execute(sql.SQL("SELECT count(*) FROM {s}.{t} WHERE NOT trashed").format(s=s, t=t))
    point_total = int(cur.fetchone()[0] or 0)
    cur.execute(sql.SQL("SELECT count(*) FROM public.{t} WHERE NOT trashed").format(t=t))
    live_total = int(cur.fetchone()[0] or 0)
    return {"back": back, "revert": revert, "remove": remove,
            "point_total": point_total, "live_total": live_total}


def _point_meta(cur, tenant_id, schema):
    cur.execute("SELECT label, created_at FROM panel.snapshots "
                "WHERE tenant_id=%s AND schema_name=%s", (tenant_id, schema))
    r = cur.fetchone()
    if r:
        return {"label": shown_label(r[0]), "at": r[1].isoformat() if r[1] else None}
    return {"label": "", "at": None}


def _option_split(row):
    """(come_back, kept) option VALUES of a select field: options of the point
    missing live (they return) and options added since (a structure restore
    keeps them, so no cell loses its value)."""
    pv = [o["value"] for o in (row.get("point_options") or [])]
    lv = [o["value"] for o in (row.get("live_options") or [])]
    return [v for v in pv if v not in lv], [v for v in lv if v not in pv]


# --------------------------------------------------------------------------- #
# the preview
# --------------------------------------------------------------------------- #
def preview(tenant_id, snap_schema, with_data, current):
    diff = sr.schema_diff(tenant_id, snap_schema)   # validates the point
    allowed, why_not = may_rewind_data(current)
    fields = []
    data = None
    conn = _conn()
    try:
        conn.set_session(readonly=True)
        with conn, conn.cursor() as cur:
            meta = _point_meta(cur, tenant_id, snap_schema)
            for r in diff["fields"]:
                if r["status"] == "same":
                    continue
                st, tid, fid = r["status"], r["table_id"], r["field_id"]
                item = {"field_id": fid, "table_id": tid, "status": st,
                        "name": r["point_name"] or r["live_name"],
                        "live_name": r["live_name"], "point_name": r["point_name"],
                        "point_type": r["point_type"], "live_type": r["live_type"],
                        "reversibility": r["reversibility"],
                        "blocked_reason": r["blocked_reason"],
                        "trash_state": r["trash_state"]}
                if st == "added":
                    # Goes to the trash; its values with it.
                    item["live_values"] = rows_with_value(cur, "public", tid, fid, r["live_type"])
                elif st == "deleted":
                    item["point_values"] = rows_with_value(cur, snap_schema, tid, fid,
                                                           r["point_type"])
                    # A recreated link field gets a new relation: the point's
                    # links are under the old one and do not follow.
                    item["links_lost"] = (r["reversibility"] == "new_id"
                                          and r["point_type"] == "link_row")
                elif st == "type_changed":
                    item["live_values"] = rows_with_value(cur, "public", tid, fid, r["live_type"])
                if r["point_type"] in ("single_select", "multiple_select") and \
                        st in ("options_changed", "settings_changed", "renamed"):
                    back, kept = _option_split(r)
                    item["options_back"], item["options_kept"] = back, kept
                fields.append(item)

            if with_data:
                from .recovery_restore import _schema_tenant_tables
                from .tenant_context import require_table_for_restore
                live_ids = {t["id"]: t["name"] for t in diff["tables"]}
                tables = []
                for t in _schema_tenant_tables(cur, snap_schema, tenant_id):
                    if t not in live_ids:
                        continue
                    try:
                        require_table_for_restore(int(t), tenant_id)
                    # silent-ok: a table that left the tenant since the point is not rewound; the restore skips it the same way
                    except Exception:
                        continue
                    c = table_row_changes(cur, snap_schema, t)
                    c.update({"id": t, "name": live_ids[t]})
                    tables.append(c)
                data = {
                    "tables": tables,
                    "back": sum(t["back"] for t in tables),
                    "revert": sum(t["revert"] for t in tables),
                    "remove": sum(t["remove"] for t in tables),
                }
    finally:
        conn.close()

    drift = fields
    blocked = [f for f in drift if f["reversibility"] == "blocked"]
    out = {
        "schema": snap_schema,
        "point": meta,
        "partial": diff["partial"],
        "with_data": bool(with_data),
        "fields": drift,
        "tables": diff["tables"],
        "tables_only_in_point": diff["tables_only_in_point"],
        "tables_only_live": diff["tables_only_live"],
        "ack_deletes": sorted(f["field_id"] for f in drift if f["status"] == "added"),
        "structure_changes": len(drift),
        "blocked": len(blocked),
        "trash_hours": trash_hours(),
        "may_rewind_data": allowed,
        "rewind_denied": why_not,
        "data": data,
    }
    if allowed:
        # Only the owner is asked to type it, so only the owner is told it.
        out["confirm_name"] = tenant_name(tenant_id)
    return out
