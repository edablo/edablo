# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/schema_restore.py  (T1069)
# Structure diff + exact structural restore for one tenant, over a frozen point
# (a Snapshots snapshot or a Recovery sandbox — both are snap_* schemas).
#
# What this adds to T71. recovery_manager restores DATA: it upserts rows over
# the INTERSECTION of columns present in both schemas, and never touches
# structure. So a field deleted after the point drops out of that intersection
# and the restore silently hands back "then, minus the deleted columns" with no
# warning that it happened. This module makes the drift visible (schema_diff)
# and reversible (restore_schema).
#
# Exact-state semantics (the maintainer, 2026-08-18): a restore brings the tenant back to
# EXACTLY the point, not to a merge of the point into now. Fields ADDED after
# the point are DELETED — through the Baserow trash, so the destructive half
# stays reversible, and only after the caller has acknowledged them by id.
#
# Structure ALWAYS travels through Baserow's own REST API, never raw SQL on
# database_field: a raw write desyncs the field cache, the FieldDependency graph
# and every formula that reads the field. The one thing raw SQL is used for here
# is READING the frozen metadata out of the snapshot schema, which is the only
# place it exists.
import json
import re

from psycopg2 import sql

from .public_errors import bulk_error_text   # T2513
from .pg import pg_connect
from . import sql_ident as _sid
from . import snapshot_manager as sm
from . import recovery_manager as rm
from . import audit
from .baserow_admin import _br_j
from .tenant_manager import (tenant_app_ids, invalidate_tenant_cache,
                             tenant_identity_table_id)
from .tenant_context import require_table_in_tenant, require_table_for_restore
from .access_audit import keep_field_settings
from .rawdata_common import invalidate_schema_cache
from .recovery_common import _tables_changed
# T2417: the value helpers live in schema_restore_values (size cap); re-exported
# because callers and tests name them through this module.
from .schema_restore_values import (_UNFILLABLE_TYPES, _fill_created,  # noqa: F401
                                    _remap_options, merged_options)


def _conn():
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


# --------------------------------------------------------------------------- #
# Field type: django_content_type.model -> the type string Baserow's REST API
# speaks. There is no mechanical rule between the two ('createdonfield' is
# 'created_on' but 'autonumberfield' is 'autonumber'), so the map is explicit.
# It was read off the live instance rather than transcribed from docs, and
# test_schema_diff.py fails the moment Baserow grows a type that is missing
# here — the alternative is a restore that quietly skips the new type.
# --------------------------------------------------------------------------- #
FIELD_TYPE_BY_MODEL = {
    "aifield": "ai",
    "autonumberfield": "autonumber",
    "booleanfield": "boolean",
    "buttonfield": "button",
    "countfield": "count",
    "createdbyfield": "created_by",
    "createdonfield": "created_on",
    "datefield": "date",
    "durationfield": "duration",
    "emailfield": "email",
    "filefield": "file",
    "formulafield": "formula",
    "lastmodifiedbyfield": "last_modified_by",
    "lastmodifiedfield": "last_modified",
    "linkrowfield": "link_row",
    "longtextfield": "long_text",
    "lookupfield": "lookup",
    "multiplecollaboratorsfield": "multiple_collaborators",
    "multipleselectfield": "multiple_select",
    "numberfield": "number",
    "passwordfield": "password",
    "phonenumberfield": "phone_number",
    "ratingfield": "rating",
    "rollupfield": "rollup",
    "singleselectfield": "single_select",
    "textfield": "text",
    "urlfield": "url",
    "uuidfield": "uuid",
}

# Not field types at all: the abstract base and a form-view join model that
# happens to inherit from it. They must never appear as a field's type.
NON_FIELD_MODELS = {"field", "formvieweditrowfield"}

# Columns Baserow COMPUTES. Sending them back is ignored at best and rejected at
# worst, and comparing them fills the diff with noise — a formula's internal
# representation changes when an unrelated field is renamed, which is not a
# structure change anybody made.
_DERIVED_PARAM_COLS = {
    "database_formulafield": {
        "error", "formula_type", "old_formula_with_field_by_id", "version",
        "internal_formula", "requires_refresh_after_insert",
        "array_formula_type", "nullable", "needs_periodic_update",
    },
    # Plumbing Baserow allocates per relation: two link fields pointing at the
    # same table differ here, so comparing them would call every recreated link
    # field "changed" forever.
    "database_linkrowfield": {"link_row_relation_id", "link_row_related_field_id"},
    # Derived from the ids beside them; renaming the target changes the name
    # without changing what is looked up.
    "database_lookupfield": {"through_field_name", "target_field_name"},
}

_SUBTYPE_PK_COLS = ("field_ptr_id", "formulafield_ptr_id")


def _ptr_col(cur, schema, table):
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema=%s AND table_name=%s AND column_name = ANY(%s)",
        (schema, table, list(_SUBTYPE_PK_COLS)),
    )
    r = cur.fetchone()
    return r[0] if r else None


def _param_tables(model, ptr_by_table):
    """Subtype tables holding MODEL's parameters, parent first. count / rollup /
    lookup descend from FormulaField, so their settings are split across
    database_formulafield (formatting) and their own table (what to aggregate)."""
    own = "database_" + model
    if ptr_by_table.get(own) == "formulafield_ptr_id":
        return ["database_formulafield", own]
    return [own]


def _derived_for(table, model):
    skip = set(_DERIVED_PARAM_COLS.get(table, ()))
    if table == "database_formulafield" and model != "formulafield":
        # A count/rollup/lookup writes its own `formula`; it is output, not input.
        skip.add("formula")
    return skip


def _read_params(cur, schema, models_by_fid, ptr_by_table, present):
    """{field_id: {param: value}} for every field in MODELS_BY_FID, read from
    SCHEMA. A subtype table missing from the schema (a pre-S1 snapshot, or a
    field type newer than the point) simply contributes nothing."""
    wanted = {}      # table -> [field ids]
    for fid, model in models_by_fid.items():
        for t in _param_tables(model, ptr_by_table):
            if t in present:
                wanted.setdefault(t, []).append(fid)
    out = {fid: {} for fid in models_by_fid}
    for table, ids in wanted.items():
        pk = ptr_by_table.get(table)
        if not pk:
            continue
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position",
            (schema, table),
        )
        cols = [r[0] for r in cur.fetchall() if r[0] not in _SUBTYPE_PK_COLS]
        if not cols:
            continue
        sel = sql.SQL(", ").join([sql.Identifier(pk)] + [sql.Identifier(c) for c in cols])
        cur.execute(sql.SQL("SELECT {} FROM {}.{} WHERE {} = ANY(%s)").format(
            sel, sql.Identifier(schema), sql.Identifier(table), sql.Identifier(pk)), (ids,))
        for row in cur.fetchall():
            fid = row[0]
            skip = _derived_for(table, models_by_fid.get(fid, ""))
            for name, val in zip(cols, row[1:]):
                if name not in skip:
                    out[fid][name] = _jsonable(val)
    return out


def _jsonable(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, (list, tuple)):
        # T2432: an ARRAY column (multiple_select_default is int8[]) is a list in
        # the REST payload too. str() gave "[]", which Baserow refuses with
        # "Expected a list of items" -- measured on the Undo of a renamed
        # multi-select field, so the rename was never taken back.
        return [_jsonable(x) for x in v]
    return str(v)


def _rest_params(params):
    """PARAMS as a Baserow REST body: drop None, and turn an array written down
    as text by an older restore ("[]", "[1, 2]") back into a list. The undo
    entries already stored carry that text, so the Undo has to read it."""
    out = {}
    for k, v in (params or {}).items():
        if v is None:
            continue
        if isinstance(v, str) and k.endswith("_default") and v.startswith("[") and v.endswith("]"):
            try:
                v = json.loads(v)
            except ValueError:
                continue
        out[k] = v
    return out


def _read_fields(cur, schema, table_ids):
    """{field_id: {...}} for the live (non-trashed) fields of TABLE_IDS in
    SCHEMA, with their type resolved through public.django_content_type.

    The content type table is deliberately NOT frozen into a snapshot: Django
    only ever appends to it, so an id captured months ago still resolves, and a
    frozen copy would shadow the live one for every unqualified read made while
    browsing the snapshot."""
    if not table_ids:
        return {}
    cur.execute(
        sql.SQL('SELECT f.id, f.name, f.table_id, f."primary", f.description, ct.model, f."order" '
                'FROM {}.database_field f '
                'JOIN public.django_content_type ct ON ct.id = f.content_type_id '
                'WHERE f.table_id = ANY(%s) AND f.trashed = false').format(sql.Identifier(schema)),
        (list(table_ids),),
    )
    out = {}
    for fid, name, tid, prim, desc, model, order in cur.fetchall():
        if model in NON_FIELD_MODELS:
            continue
        out[int(fid)] = {
            "id": int(fid), "name": name, "table_id": int(tid),
            "primary": bool(prim), "description": desc,
            "model": model, "type": FIELD_TYPE_BY_MODEL.get(model, model),
            "known_type": model in FIELD_TYPE_BY_MODEL,
            "order": order,
        }
    return out


def _read_options(cur, schema, field_ids):
    """{field_id: [{id,value,color,order}]} — select options, order-stable."""
    if not field_ids:
        return {}
    cur.execute(
        sql.SQL("SELECT field_id, id, value, color, \"order\" FROM {}.database_selectoption "
                "WHERE field_id = ANY(%s) ORDER BY field_id, \"order\", id")
        .format(sql.Identifier(schema)),
        (list(field_ids),),
    )
    out = {}
    for fid, oid, value, color, order in cur.fetchall():
        out.setdefault(int(fid), []).append(
            {"id": int(oid), "value": value, "color": color, "order": _jsonable(order)})
    return out


def _opts_comparable(opts):
    """Options compared by VALUE and COLOUR, in order — deliberately NOT by id.

    database_selectoption is hard-deleted, so an option removed after the point
    can never be handed its old id back (Baserow allocates a fresh one). Keeping
    the id in the comparison made this row permanently unresolvable: restore,
    and the screen still says "options changed" about options that now read
    exactly like the point's — a diff that cannot converge teaches the owner to
    ignore it. The id difference is not lost, it is handled where it actually
    bites: _option_map re-points the restored cells."""
    return [(o["value"], o["color"]) for o in (opts or [])]


# --------------------------------------------------------------------------- #
# Owning the point
# --------------------------------------------------------------------------- #
def owned_point(cur, tenant_id, schema):
    """'snapshot' | 'recovery' | None. A structure diff is offered over BOTH
    kinds of frozen point: they are the same schema shape, and the Snapshots tab
    is where an owner actually lands when something went missing."""
    if not schema or not re.match(r"^snap_[a-z0-9_]+$", schema):
        return None
    sm._ensure_registry(cur)
    cur.execute("SELECT kind FROM panel.snapshots "
                "WHERE tenant_id=%s AND schema_name=%s AND status='ready'", (tenant_id, schema))
    r = cur.fetchone()
    if r:
        return "recovery" if r[0] == "recovery" else "snapshot"
    rm._ensure_registry(cur)
    cur.execute("SELECT 1 FROM panel.recovery_jobs "
                "WHERE tenant_id=%s AND snap_schema=%s AND status='ready' LIMIT 1",
                (tenant_id, schema))
    return "recovery" if cur.fetchone() else None


def _schema_tables(cur, schema, tenant_id):
    """{table_id: name} for the tenant's non-trashed tables recorded in SCHEMA,
    MINUS the tenant identity ('users') table.

    That exclusion is not cosmetic. This map decides what the structure diff
    compares and therefore what the restore is allowed to change, and the
    identity table is where login and capabilities live: its columns are
    resolved BY CANONICAL NAME (tenant_manager._tenant_user_fieldmap), so
    trashing one because it postdates the point would not "revert a field", it
    would break authentication for the tenant. A platform migration that adds a
    users column (2FA, must_reset) is exactly the drift that would show up here.

    Everything else in this pipeline already excludes it — snapshot_manager
    skips its DATA, recovery_open.sh takes an EXCLUDE_TID argument, and
    tenant_identity_table_id documents itself as the single source of the rule.
    The diff was the one place that read database_table metadata directly and
    so never applied it: the users table has no data table inside a snapshot,
    but its database_field rows are frozen like everyone else's, which is how
    it reached a destructive path. T1069 lists it under NON-GOALS."""
    app_ids = [int(a) for a in (tenant_app_ids(tenant_id) or [])]
    if not app_ids:
        return {}
    cur.execute(
        sql.SQL("SELECT id, name FROM {}.database_table "
                "WHERE database_id = ANY(%s) AND trashed = false").format(sql.Identifier(schema)),
        (app_ids,),
    )
    from .platform_tables import private_table_ids
    hidden = set(private_table_ids(tenant_id))   # T723 S0: management-private tables
    users_tid = tenant_identity_table_id(tenant_id)
    if users_tid:
        hidden.add(int(users_tid))
    return {int(r[0]): r[1] for r in cur.fetchall() if int(r[0]) not in hidden}


def _trash_state(cur, field_ids):
    """{field_id: 'live'|'trashed'|'restorable'|'gone'}.

    'restorable' is the only state that returns a field WITH its original id and
    its values: Baserow's soft delete keeps database_field, keeps the physical
    field_XXXXX column, and keeps a core_trashentry that the trash API can act
    on. Once that entry is marked for permanent deletion the column is on its
    way out and only a recreate is left."""
    if not field_ids:
        return {}
    cur.execute(
        "SELECT f.id, f.trashed, te.id IS NOT NULL, "
        "       COALESCE(te.should_be_permanently_deleted, false) "
        "FROM database_field f "
        "LEFT JOIN core_trashentry te ON te.trash_item_type = 'field' "
        "  AND te.trash_item_id = f.id AND te.should_be_permanently_deleted = false "
        "WHERE f.id = ANY(%s)",
        (list(field_ids),),
    )
    out = {}
    for fid, trashed, has_entry, purging in cur.fetchall():
        if not trashed:
            out[int(fid)] = "live"
        elif has_entry and not purging:
            out[int(fid)] = "restorable"
        else:
            out[int(fid)] = "trashed"
    for fid in field_ids:
        out.setdefault(int(fid), "gone")
    return out


# --------------------------------------------------------------------------- #
# S2 — the diff
# --------------------------------------------------------------------------- #
def schema_diff(tenant_id, snap_schema):
    """Per-field structure drift between a frozen point and live, plus what it
    would take to reverse each row. Read-only."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            kind = owned_point(cur, tenant_id, snap_schema)
            if not kind:
                raise ValueError("Restore point not found")
            partial = not sm.field_params_frozen(cur, snap_schema)

            snap_tables = _schema_tables(cur, snap_schema, tenant_id)
            live_tables = _schema_tables(cur, "public", tenant_id)
            both = sorted(set(snap_tables) & set(live_tables))
            only_snap = sorted(set(snap_tables) - set(live_tables))
            only_live = sorted(set(live_tables) - set(snap_tables))

            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=%s",
                (snap_schema,))
            present = {r[0] for r in cur.fetchall()}
            ptr_by_table = {}
            for t in set(sm.field_subtype_tables(cur)) | present:
                if t.startswith("database_") and t.endswith("field"):
                    p = _ptr_col(cur, "public", t)
                    if p:
                        ptr_by_table[t] = p

            snap_f = _read_fields(cur, snap_schema, both)
            live_f = _read_fields(cur, "public", both)
            snap_p = _read_params(cur, snap_schema, {k: v["model"] for k, v in snap_f.items()},
                                  ptr_by_table, present)
            live_p = _read_params(cur, "public", {k: v["model"] for k, v in live_f.items()},
                                  ptr_by_table, set(ptr_by_table))
            snap_o = _read_options(cur, snap_schema, list(snap_f))
            live_o = _read_options(cur, "public", list(live_f))
            gone = [fid for fid in snap_f if fid not in live_f]
            state = _trash_state(cur, gone)

            rows = []
            for fid, sf in snap_f.items():
                lf = live_f.get(fid)
                if lf is None:
                    st = state.get(fid, "gone")
                    rows.append(_row(sf, None, snap_p.get(fid, {}), {},
                                     snap_o.get(fid, []), [],
                                     status="deleted",
                                     reversibility=("full" if st == "restorable" else "new_id"),
                                     trash_state=st, partial=partial))
                    continue
                rows.append(_diff_row(sf, lf, snap_p.get(fid, {}), live_p.get(fid, {}),
                                      snap_o.get(fid, []), live_o.get(fid, []), partial))
            for fid, lf in live_f.items():
                if fid in snap_f:
                    continue
                rows.append(_row(None, lf, {}, live_p.get(fid, {}), [], live_o.get(fid, []),
                                 status="added", reversibility="full", partial=partial))

            rows.sort(key=lambda r: (r["table_id"], r["name"] or "", r["field_id"]))
            counts = {}
            for r in rows:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            return {
                "schema": snap_schema, "kind": kind, "partial": partial,
                "tables": [{"id": t, "name": live_tables[t]} for t in both],
                "tables_only_in_point": [{"id": t, "name": snap_tables[t]} for t in only_snap],
                "tables_only_live": [{"id": t, "name": live_tables[t]} for t in only_live],
                "fields": rows,
                "counts": counts,
                "changed": sum(v for k, v in counts.items() if k != "same"),
            }
    finally:
        conn.close()


def _row(sf, lf, sp, lp, so, lo, status, reversibility, trash_state=None, partial=False,
         changes=None):
    ref = sf or lf
    blocked = ref is not None and not ref.get("known_type", True)
    return {
        "field_id": ref["id"],
        "table_id": ref["table_id"],
        "name": (sf or lf)["name"],
        "live_name": lf["name"] if lf else None,
        "point_name": sf["name"] if sf else None,
        "point_type": sf["type"] if sf else None,
        "live_type": lf["type"] if lf else None,
        "point_params": sp,
        "live_params": lp,
        "point_options": so,
        "live_options": lo,
        "primary": bool(ref.get("primary")),
        "status": status,
        "changes": changes or [],
        # An unknown field type has no REST payload we can build, so the button
        # must not promise a restore it cannot perform.
        "reversibility": "blocked" if blocked else reversibility,
        "blocked_reason": ("Unknown field type '%s'" % ref["model"]) if blocked else None,
        "trash_state": trash_state,
        # A pre-S1 point holds no field parameters, so "settings match" is not
        # something it can honestly claim.
        "params_known": not partial,
    }


def _diff_row(sf, lf, sp, lp, so, lo, partial):
    changes = []
    if sf["model"] != lf["model"]:
        changes.append("type")
    if (sf["name"] or "") != (lf["name"] or ""):
        changes.append("name")
    if _opts_comparable(so) != _opts_comparable(lo):
        changes.append("options")
    if not partial and sf["model"] == lf["model"] and sp != lp:
        changes.append("settings")
    if not changes:
        status, rev = "same", None
    elif "type" in changes:
        # Reverting a type is a backwards conversion: everything written since
        # the change is put through it, and what does not fit is lost. The data
        # upsert that follows repairs the snapshot's own rows, not rows created
        # afterwards — hence 'lossy', loudly.
        status, rev = "type_changed", "lossy"
    elif "name" in changes:
        status, rev = "renamed", "full"
    elif "options" in changes:
        status, rev = "options_changed", "full"
    else:
        status, rev = "settings_changed", "full"
    return _row(sf, lf, sp, lp, so, lo, status=status, reversibility=rev,
                partial=partial, changes=changes)


# --------------------------------------------------------------------------- #
# S3 — the restore
# --------------------------------------------------------------------------- #
def _payload_for(row, params_source, type_str, keep_live_options=False):
    """The Baserow field payload that puts a field back to its point state.
    Subtype column names ARE the REST parameter names (verified against the live
    schema for all 26 types), so the frozen row is the payload once the derived
    columns are dropped — which _read_params already did.

    T2417: KEEP_LIVE_OPTIONS (a structure-only restore) sends the point's options
    PLUS the ones added since. Sending the point's list alone makes Baserow
    delete the newer options, and with them the value of every cell that used
    one -- a structure restore that empties cells is the silent data loss the
    ticket is about."""
    body = {"name": row["point_name"], "type": type_str}
    body.update(_rest_params(params_source))
    opts = row.get("point_options") or []
    if type_str in ("single_select", "multiple_select"):
        if keep_live_options and row.get("live_type") == type_str:
            opts = merged_options(opts, row.get("live_options") or [])
        body["select_options"] = [{"id": o["id"], "value": o["value"], "color": o["color"]}
                                  for o in opts]
    return body


def _apply_row(row, actions, keep_live_options=False):
    """Perform ONE field's structural revert through Baserow. Appends an entry
    to ACTIONS describing what to do to undo it."""
    fid, tid = row["field_id"], row["table_id"]
    status = row["status"]
    if status == "deleted":
        if row["reversibility"] == "full":
            # The only path that returns the ORIGINAL field id — and with it the
            # physical column and its values, which no snapshot can give back.
            _br_j("/api/trash/restore/", method="PATCH",
                  body={"trash_item_type": "field", "trash_item_id": fid})
            actions.append({"op": "untrashed", "field_id": fid, "table_id": tid})
        else:
            body = _payload_for(row, row["point_params"], row["point_type"])
            created = _br_j("/api/database/fields/table/%d/" % tid, method="POST",
                            body=body, raise_400_as_422=True)
            actions.append({"op": "created", "field_id": int(created.get("id") or 0),
                            "table_id": tid, "old_field_id": fid,
                            "point_type": row["point_type"],
                            "option_map": _option_map(row, created)})
        return
    if status == "added":
        # Soft delete: the field lands in the trash, so this destructive half is
        # itself reversible for the trash window.
        _br_j("/api/database/fields/%d/" % fid, method="DELETE", raise_400_as_422=True)
        actions.append({"op": "trashed", "field_id": fid, "table_id": tid})
        return
    # renamed / type_changed / options_changed / settings_changed
    before = {"name": row["live_name"], "type": row["live_type"]}
    before.update(row["live_params"] or {})
    if row["live_type"] in ("single_select", "multiple_select"):
        before["select_options"] = [{"id": o["id"], "value": o["value"], "color": o["color"]}
                                    for o in (row["live_options"] or [])]
    body = _payload_for(row, row["point_params"], row["point_type"],
                        keep_live_options=keep_live_options)
    if row["point_type"] == row["live_type"]:
        # Not a conversion: keep Baserow off the type-change path entirely.
        body.pop("type", None)
    after = _br_j("/api/database/fields/%d/" % fid, method="PATCH", body=body,
                  raise_400_as_422=True)
    # after_type: the type the restore left. The Undo reads cells in it to tell an
    # untouched cell from an edited one (restore_undo, T2417 follow-up).
    actions.append({"op": "patched", "field_id": fid, "table_id": tid, "before": before,
                    "after_type": row["point_type"],
                    "option_map": _option_map(row, after)})


def _mselect_fixups(actions, table_id):
    """{live_field_id: (old_field_id_or_None, option_map)} for the MULTIPLE-SELECT
    fields this restore just rebuilt in one table -- what recovery_restore needs
    in order to find their values in the point and write them with live ids.

    Two shapes, and the first is the one T1771 was filed for while the second is
    the one that had to be fixed for it to matter:
      * a field that was PATCHED keeps its id, so its junction has the same name
        on both sides; only its re-created OPTIONS moved, and `option_map` says
        where to.
      * a field that was CREATED (it was missing from live and had to be rebuilt)
        has a NEW id, and the id is in the junction's table name AND in its option
        column. Its values sit in the point under the OLD name, where nothing was
        looking: the junction restore reported "not in this recovery point",
        which is true of the name and false of the data.
    ⚠ `_fill_created` does not cover this and cannot: it copies a COLUMN, and a
    multiple-select has none -- its values are the junction. That is why a
    recreated multi-select came back empty even after T1748 froze the junctions.

    Single-select is deliberately NOT here: its value IS a column, `_remap_options`
    rewrites it, and adding it to this map would mean two writers for one cell.
    """
    out = {}
    for a in actions or []:
        if int(a.get("table_id") or 0) != int(table_id):
            continue
        if a.get("op") == "created":
            if a.get("point_type") != "multiple_select":
                continue
            old_fid = int(a.get("old_field_id") or 0) or None
        elif a.get("op") == "patched":
            # A patch does not say the type; an option map on a field whose
            # junction does not exist is harmless (the lookup simply misses), so
            # this is offered for every patched field rather than guessed at.
            old_fid = None
        else:
            continue
        omap = {int(k): int(v) for k, v in (a.get("option_map") or {}).items()}
        fid = int(a.get("field_id") or 0)
        if fid and (old_fid or omap):
            out[fid] = (old_fid, omap)
    return out


def _option_map(row, after):
    """{point_option_id: live_option_id} for select options that had to be
    RE-CREATED rather than kept.

    database_selectoption has no `trashed` column: deleting an option is a hard
    delete, so an option removed after the point cannot be handed its old id
    back — Baserow allocates a fresh one and matches on value. That matters
    beyond cosmetics, because the row upsert that follows writes the POINT's raw
    option ids into the single-select column. Without this map those rows would
    come back pointing at an id that no longer exists: a cell that looks empty
    and reads as "the value was never there", which is the worst thing a restore
    can say. Verified on the sandbox 2026-08-24 (option 5790 'Done' came back as
    5794), and there is no FK from the data column that would have caught it."""
    if row["point_type"] not in ("single_select", "multiple_select"):
        return {}
    by_value = {}
    for o in (after or {}).get("select_options") or []:
        by_value.setdefault(o.get("value"), o.get("id"))
    out = {}
    for o in row.get("point_options") or []:
        new_id = by_value.get(o["value"])
        if new_id is not None and int(new_id) != int(o["id"]):
            out[str(o["id"])] = int(new_id)
    return out


class DataRewindDenied(PermissionError):
    """The caller may not rewind data (not the real owner, or inside View-As)."""


def restore_schema(tenant_id, snap_schema, ack_deletes, current, with_data=False,
                   confirm_name=""):
    """Bring the tenant's STRUCTURE back to the point -- and, with WITH_DATA, its
    rows too.

    T2417: these were one operation that the screen described as the first.
    Step 4 rewound every row of every table while the dialog said "Rows are not
    rewound here", so a structure restore silently removed everything typed
    since the point. Now:
      * structure only (default): fields come back WITH their values (untrash,
        or recreate and fill from the point for the rows that still exist);
        options added since are kept; no row is inserted, rewritten or removed.
      * with_data: the exact point, every row of every table -- the old
        behaviour. The REAL owner outside View-As only, judged here, with the
        company name typed as confirmation. The pre-restore snapshot makes both
        undoable.

    ACK_DELETES is the list of field ids the caller saw named in the confirm
    dialog. The server recomputes the diff and refuses unless the two sets match
    exactly: it is the same "do not trust the UI gate" rule restore_tenant
    follows, and it also catches the case where somebody adds a field between
    the diff being read and the button being pressed — which would otherwise
    delete a field nobody was ever shown."""
    if with_data:
        from .restore_preview import may_rewind_data, name_matches
        ok, why = may_rewind_data(current)
        if not ok:
            raise DataRewindDenied(
                "Only the owner can restore data, and not while viewing as another role"
                if why == "view_as" else "Only the owner can restore data")
        if not name_matches(tenant_id, confirm_name):
            raise ValueError("Type the company name exactly to confirm restoring data")
    actor = rm._actor(current)
    diff = schema_diff(tenant_id, snap_schema)
    if diff["partial"]:
        raise ValueError(
            "This restore point predates field-parameter snapshots, so its field "
            "settings were never captured. Its rows can still be restored from "
            "the Recovery tab; its structure cannot.")
    todo = [r for r in diff["fields"] if r["status"] != "same"]
    blocked = [r for r in todo if r["reversibility"] == "blocked"]
    if blocked:
        raise ValueError("Cannot restore: %s" % "; ".join(
            "%s (%s)" % (r["name"], r["blocked_reason"]) for r in blocked[:5]))
    will_delete = sorted(r["field_id"] for r in todo if r["status"] == "added")
    if sorted(int(x) for x in (ack_deletes or [])) != will_delete:
        raise ValueError(
            "The structure changed since this diff was read. Reopen the "
            "structure changes and confirm the fields to be deleted again.")
    if not todo and not with_data:
        raise ValueError("Live structure already matches this restore point")
    for tid in {r["table_id"] for r in todo}:
        require_table_in_tenant(int(tid), tenant_id)

    # 1. the undo anchor. Taken BEFORE anything moves, exactly like every other
    #    bring-back — an auto-snapshot of live is what makes step 7 exact.
    undo = sm.create_snapshot(tenant_id, "Before data restore" if with_data
                              else "Before structure restore", actor)
    undo_schema = undo["schema_name"]

    # 2. structure, through Baserow only. The order is load-bearing, not tidy:
    #    the fields added since the point go FIRST so a name they took is free
    #    again before a returning field claims it; the returns come next; and a
    #    type revert has to precede the settings edits, because a type change
    #    CASCADES. (Seen on the sandbox: flipping Qty number->text also blanked
    #    the decimal places of the formula reading it, so the formula shows up
    #    as settings_changed, and patching those places back while Qty is still
    #    text is a setting that does not apply to the field's current type.)
    order = {"added": 0, "deleted": 1, "type_changed": 2, "renamed": 3}
    actions, failed = [], []
    for row in sorted(todo, key=lambda r: order.get(r["status"], 4)):
        try:
            _apply_row(row, actions, keep_live_options=not with_data)
            if actions and actions[-1].get("old_field_id") == row["field_id"]:
                keep_field_settings(tenant_id, actions, actor, _br_j)
        except Exception as e:
            # Structure cannot roll back as one transaction — Baserow applies
            # each field on its own. Recording the failure and carrying on beats
            # stopping halfway with no record: `actions` still describes exactly
            # what DID happen, so undo stays exact either way.
            failed.append({"field_id": row["field_id"], "name": row["name"],
                           "status": row["status"], "error": bulk_error_text(e, "schema_restore")[:200]})

    # 2b. T2432: the undo entry, NOW and committed on its own. Step 2 already
    #     changed the structure through Baserow, outside any transaction of
    #     ours; this row used to be written only at the end of step 4, so a row
    #     copy that failed left fields deleted/re-created with nothing in the
    #     Recovery tab to undo them. Written here, a failed step 4 still leaves
    #     an Undo that reverses the fields and replays the pre-restore snapshot.
    restore_id = _record_undo_entry(tenant_id, snap_schema, undo_schema, actor, actions,
                                    mode="schema+rows" if with_data else "schema")

    # 3. caches: the field cache, the tenant registry and the per-table schema
    #    caches all hold a view of the structure that just changed.
    for tid in {a["table_id"] for a in actions}:
        invalidate_schema_cache(int(tid))
    invalidate_tenant_cache()

    # 4. data — the restored columns are inside the column intersection now, so
    #    the ordinary row replace finally carries them.
    totals = {"inserted": 0, "updated": 0, "deleted": 0}
    _junctions = {"moved": 0, "skipped": 0, "notes": []}   # T1748
    remapped = filled = 0
    trash_entries = []   # T2634: what the Undo gives back to the trash
    _touched = [a["table_id"] for a in actions]
    conn = _conn()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            rm._ensure_registry(cur)   # owns the schema_actions column too
            point_tables = rm._schema_tenant_tables(cur, snap_schema, tenant_id) if with_data else []
            if not with_data:
                from .schema_restore_values import structure_only_values
                filled = structure_only_values(cur, snap_schema, actions, _junctions)
                # T2417 follow-up: the cells THIS restore changed and the value it
                # left in each -- what lets the Undo spare every later edit.
                from .restore_undo import record_changed_cells
                record_changed_cells(cur, restore_id, undo_schema, actions)
            for tid in point_tables:
                try:
                    require_table_for_restore(int(tid), tenant_id)
                # silent-ok: a table in the point that is no longer the tenant's live table is out of scope, not an error (same skip as restore_tenant)
                except Exception:
                    continue
                # T1748: table_id makes the replace carry links and multi-select
                # choices too. This is the "analogous gap" the audit named, and
                # it closes in recovery_restore because BOTH whole-table paths
                # come through that one function -- fixing it here as well would
                # be a second copy of the same repair.
                _touched.append(tid)
                ins, chg, dele = rm._replace_from_schema(cur, snap_schema, _sid.tbl(tid),
                                                         table_id=tid, junctions=_junctions,
                                                         mselect_fixups=_mselect_fixups(actions, tid),
                                                         entries=trash_entries)
                totals["inserted"] += ins
                totals["updated"] += chg
                totals["deleted"] += dele
            # The rows now carry the point's option ids; re-point the ones whose
            # option had to be re-created (see _option_map). Single-select only,
            # and T1748 changed WHY.
            # Until then a multiple-select value was simply not in the point --
            # its junction, database_multipleselect_<field>, was never frozen --
            # so remapping was "a fix for something that did not happen". The
            # snapshot freezes those junctions now and _replace_from_schema
            # carries them, so the value IS restored.
            # T1771 closed the rest: a RECREATED option's new id, and -- the half
            # that had to come first -- a recreated FIELD's new name. Both travel
            # into the junction restore through `_mselect_fixups` above, so the
            # loop below stays what it always was: single-select columns.
            # A field that had to be RECREATED wears a new column name, so the
            # replace above could not have carried its values: they sit in the
            # point under the OLD name and nothing else will ever go looking for
            # them. Copying them across is what makes new_id a restore at all
            # rather than an empty column with the right title.
            for a in actions if with_data else []:
                if a["op"] == "created":
                    filled += _fill_created(cur, snap_schema, a)
            for a in actions:
                # Structure only: a PATCHED field's cells hold LIVE option ids
                # (nothing copied the point's in), so only a recreated field's
                # cells -- filled from the point -- need re-pointing.
                if not with_data and a["op"] != "created":
                    continue
                remapped += _remap_options(cur, a["table_id"], a["field_id"],
                                           a.get("option_map") or {})
            cur.execute(
                "UPDATE panel.recovery_restores SET row_count=%s, schema_actions=%s, trash_state=%s WHERE id=%s",
                (totals["inserted"] + totals["updated"] + totals["deleted"],
                 json.dumps(actions), json.dumps({"entries": trash_entries}), restore_id),
            )
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        # silent-ok: rolling back an already-failed connection is cleanup of a thing that is gone; the error worth raising is re-raised below
        except Exception:
            pass
        raise
    finally:
        conn.close()

    _tables_changed(_touched)   # T2435: rows were written straight into PG

    summary = {"remapped_option_cells": remapped, "refilled_cells": filled,
               "restored_fields": len([a for a in actions if a["op"] == "untrashed"]),
               "recreated_fields": len([a for a in actions if a["op"] == "created"]),
               "deleted_fields": len([a for a in actions if a["op"] == "trashed"]),
               "changed_fields": len([a for a in actions if a["op"] == "patched"])}
    audit.log_change("recovery_restore_schema", 0, None,
                     {"snap_schema": snap_schema, "undo_schema": undo_schema,
                      "with_data": bool(with_data), "failed": failed,
                      "links_moved": _junctions["moved"],
                      "links_skipped": _junctions["skipped"],
                      **summary, **totals},
                     current, source="recovery")
    return {"restore_id": restore_id, "undo_schema": undo_schema,
            "undo_snapshot_id": undo.get("id"), "failed": failed,
            "with_data": bool(with_data),
            "links_moved": _junctions["moved"], "links_skipped": _junctions["skipped"],
            "link_notes": _junctions["notes"][:20],
            **summary, **totals}


def _record_undo_entry(tenant_id, snap_schema, undo_schema, actor, actions,
                       mode="schema+rows"):
    """Insert the undo row ('schema' or 'schema+rows') in its own committed
    transaction and return its id (see step 2b of restore_schema)."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            rm._ensure_registry(cur)   # owns the schema_actions column too
            cur.execute(
                "INSERT INTO panel.recovery_restores "
                "(tenant_id, snap_schema, table_id, undo_schema, row_count, created_by, "
                " mode, schema_actions) "
                "VALUES (%s,%s,0,%s,0,%s,%s,%s) RETURNING id",
                (tenant_id, snap_schema, undo_schema, actor, mode, json.dumps(actions)),
            )
            return cur.fetchone()[0]
    finally:
        conn.close()


def undo_schema_actions(actions, keep_options=None):
    """Reverse the structural half of a 'schema+rows' restore. Called by
    recovery_manager.undo_restore BEFORE it replays the data, so the columns are
    back in place by the time the rows arrive. Errors are collected, not raised:
    the row half of the undo is worth completing even if one field refuses."""
    failed = []
    for a in reversed(list(actions or [])):
        op, fid = a.get("op"), int(a.get("field_id") or 0)
        try:
            if op == "untrashed":
                # It was in the trash before the restore; put it back there.
                _br_j("/api/database/fields/%d/" % fid, method="DELETE")
            elif op == "created":
                _br_j("/api/database/fields/%d/" % fid, method="DELETE")
            elif op == "trashed":
                _br_j("/api/trash/restore/", method="PATCH",
                      body={"trash_item_type": "field", "trash_item_id": fid})
            elif op == "patched":
                body = _rest_params(a.get("before"))
                # T2417 follow-up: options the team uses that the old list lacks
                # are sent along -- Baserow empties every cell of a removed option.
                extra = (keep_options or {}).get(fid)
                if extra and "select_options" in body:
                    body["select_options"] = list(body["select_options"]) + list(extra)
                _br_j("/api/database/fields/%d/" % fid, method="PATCH", body=body)
        except Exception as e:
            failed.append({"field_id": fid, "op": op, "error": bulk_error_text(e, "schema_restore")[:200]})
        else:
            try:
                invalidate_schema_cache(int(a.get("table_id") or 0))
            # silent-ok: a cache that refuses to drop costs one stale read, and reporting it here would bury the structural failures collected above
            except Exception:
                pass
    invalidate_tenant_cache()
    return failed
