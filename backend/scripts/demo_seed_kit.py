#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/demo_seed_kit.py -- T828: the machinery every demo tenant seed
# needs, so a vertical costs its DOMAIN and nothing else.
#
# seed_demo_catering.py (S1) grew this in one piece: tenant provisioning, table
# and row helpers, v3 page/widget builders, the sidebar file set, config writing
# and the invite file. Four more verticals are coming (stone countertops, CNC
# machining, marketing agency, project management -- the maintainer 2026-08-26), and
# copying ~250 lines of machinery per vertical is exactly the two-copies debt
# INSTRUKCJA forbids: the next fix to the widget shape would then have to be made
# five times, and would be made three.
#
# So the split is by WHAT CHANGES: everything here is vertical-agnostic and takes
# its identity from a DemoTenant; a seed script holds only its own tables, rows
# and pages. Nothing in here is new behaviour -- it is S1's code, moved.
#
# Every seed built on this kit stays idempotent in the same three ways S1 was:
#   * an existing tenant is REUSED (subdomain and owner ensured, never recreated)
#   * an existing table is reused by name, its fields resolved from live schema
#   * a table that already holds rows is NOT re-seeded (ids re-derived by primary)
# Page and sidebar configs are ALWAYS rewritten, draft and live identically.
#
# DATA ROOT: demo tenants are served on their real hosts (LIVE build) and the beta
# channel mirrors LIVE's per-tenant config (T84-S5), so configs MUST land in the
# LIVE data root:
#
#   set -a && . ./.env && set +a \
#     && PANEL_DATA_DIR=/path/to/edablo-data \
#        DEMO_LOGIN_PASSWORD='<demo password>' \
#        python3 backend/scripts/seed_demo_<vertical>.py
#
# Credentials never reach stdout: the owner invite is written to
# <tenant data root>/INVITE.txt (0600) and the demo password comes from the env.

import datetime as dt
import json
import os
import secrets
import sys
import urllib.parse

# T1807: the repo root, derived from THIS file. It used to be the literal
# "/path/to/edablo", which is the development machine -- a directory that
# does NOT exist on the production host since the T1628 split, and production is
# where the demo tenants' data actually lives. A seed that cannot run where the
# data is cannot fix anything.
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))

from backend import router_provision as rp          # noqa: E402
from backend import tenant_manager as tm            # noqa: E402
from backend import invite_tokens                   # noqa: E402
from backend import tenant_paths as tp              # noqa: E402
from backend.atomic_json import write_json_atomic   # noqa: E402
from backend.baserow_admin import _br_j             # noqa: E402
from backend import recordlayout_schema as rls  # noqa: E402

REG_TBL = rp._T_TBL_ID
F_ID    = tm._T_ID
F_SUB   = tm._T_SUBDOMAIN

# T2350: DEMO_TODAY=YYYY-MM-DD pins "today" for a seed whose screens must look the
# same on every run (backend/scripts/screenshots). Unset = the run date, as always.
_PINNED = os.environ.get("DEMO_TODAY", "").strip()
TODAY = dt.date.fromisoformat(_PINNED) if _PINNED else dt.date.today()


def D(off):
    """A date `off` days from the run date. Demo data is seeded RELATIVE to the
    run so a calendar or kanban is never staring at last month at demo time."""
    return (TODAY + dt.timedelta(days=off)).isoformat()


# T828 S4: the value a stat-tile date CONDITION must carry -- the TOKEN, never a
# day from D(0).
#
# The seeds put their DATA relative to the run (that is what D() is for), but the
# dashboard conditions were written with `D(0)`, i.e. the run day baked in as a
# literal. That is invisible on the day of the seed and wrong every day after:
# measured on demo-serwis against LIVE, the "overdue" tile answers 5 with the
# token (truth: 5), 1 when the baked day is three weeks old, and 0 when it is a
# month old -- a tile reading "0 overdue" on a board visibly full of overdue
# rows, in front of a client. A reset re-dates the rows and would NOT have fixed
# it, because the drifting half lives in the page config, not in the data.
#
# WHY THE PLAIN OPERATOR `lt` STAYS, rather than the honest `date_is_before`:
# the demo tenants are served by LIVE, and LIVE is dozens of commits behind dev.
# On that build `filters_sql` understands exactly ONE date token -- the literal
# 'today' -- and nothing else; the richer resolver (`this_month`, `days_ago::N`,
# every operator in the date family) landed in T1173 and is not released yet.
# `lt` + 'today' is therefore the one spelling that is correct on BOTH builds.
# Verified on LIVE 56ef1284: lt/'today' and date_is_before/'today' both return
# the truth today, but only this pair is safe to assume for older builds too.
# Once T1173 reaches LIVE this can become date_is_before with any token.
#
# T2350: under DEMO_TODAY the condition carries the pinned DAY instead -- the server
# resolves 'today' by its own clock, which a pinned seed must not follow.
TODAY_TOKEN = TODAY.isoformat() if _PINNED else "today"


class DemoTenant:
    """Identity of one demo tenant -- everything a seed must state about itself."""

    def __init__(self, tenant_id, subdomain, name, owner_email, owner_name,
                 language="en", invite_host=None, palette="orange",
                 sidebar_tone="tint", demo_login_email=None,
                 demo_login_role="owner", demo_login_designer=True,
                 demo_login_name="Demo", public_demo=False, films=True):
        self.tenant_id = tenant_id
        self.subdomain = subdomain
        self.name = name
        self.owner_email = owner_email
        self.owner_name = owner_name
        self.language = language
        self.invite_host = invite_host or f"https://{subdomain}.example.com"
        # MEASURED (T828, 2026-08-26): the sidebar hue -- and with it the whole
        # tenant accent (T100) -- comes from `globalColor` inside
        # sidebar_config/full_config.json, NOT from color.json. Seeding a lovely
        # palette into color.json alone changes NOTHING: demo-marketing served
        # {"id":"violet"} from the API while the browser reported --accent
        # #c2410c and a #fef3c7 sidebar, i.e. the untouched default. `palette` is
        # an id from frontend/src/components/sidebarColors.js; `sidebar_tone` is
        # 'tint' or 'dark'.
        self.palette = palette
        self.sidebar_tone = sidebar_tone
        self.demo_login_email = demo_login_email or os.environ.get(
            "DEMO_LOGIN_EMAIL", "demo@example.com")
        self.demo_login_password = os.environ.get("DEMO_LOGIN_PASSWORD", "")
        # T2386: the PUBLIC demo signs everybody in as one ordinary user -- not the
        # owner and not a designer -- and prints that sign-in on its login page
        # (backend/public_demo.py reads the PUBLIC_DEMO.json that finish() writes).
        self.demo_login_role = demo_login_role
        self.demo_login_designer = demo_login_designer
        self.demo_login_name = demo_login_name
        self.public_demo = public_demo
        # T2396 S7: False = without the parts that leave the tenant or cost AI credits.
        self.films = films


# ---------------------------------------------------------------- tenant ----

def find_row_id(table_id, field_key, value):
    q = urllib.parse.quote((value or "").strip().lower(), safe="")
    r = _br_j(f"/api/database/rows/table/{int(table_id)}/"
              f"?filter__{field_key}__equal={q}&size=1")
    res = r.get("results") or []
    return (res[0]["id"], res[0]) if res else (None, None)


def _ensure_subdomain(cfg, reg_row_id, reg_row):
    cur = (reg_row.get(F_SUB) or "").strip().lower()
    if cur != cfg.subdomain:
        _br_j(f"/api/database/rows/table/{REG_TBL}/{reg_row_id}/", "PATCH",
              {F_SUB: cfg.subdomain})
        print(f"  -> subdomain set to {cfg.subdomain!r}")
    else:
        print(f"  -> subdomain already {cfg.subdomain!r} (no-op)")


def _ensure_owner(cfg, users_tid, fmap):
    """Add the owner if absent (idempotent); return the owner row id."""
    if tm.get_tenant_user(cfg.owner_email, cfg.tenant_id):
        print("  -> owner already present (no add)")
    else:
        body = {fmap["email"]: cfg.owner_email, fmap["role"]: "owner",
                fmap["name"]: cfg.owner_name, fmap["active"]: True}
        if fmap.get("must_reset"):
            body[fmap["must_reset"]] = True
        rid = _br_j(f"/api/database/rows/table/{int(users_tid)}/", "POST", body)["id"]
        print(f"  -> owner row created id={rid}")
        tm.invalidate_tenant_cache()
    row_id, _ = find_row_id(users_tid, fmap["email"], cfg.owner_email)
    return row_id


def _ensure_demo_login(cfg, users_tid, fmap):
    """Create/refresh the shareable demo owner and set its password from the
    environment. Skipped when the env password is empty. The password is never
    printed -- an SSH transcript must not carry credentials."""
    if not cfg.demo_login_password:
        print("  -> demo login: skipped (DEMO_LOGIN_PASSWORD not set)")
        return
    if ensure_login(cfg.tenant_id, users_tid, fmap, cfg.demo_login_email, cfg.demo_login_name,
                    cfg.demo_login_role, cfg.demo_login_designer, cfg.demo_login_password):
        print(f"  -> demo login ready ({cfg.demo_login_email}); password set from env")


def ensure_login(tenant_id, users_tid, fmap, email, name, role, designer, password):
    """One non-owner account of a demo tenant, through the same users table and the
    same password writer the panel's Users screen uses -- never an SQL INSERT.
    Re-asserted on every run, so the nightly reset also repairs the account itself
    (role, name, capability), not only the rows it edits. The password is never
    printed. -> True when the account is ready."""
    body = {fmap["role"]: role, fmap["name"]: name, fmap["active"]: True}
    if fmap.get("designer"):
        body[fmap["designer"]] = bool(designer)
    if fmap.get("must_reset"):
        body[fmap["must_reset"]] = False
    if not tm.get_tenant_user(email, tenant_id):
        rid = _br_j(f"/api/database/rows/table/{int(users_tid)}/", "POST",
                    {fmap["email"]: email, **body})["id"]
        print(f"  -> login row created id={rid} ({email})")
        tm.invalidate_tenant_cache()
    row_id, _ = find_row_id(users_tid, fmap["email"], email)
    if not row_id:
        print(f"  !! login {email}: row not resolvable, password NOT set")
        return False
    _br_j(f"/api/database/rows/table/{int(users_tid)}/{row_id}/", "PATCH", body)
    tm.invalidate_tenant_cache()
    tm.set_user_password(tenant_id, users_tid, fmap, row_id, tm.hash_password(password))
    return True


def _provision_fresh(cfg):
    """workspace + app + users table + registry row (WITH subdomain); rollback
    mirrors provision_tenant / t63_s1a on any failure."""
    workspace_id = app_id = seeded_root = tenant_row_id = None
    try:
        workspace_id = rp._create_tenant_workspace(cfg.name)
        print(f"  workspace id={workspace_id}")
        app_id = rp._create_baserow_app_in(workspace_id, cfg.name)
        print(f"  app id={app_id}")
        seeded_root = rp.tenant_data_root(cfg.tenant_id)
        rp._seed_tenant_config(cfg.tenant_id, app_id, cfg.language)
        users_tid, fmap = rp._create_users_table(app_id)
        print(f"  users table id={users_tid}")
        tenant_row_id = rp._add_row(REG_TBL, {
            rp._T_ID: cfg.tenant_id, rp._T_NAME: cfg.name, rp._T_APP: app_id,
            rp._T_ACTIVE: True, rp._T_BRANDING: "",
            rp._T_USERS_TBL: users_tid, rp._T_WORKSPACE: workspace_id,
            F_SUB: cfg.subdomain,
        })
        print(f"  registry row id={tenant_row_id}  subdomain={cfg.subdomain!r}")
    except Exception as e:
        print(f"  !! create failed ({e}) -- rolling back")
        rp._delete_row(REG_TBL, tenant_row_id); rp._rmtree_quiet(seeded_root)
        rp._delete_baserow_app(app_id); rp._delete_baserow_workspace(workspace_id)
        raise
    tm.invalidate_tenant_cache()
    return app_id, users_tid, fmap


def ensure_tenant(cfg):
    """Reuse or provision the tenant, ensure owner + demo login.
    Returns (app_id, users_tid, users_fmap, owner_row_id) or raises."""
    if not rp._valid_email(cfg.owner_email):
        raise SystemExit("ABORT: owner email invalid")
    existing = tm.get_tenant(cfg.tenant_id)
    if existing:
        app_id = int(existing.get("baserow_app_id"))
        print(f"tenant {cfg.tenant_id!r} already in registry (app={app_id}) -- reusing")
        reg_row_id, reg_row = find_row_id(REG_TBL, F_ID, cfg.tenant_id)
        if not reg_row_id:
            raise SystemExit("ABORT: tenant active but registry row not found")
        _ensure_subdomain(cfg, reg_row_id, reg_row)
        if reg_row.get(rp._T_NAME) != cfg.name:   # T2369: the seed renamed its company
            _br_j(f"/api/database/rows/table/{REG_TBL}/{reg_row_id}/", "PATCH", {rp._T_NAME: cfg.name})
            print(f"  -> name set to {cfg.name!r}")
        if _br_j(f"/api/applications/{app_id}/").get("name") != cfg.name:   # the base, as Databases shows it
            _br_j(f"/api/applications/{app_id}/", "PATCH", {"name": cfg.name})
        tm.invalidate_tenant_cache()
        users_tid, ufmap = tm.tenant_users_table(cfg.tenant_id)
        if not users_tid or not ufmap:
            raise SystemExit("ABORT: users table unavailable")
    else:
        print(f"provisioning fresh demo tenant {cfg.tenant_id!r} ...")
        app_id, users_tid, ufmap = _provision_fresh(cfg)
    owner_row = _ensure_owner(cfg, users_tid, ufmap)
    if not owner_row:
        raise SystemExit("ABORT: could not resolve owner row id")
    _ensure_demo_login(cfg, users_tid, ufmap)
    return app_id, users_tid, ufmap, owner_row


# ------------------------------------------------------------- baserow -------

def _mk_table(app_id, name):
    return _br_j(f"/api/database/tables/database/{int(app_id)}/", "POST", {"name": name})["id"]


def table_fields(tid):
    return _br_j(f"/api/database/fields/table/{int(tid)}/")


def table_rows(tid, size=200):
    return _br_j(f"/api/database/rows/table/{int(tid)}/"
                 f"?user_field_names=true&size={size}").get("results") or []


def batch_rows(tid, items):
    """Batch-insert rows (user_field_names). Returns created row ids in order."""
    out = []
    for i in range(0, len(items), 100):
        r = _br_j(f"/api/database/rows/table/{int(tid)}/batch/?user_field_names=true",
                  "POST", {"items": items[i:i + 100]})
        out += [it["id"] for it in (r.get("items") or [])]
    return out


def tables_by_name(app_id):
    return {t["name"]: t["id"] for t in _br_j(f"/api/database/tables/database/{app_id}/")}


def ensure_table(app_id, existing_by_name, name, primary, fields):
    """Create (or reuse by name) a table; on create: rename the primary seed
    field, drop the other seed fields + seed rows (the _create_users_table
    pattern), then add `fields` = [(name, body_extra), ...].
    Returns (tid, fmap name -> int field id, created:bool)."""
    if name in existing_by_name:
        tid, created = existing_by_name[name], False
        print(f"  = table {name!r} exists (id={tid})")
    else:
        tid, created = _mk_table(app_id, name), True
        seed = table_fields(tid)
        prim = next(f for f in seed if f.get("primary"))
        _br_j(f"/api/database/fields/{prim['id']}/", "PATCH", {"name": primary})
        for f in seed:
            if f.get("primary"):
                continue
            try:
                _br_j(f"/api/database/fields/{f['id']}/", "DELETE")
            # Best-effort teardown of Baserow's seed columns on a freshly
            # created table; the field list read on the next line is the truth.
            # silent-ok: demo-seed teardown, nothing downstream reads a result
            except Exception:
                pass
        for fname, extra in fields:
            b = {"name": fname}
            b.update(extra)
            _br_j(f"/api/database/fields/table/{tid}/", "POST", b)
        for row in _br_j(f"/api/database/rows/table/{tid}/?size=200").get("results", []):
            try:
                _br_j(f"/api/database/rows/table/{tid}/{row['id']}/", "DELETE")
            # Same teardown for Baserow's two seed ROWS; seed_rows() re-checks
            # emptiness before inserting, so a survivor is caught there.
            # silent-ok: demo-seed teardown, nothing downstream reads a result
            except Exception:
                pass
        print(f"  + table {name!r} created (id={tid})")
    fmap = {f["name"]: f["id"] for f in table_fields(tid)}
    return tid, fmap, created


def seed_rows(tid, name, primary, items):
    """Insert `items` unless the table already has rows; either way return
    {primary_value: row_id} so link seeding works on re-runs too."""
    have = table_rows(tid)
    if have:
        print(f"  = rows in {name!r} exist ({len(have)}) -- not re-seeding")
        return {str(r.get(primary) or ""): r["id"] for r in have}
    ids = batch_rows(tid, items)
    print(f"  + {len(ids)} rows -> {name!r}")
    return {str(it[primary]): rid for it, rid in zip(items, ids)}


def fk(fmap, name):
    """'field_<id>' for a column name -- the key every page config speaks."""
    return "field_%d" % fmap[name]


# ------------------------------------------------------- field type bodies ---

def NUM(dec=0):
    return {"type": "number", "number_decimal_places": dec, "number_negative": False}


def SEL(*opts):
    return {"type": "single_select",
            "select_options": [{"value": v, "color": c} for v, c in opts]}


def MSEL(*opts):
    return {"type": "multiple_select",
            "select_options": [{"value": v, "color": c} for v, c in opts]}


def LINK(tid):
    return {"type": "link_row", "link_row_table_id": int(tid)}


MONEY = {"type": "number", "number_decimal_places": 2, "number_negative": False, "number_separator": "COMMA_PERIOD"}   # T2369: 1,234.50
TEXT  = {"type": "text"}
LTEXT = {"type": "long_text"}
BOOL  = {"type": "boolean"}
DATE  = {"type": "date", "date_format": "EU"}
EMAIL = {"type": "email"}
PHONE = {"type": "phone_number"}


# ------------------------------------------------------------ page configs ---

def wid():
    return "w_" + secrets.token_hex(6)


def vid():
    return "v_" + secrets.token_hex(4)


def section(layout):
    return {
        "id": "sec_" + secrets.token_hex(4),
        "header": {"visible": False, "title": "", "frameStyle": "none",
                   "bgColor": "none", "buttons": [], "print": True,
                   "pdf": {"enabled": False, "header": False, "orientation": "auto",
                           "colors": True, "title": "", "filename": "",
                           "visibleTo": [], "ownerOnly": False}},
        "body": {"kind": "composer", "layout": layout},
    }


def page(page_id, widgets):
    return {"pageId": page_id, "_v": 3, "_gridRes": 2,
            "views": [{"id": vid(), "label": "View 1", "sections": [section(widgets)]}]}


def cond(fid, uidt, operator, value, label):
    return {"id": "f" + secrets.token_hex(3), "type": "condition",
            "field": f"field_{fid}", "fieldUidt": uidt, "operator": operator,
            "value": value, "_fieldLabel": label}


def filters(*conds):
    return {"logicalOperator": "and", "conditions": list(conds)}


def data_widget(x, y, w, h, tid, vtype, type_config, visible_fields=None,
                sort=None, group=None, name=None, dev_filter=None,
                record_layout_id=None, create_form_id=None):
    type_config = dict(type_config or {})
    pin_create_form(type_config, create_form_id)
    # T1807: the PIN. Every renderer computes `canOpen = !!recordLayoutId` from
    # its own typeConfig, so a layout file the widget does not name is a layout
    # the click cannot reach. The table needs `allowEnlarge` on top, because it
    # is the single view whose "Open record details" toggle defaults to FALSE
    # (widgetConfig/interactions/index.jsx:84) -- every other view defaults on.
    if record_layout_id:
        type_config.setdefault("recordLayoutId", record_layout_id)
        if vtype == "table":
            type_config.setdefault("allowEnlarge", True)
    if vtype == "table" and visible_fields and "colOrder" not in type_config:
        # The table renderer reads its columns from typeConfig.colOrder/columns
        # (ViewRouter flattens typeConfig into the legacy flat cfg; useTableData
        # never consults the v2 `visibleFields`) -- mirror the curated list there,
        # or the grid falls back to EVERY schema field including the auto-created
        # reverse links (T828 S1 fix, found by the maintainer clicking the first demo).
        type_config["colOrder"] = list(visible_fields)
        type_config["columns"] = {fid: {"visible": True} for fid in visible_fields}
    view = {"viewId": vid(), "name": name or vtype.title(), "type": vtype,
            "userFilter": {}, "visibleFields": visible_fields or [],
            "sort": sort or [], "group": group or [], "typeConfig": type_config}
    return {"id": wid(), "type": "data", "x": x, "y": y, "w": w, "h": h,
            "config": {}, "_v": 2,
            "shared": {"databaseId": "baserow", "tableId": str(tid),
                       "developerFilter": dev_filter or filters(),
                       "permissions": {}},
            "views": [view],
            "viewAccess": {"enabledTypes": [vtype],
                           "defaultViewId": view["viewId"],
                           "allowUserSwitch": False}}


def stat_widget(x, y, tid, title, desc, conds, color_rules, w=6, h=6,
                list_fields=None, record_layout_id=None):
    """`list_fields` only for a tile whose table no page shows as a TABLE --
    otherwise fill_stat_lists copies the columns from that page (T1816)."""
    out = _stat_widget(x, y, tid, title, desc, conds, color_rules, w, h)
    if list_fields:
        out["config"]["listTable"] = _list_config(
            {"colOrder": list(list_fields), "recordLayoutId": record_layout_id})
    return out


def _stat_widget(x, y, tid, title, desc, conds, color_rules, w, h):
    return {"id": wid(), "type": "stat", "x": x, "y": y, "w": w, "h": h,
            "config": {"tableId": str(tid), "field": "",
                       "aggregation": "count_records",
                       "filters": filters(*conds),
                       "onClick": {"action": "filtered_list"},
                       "colorRules": color_rules,
                       "title": title, "description": desc,
                       "frameStyle": "border", "decimals": 0}}


RULES_ZERO_GOOD = [
    {"id": "pxpnw", "operator": "=", "value": "0", "color": "#22c55e", "applyBg": True},
    {"id": "otherwise", "operator": "otherwise", "color": "#ef4444", "applyBg": True, "blink": True},
]
RULES_NEUTRAL = [
    {"id": "otherwise", "operator": "otherwise", "color": "#3b82f6", "applyBg": True},
]
RULES_GREEN = [
    {"id": "otherwise", "operator": "otherwise", "color": "#22c55e", "applyBg": True},
]


# --------------------------------------------------- record layouts ----
# T1807: until now the kit wrote page_configs and the sidebar and NOTHING else,
# so every demo tenant came out with zero record layouts -- and a record layout
# is what makes a row or a card OPEN. Measured 2026-09-22 on production: five of
# six demos had 0 layouts and 0 pinned widgets, i.e. clicking a row or a card did
# nothing on every demo screen. The one layout `demo-catering` had was made by
# hand in the Designer and holds a single field, so there was no pattern to copy
# either.
#
# TWO halves, and neither works alone (this is the part T1807's first reading got
# wrong). The FILE gives the table something to open; the PIN tells the widget to
# use it -- every renderer computes `canOpen = !!recordLayoutId` from its OWN
# typeConfig (Kanban:677, Gallery:323, ListView:532, Calendar:531). A layout file
# with no pin changes nothing at all. The table view needs a third thing on top:
# `allowEnlarge: true`, because the table is the one view whose "Open record
# details" toggle defaults to FALSE (widgetConfig/interactions/index.jsx:84).
#
# `clickLayoutId` on the envelope is the TABLE pin and a separate consumer: it is
# what Raw Data derives its row click from (`utils/rawDataEnvelope.js:81`). Set
# here too, so the demo behaves the same way in Raw Data as on its pages.

RL_DEFAULT_ID = "rl_default"   # the id every seeded layout carries -- and the pin value
RL_ROW_H = 4          # one field row at _gridRes 2 (matches what the Designer writes)
RL_COLS  = 24


def rl_field(field_id, title, editable=True, required=False):
    """One `field` record-widget. Field ids are STRING field_XXXX (D3).
    `required` is read only by a FORM (utils/formRequired.js); a layout never
    sets it."""
    cfg = {"fieldId": field_id, "lastKnownTitle": title, "editable": editable}
    if required:
        cfg["required"] = True
    return {"type": "field", "config": cfg}


def rl_section(table_id, index, title, items, fmap, required=()):
    """One section of a record layout. `items` are (field name, width[, height])
    in 24-column units; fields flow left to right and wrap. Field NAMES, not ids,
    so a seed reads like the rest of the file -- `fk` resolves them against the
    live schema and raises on a typo instead of writing a dead reference."""
    grid, widgets = [], {}
    x = y = 0
    for item in items:
        name, w = item[0], int(item[1])
        h = int(item[2]) if len(item) > 2 else RL_ROW_H
        w = max(1, min(RL_COLS, w))
        if x + w > RL_COLS:
            x, y = 0, y + RL_ROW_H
        fid = fk(fmap, name)
        key = "w_" + fid
        widgets[key] = rl_field(fid, name, required=name in required)
        grid.append({"i": key, "x": x, "y": y, "w": w, "h": h})
        x += w
        if h > RL_ROW_H:                      # a tall field owns its row outright
            x, y = 0, y + h
    return {"id": "sec_%s_%d" % (table_id, index),
            "header": {"visible": bool(title), "title": title or "",
                       "frameStyle": "none", "bgColor": "none",
                       "buttons": [], "print": True},
            "body": {"kind": "composer", "grid": grid, "widgets": widgets}}


def record_layout(table_id, fmap, sections, name="Default"):
    """A complete record-layouts envelope for one table, normalized and validated
    by the SAME code the server runs on a PUT -- a seed that writes a file the
    server would reject is a bug that surfaces days later, on a click.

    `sections` is [(section title, [(field name, width[, height]), ...]), ...].
    A section title also becomes a SectionNav chip in the record modal."""
    secs = [rl_section(table_id, i, title, items, fmap)
            for i, (title, items) in enumerate(sections)]
    cfg = {"layouts": [{"layoutId": RL_DEFAULT_ID, "name": name, "default": True,
                        "sections": secs, "headerGrid": [], "headerWidgets": {}}]}
    out = rls.normalize_record_layouts(cfg, table_id)
    out["_gridRes"] = rls.GRID_RES
    out[rls.CLICK_LAYOUT_KEY] = RL_DEFAULT_ID     # the TABLE pin -> Raw Data
    errs = rls.validate_record_layouts(out)
    if errs:
        raise SystemExit("record layout for table %s is invalid: %s"
                         % (table_id, "; ".join(errs)))
    return out


# --------------------------------------------------- record forms ------
# T1810: the CREATE half. A layout opens an existing row; a form makes a new one.
# Same envelope with "forms"/"formId" (recordlayout_schema.py:13), same sections
# builder, same rule: normalized and validated by the code the server runs on a
# PUT. And the same two halves -- a form file nobody names adds no button: the
# widget needs `allowCreateRecord` (the "+" in its toolbar) and `addFormId`
# pointing at the form (utils/addActions.js). `pin_create_form` is that pin.
#
# ONE form per tenant, on the table a user naturally adds to (the maintainer's decision
# 2026-09-25): serwis Zgloszenia, kamien Zamowienia, marketing and projekty
# Zadania, wynajem Rezerwacje, catering Dostawy. A form on every table would turn
# a demo into an editor.

FM_DEFAULT_ID = "fm_default"


def record_form(table_id, fmap, sections, name, required=()):
    """A complete record-forms envelope for one table with ONE form.

    `sections` has the record_layout shape; `required` names the fields a new
    record makes no sense without -- submit refuses while they are empty."""
    unknown = [n for n in required
               if not any(n == it[0] for _t, items in sections for it in items)]
    if unknown:
        raise SystemExit("form for table %s marks fields required that it never "
                         "shows: %s" % (table_id, ", ".join(unknown)))
    secs = [rl_section(table_id, i, title, items, fmap, required=required)
            for i, (title, items) in enumerate(sections)]
    cfg = {"forms": [{"formId": FM_DEFAULT_ID, "name": name, "sections": secs, "publicOptIn": True,   # T2744
                      "headerGrid": [], "headerWidgets": {}}]}
    out = rls.normalize_record_forms(cfg, table_id)
    out["_gridRes"] = rls.GRID_RES
    errs = rls.validate_record_forms(out)
    if errs:
        raise SystemExit("record form for table %s is invalid: %s"
                         % (table_id, "; ".join(errs)))
    return out


def pin_create_form(type_config, form_id):
    """The widget half of a form, in place: the "+" button and which form it
    opens. Shared with seed_demo_catering.py's own data_widget copy."""
    if form_id:
        type_config.setdefault("allowCreateRecord", True)
        type_config.setdefault("addFormId", form_id)


# ------------------------------------ derived from the pages (T1816, T1817) ----
# Both fixes below READ what a seed already declared instead of asking it to say
# it twice. Every demo table a user looks at has one curated table widget on some
# page (its columns and its record pin), and that is exactly what a tile's list and
# a related-records list should show. A second hand-written column list per tile
# would be 40-odd lists that drift from the page the user just came from.

def _page_widgets(page_obj):
    for view in page_obj.get("views") or []:
        for sec in view.get("sections") or []:
            for w in (sec.get("body") or {}).get("layout") or []:
                yield w


def table_views(pages_by_id):
    """{tableId (str): typeConfig} of the FIRST table-type data widget per table,
    in page order -- the curated view of that table."""
    out = {}
    for pid in sorted(pages_by_id):
        for w in _page_widgets(pages_by_id[pid]):
            if w.get("type") != "data":
                continue
            view = (w.get("views") or [{}])[0]
            if view.get("type") == "table":
                out.setdefault(str(w["shared"]["tableId"]), view.get("typeConfig") or {})
    return out


def _list_config(tc):
    """The Table-widget keys a list needs: columns, and the pin if there is one."""
    cfg = {"colOrder": list(tc.get("colOrder") or []),
           "columns": {f: {"visible": True} for f in tc.get("colOrder") or []}}
    if tc.get("recordLayoutId"):
        cfg["recordLayoutId"] = tc["recordLayoutId"]
        cfg["allowEnlarge"] = True
    return cfg


def fill_stat_lists(pages_by_id):
    """T1816: a tile's "Show filtered list" opens a Table widget configured by the
    tile's `listTable` -- and no seed ever wrote one, so every demo tile's list said
    "No columns selected" while the tile counted rows. Filled here from the table's
    curated view, in place. A tile on a table no page shows as a table is refused:
    there is no honest default to fall back to (the schema order includes the
    reverse links T828 S1 had to hide)."""
    views = table_views(pages_by_id)
    missing = []
    for pid, pg in pages_by_id.items():
        for w in _page_widgets(pg):
            cfg = w.get("config") or {}
            if w.get("type") != "stat" or (cfg.get("onClick") or {}).get("action") != "filtered_list":
                continue
            if cfg.get("listTable"):
                continue
            tc = views.get(str(cfg.get("tableId")))
            if not tc or not tc.get("colOrder"):
                missing.append("%s:%s" % (pid, cfg.get("title")))
                continue
            cfg["listTable"] = _list_config(tc)
    if missing:
        raise SystemExit("stat tile list: no table view to copy columns from: "
                         + ", ".join(missing))


def related_section(table_id, index, title, link_field_id, child_tid, child_tc, height=16):
    """T1817: one full-width section holding a `linked` record widget -- the rows of
    `child_tid` that point at this record, as a table with the child's curated
    columns. Same envelope the Designer writes for a linked view."""
    tc = _list_config(child_tc)
    envelope = {"_v": 2, "type": "data",
                "shared": {"databaseId": "baserow", "tableId": int(child_tid),
                           "developerFilter": filters(), "permissions": {}},
                "views": [{"viewId": "default", "name": "Table", "type": "table",
                           "userFilter": {}, "visibleFields": [], "sort": [],
                           "group": [], "typeConfig": tc}]}
    key = "w_rel_%s" % child_tid
    return {"id": "sec_%s_%d" % (table_id, index),
            "header": {"visible": True, "title": title, "frameStyle": "none",
                       "bgColor": "none", "buttons": [], "print": True},
            "body": {"kind": "composer",
                     "grid": [{"i": key, "x": 0, "y": 0, "w": RL_COLS, "h": height}],
                     "widgets": {key: {"type": "linked",
                                       "config": {"fieldId": link_field_id, "title": title,
                                                  "size": "default", "titleMode": "hidden",
                                                  "descriptionMode": "off",
                                                  "defaultViewType": "table",
                                                  "envelope": envelope}}}}}


def add_related_lists(layouts_by_table, pages_by_id, pairs):
    """T1817: append a related-records section to a parent's DEFAULT layout.

    `pairs` = [(parent tid, child tid, section title), ...]. The link field is
    looked up on the PARENT by what it points at (link_row_table_id == child), not
    by name: Baserow names the reverse field itself, and a name guess that misses
    is a KeyError in the middle of a production run. Runs before anything is
    written, so a refusal leaves the tenant as it was."""
    views = table_views(pages_by_id)
    for parent, child, title in pairs:
        env = layouts_by_table[parent]
        links = [f for f in table_fields(parent)
                 if f.get("type") == "link_row" and int(f.get("link_row_table_id") or 0) == int(child)]
        if len(links) != 1:
            raise SystemExit("related list %s -> %s: expected ONE link field, found %d"
                             % (parent, child, len(links)))
        child_tc = views.get(str(child))
        if not child_tc or not child_tc.get("colOrder"):
            raise SystemExit("related list %s -> %s: no table view of the child" % (parent, child))
        # drop the column linking back to the parent: it would repeat THIS record
        # on every line of its own list
        back_ids = {"field_%s" % f["id"] for f in table_fields(child)
                    if f.get("type") == "link_row" and int(f.get("link_row_table_id") or 0) == int(parent)}
        child_tc = dict(child_tc, colOrder=[c for c in child_tc["colOrder"] if c not in back_ids])
        item = next((it for it in env["layouts"] if it.get("default")), env["layouts"][0])
        secs = item.setdefault("sections", [])
        secs.append(related_section(parent, len(secs), title, "field_%s" % links[0]["id"],
                                    child, child_tc))
        errs = rls.validate_record_layouts(env)
        if errs:
            raise SystemExit("related list %s -> %s makes the layout invalid: %s"
                             % (parent, child, "; ".join(errs)))


def write_record_forms(cfg, forms_by_table):
    """Same contract as write_record_layouts, into record_forms/."""
    _write_record_envelopes(cfg, forms_by_table, tp.record_forms_dir, "record forms")


def write_record_layouts(cfg, layouts_by_table):
    """Both namespaces, same file -- the demo is presented on LIVE and a designer
    opening it must not find a different draft (same rule as write_configs).

    `cfg` is a DemoTenant or a bare tenant id: seed_demo_catering.py predates the
    kit and carries a module-level TENANT_ID instead of a DemoTenant, and one
    signature that takes both is cheaper than a second writer.

    Skipped by DEMO_SEED_SKIP_CONFIGS=1 together with the pages: a layout is
    configuration, and a data-only reset (demo_reset.py) must not discard one
    somebody polished in the Designer between presentations."""
    _write_record_envelopes(cfg, layouts_by_table, tp.record_layouts_dir,
                            "record layouts")


def _write_record_envelopes(cfg, by_table, dir_fn, label):
    if os.environ.get("DEMO_SEED_SKIP_CONFIGS") == "1":
        print(f"  -> {label} NOT written (DEMO_SEED_SKIP_CONFIGS=1)")
        return
    tenant_id = getattr(cfg, "tenant_id", cfg)
    for ns in (tp.NS_DRAFT, tp.NS_LIVE):
        ldir = dir_fn(tenant_id, ns)
        for tid, env in by_table.items():
            write_json_atomic(os.path.join(ldir, "%s.json" % tid), env,
                              ensure_ascii=False, indent=2)
        print(f"  -> {label} written ({ns}): {len(by_table)} table(s)")


# ---------------------------------------------------------------- sidebar ----

def sidebar_files(pages_map, sections, palette="orange", sidebar_tone="tint"):
    """The sidebar files router_sidebar reads.

    pages_map: key -> (page_id, label, lucide icon)
    sections:  [(section_id, label, icon, [page keys...]), ...]
    palette:   a sidebarColors id ('violet', 'slate', 'emerald', ...) -- this is
               what actually paints the sidebar and seeds the tenant accent."""
    out_sections, order, sub_icons = [], [], {}
    for sid, label, icon, keys in sections:
        subs = []
        for k in keys:
            pid, plabel, picon = pages_map[k]
            subs.append({"id": pid, "label": plabel, "icon": picon,
                         "url": "/" + pid, "visibleTo": None, "hidden": False})
            sub_icons[pid] = picon
        out_sections.append({"id": sid, "label": label, "icon": icon, "color": None,
                             "visibleTo": None, "hidden": False, "system": False,
                             "subs": subs})
        order.append({"id": sid, "icon": icon.lower(),
                      "sub_icons": {pages_map[k][0]: pages_map[k][2] for k in keys},
                      "subs": [pages_map[k][0] for k in keys]})
    return {
        "full_config.json": {"sections": out_sections,
                             "globalColor": palette, "accentColor": None,
                             "sidebarTone": sidebar_tone,
                             "panel_roles": {}, "hideLogo": False},
        "order.json": order,
        "sub_icons.json": sub_icons,
        "color.json": {"id": palette, "name": palette.title()},
        "hidden.json": [], "labels.json": {}, "panel_roles.json": {}, "extra.json": [],
    }


# ------------------------------------------------------------ finalisation ---

def write_configs(cfg, pages_by_id, sidebar):
    """Both namespaces get identical copies: the demo is presented on LIVE, and a
    designer opening it must not see a different draft.

    DEMO_SEED_SKIP_CONFIGS=1 skips this entirely. That is what makes a data-only
    reset possible (demo_reset.py): a demo tenant is the one place someone
    actually polishes a page in the Designer between presentations, and rewriting
    the configs would discard that silently -- which is exactly what nearly
    happened to demo-catering's `pg_d0c006`."""
    if os.environ.get("DEMO_SEED_SKIP_CONFIGS") == "1":
        print("  -> configs NOT written (DEMO_SEED_SKIP_CONFIGS=1)")
        return
    fill_stat_lists(pages_by_id)          # T1816: every tile's list gets columns
    for ns in (tp.NS_DRAFT, tp.NS_LIVE):
        pdir = tp.page_configs_dir(cfg.tenant_id, ns)
        for pid, obj in pages_by_id.items():
            write_json_atomic(os.path.join(pdir, pid + ".json"), obj,
                              ensure_ascii=False, indent=2)
        sdir = tp.sidebar_config_dir(cfg.tenant_id, ns)
        for fn, obj in sidebar.items():
            write_json_atomic(os.path.join(sdir, fn), obj,
                              ensure_ascii=False, indent=2)
        print(f"  -> configs written ({ns}): {len(pages_by_id)} pages + sidebar")
    # T2434: the seed uploads its images straight to Baserow, past the upload
    # endpoint that records ownership -- record it here, or the page-config GET
    # refuses to sign the demo's own pictures.
    from backend import file_tokens as _ft
    print(f"  -> config file names owned: {_ft.register_config_names(cfg.tenant_id, 'seed-script')}")


def write_invite(cfg, owner_row, users_tid, ufmap):
    token = invite_tokens.create_for_row(owner_row, cfg.tenant_id, users_tid, ufmap)
    path = os.path.join(tp.tenant_data_root(cfg.tenant_id), "INVITE.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(cfg.invite_host + "/panel/invite/" + token + "\n")
    os.chmod(path, 0o600)
    print(f"invite link -> {path} (0600, valid 72h, single-use)")


def write_demo_login(cfg):
    """Record the demo login where the next person can find it.

    T828 S3: the kit SET this password (from DEMO_LOGIN_PASSWORD) and then
    recorded it nowhere, so the credential lived only in the shell that ran the
    seed and died with it. The four earlier tenants have a DEMO_LOGIN.txt only
    because whoever seeded them wrote one by hand -- `demo-rental` was the first
    to be provisioned without that manual step and came out with a login nobody
    could use. Same file, same 0600, same directory as INVITE.txt, written by the
    kit so it cannot be forgotten again.

    Not printed to stdout, deliberately: a seed is routinely run through a logged
    SSH channel and a password in a transcript is a password leaked."""
    if not cfg.demo_login_password:
        return
    path = os.path.join(tp.tenant_data_root(cfg.tenant_id), "DEMO_LOGIN.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(cfg.demo_login_password + "\n")
    os.chmod(path, 0o600)
    print(f"demo login   -> {path} (0600, {cfg.demo_login_email})")


def write_public_demo(cfg):
    """T2386: the switch backend/public_demo.py reads. The password goes on the login
    page, so it is no secret -- but it is still not printed here (a transcript is
    no place for any password, and nobody should learn that habit from this one)."""
    if not cfg.public_demo or not cfg.demo_login_password:
        return
    path = os.path.join(tp.tenant_data_root(cfg.tenant_id), "PUBLIC_DEMO.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"login": cfg.demo_login_email.strip().lower(),
                   "password": cfg.demo_login_password}, fh)
    os.chmod(path, 0o640)
    print(f"public demo  -> {path} ({cfg.demo_login_email})")


def finish(cfg):
    write_demo_login(cfg)
    write_public_demo(cfg)
    tm.invalidate_tenant_cache()
    print("resolution check:", tm.tenant_for_subdomain(cfg.subdomain) and "OK" or "FAILED")
    print("SEED DONE")
