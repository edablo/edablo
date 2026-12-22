#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_schema_diff.py -- T1069 headless checks.
#
# Two halves. The first is pure logic (statuses, reversibility, the Baserow
# payload) and runs anywhere, CI included. The second needs the live Postgres
# and is SKIPPED, not failed, when it is out of reach -- its job is the
# anti-drift guard that would otherwise only be noticed by a restore quietly
# skipping a field type Baserow grew after this was written.
#   set -a && . /path/to/edablo/.env && set +a && python3 backend/scripts/test_schema_diff.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import schema_restore as sr  # noqa: E402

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


def field(fid=1, name="F", model="textfield", table_id=9, primary=False):
    return {"id": fid, "name": name, "table_id": table_id, "primary": primary,
            "description": None, "model": model,
            "type": sr.FIELD_TYPE_BY_MODEL.get(model, model),
            "known_type": model in sr.FIELD_TYPE_BY_MODEL, "order": 1}


print("\n-- status + reversibility --")
r = sr._diff_row(field(), field(), {}, {}, [], [], partial=False)
check("identical fields are 'same' with no reversibility",
      r["status"] == "same" and r["reversibility"] is None)

r = sr._diff_row(field(name="A"), field(name="B"), {}, {}, [], [], partial=False)
check("a rename is 'renamed' / full", r["status"] == "renamed" and r["reversibility"] == "full")

r = sr._diff_row(field(model="numberfield"), field(model="textfield"), {}, {}, [], [], partial=False)
check("a type change is 'type_changed' / lossy",
      r["status"] == "type_changed" and r["reversibility"] == "lossy")

# Precedence matters: a field can drift on several axes at once, and the row
# must be labelled by the one that decides what a revert costs.
r = sr._diff_row(field(name="A", model="numberfield"), field(name="B", model="textfield"),
                 {"a": 1}, {"b": 2}, [], [], partial=False)
check("type wins over name when both changed",
      r["status"] == "type_changed" and set(r["changes"]) >= {"type", "name"})

opts_a = [{"id": 1, "value": "Open", "color": "blue", "order": 1}]
opts_b = [{"id": 1, "value": "Open", "color": "red", "order": 1}]
r = sr._diff_row(field(model="singleselectfield"), field(model="singleselectfield"),
                 {}, {}, opts_a, opts_b, partial=False)
check("an option colour change is 'options_changed' / full",
      r["status"] == "options_changed" and r["reversibility"] == "full")

# An option Baserow had to recreate reads the same to a human and cannot be
# handed its old id back; keeping the id in the comparison made this row
# permanently unresolvable after a restore.
r = sr._diff_row(field(model="singleselectfield"), field(model="singleselectfield"), {}, {},
                 [{"id": 1, "value": "Open", "color": "blue", "order": 1}],
                 [{"id": 99, "value": "Open", "color": "blue", "order": 1}], partial=False)
check("an option that only changed id is not drift", r["status"] == "same")

r = sr._diff_row(field(model="numberfield"), field(model="numberfield"),
                 {"number_decimal_places": 2}, {"number_decimal_places": 0}, [], [],
                 partial=False)
check("a parameter change is 'settings_changed' / full",
      r["status"] == "settings_changed" and r["reversibility"] == "full")

# A pre-S1 point froze no parameters, so it cannot claim they differ OR match.
r = sr._diff_row(field(model="numberfield"), field(model="numberfield"),
                 {}, {"number_decimal_places": 0}, [], [], partial=True)
check("a partial point reports no parameter drift",
      r["status"] == "same" and r["params_known"] is False)

r = sr._row(field(model="wormholefield"), None, {}, {}, [], [],
            status="deleted", reversibility="new_id")
check("an unknown field type is blocked, not promised",
      r["reversibility"] == "blocked" and "wormhole" in (r["blocked_reason"] or ""))

print("\n-- the Baserow payload --")
row = sr._row(field(name="Amount", model="numberfield"), None,
              {"number_decimal_places": 2, "number_default": None}, {}, [], [],
              status="deleted", reversibility="new_id")
body = sr._payload_for(row, row["point_params"], "number")
check("payload carries name, type and the frozen parameters",
      body["name"] == "Amount" and body["type"] == "number"
      and body["number_decimal_places"] == 2)
check("a null parameter is omitted rather than sent as null",
      "number_default" not in body)

row = sr._row(field(model="singleselectfield"), None, {},
              {}, [{"id": 7, "value": "Open", "color": "blue", "order": 1}], [],
              status="deleted", reversibility="new_id")
body = sr._payload_for(row, {}, "single_select")
check("select options travel with their ids",
      body["select_options"] == [{"id": 7, "value": "Open", "color": "blue"}])

print("\n-- select option remap --")
row = sr._row(field(model="singleselectfield"), field(model="singleselectfield"), {}, {},
              [{"id": 5790, "value": "Done", "color": "green", "order": 1},
               {"id": 5789, "value": "Open", "color": "blue", "order": 0}],
              [], status="options_changed", reversibility="full")
row["point_type"] = "single_select"
after = {"select_options": [{"id": 5789, "value": "Open"}, {"id": 5794, "value": "Done"}]}
check("an option Baserow had to recreate is mapped to its new id",
      sr._option_map(row, after) == {"5790": 5794})
check("an option that kept its id is not remapped",
      "5789" not in sr._option_map(row, after))
row["point_type"] = "text"
check("a non-select field never produces a remap", sr._option_map(row, after) == {})

print("\n-- unfillable types --")
check("junction- and engine-owned types are excluded from the refill",
      {"link_row", "multiple_select", "formula", "lookup"} <= sr._UNFILLABLE_TYPES)
check("a plain column type is fillable", "number" not in sr._UNFILLABLE_TYPES)

print("\n-- live Postgres (anti-drift) --")
try:
    from backend.pg import pg_connect
    conn = pg_connect(_apply_snapshot=False, connect_timeout=5)
except Exception as e:                                  # noqa: BLE001
    print(f"  skip  no database reachable ({str(e).splitlines()[0][:60]})")
    conn = None

if conn is not None:
    try:
        with conn, conn.cursor() as cur:
            subs = set(sr.sm.field_subtype_tables(cur))
            check("field parameter tables are discoverable", len(subs) >= 20)
            check("database_field itself is not one of them",
                  "database_field" not in subs)
            cur.execute(
                "SELECT DISTINCT ct.model FROM database_field f "
                "JOIN django_content_type ct ON ct.id = f.content_type_id")
            models = {r[0] for r in cur.fetchall()} - sr.NON_FIELD_MODELS
            missing = sorted(models - set(sr.FIELD_TYPE_BY_MODEL))
            # The one that matters: a Baserow upgrade adding a field type must
            # break HERE, loudly, rather than in a restore that skips it.
            check("every field type in use maps to a REST type (missing: %s)" % (missing or "none"),
                  not missing)
            check("a schema holding no subtype tables reads as a partial point",
                  sr.sm.field_params_frozen(cur, "information_schema") is False)
    finally:
        conn.close()

# --------------------------------------------------------------------------- #
# The identity table must never enter the diff (T1069 NON-GOALS)
# --------------------------------------------------------------------------- #
# _schema_tables decides what the diff compares and therefore what a restore is
# allowed to change. The tenant's users table is where login and capabilities
# live, resolved BY CANONICAL COLUMN NAME, so a restore trashing a users column
# that postdates the point breaks authentication rather than reverting a field.
# Pure stub: no database, so this runs in CI like the rest of the first half.
print("\n-- the tenant identity table is excluded from the structure diff --")


class _StubCur:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, *a, **kw):
        pass

    def fetchall(self):
        return self._rows


_ROWS = [(938, "Projects"), (937, "__edablo_users"), (1130, "_t1069_s4")]
_orig_apps, _orig_ident = sr.tenant_app_ids, sr.tenant_identity_table_id
try:
    sr.tenant_app_ids = lambda t: [272]
    sr.tenant_identity_table_id = lambda t: 937
    got = sr._schema_tables(_StubCur(_ROWS), "snap_x", "sandbox")
    check("the users table is not in the compared set", 937 not in got)
    check("ordinary tables still are", 938 in got and 1130 in got)

    # A tenant with no registered identity table must not lose a table to a
    # None-vs-int comparison.
    sr.tenant_identity_table_id = lambda t: None
    got = sr._schema_tables(_StubCur(_ROWS), "snap_x", "sandbox")
    check("no registered identity table drops nothing", len(got) == 3)

    # No apps -> empty, never "everything".
    sr.tenant_app_ids = lambda t: []
    check("a tenant with no app compares nothing",
          sr._schema_tables(_StubCur(_ROWS), "snap_x", "sandbox") == {})
finally:
    sr.tenant_app_ids, sr.tenant_identity_table_id = _orig_apps, _orig_ident

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
