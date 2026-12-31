# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_baserow_schema.py
# T214: schema/directory surface of the legacy /api/baserow proxy, extracted
# VERBATIM from router_baserow.py -- table listing, the fields endpoint (uidt
# icon mapping + the T9 conditional-rollup sidecar -> base_uidt), workspace
# users and the F8/T101 select-option endpoints. Routes and behaviour are
# byte-identical; router_baserow re-exports _TYPE_MAP / _FIELD_CACHE for
# back-compat importers. Wired into the app in main.py.

import json, os

from fastapi import APIRouter, Depends, HTTPException, Body, Header
from fastapi.responses import JSONResponse

from .deps import get_current_user
from .schema_lookup import (link_meta as _link_meta, select_options as _select_options,   # T1347
                            field_type as _field_type,   # T1486
                            field_catalog_with_description as _field_catalog_with_description)
from .permissions import hidden_cols_for_request as _perm_hidden_cols, blocked_cols_for_request as _perm_field_blocked
from .permissions_fields import masked_link_cols_for_request as _perm_masked_links   # T2139
from .baserow_client import _pg
from .tenant_context import require_table_in_tenant
from .tenant_ids import require_field_in_tenant   # T2462
from .baserow_rows_common import _require_table_reach   # T2512
from .tenant_manager import tenant_app_ids, is_internal_table_name  # T38: multi-base listing; identity-table picker exclusion; T977: internal fixture tables
from .tenant_paths import conditional_rollups_dir, field_meta_dir  # T9: cr sidecar -> base_uidt icon; T310: lookup style inheritance
from .rollup_schema import workspace_targets as _workspace_targets   # T2675
from .native_button import add_button_info   # T2733
from .people_choices import without_deleted   # T2517
from .baserow_admin import _br_j, set_undo_session  # admin-JWT REST helper; T136 S5: schema-undo session tagging
from .router_rawdata_views import canonical_field_order  # T1290: the table's field order lives in its default Raw Data view
from . import baserow_identity as _bid  # T206: bot-domain filter for collaborator pickers
from .date_display import OPT_TABLES as _DATE_OPT_TABLES  # T803: one map of where date display options live
from .observability.swallow import swallow  # T990: a fallback may be broad, not silent
from .permissions_common import refuse_unreadable, can_design, effective_roles   # T1422, T2426
from .scoped_cache import ScopedTTLCache   # T2404

router = APIRouter()

# Baserow model name -> NocoDB-compatible uidt
_TYPE_MAP = {
    "textfield":          "SingleLineText",
    "longtextfield":      "LongText",
    "numberfield":        "Decimal",
    "booleanfield":       "Checkbox",
    "datefield":          "Date",
    "singleselectfield":  "SingleSelect",
    "multipleselectfield": "MultiSelect",
    "linkrowfield":       "LinkToAnotherRecord",
    "filefield":          "Attachment",
    "emailfield":         "Email",
    "urlfield":           "URL",
    "phonenumberfield":   "PhoneNumber",
    "ratingfield":        "Rating",
    "formulafield":       "Formula",  # overridden below per formula_type
    "lookupfield":        "Lookup",
    "countfield":         "Count",
    "rollupfield":        "Rollup",
    "autonumberfield":    "AutoNumber",
    "durationfield":      "Duration",
    "uuidfield":          "UUID",
    "passwordfield":      "Password",
    "createdbyfield":     "CreatedBy",
    "lastmodifiedbyfield": "LastModifiedBy",
    "createdonfield":     "CreatedTime",
    "lastmodifiedfield":  "LastModifiedTime",
    "multiplecollaboratorsfield": "MultipleCollaborators",
    "buttonfield":        "Button",   # T2733: Baserow 2.4 and newer
}

# ── GET /api/baserow/tables ─────────────────────────────────────────
@router.get("/api/baserow/tables")
def list_tables(include_system: bool = False, current=Depends(get_current_user)):
    # T38-S3: a tenant may own several Baserow bases (primary + extras). List
    # tables across ALL of them and tag each row with its base (base_id +
    # base_label = core_application.name) so the picker can group by base. A
    # single-base tenant (the default) gets exactly one app_id -> byte-for-byte
    # the old single-app result, just with the extra tags (the front ignores
    # unknown keys). Ordered primary-base-first, then by table id within a base.
    app_ids = tenant_app_ids(current["tenant_id"])
    if not app_ids:
        return JSONResponse({"tables": []})
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            'SELECT t.id, t.name, t.database_id, a.name '
            'FROM database_table t '
            'JOIN core_application a ON a.id = t.database_id '
            'WHERE t.database_id = ANY(%s) AND NOT t.trashed '
            'ORDER BY t.database_id, t.id', (app_ids,))
        rows = cur.fetchall()
        order_idx = {aid: i for i, aid in enumerate(app_ids)}
        tables = [{"id": str(r[0]), "title": r[1],
                   "base_id": r[2], "base_label": r[3]} for r in rows]
        # stable sort -> primary base first; within-base order (by id) preserved
        tables.sort(key=lambda t: order_idx.get(t["base_id"], len(order_idx)))
        # The tenant identity ('users') table is a system table -- exclude it from
        # every widget picker (data source, linked-record target, master-detail).
        # Single source: tenant_identity_table_id (Raw Data filters on the same).
        # NOTE: ids here are strings (str(r[0])), so compare against str(...).
        # T723 S0: plus the management tenant's private control-plane tables.
        from .platform_tables import hidden_table_ids
        _hidden = {str(i) for i in hidden_table_ids(current["tenant_id"])}
        tables = [t for t in tables if t["id"] not in _hidden]
        # T2139: a table hidden from the caller's roles is not even NAMED in the
        # list (owner / owner-not-previewing: nothing hidden).
        from .table_reach import hidden_for
        _role_hidden = {str(i) for i in hidden_for(current)}
        if _role_hidden:
            tables = [t for t in tables if t["id"] not in _role_hidden]
        # T2229/T2426: the list names only the tables the caller may READ (table_reach) --
        # a personal token since T2229, a browser session too since T2426. Owner and a
        # designer viewing as themselves get None here = every table, as before. The team
        # connector (edablo-team) builds its map of the workspace from this list, so a
        # table it would get 403 on must not be named here either.
        from .table_reach import reachable_tables
        _reach = reachable_tables(current)
        if _reach is not None:
            tables = [t for t in tables if int(t["id"]) in _reach]
        # T977: panel-internal fixture tables (the smoke-test table) are dropped
        # from every picker too. `?include_system=1` is the ONE opt-in, used by
        # the post-deploy smoke, which resolves its table BY NAME through this
        # endpoint (backend/scripts/smoke/smoke.cjs) -- without the opt-in the
        # smoke would fail on every deploy. The opt-in reveals ONLY these
        # fixture names; the identity table is filtered ABOVE it and stays
        # hidden no matter what the caller asks for.
        # T2426: the opt-in is for the people who run the smoke and build the interface
        if not (include_system and (can_design(current) or "owner" in effective_roles(current))):
            tables = [t for t in tables if not is_internal_table_name(t["title"])]
        return JSONResponse({"tables": tables})
    finally:
        conn.close()

# ── GET /api/baserow/tables/{table_id}/fields ───────────────────────
_FIELD_CACHE_TTL = 5   # seconds (low so column picker always sees fresh fields)
_FIELD_CACHE = ScopedTTLCache("field lists", _FIELD_CACHE_TTL, maxsize=500)   # T2404: tid -> fields

# T189: panel-managed helper fields use a reserved name prefix so they can be
# auto-provisioned on target tables (e.g. the conditional-rollup link
# empty/not_empty count() helper) yet stay invisible in the panel -- dropped from
# list_fields, the single user-facing field source (grid + every field picker).
# Non-user-facing paths (the CR compiler / helper provisioning) read these
# straight from Baserow via _br_j, so hiding them here is display-only.
_MANAGED_FIELD_PREFIXES = ("_cr_linkcount_",)


def _enrich_lookup_presentation(cur, fi, target_fid, aft, src_field_meta):
    """A lookup renders like the field it MIRRORS -- one list for both kinds.

    T1027. Everything below used to live in four `fmodel == "lookupfield"`
    blocks inside list_fields, which meant it applied to a NATIVE lookup only.
    A lookup that carries a filter is compiled to a Baserow formula field
    (`filter(lookup(...), ...)`), so its Django model is formulafield and every
    one of those blocks skipped it -- even though the stored value is byte-for
    -byte the same shape. The maintainer 2026-08-14: two lookups of the same select in
    table 860, one filtered one not, side by side; the filtered one rendered as
    plain text, the other as a coloured chip. The target field is the ONLY
    input any of this needs, so the caller resolves it (native: the
    database_lookupfield row; conditional: the sidecar) and this runs the same
    way for both.

    Writes onto `fi`: select options + `select_lookup`, `link_lookup`,
    `lookup_link` (+ target table) and the T310 style family. Never overwrites
    a format the field already set for itself -- the lookup's own
    database_formulafield copy, read by the caller, wins where present.
    """
    # Lookup -> SingleSelect/MultiSelect: options (with colours) from the target.
    # Distinguish a select-target lookup from a link-target lookup: an empty
    # looked-up SELECT means "no option chosen" and must render blank, NOT the
    # "Unnamed row" label reserved for a genuine empty-primary linked row (T168).
    if aft in ("single_select", "multiple_select"):
        fi["select_lookup"] = True
        try:
            fi["options"] = [{"title": v, "color": c} for _i, v, c in _select_options(cur, target_fid)]   # T1347
        except Exception:
            swallow("router_baserow_schema.lookup_options", target_field_id=target_fid)
    # The target's ACTUAL type, via content_type. Everything below keys off it.
    _src = None
    try:
        # T1486: include_trashed=True is what this query always did by leaving
        # the clause out -- a link target that has been trashed still has a type,
        # and this lookup is how the broken link is described.
        _src = _field_type(cur, target_fid, include_trashed=True)
    except Exception:
        swallow("router_baserow_schema.lookup_target_type", target_field_id=target_fid)
    if not _src:
        return
    _stid, _smodel = _src
    # A target that is itself a Link / SingleSelect / MultipleSelect surfaces a
    # relation-like or coloured-entity value, so it renders as chips; a lookup of
    # an ordinary scalar (incl. a Text/Number PRIMARY field) renders as plain
    # text. Flagged by the target's type, NOT by whether it happens to be primary
    # (the maintainer 2026-07-09: the old "is primary" heuristic over-fired).
    if _smodel in ("linkrowfield", "singleselectfield", "multipleselectfield"):
        fi["link_lookup"] = True
    # Target that is itself a link_row: a two-hop "lookup of a link". The value
    # only carries the intermediate row + a flat 2nd-hop string, but the real
    # target table IS resolvable from schema -- tag it so a linked-records widget
    # can offer this field as a source (T134: /lookup-link/.../target-rows).
    # Distinct from link_lookup (lookup of the target PRIMARY, rendered as chips).
    if _smodel == "linkrowfield":
        try:
            _ll = _link_meta(cur, target_fid)   # T1347
            if _ll and _ll[0]:
                fi["lookup_link"] = True
                fi["lookup_link_target_table_id"] = _ll[0]
        except Exception:
            swallow("router_baserow_schema.lookup_link_target", target_field_id=target_fid)
    # T310: checkbox/rating glyph styles, rating scale, number format, duration
    # format, date display meta and progress-bar appearance all inherit from the
    # target field plus the target TABLE's field_meta, so a looked-up column
    # renders exactly like the field it mirrors. Local layers still win where they
    # exist: the host table's own field_meta and per-widget formats merge on the
    # frontend AFTER this.
    try:
        _sfm = src_field_meta(_stid).get(f"field_{target_fid}") or {}
        if _smodel == "booleanfield":
            if isinstance(_sfm.get("checkboxStyle"), dict):
                fi["checkboxStyle"] = _sfm["checkboxStyle"]
        elif _smodel == "ratingfield":
            # arrives as array_formula_type "number" -> uidt FormulaNumber; flag it
            # so the grid / FieldValue render read-only rating glyphs in the source
            # scale instead of a number.
            fi["rating_lookup"] = True
            cur.execute("SELECT max_value FROM database_ratingfield WHERE field_ptr_id = %s", (target_fid,))
            _mx = cur.fetchone()
            fi["max_value"] = (_mx[0] if _mx and _mx[0] else 5)
            if isinstance(_sfm.get("ratingStyle"), dict):
                fi["ratingStyle"] = _sfm["ratingStyle"]
        elif _smodel == "durationfield":
            # arrives as FormulaNumber (raw seconds) -- flag + source format so it
            # prints h:mm.
            fi["duration_lookup"] = True
            cur.execute("SELECT duration_format FROM database_durationfield WHERE field_ptr_id = %s", (target_fid,))
            _df = cur.fetchone()
            fi["duration_format"] = (_df[0] if _df and _df[0] else "h:mm:ss")
        elif _smodel == "numberfield":
            # fill number-format gaps from the source (the lookup's own
            # database_formulafield copy, read by the caller, wins where set).
            cur.execute("SELECT number_decimal_places, number_separator, number_prefix, number_suffix FROM database_numberfield WHERE field_ptr_id = %s", (target_fid,))
            _nf = cur.fetchone()
            if _nf:
                if fi.get("dtxs") is None and _nf[0] is not None:
                    fi["dtxs"] = str(_nf[0])
                if not fi.get("number_separator") and _nf[1]:
                    fi["number_separator"] = _nf[1]
                if not fi.get("number_prefix") and _nf[2]:
                    fi["number_prefix"] = _nf[2]
                if not fi.get("number_suffix") and _nf[3]:
                    fi["number_suffix"] = _nf[3]
            # progress-bar appearance (source field_meta) + a default display mode:
            # a source with a bar configured shows the bar here too, unless the host
            # widget sets its own progress display explicitly.
            _pm, _ps, _pe = _sfm.get("progressMax"), _sfm.get("progressStart"), _sfm.get("progressEnd")
            if isinstance(_pm, (int, float)) and _pm > 0:
                fi["progressMax"] = _pm
            if isinstance(_ps, str) and _ps:
                fi["progressStart"] = _ps
            if isinstance(_pe, str) and _pe:
                fi["progressEnd"] = _pe
            if fi.get("progressMax") or fi.get("progressStart") or fi.get("progressEnd"):
                fi["progressMode"] = "barValue"
        elif _smodel == "datefield":
            # T183 read the lookup's OWN formulafield date meta; fill what that
            # left unset from the source date field itself.
            cur.execute("SELECT date_format, date_include_time, date_time_format, date_show_tzinfo, date_force_timezone FROM database_datefield WHERE field_ptr_id = %s", (target_fid,))
            _dd = cur.fetchone()
            if _dd:
                if not fi.get("date_format") and _dd[0]:
                    fi["date_format"] = _dd[0]
                if not fi.get("date_include_time") and _dd[1]:
                    fi["date_include_time"] = True
                if not fi.get("date_time_format") and _dd[2]:
                    fi["date_time_format"] = _dd[2]
                if not fi.get("date_show_tzinfo") and _dd[3]:
                    fi["date_show_tzinfo"] = True
                if not fi.get("date_force_timezone") and _dd[4]:
                    fi["date_force_timezone"] = _dd[4]
    except Exception:
        swallow("router_baserow_schema.lookup_style_inherit", target_field_id=target_fid)


def _apply_canonical_order(fields, canon):
    """Reorder `fields` (PG order) by `canon` (field keys from the table's default
    Raw Data view), splicing in every field the canon has never seen.

    `canon` and `fields[i]["id"]` are both field KEYS ("field_9255"). They have
    to be: colOrder stores keys, this payload emits keys, and a canon converted
    to bare ints matches nothing -- which is not an error but a silent no-op
    (200, right field set, untouched order), so nothing but a real request
    against real data can catch it.

    T1290. Placement rules are the Python twin of sanitizeRawView in
    utils/rawDataEnvelope.js -- the same file feeds both, so they must agree on
    where an unseen field goes:
      - a brand-new field carries Baserow's true max order, so it forms an
        unbroken run at the very END of the PG order -> it lands at the end here
        too, never next to a neighbour that happens to have been dragged late;
      - a duplicated / "insert right" field gets an order just after its SOURCE
        -> it keeps the anchor-by-PG-predecessor placement, i.e. it shows up
        beside the source's CURRENT position, which is what those two actions
        visually promise.
    An empty canon returns the list untouched (a table with no saved raw view
    keeps the PG order it has always had).
    """
    if not canon:
        return fields
    by_id    = {f.get("id"): f for f in fields}
    live_ids = [f.get("id") for f in fields]
    order    = [fid for fid in canon if fid in by_id]   # canon ∩ live, canon order
    known    = set(order)

    tail = len(live_ids)
    while tail > 0 and live_ids[tail - 1] not in known:
        tail -= 1
    trailing = live_ids[tail:]                          # unbroken brand-new run at the PG end
    seen = known | set(trailing)

    for i in range(tail):
        fid = live_ids[i]
        if fid in seen:
            continue
        anchor_pos = -1
        for j in range(i - 1, -1, -1):
            if live_ids[j] in order:                    # nearest predecessor already placed
                anchor_pos = order.index(live_ids[j])
                break
        order.insert(anchor_pos + 1 if anchor_pos >= 0 else 0, fid)
        seen.add(fid)
    order.extend(trailing)
    return [by_id[fid] for fid in order]


def _with_no_access(fields, masked):
    """T2139: copy (never mutate -- the list is the shared _FIELD_CACHE) each
    masked link field with noAccess=True so the client renders "No access"."""
    if not masked:
        return fields
    return [dict(f, noAccess=True) if f.get("id") in masked else f for f in fields]


@router.get("/api/baserow/tables/{table_id}/fields")
def list_fields(table_id: str, pageId: str = None, widgetId: str = None, current=Depends(get_current_user)):
    require_table_in_tenant(table_id, current["tenant_id"])   # 404 for an id that is not a number
    tid = int(table_id)   # int-ok: the line above answered 404 for text
    _require_table_reach(current, tid)   # T2512: names, types and options are a read of the table
    try:
        _hidden = _perm_hidden_cols(current, pageId, widgetId)  # E4 1b: cols the REAL role may not see
        # E18-S3: table-global field role-access -- blocked fields never appear in
        # the schema for the role (name/type must not leak), widget context or not.
        # T2139: a link into a table hidden from the role stays in the schema,
        # flagged noAccess, so the column renders "No access" instead of vanishing.
        _masked = _perm_masked_links(current, tid) - _hidden
        _hidden = _hidden | (_perm_field_blocked(current, tid) - _masked)
    except Exception:
        # T1422: the visibleTo layer answered "nothing hidden" and leaked field
        # names and types for every role. The roleAccess layer below it already
        # refused -- but by letting FieldMetaUnreadable escape as a 500, which is
        # fail-closed and unreadable: measured live as "Internal Server Error"
        # with nothing saying the overlay is the problem. Both layers now answer
        # 503 through one guard, which is a refusal a caller can act on.
        refuse_unreadable('router_baserow_schema.list_fields', tid=tid,
                          page=pageId, widget=widgetId)
    # T2429: the cache is shared by every request of the process and keyed by
    # table id only -- a snapshot read neither reads nor fills it.
    from .snapshot_ctx import get_snapshot_schema
    _snap = get_snapshot_schema() is not None
    cached_fields = None if _snap else _FIELD_CACHE.get(tid)
    if cached_fields is not None:
        if True:
            return JSONResponse({"fields": _with_no_access([f for f in cached_fields if f.get("id") not in _hidden], _masked)})
    conn = _pg()
    try:
        cur = conn.cursor()
        rows = _field_catalog_with_description(cur, tid)   # T1486
        # T9: conditional rollup/count/lookup fields are persisted as Baserow
        # formula fields; surface their semantic type via base_uidt so headers and
        # the column picker show the Rollup/Count/Lookup icon (Sigma / calc /
        # search) and tint, not the generic formula fx.
        # T1027: the SAME read also yields the conditional lookup's TARGET field.
        # A lookup with a filter compiles to a Baserow FORMULA field, so the model
        # name stops saying "lookup" -- but the sidecar still knows which field it
        # mirrors, which is all the presentation-inheritance block below needs.
        # Free: one file read, already happening.
        _cr_base = {}
        _cr_lookup_target = {}
        try:
            _crp = os.path.join(conditional_rollups_dir(current["tenant_id"]), f"{tid}.json")
            if os.path.exists(_crp):
                with open(_crp, encoding="utf-8") as _crf:
                    for _r in (json.load(_crf).get("rollups") or []):
                        _bk = {"rollup": "Rollup", "count": "Count", "lookup": "Lookup"}.get(_r.get("kind"))
                        if _r.get("fieldId") and _bk:
                            _cr_base[_r["fieldId"]] = _bk
                        if _r.get("kind") == "lookup" and _r.get("fieldId"):
                            _tf = str(_r.get("targetFieldId") or "")
                            if _tf.startswith("field_") and _tf[6:].isdigit():
                                _cr_lookup_target[_r["fieldId"]] = int(_tf[6:])
                _cr_lookup_target = _workspace_targets(cur, _cr_lookup_target, current["tenant_id"])   # T2675
        except Exception:
            swallow("router_baserow_schema.cr_sidecar", table_id=tid)
            _cr_base = {}
            _cr_lookup_target = {}
        # T310: per-request cache of SOURCE-table field_meta for the lookup
        # style-inheritance block below. One JSON read per distinct source table.
        _src_fm_cache = {}
        def _src_field_meta(_stid):
            if _stid not in _src_fm_cache:
                try:
                    with open(os.path.join(field_meta_dir(current["tenant_id"]), f"{_stid}.json"), encoding="utf-8") as _f:
                        _src_fm_cache[_stid] = (json.load(_f).get("fields") or {})
                except Exception:
                    _src_fm_cache[_stid] = {}
            return _src_fm_cache[_stid]
        # T985: THIS table's own field_meta, read once -- the selectStyle overlay
        # that turns a text-result formula into pseudo-options further down.
        _fm_host = _src_field_meta(tid)
        fields = []
        for fid, fname, fmodel, fprimary, fdesc in rows:
            if isinstance(fname, str) and fname.startswith(_MANAGED_FIELD_PREFIXES):
                continue   # T189: panel-managed helper -- invisible in grid + pickers
            uidt = _TYPE_MAP.get(fmodel, "SingleLineText")
            fi = {"id": f"field_{fid}", "title": fname, "uidt": uidt, "base_uidt": uidt,
                  "primary": bool(fprimary),
                  "description": fdesc or None,
                  "system": False, "options": [], "dtxs": None, "dtxp": None, "meta": {},
                  **({} if fmodel in _TYPE_MAP else {"unmapped": True})}   # T2744: called text above, but no form can edit it
            if fi["id"] in _cr_base:
                fi["base_uidt"] = _cr_base[fi["id"]]   # T9: Formula -> Rollup/Count/Lookup icon
            # Formula / Rollup / Lookup: detect result type from database_formulafield
            if fmodel in ("formulafield", "rollupfield", "lookupfield"):
                try:
                    cur.execute(
                        "SELECT formula_type, array_formula_type, number_decimal_places, number_separator, number_prefix, number_suffix, date_format, date_include_time, date_time_format, date_show_tzinfo, date_force_timezone FROM database_formulafield WHERE field_ptr_id = %s",
                        (fid,)
                    )
                    row = cur.fetchone()
                    if row:
                        ft, aft = row[0] or "", row[1] or ""
                        effective = aft if aft else ft
                        if effective in ("number", "integer", "decimal", "duration"):
                            fi["uidt"] = "FormulaNumber"
                            if row[2] is not None:
                                fi["dtxs"] = str(row[2])
                            fi["number_separator"] = row[3] or ""
                            fi["number_prefix"] = row[4] or ""
                            fi["number_suffix"] = row[5] or ""
                        elif effective == "date":
                            fi["uidt"] = "FormulaDate"
                            # T183: a date-result formula/rollup/lookup carries its
                            # own display meta on database_formulafield (date_format /
                            # include_time / 12-24h / timezone), NOT on a native
                            # _tz_table, so the generic date passthrough below never
                            # reached it and the grid / record-detail formatter fell
                            # back to the raw ISO string. Surface the same keys a
                            # native date field exposes so fmtDateTimeCell formats it.
                            if row[6]:
                                fi["date_format"] = row[6]          # EU | US | ISO
                            if row[7]:
                                fi["date_include_time"] = True
                            if row[8]:
                                fi["date_time_format"] = row[8]     # 24 | 12
                            if row[9]:
                                fi["date_show_tzinfo"] = True
                            if row[10]:
                                fi["date_force_timezone"] = row[10]
                        elif effective == "boolean":
                            fi["uidt"] = "FormulaBoolean"
                        elif effective == "button":
                            fi["uidt"] = "FormulaButton"
                        elif effective == "single_file":
                            # Lookup/formula whose array element type is a file
                            # (Baserow array_formula_type "single_file"): keep uidt
                            # (Lookup/Formula -> read-only) but flag it so the grid
                            # renders attachment thumbnails instead of the raw hashed
                            # file name that fmtLinked would otherwise surface (x.name).
                            fi["attachment_lookup"] = True
                        # else keep Formula / Rollup / Lookup (text)
                        # T1027: EVERYTHING a lookup inherits from the field it
                        # mirrors -- select options + colours, chip-vs-text, the
                        # two-hop link target, and the T310 style family -- hangs
                        # off ONE fact: which field is the target. Resolve it once,
                        # here, from whichever place knows it, and let a single
                        # helper do the inheriting. It used to be four separate
                        # `fmodel == "lookupfield"` blocks, each re-querying the
                        # same target and each blind to the filtered twin: a lookup
                        # WITH a filter is compiled to a formula field, so every one
                        # of them fell through and the field arrived at the grid as
                        # bare text while the unfiltered lookup beside it rendered
                        # coloured chips (the maintainer 2026-08-14, table 860 -- identical
                        # [{id, value:{id,value,color}}] payload in PG, different
                        # metadata). One list, one gate, both kinds.
                        _target_fid = None
                        if fmodel == "lookupfield":
                            try:
                                cur.execute(
                                    "SELECT target_field_id FROM database_lookupfield WHERE formulafield_ptr_id = %s",
                                    (fid,)
                                )
                                _lf = cur.fetchone()
                                _target_fid = _lf[0] if _lf else None
                            except Exception:
                                swallow("router_baserow_schema.lookup_target", field_id=fid)
                        elif fmodel == "formulafield":
                            # conditional lookup: the sidecar is the source of truth
                            # (the compiled formula is a generated artefact)
                            _target_fid = _cr_lookup_target.get(fi["id"])
                        if _target_fid:
                            _enrich_lookup_presentation(cur, fi, _target_fid, aft, _src_field_meta)
                except Exception:
                    swallow("router_baserow_schema.formula_result_type", field_id=fid)
            if fmodel == "linkrowfield":
                try:
                    lr = _link_meta(cur, fid)   # T1347
                    fi["link_row_multiple_relationships"] = lr[3] if lr else True
                    fi["link_row_table_id"] = lr[0] if lr else None
                except Exception:
                    fi["link_row_multiple_relationships"] = True
                    fi["link_row_table_id"] = None
            if fmodel in ("singleselectfield", "multipleselectfield"):
                # T86: the option id ships alongside title/color. Cell values are
                # still stored/compared by TITLE (unchanged); the id is what
                # rename-safe per-view configs key on (kanban columnOrder /
                # hiddenColumns). Additive -- every existing consumer reads only
                # title + color.
                # T1486: this file has imported the canon since T1347 and still
                # wrote the query -- an import is not a call.
                fi["options"] = [{"id": o[0], "title": o[1], "color": o[2]}
                                 for o in _select_options(cur, fid)]
            # T985: a FORMULA field whose text result is displayed as a select
            # (T981 selectStyle) gets PSEUDO-OPTIONS in the very same shape, so
            # every consumer of this schema -- filter builder, dropdown config,
            # section filters, the end-user dropdown pills -- offers the option
            # picker without learning what selectStyle is. Deliberately server-
            # side: getBrFields is the ONE thing all those surfaces share, while
            # field_meta enrichment on the client is per-surface (the T829/T981-S2
            # trap) and two of these config panels read the raw schema.
            # No `id` (there is no database_selectoption row behind these) --
            # every consumer of options reads title + color; the id is only used
            # by rename-safe kanban configs, which cannot target a formula.
            elif fmodel == "formulafield":
                _sty = (_fm_host.get(f"field_{fid}") or {}).get("selectStyle")
                if isinstance(_sty, dict) and _sty.get("options"):
                    fi["options"] = [{"title": str(o.get("value") or ""), "color": o.get("color") or ""}
                                     for o in _sty["options"]
                                     if isinstance(o, dict) and str(o.get("value") or "").strip()]
            # datefield/createdonfield/lastmodifiedfield: read timezone config
            # T803: the map lives in date_display -- the PDF writers walk the SAME
            # one, so a new date-ish model cannot reach the grid and miss paper.
            _tz_table = _DATE_OPT_TABLES.get(fmodel)
            if _tz_table:
                try:
                    cur.execute(
                        f"SELECT date_include_time, date_force_timezone, date_show_tzinfo, date_format, date_time_format FROM {_tz_table} WHERE field_ptr_id = %s",
                        (fid,)
                    )
                    _r = cur.fetchone()
                    if _r:
                        _inc_time, _force_tz, _show_tz, _date_fmt, _time_fmt = _r
                        if fmodel == "datefield" and _inc_time:
                            fi["uidt"] = "DateTime"
                        if _force_tz:
                            fi["date_force_timezone"] = _force_tz
                        if _show_tz:
                            fi["date_show_tzinfo"] = True
                        # E18-S1: native Baserow date format = render base (replaces per-view fieldFormats.dateFormat)
                        if _date_fmt:
                            fi["date_format"] = _date_fmt        # EU | US | ISO
                        if _time_fmt:
                            fi["date_time_format"] = _time_fmt   # 24 | 12
                except Exception:
                    pass
            # durationfield: pass duration_format to frontend
            if fmodel == "durationfield":
                try:
                    cur.execute(
                        "SELECT duration_format FROM database_durationfield WHERE field_ptr_id = %s",
                        (fid,)
                    )
                    r3 = cur.fetchone()
                    if r3:
                        fi["duration_format"] = r3[0] or "h:mm:ss"
                except Exception:
                    fi["duration_format"] = "h:mm:ss"
            # numberfield: decimal places and separator
            if fmodel == "numberfield":
                try:
                    cur.execute(
                        "SELECT number_decimal_places, number_separator, number_prefix, number_suffix, number_negative FROM database_numberfield WHERE field_ptr_id = %s",
                        (fid,)
                    )
                    rn = cur.fetchone()
                    if rn:
                        fi["dtxs"] = str(rn[0]) if rn[0] is not None else "0"
                        fi["number_separator"] = rn[1] or ""
                        fi["number_prefix"] = rn[2] or ""
                        fi["number_suffix"] = rn[3] or ""
                        fi["number_negative"] = bool(rn[4])
                except Exception:
                    pass
            fields.append(fi)
        add_button_info(cur, fields)
        # T1290: hand the list back in the TABLE's order, not Baserow's raw one.
        # Ordered before the cache write, so every reader of this endpoint -- the
        # widget column picker, card slots, filter/group/sort pickers, the record
        # layout designer -- inherits it without touching a single component.
        fields = _apply_canonical_order(fields, canonical_field_order(current["tenant_id"], tid))
        if not _snap:
            _FIELD_CACHE.put(tid, fields)
        return JSONResponse({"fields": _with_no_access([f for f in fields if f.get("id") not in _hidden], _masked)})
    finally:
        conn.close()

from .baserow_admin import BASEROW_ADMIN_EMAIL   # T2430

# ── GET /api/baserow/workspace-users ───────────────────────────────
# Scoped to the caller tenant's Baserow app workspace(s), NOT the whole
# instance (D5 fix closed the cross-tenant collaborator leak). T38: a tenant
# may own several apps (primary + extra_app_ids), so scope to the full
# membership set via tenant_app_ids() and DISTINCT the user rows (the same
# collaborator can belong to more than one of the tenant's app workspaces).
@router.get("/api/baserow/workspace-users")
def get_workspace_users(current=Depends(get_current_user)):
    """Return Baserow users scoped to the caller's app workspace(s) (D5 fix; T38 multi-app)."""
    app_ids = tenant_app_ids(current["tenant_id"])
    if not app_ids:
        return JSONResponse({"users": []})
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT DISTINCT u.id, u.first_name, u.last_name, u.email "
            "FROM auth_user u "
            "JOIN core_workspaceuser wu ON wu.user_id = u.id "
            "JOIN core_application a ON a.workspace_id = wu.workspace_id "
            "WHERE a.id = ANY(%s) AND u.is_active = true "
            # T206: automation-bot accounts are legitimate created-by authors
            # but must never be assignable as people -- keep them out of every
            # collaborator picker (this endpoint feeds them all).
            "AND u.email NOT LIKE %s "
            # T2430: the platform's own Baserow account (it is a member of every
            # workspace the panel works in) is not a person of this company.
            "AND LOWER(u.email) <> %s "
            "ORDER BY u.first_name, u.last_name",
            (app_ids, "%@" + _bid.BOT_EMAIL_DOMAIN, (BASEROW_ADMIN_EMAIL or "").lower() or "\x00")
        )
        rows = cur.fetchall()
        # T2434: a write identity created since then lives on a tenant-scoped
        # stand-in address; show the person's panel login instead.
        try:
            logins = _bid.panel_logins_by_uid(current["tenant_id"])
        except Exception:   # noqa: BLE001 -- psycopg2 errors; the stand-in is still a working value
            from .observability.swallow import swallow
            swallow("router_baserow_schema.workspace_users_logins", tenant=current["tenant_id"])
            logins = {}
        rows = without_deleted(current["tenant_id"], rows, logins)
        from .person_keys import People   # T2617: the address only for the owner, a designer and for oneself
        people = People(current)
        users = [
            {
                "id": uid,
                "name": people.label(((f or "") + " " + (l or "")).strip() or logins.get(uid) or e or ""),
                "email": people.address(logins.get(uid) or e or "")
            }
            for uid, f, l, e in rows
        ]
        return JSONResponse({"users": users})
    finally:
        conn.close()

def _require_option_field(current, tid, field_id):
    """T2371: the three option routes take a bare FIELD id, so nothing about
    the request says which table it belongs to -- and they checked the tenant
    only. The option list of a select IS its data dictionary (statuses, cost
    categories), readable and extendable for a field the role may not see or a
    table it has no way to. Same two gates as every field read: a way to the
    table, and the field visible to the caller's roles. A rule set that cannot
    be read refuses (T1422)."""
    from .table_reach import require_table_reachable
    from .permissions_common import refuse_unreadable
    require_table_reachable(current, tid)
    try:
        blocked = _perm_field_blocked(current, tid)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('router_baserow_schema._require_option_field', tid=tid)
    if f"field_{int(field_id)}" in blocked:
        raise HTTPException(status_code=403, detail="No access to this field")


# T2441 point 2 (Gemini audit part 26): the option routes checked addRoles and
# visibility, never editRoles -- so a role that may not WRITE a read-only Status
# field could rename "In progress" to "Approved" and every row holding that option
# changed value with it (filters, transitions and automations match on labels).
# Two rules now:
#   * a NEW option = addRoles AND the field is not edit-blocked for the caller;
#   * renaming, recolouring or reordering EXISTING options is a schema change of
#     the field for everyone = owner or designer only (deleting stays owner-only
#     via /api/raw/.../fields, as before).
# Every write is capped, drops the schema cache and leaves a schema_audit row.
OPTION_MAX_LEN = 255           # Baserow's own column width for an option value
OPTION_MAX_COUNT = 500         # options per field after the write
OPTION_MAX_NEW_PER_CALL = 50


def _can_restructure_options(current):
    from .permissions_common import can_design
    from .permissions import gate_roles
    try:
        if 'owner' in gate_roles(current):
            return True
    except Exception:              # noqa: BLE001 -- unreadable roles -> fall to designer check
        swallow("router_baserow_schema.gate_roles")
    return can_design(current)


def _require_option_add(current, tid, field_id):
    """addRoles AND not edit-blocked (editRoles)."""
    from .permissions_fields import adding_switched_on, can_add_on_field, edit_blocked_cols_for_request
    from .permissions_common import refuse_unreadable
    if not can_add_on_field(current, int(tid), f"field_{field_id}") or not (
            _can_restructure_options(current) or adding_switched_on(current, int(tid), field_id)):
        raise HTTPException(status_code=403, detail="Not allowed to add options to this field")
    try:
        eblocked = edit_blocked_cols_for_request(current, int(tid))
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('router_baserow_schema._require_option_add', tid=tid)
    if f"field_{int(field_id)}" in eblocked:
        raise HTTPException(status_code=403,
                            detail="This field is read-only for your role, so its options cannot be changed")


def _clean_option_value(v):
    val = str(v if v is not None else "").strip()
    if len(val) > OPTION_MAX_LEN:
        raise HTTPException(status_code=400, detail=f"Option text is too long (max {OPTION_MAX_LEN} characters)")
    return val


def _after_option_write(current, tid, field_id, action, before, after):
    from .rawdata_common import invalidate_schema_cache, _schema_audit
    try:
        invalidate_schema_cache(int(tid), int(field_id))
    except Exception:              # noqa: BLE001 -- the write itself already happened
        swallow("router_baserow_schema.invalidate_schema_cache", table_id=tid, field_id=field_id)
    _slim = lambda opts: [{"id": o.get("id"), "value": o.get("value"), "color": o.get("color")}  # noqa: E731
                          for o in (opts or [])]
    _schema_audit(action, int(tid), int(field_id),
                  {"before": _slim(before), "after": _slim(after)}, current)


# ── F8 slice A: inline add of a single/multiple-select option ─────────
# Appends ONE option to a select field globally (mirrors what the Baserow UI
# does). Reuses the admin JWT helper. Access = any authenticated user whose
# tenant owns the table (F8: explicitly NOT owner-only). Idempotent on value
# (case-insensitive): an existing matching option is returned, never duplicated.
# All existing options are re-sent WITH their ids so none are deleted.
@router.post("/api/fields/{field_id}/options")
def add_select_option(field_id: int, body: dict = Body(...), current=Depends(get_current_user),
                      x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    val = _clean_option_value((body or {}).get("value", ""))
    if not val:
        raise HTTPException(status_code=400, detail="Empty option value")
    color = str((body or {}).get("color", "") or "blue").strip()[:32]
    tid = require_field_in_tenant(field_id, current["tenant_id"])   # T2462: before Baserow, one 404 for foreign and missing
    _require_option_field(current, tid, field_id)   # T2371
    field = _br_j(f"/api/database/fields/{field_id}/")
    if field.get("type") not in ("single_select", "multiple_select"):
        raise HTTPException(status_code=400, detail="Field is not a select field")
    # T101-S2: role-gate the +New affordance (addRoles); T2441: and editRoles.
    _require_option_add(current, int(tid), field_id)
    existing = field.get("select_options") or []
    for o in existing:
        if str(o.get("value", "")).strip().lower() == val.lower():
            # Idempotent branch: NOTHING was written -> no Baserow action in the
            # log, so created=False and the client must NOT register an undo step
            # (a stack entry without a log entry would desync stack vs log).
            return {"id": o.get("id"), "value": o.get("value"), "color": o.get("color"),
                    "table_id": int(tid), "created": False}
    keep = [{"id": o["id"], "value": o.get("value"), "color": o.get("color")}
            for o in existing if o.get("id") is not None]
    if len(keep) >= OPTION_MAX_COUNT:
        raise HTTPException(status_code=400, detail=f"This field already has {OPTION_MAX_COUNT} options")
    keep.append({"value": val, "color": color})
    # T136 S5 tail: tag the mutation with the caller tab's schema-undo session so
    # the update_field action is reachable by the /api/raw/schema/undo proxy.
    set_undo_session(x_edablo_session)
    updated = _br_j(f"/api/database/fields/{field_id}/", method="PATCH", body={"select_options": keep})
    added = None
    for o in (updated.get("select_options") or []):
        if str(o.get("value", "")).strip() == val:
            added = o
    if not added:
        raise HTTPException(status_code=502, detail="Option not created")
    _after_option_write(current, tid, field_id, "add_select_option",
                        existing, updated.get("select_options"))
    # table_id + created ride along so the caller can register the native
    # schema-undo step without threading the table through the component tree.
    return {"id": added.get("id"), "value": added.get("value"), "color": added.get("color"),
            "table_id": int(tid), "created": True}


# T101-S2: read a select field's options for the in-context picker manager.
# Role-gated like add (can_add_on_field); returns Baserow colour NAMES so the
# manager works in the same colour space as the field editor.
@router.get("/api/fields/{field_id}/options")
def list_select_options(field_id: int, current=Depends(get_current_user)):
    tid = require_field_in_tenant(field_id, current["tenant_id"])   # T2462: before Baserow, one 404 for foreign and missing
    _require_option_field(current, tid, field_id)   # T2371
    # T2481: a live field of a table in the trash passes the guard; Baserow's 404 is "gone".
    field = _br_j(f"/api/database/fields/{field_id}/", not_found="Field not found")
    if field.get("type") not in ("single_select", "multiple_select"):
        raise HTTPException(status_code=400, detail="Field is not a select field")
    from .permissions_fields import adding_switched_on, can_add_on_field, edit_blocked_cols_for_request
    if not can_add_on_field(current, int(tid), f"field_{field_id}"):
        raise HTTPException(status_code=403, detail="Not allowed to manage options on this field")
    try:
        _ro = f"field_{int(field_id)}" in edit_blocked_cols_for_request(current, int(tid))
    except Exception:              # noqa: BLE001 -- a hint only; the writes re-check
        _ro = True
    return {"options": [{"id": o.get("id"), "value": o.get("value"), "color": o.get("color")}
                        for o in (field.get("select_options") or [])],
            # T2441: what the caller may do here -- the writes enforce the same.
            "canAdd": not _ro and (_can_restructure_options(current) or adding_switched_on(current, int(tid), field_id)),
            "canEdit": (not _ro) and _can_restructure_options(current)}


# T101-S2: manage a select field's options from the in-context picker -- reorder,
# rename, recolor, add -- but NEVER delete. Same role gate as add; deletion is
# enforced server-side (every existing option id must still be present), so the
# missing trash button is not the only guard. Full management incl. delete stays
# owner-only via /api/raw/.../fields. Body: {options:[{id?,value,color}]} in order.
@router.patch("/api/fields/{field_id}/options")
def manage_select_options(field_id: int, body: dict = Body(...), current=Depends(get_current_user),
                          x_edablo_session: str = Header(default=None, alias="X-Edablo-Session")):
    raw = (body or {}).get("options")
    if not isinstance(raw, list):
        raise HTTPException(status_code=400, detail="options must be a list")
    tid = require_field_in_tenant(field_id, current["tenant_id"])   # T2462: before Baserow, one 404 for foreign and missing
    _require_option_field(current, tid, field_id)   # T2371
    field = _br_j(f"/api/database/fields/{field_id}/")
    if field.get("type") not in ("single_select", "multiple_select"):
        raise HTTPException(status_code=400, detail="Field is not a select field")
    _require_option_add(current, int(tid), field_id)          # T2441: addRoles AND editRoles
    if len(raw) > OPTION_MAX_COUNT:
        raise HTTPException(status_code=400, detail=f"Too many options (max {OPTION_MAX_COUNT})")
    existing = [o for o in (field.get("select_options") or []) if o.get("id") is not None]
    by_id = {int(o["id"]): o for o in existing}   # int-ok: from Baserow
    existing_ids = set(by_id)
    out, seen = [], set()
    for o in raw:
        if not isinstance(o, dict):
            raise HTTPException(status_code=400, detail="Each option must be an object")
        val = _clean_option_value(o.get("value", ""))
        if not val:
            continue  # never persist a half-typed empty option
        item = {"value": val, "color": str(o.get("color", "") or "blue").strip()[:32]}
        oid = o.get("id")
        if oid is not None:
            try:
                oid = int(oid)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Option id must be a number")
            # T2441: an id that is not this field's option would make Baserow
            # treat it as new or fail -- refuse instead of guessing.
            if oid not in existing_ids or oid in seen:
                raise HTTPException(status_code=400, detail="Unknown or repeated option id")
            item["id"] = oid; seen.add(oid)
        out.append(item)
    if existing_ids - seen:
        raise HTTPException(status_code=403, detail="Removing options is not allowed here")
    if not out:
        raise HTTPException(status_code=400, detail="At least one option required")
    new_count = sum(1 for i in out if "id" not in i)
    if new_count > OPTION_MAX_NEW_PER_CALL:
        raise HTTPException(status_code=400, detail=f"Too many new options at once (max {OPTION_MAX_NEW_PER_CALL})")
    # T2441: anything that changes an EXISTING option -- its text, its colour or
    # the order of the existing ones -- changes the field for every row and every
    # user. That is a schema change: owner or designer only.
    changed = any(i["value"] != str(by_id[i["id"]].get("value") or "")
                  or i["color"] != str(by_id[i["id"]].get("color") or "")
                  for i in out if "id" in i)
    old_order = [int(o["id"]) for o in existing]   # int-ok: from Baserow
    new_order = [i["id"] for i in out if "id" in i]
    if (changed or new_order != old_order) and not _can_restructure_options(current):
        raise HTTPException(status_code=403,
                            detail="Renaming, recolouring or reordering options changes this field for "
                                   "everyone - ask a designer. You can still add new options.")
    # T136 S5 tail: tag the mutation so the tab's schema-undo proxy can reach it.
    set_undo_session(x_edablo_session)
    updated = _br_j(f"/api/database/fields/{field_id}/", method="PATCH",
                    body={"select_options": out}, raise_400_as_422=True)
    _after_option_write(current, tid, field_id, "manage_select_options",
                        existing, updated.get("select_options"))
    return {"table_id": int(tid),
            "options": [{"id": o.get("id"), "value": o.get("value"), "color": o.get("color")}
                        for o in (updated.get("select_options") or [])]}
