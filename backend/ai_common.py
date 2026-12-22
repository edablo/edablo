# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_common.py -- T81-S5: shared helpers for the /api/ai family,
# extracted verbatim from router_ai.py: the per-table schema cache
# (_SCHEMA_TTL/_schema_lock/_schema_cache/_fetch_schema; rawdata_common.
# invalidate_schema_cache pops _schema_cache via the router_ai re-export)
# and _canon_option (used by nl-filter and fill-fields). Must NOT import
# any router_ai* module. Unused header imports kept verbatim on purpose
# (zero-behaviour-change split).

import threading


from .pg import pg_connect
from .schema_lookup import field_catalog, primary_field, link_meta, select_options   # T1347
from .router_baserow import _TYPE_MAP
from .scoped_cache import ScopedTTLCache   # T2448 p5



# ---- schema fetch (server-authoritative, cached 300s) -----------------------
_SCHEMA_TTL = 300
_schema_lock = threading.Lock()
_schema_cache = ScopedTTLCache('ai_schema', _SCHEMA_TTL, maxsize=2000)   # T2448 p5: tid -> (table_name, fields); the snapshot is part of the key


def _fetch_schema(tid):
    # T2448 p5: the cache keeps live and snapshot answers apart by itself (it was keyed by table id
    # only and a snapshot read had to skip it by hand).
    hit = _schema_cache.get(tid)
    if hit is not None:
        return hit
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM database_table WHERE id=%s", (tid,))
        r = cur.fetchone()
        table_name = r[0] if r else ("table " + str(tid))
        rows = field_catalog(cur, tid)   # T1347
        fields = []
        for fid, fname, fmodel in rows:
            uidt = _TYPE_MAP.get(fmodel, "SingleLineText")
            if fmodel in ("formulafield", "rollupfield", "lookupfield"):
                try:
                    cur.execute(
                        "SELECT formula_type, array_formula_type FROM database_formulafield WHERE field_ptr_id=%s",
                        (fid,))
                    fr = cur.fetchone()
                    if fr:
                        ft, aft = fr[0] or "", fr[1] or ""
                        eff = aft if aft else ft
                        if eff in ("number", "integer", "decimal", "duration"):
                            uidt = "FormulaNumber"
                        elif eff == "date":
                            uidt = "FormulaDate"
                        elif eff == "boolean":
                            uidt = "FormulaBoolean"
                except Exception:
                    pass
            f = {"id": "field_" + str(fid), "fid": fid, "title": fname, "uidt": uidt,
                 "model": fmodel, "options": [], "lookup_options": [],
                 "link_table_id": None, "link_primary_col": None}
            if fmodel in ("singleselectfield", "multipleselectfield"):
                f["options"] = [v for _i, v, _c in select_options(cur, fid)]   # T1347
            elif fmodel == "lookupfield":
                # T1021: a lookup OF a select can be FILTERED by option label but
                # NEVER written, so its labels get their own key. `options` in
                # this dict means "values this field may be SET to" -- router_ai_fill
                # and router_automations read it that way -- and putting a
                # read-only field's vocabulary there would hand a writer a list it
                # is not allowed to use. Empty for a lookup of anything else: the
                # selectoption query simply returns nothing for a non-select
                # target, so no type check is needed to keep this cheap.
                cur.execute("SELECT target_field_id FROM database_lookupfield WHERE formulafield_ptr_id=%s", (fid,))
                lf = cur.fetchone()
                if lf and lf[0]:
                    f["lookup_options"] = [v for _i, v, _c in select_options(cur, lf[0])]   # T1347
            elif fmodel == "linkrowfield":
                lr = link_meta(cur, fid)   # T1347
                if lr and lr[0]:
                    f["link_table_id"] = lr[0]
                    pf_id, _pf_name = primary_field(cur, lr[0])
                    if pf_id:
                        f["link_primary_col"] = "field_" + str(pf_id)
            fields.append(f)
    finally:
        conn.close()
    _schema_cache.put(tid, (table_name, fields))
    return table_name, fields


# T1100: the schema a model is SHOWN -- and whose names and select options can
# come straight back in its answer -- must not contain a field the caller's REAL
# role may not see. field_meta.roleAccess is "data AND name" (permissions.py),
# and _fetch_schema above is a shared, role-less cache, so the strip happens per
# request, here, and every AI endpoint that puts the schema into a prompt runs
# its fields through this first (nl_filter, formula_assist,
# automation_formula_assist, formula_explain). Owner: no-op, like every gate.
def visible_fields(fields, current, tid):
    from .permissions import blocked_cols_for_request   # local: permissions imports router_baserow, as does this module
    blocked = blocked_cols_for_request(current, tid)
    if not blocked:
        return fields
    return [f for f in fields if str(f.get("id")) not in blocked]



def _canon_option(label, options):
    t = str(label).strip().lower()
    for o in options:
        if str(o).strip().lower() == t:
            return o
    return None
