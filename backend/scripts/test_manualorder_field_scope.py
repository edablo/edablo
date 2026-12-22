#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_manualorder_field_scope.py -- T2429: PUT /api/manual-orders
# must never delete (or even store) a field that is not a field of the table in
# the URL. Before the fix a designer stored {"fieldId": "field_<any id>"} in the
# draft and the next PUT with "orders": [] DELETED that field with the admin JWT
# -- a field of any table of any tenant.
#
#   a. PUT with a foreign fieldId -> 422, nothing created, nothing deleted,
#      draft untouched;
#   b. a draft that ALREADY carries a foreign id (written before the fix) and a
#      PUT without it -> the foreign field is NOT deleted, the save succeeds;
#   c. own field removed -> deleted exactly once, schema cache invalidated;
#   d. a field of this table that is in LIVE -> not deleted (old guard kept);
#   e. an unknown id that is not yet in this table's config -> 422 (field ids
#      are sequential: an unknown id is someone's future field);
#      an unknown id already in the draft (field deleted by hand) -> accepted;
#   f. foreign linkFieldId -> 422; invalid shape -> 422 BEFORE any create;
#   g. a non-designer -> 403.
#
# No database, no Baserow: _field_owners, _br_j and the tenant check are faked;
# the principal has the real shape capabilities() reads (current["user"]).
#
#   python3 backend/scripts/test_manualorder_field_scope.py
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import router_manualorder as rm  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)


TID = 900
OWN = {"field_9001": (TID, "numberfield"), "field_9002": (TID, "numberfield"),
       "field_9003": (TID, "linkrowfield"), "field_9004": (TID, "longtextfield"),
       "field_9005": (TID, "numberfield")}
PRICE = {"field_9010": (TID, "numberfield"), "field_9011": (TID, "textfield")}   # ordinary fields of THIS table
FOREIGN = {"field_5": (17, "numberfield")}   # a field of another tenant's table
OWNERS = {**OWN, **PRICE, **FOREIGN}

TMP = tempfile.mkdtemp(prefix="t2429_")
CALLS = []                           # Baserow calls, in order
INVALIDATED = []
NEXT_ID = [9100]


def fake_br_j(path, method="GET", body=None, **kw):
    CALLS.append((method, path))
    if method == "POST":
        NEXT_ID[0] += 1
        OWNERS[f"field_{NEXT_ID[0]}"] = (TID, "longtextfield" if (body or {}).get("type") == "long_text" else "numberfield")
        return {"id": NEXT_ID[0]}
    return {}


rm._br_j = fake_br_j
rm._field_owners = lambda fids: {f: OWNERS[f] for f in fids if f in OWNERS}
rm.require_table_in_tenant = lambda tid, tenant: None
rm.invalidate_schema_cache = lambda tid, field_id=None: INVALIDATED.append(tid)
rm.manual_orders_dir = lambda tenant, ns: os.path.join(TMP, tenant, ns)

DESIGNER = {"tenant_id": "demo", "user": {"email": "d@example.test", "designer": True,
                                          "roles": ["role1", "role2"]}}
PLAIN = {"tenant_id": "demo", "user": {"email": "u@example.test", "roles": ["role1"]}}


def write(ns, orders):
    d = os.path.join(TMP, "demo", ns)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, f"{TID}.json"), "w") as f:
        json.dump({"_v": 1, "tableId": TID, "orders": orders}, f)


def read(ns):
    p = os.path.join(TMP, "demo", ns, f"{TID}.json")
    return json.load(open(p)) if os.path.exists(p) else None


def reset(draft=None, live=None):
    CALLS.clear()
    INVALIDATED.clear()
    write("draft", draft or [])
    write("live", live or [])


def put(body, user=DESIGNER):
    try:
        r = rm.put_manual_orders(str(TID), body, user)
        return 200, json.loads(r.body)
    except HTTPException as e:
        return e.status_code, e.detail


def order(fid, oid="mo_a", **kw):
    return {"orderId": oid, "name": "Order", "default": True, "fieldId": fid, **kw}


def deletes():
    return [p for m, p in CALLS if m == "DELETE"]


# a. foreign fieldId is refused outright
reset()
code, det = put({"orders": [order("field_5")]})
check("a. foreign fieldId -> 422", code == 422, (code, det))
check("a. readable error names the field", "field_5" in json.dumps(det), det)
check("a. no Baserow call at all", CALLS == [], CALLS)
check("a. draft untouched", read("draft")["orders"] == [], read("draft"))
# ... and the two-step attack therefore has nothing to delete
code, _ = put({"orders": []})
check("a. follow-up PUT orders=[] deletes nothing", deletes() == [], CALLS)

# b. poisoned draft from before the fix: PUT without the id saves, deletes nothing
reset(draft=[order("field_5")])
code, det = put({"orders": []})
check("b. save without the poisoned id -> 200", code == 200, (code, det))
check("b. foreign field_5 NOT deleted", "/api/database/fields/5/" not in deletes(), CALLS)
# ... and the poisoned entry itself cannot be re-saved
reset(draft=[order("field_5")])
code, det = put({"orders": [order("field_5")]})
check("b. re-saving the poisoned entry -> 422", code == 422, (code, det))

# c. own field removed -> deleted once, cache invalidated
reset(draft=[order("field_9001")])
code, det = put({"orders": []})
check("c. remove own order -> 200", code == 200, (code, det))
check("c. own field deleted once", deletes() == ["/api/database/fields/9001/"], CALLS)
check("c. schema cache invalidated", INVALIDATED == [TID], INVALIDATED)

# d. LIVE still references it -> kept
reset(draft=[order("field_9002")], live=[order("field_9002")])
code, det = put({"orders": []})
check("d. field referenced by LIVE not deleted", code == 200 and deletes() == [], (code, CALLS))

# e. unknown ids
reset()
code, det = put({"orders": [order("field_99999")]})
check("e. unknown id not in config -> 422", code == 422 and CALLS == [], (code, det, CALLS))
reset(draft=[order("field_88888")])
code, det = put({"orders": [order("field_88888")]})
check("e. unknown id already in draft -> 200", code == 200, (code, det))
check("e. and nothing deleted", deletes() == [], CALLS)

# f. foreign linkFieldId; invalid shape refused before any create
reset()
code, det = put({"orders": [order(None, kind="list", linkFieldId="field_5")]})
check("f. foreign linkFieldId -> 422, nothing created", code == 422 and CALLS == [], (code, det, CALLS))
reset()
code, det = put({"orders": [order(None, kind="list")]})   # kind=list without linkFieldId
check("f. invalid shape -> 422 before any create", code == 422 and CALLS == [], (code, det, CALLS))
reset()
code, det = put({"orders": [order(None, kind="list", linkFieldId="field_9003")]})
check("f. own linkFieldId + new order -> 200, one field created",
      code == 200 and [m for m, _ in CALLS] == ["POST"], (code, det, CALLS))

# g. non-designer
reset(draft=[order("field_9001")])
code, det = put({"orders": []}, user=PLAIN)
check("g. non-designer -> 403, nothing deleted", code == 403 and CALLS == [], (code, CALLS))

# h. release review of ef010c64f: an ordinary field of THIS table (Price) may
#    not be claimed -- the claim is what made it deletable.
reset()
code, det = put({"orders": [order("field_9010")]})
check("h. claim own-table number field Price -> 422", code == 422 and CALLS == [], (code, det, CALLS))
check("h. error tells the client to send null", "send fieldId null" in json.dumps(det), det)
reset(draft=[order("field_9011")])                  # pre-fix draft holding a text field
code, det = put({"orders": []})
check("h. poisoned draft with a text field: PUT [] deletes nothing", code == 200 and deletes() == [], (code, CALLS))
reset(draft=[order("field_9010")])                  # pre-fix draft holding a number field of the table
code, det = put({"orders": [order("field_9010")]})
check("h. known number field in a pre-fix draft: re-save keeps it, deletes nothing (none exist on LIVE, point 3)", deletes() == [], CALLS)
reset(draft=[order("field_9011")])
code, det = put({"orders": [order("field_9011")]})
check("h. re-saving a known text field -> 422", code == 422, (code, det))
reset(draft=[order("field_9004", kind="list", linkFieldId="field_9003")])
code, det = put({"orders": []})
check("h. own list carrier (long text) removed -> deleted",
      code == 200 and deletes() == ["/api/database/fields/9004/"], (code, CALLS))
reset(draft=[order("field_9001", kind="list", linkFieldId="field_9003")])
code, det = put({"orders": []})
check("h. kind=list entry pointing at a number field -> not deleted", code == 200 and deletes() == [], (code, CALLS))

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
