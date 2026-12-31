#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_platform_tables.py -- T723 S0 headless checks.
#
# What the management tenant may NOT reach through the panel's generic table
# API, proved without a database: the registry lookup is stubbed, the rest is
# the real module and the real guard.
#   python3 backend/scripts/test_platform_tables.py
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import platform_tables as pt  # noqa: E402
from backend import tenant_manager as tm  # noqa: E402
from backend import tenant_users as tu  # noqa: E402
from backend import tenant_context as tc  # noqa: E402
from backend import validate as vd  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}")


def status_of(fn, *a):
    try:
        fn(*a)
        return None
    except HTTPException as e:
        return e.status_code


MGMT_TABLES = {"tenants": 935, "platform_users": 936, "baserow_user_tokens": 939,
               "__edablo_users": 947, "Tickets": 1079, "Slices": 1080, "Plans": 1282, "Tenant usage": 1283,
               "Operator notes": 2000}
CLIENT_TABLES = {"Tickets": 5001, "Orders": 5002}

_orig = (tm.is_management_tenant, tm.get_tenant, tu.tenant_identity_table_id,
         tc.tenant_app_ids, tc._table_database_id, tc.tenant_identity_table_id)
try:
    tm.is_management_tenant = lambda t: t == "edablo"
    tm.get_tenant = lambda t: {"edablo": {"baserow_app_id": 271, "users_table_id": 947},
                               "acme": {"baserow_app_id": 300, "users_table_id": 5000}}.get(t)
    tu.tenant_identity_table_id = lambda t: {"edablo": 947, "acme": 5000}.get(t)
    tc.tenant_identity_table_id = tu.tenant_identity_table_id
    pt.identity_named_ids = tc.identity_named_ids = lambda t: set()   # T2719: no database here
    pt._is_plan_link_side = lambda fid: False   # T2735: its own test is test_t2735_access
    # The registry lookup is the one thing that needs Postgres; seed the cache.
    pt._CACHE["edablo"] = (time.monotonic() + 3600, dict(MGMT_TABLES))
    tc.tenant_app_ids = lambda t: {"edablo": [271], "acme": [300]}.get(t, [])
    tc._table_database_id = lambda tid: 271 if tid < 5000 else 300

    print("\n-- private tables: management tenant only --")
    check("private = operator identity, token ciphertexts, backlog",
          pt.private_table_ids("edablo") == {936, 939, 1079, 1080})
    check("hidden = private + the identity table",
          pt.hidden_table_ids("edablo") == {936, 939, 1079, 1080, 947})
    check("a client tenant's own 'Tickets' table is untouched",
          pt.private_table_ids("acme") == set() and pt.hidden_table_ids("acme") == {5000})
    check("the registry, Plans, usage history and new tables are NOT hidden",
          not ({935, 1282, 1283, 2000} & pt.hidden_table_ids("edablo")))

    print("\n-- the guard: 404, like the identity table --")
    for tid in (936, 939, 1079, 1080, 947):
        check(f"guard refuses {tid} on edablo",
              status_of(tc.require_table_in_tenant, tid, "edablo") == 404)
    check("guard admits the registry", status_of(tc.require_table_in_tenant, 935, "edablo") is None)
    check("guard admits a new table", status_of(tc.require_table_in_tenant, 2000, "edablo") is None)
    check("guard admits a client's own 'Tickets'",
          status_of(tc.require_table_in_tenant, 5001, "acme") is None)

    print("\n-- registry: rows --")
    check("no create/duplicate/delete of a registry row",
          status_of(pt.refuse_registry_row_change, 935, "edablo") == 403)
    check("other tables unaffected", status_of(pt.refuse_registry_row_change, 2000, "edablo") is None)
    check("not the registry on another tenant", status_of(pt.refuse_registry_row_change, 935, "acme") is None)

    print("\n-- registry: values --")
    schema = {"tenant_id": {"id": 11685}, "name": {"id": 11688}, "baserow_app_id": {"id": 11689},
              "active": {"id": 11690}, "branding": {"id": 11691}, "subdomain": {"id": 11692},
              "users_table_id": {"id": 11693}, "extra_app_ids": {"id": 11725},
              "max_databases": {"id": 11726}, "workspace_id": {"id": 11751}, "Notes": {"id": 99999}}
    locked = pt.locked_value_titles(935, "edablo", schema)
    check("machine fields are read-only",
          locked == {"tenant_id", "baserow_app_id", "active", "subdomain", "users_table_id",
                     "extra_app_ids", "workspace_id"})
    check("name / branding / max_databases / operator's own fields stay editable",
          not ({"name", "branding", "max_databases", "Notes"} & locked))
    check("no lock on a non-registry table", pt.locked_value_titles(2000, "edablo", schema) == set())

    print("\n-- registry: schema --")
    check("table rename/delete refused", status_of(pt.refuse_registry_schema_change, 935, "edablo") == 403)
    check("type change/delete of a code-read field refused",
          status_of(pt.refuse_registry_schema_change, 935, "edablo", 11689) == 403)
    check("...also for an editable-value field the code reads (max_databases)",
          status_of(pt.refuse_registry_schema_change, 935, "edablo", 11726) == 403)
    # T2660: the editor sends the WHOLE definition; only what differs counts.
    stored = {"id": 15836, "name": "usage_storage_files_mb", "type": "number", "description": None,
              "number_decimal_places": 1, "number_negative": False, "number_separator": "",
              "number_prefix": "", "number_suffix": "", "number_default": None}
    full = {k: v for k, v in stored.items() if k != "id"}

    def patch(fid, before=stored, **changes):
        return status_of(lambda: pt.refuse_registry_schema_change(
            935, "edablo", fid, body={**full, **changes}, before=lambda: before))
    check("T2660: separator, prefix, suffix, description of a code-read field pass",
          patch(15836, number_separator="SPACE_COMMA", number_prefix="~", number_suffix="MB",
                description="Files") is None)
    for key, val in (("type", "text"), ("name", "x"), ("number_decimal_places", 0),
                     ("number_negative", True), ("number_default", 5), ("unknown_key", 1)):
        check(f"T2660: ...but not together with {key}",
              patch(15836, number_separator="SPACE_COMMA", **{key: val}) == 403)
    check("T2660: an unreadable stored field refuses", patch(15836, before=None) == 403)
    check("T2660: the same on the usage history",
          status_of(lambda: pt.refuse_registry_schema_change(
              1283, "edablo", 15854, body={"number_separator": "SPACE_COMMA"}, before=lambda: stored)) is None)
    check("T2660: a table-level change stays refused",
          status_of(lambda: pt.refuse_registry_schema_change(
              935, "edablo", None, body={"number_separator": ""}, before=lambda: stored)) == 403)
    check("operator's own field may be changed",
          status_of(pt.refuse_registry_schema_change, 935, "edablo", 99999) is None)
    check("other tables' schema is free",
          status_of(pt.refuse_registry_schema_change, 2000, "edablo") is None)

    print("\n-- wiring: the guard-plus-refusal helpers and validate_write --")
    check("row delete on the registry -> 403",
          status_of(tc.require_table_for_row_delete, 935, "edablo") == 403)
    check("row delete on a private table -> 404 (guard first)",
          status_of(tc.require_table_for_row_delete, 939, "edablo") == 404)
    check("row delete elsewhere passes", status_of(tc.require_table_for_row_delete, 2000, "edablo") is None)
    check("schema edit of a code-read registry field -> 403",
          status_of(tc.require_table_for_schema_edit, 935, "edablo", 11685) == 403)
    check("schema edit on a client table passes",
          status_of(tc.require_table_for_schema_edit, 5002, "acme", 1) is None)
    err = vd.validate_write(935, {"name": "x"}, "edablo", row_id=None)
    check("CREATE in the registry refused by validate_write (every create path)",
          (err.get("_table") or {}).get("code") == "read_only")
    check("...even with an empty payload",
          (vd.validate_write(935, {}, "edablo", row_id=None).get("_table") or {}).get("code") == "read_only")

    print("\n-- T723 S4: plans, overrides, usage --")
    s4 = dict(schema, **{"Plan": {"id": 15822}, "Max databases (override)": {"id": 15829},
                         "Billing email": {"id": 15831}, "usage_records_total": {"id": 15836}})
    lk = pt.locked_value_titles(935, "edablo", s4)
    check("usage_* columns are collector-only (read-only)", "usage_records_total" in lk)
    check("plan link, overrides and billing stay editable",
          not ({"Plan", "Max databases (override)", "Billing email"} & lk))
    check("plan link / override field: type cannot change",
          status_of(pt.refuse_registry_schema_change, 935, "edablo", 15822) == 403
          and status_of(pt.refuse_registry_schema_change, 935, "edablo", 15829) == 403)
    check("Plans: rename/delete of the table refused",
          status_of(pt.refuse_registry_schema_change, 1282, "edablo") == 403)
    check("Plans: a limit field the code reads is type-locked",
          status_of(pt.refuse_registry_schema_change, 1282, "edablo", 15819) == 403)
    check("Plans: a field the maintainer adds is free",
          status_of(pt.refuse_registry_schema_change, 1282, "edablo", 99999) is None)
    check("Plans: rows may be created (the maintainer adds plans)",
          status_of(pt.refuse_registry_row_change, 1282, "edablo") is None
          and vd.validate_write(1282, {}, "edablo", row_id=None) == {})
    check("usage history: no create/delete through the panel",
          status_of(pt.refuse_registry_row_change, 1283, "edablo") == 403
          and (vd.validate_write(1283, {"Key": "x"}, "edablo", row_id=None).get("_table") or {}).get("code") == "read_only")
    check("usage history: every field value-locked",
          pt.locked_value_titles(1283, "edablo", {"Key": {"id": 15851}, "Records total": {"id": 15854}})
          == {"Key", "Records total"})
    check("usage history: any schema change refused",
          status_of(pt.refuse_registry_schema_change, 1283, "edablo", 15854) == 403)
    check("operator's own table remains ordinary",
          status_of(pt.refuse_registry_schema_change, 2000, "edablo") is None
          and status_of(pt.refuse_registry_row_change, 2000, "edablo") is None)
finally:
    (tm.is_management_tenant, tm.get_tenant, tu.tenant_identity_table_id,
     tc.tenant_app_ids, tc._table_database_id, tc.tenant_identity_table_id) = _orig
    pt._CACHE.clear()

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
