#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_also_set.py -- T2602: "Also set in linked records".

A button press or a form submit that also changes the records its record links to:
the setting names fields by id, EVERY linked record is checked with the rights of the
person before the first write, one refusal refuses all, and a write that fails after
the form's record exists is reported and not raised. The database is stubbed.

    python3 backend/scripts/test_also_set.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse
    from backend import also_set as A
    from backend import baserow_rows_common as RC, pg, router_baserow as RB
    from backend import row_batch, schema_lookup, tenant_context, validate
    from backend import template_layouts as tl
    from backend.recordlayout_schema import normalize_record_forms, validate_record_forms
except Exception as exc:                                  # pragma: no cover
    skip_import("test_also_set", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


def refused(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code, str(e.detail)
    return None


class _Conn:
    def cursor(self): return None
    def close(self): pass


# hand-overs (10) link to bookings (20) and machines (30)
FIELDS = {10: [(101, "Booking", None), (102, "Machine", None), (103, "Out at", None)],
          20: [(201, "Status", None), (202, "Seen on", None)], 30: [(301, "State", None)]}
LINKS = {101: (20, 1, 2, True), 102: (30, 3, 4, True)}
pg.pg_connect = lambda *a, **k: _Conn()
schema_lookup.field_catalog = lambda cur, tid: FIELDS[int(tid)]
schema_lookup.link_meta = lambda cur, fid: LINKS.get(int(fid))
tenants = []
tenant_context.require_table_in_tenant = lambda tid, ten: tenants.append((int(tid), ten))
gates, deny = [], {}


def gate(name):
    def run(user, *a):
        gates.append((name, a))
        if deny.get(name) in [x for x in a if isinstance(x, int)]:
            raise HTTPException(status_code=403, detail=name)
    return run


RC._require_table_reach = gate("table")
RC._require_rows_in_scope = lambda user, tid, rows: gate("row")(user, *rows)
RC._reject_hidden_write = lambda user, page, widget, tid, titles, **k: gate("field")(user, tid, tuple(titles), k.get("skip_edit_roles"))
validate.validate_write = lambda tid, body, *a, **k: "not a stage move" if deny.get("value") == tid else None
written = []
row_batch.write_rows = lambda tid, rows, user, **k: (written.extend((tid, r, b, k) for r, b in rows) or [{"status": "ok"}] * len(rows), None)

ME = {"tenant_id": 7, "role": "role1", "username": "m"}
ROW = {"Booking": [{"id": 5, "value": "B-5"}], "Machine": [{"id": 8, "value": "M-8"}, {"id": 9, "value": "M-9"}]}
ALSO = {"field_101": {"field_201": "Returned"}, "field_102": {"field_301": "Available"}}

print("== resolve ==")
out = A.resolve(ALSO, 10, ROW, ME)
check("every linked record with its own values, by title", out == [
    {"tableId": "20", "rowId": 5, "values": {"Status": "Returned"}},
    {"tableId": "30", "rowId": 8, "values": {"State": "Available"}},
    {"tableId": "30", "rowId": 9, "values": {"State": "Available"}}], out)
check("nothing is written while resolving", not written)
check("table, row and field gates run for each of the three", [n for n, _ in gates] == ["table", "row", "field"] * 3, gates)
check("the field gate is the one of an ordinary edit, not the exempt one of a form", all(a[-1] is None for n, a in gates if n == "field"))
check("the linked table must belong to the tenant", {(20, 7), (30, 7)} == set(tenants), tenants)
check("a form sends plain ids", [t["rowId"] for t in A.resolve({"field_101": ALSO["field_101"]}, 10, {"Booking": [5, "6"]}, ME)] == [5, 6])
check("no link, no change", A.resolve(ALSO, 10, {}, ME) == [])
got = A.resolve({"field_101": {"field_202": {"mode": "dynamic", "src": "today"}}}, 10, ROW, ME) if (
    setattr(RB, "get_table_record", lambda **k: JSONResponse({"Seen on": None})) is None) else None
check("a date source resolves", len(got[0]["values"]["Seen on"]) == 10, got)

print("== refusals, before the first write ==")
for name, on, code in (("table", 30, 403), ("row", 9, 403), ("field", 30, 403), ("value", 30, 422)):
    deny.clear(); deny[name] = on
    r = refused(lambda: A.resolve(ALSO, 10, ROW, ME))
    check(f"{name}: one refusal refuses the whole press", r and r[0] == code and not written, r)
deny.clear()
for label, also in (("a field that is no link", {"field_103": {"field_201": 1}}), ("a deleted link", {"field_999": {"field_201": 1}}),
                    ("a deleted field there", {"field_101": {"field_999": 1}})):
    r = refused(lambda: A.resolve(also, 10, ROW, ME))
    check(f"{label} is refused and says so", r and r[0] == 422 and "Nothing was changed" in r[1], r)
r = refused(lambda: A.resolve(ALSO, 10, {"Booking": list(range(1, A.CAP + 2))}, ME))
check("more linked records than the limit are refused", r and r[0] == 422, r)

print("== after a submit ==")
made = JSONResponse({"id": 1, "created": True})
check("written, and the answer stays as it was", A.after_submit(made, out, ME) is made and len(written) == 3)
check("with the edit rights of the person", not any(k.get("skip_edit_roles") for *_x, k in written))
row_batch.write_rows = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("gone"))
body = json.loads(A.after_submit(made, out, ME).body)
check("a failure is reported, the record stays created", body == {"id": 1, "created": True, "linkedFailed": True}, body)
check("a refused submit writes nothing", A.after_submit(JSONResponse({}, status_code=422), out, ME).status_code == 422)

print("== the setting ==")
check("absent or empty means off", not any(A.has(c) for c in (None, {}, {"alsoSet": None}, {"alsoSet": {}}, {"alsoSet": {"field_1": {}}})))
check("shape problems are named", A.problems({"x": {"field_1": 1}}, "f") and A.problems([1], "f") and not A.problems(ALSO, "f") and not A.problems(None, "f"))
form = {"forms": [{"formId": "fm_a", "name": "F", "sections": [], "alsoSet": ALSO}]}
cfg = normalize_record_forms(form, 10)
check("a saved form keeps it", cfg["forms"][0]["alsoSet"] == ALSO and not [e for e in validate_record_forms(cfg) if "alsoSet" in e], cfg["forms"][0])
cfg["forms"][0]["alsoSet"] = {"field_101": "Returned"}
check("a wrong shape is refused at save", any("alsoSet" in e for e in validate_record_forms(cfg)))

print("== a locked link that comes from the parent record ==")
from backend import form_parent_link as FP  # noqa: E402

schema_lookup.link_meta_many = lambda cur, fids: {f: LINKS[f] for f in fids if f in LINKS}
_read, A.read = A.read, lambda tid, rid, user: {"Booking": [{"id": 5, "value": "B"}], "Machine": [{"id": 8, "value": "M"}]}
check("the parent's one link to that table", FP.links_of_parent(10, 1, 30, ME) == [{"id": 8}])
check("no link to that table: empty", FP.links_of_parent(10, 1, 99, ME) == [])
LINKS[103] = (30, 5, 6, True)
check("two links to that table: no guess", FP.links_of_parent(10, 1, 30, ME) == [])
del LINKS[103]
A.read = _read

print("== the template notation ==")
opt = [{"id": "back", "label": {x: "Zurück" if x == "de" else "Back" for x in ("en", "pl", "de", "es", "it")}}]
index = {"h": {"b": {"type": "link_row", "to": "r", "name": "B"}, "n": {"type": "text", "name": "N"}},
         "r": {"s": {"type": "single_select", "options": opt, "name": "S"}}}
ids = tl.Ids(index, "de", {"h": 10, "r": 20}, {("h", "b"): 101, ("h", "n"): 103, ("r", "s"): 201})
act = tl.button(ids, "h", {"label": "x", "set": {"n": "a"}, "also": {"b": {"s": "back"}}}, "b1")["action"]
check('"also" becomes the setting, options by their name', act["alsoSet"] == {"field_101": {"field_201": "Zurück"}}, act)
check("a button without it carries nothing", "alsoSet" not in tl.button(ids, "h", {"label": "x", "set": {"n": "a"}}, "b2")["action"])
tl.button(ids, "h", {"label": "x", "set": {"n": "a"}, "also": {"n": {"s": "back"}}}, "b3")
check('"also" through a field that is no link is an error', any("is not a link" in m for m in ids.missing), ids.missing)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
