#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_northfield_activity.py -- T2396 S9: what the product pictures
of `demo-rental` need besides the rows.

  1. A technical login (owner and designer, invented address) for screenshots/capture.cjs:
     the settings screens are the owner's. Its password arrives on stdin, never printed.
  2. A change history and comments. Those widgets read what the PANEL recorded, not the
     rows, so the edits go through the panel's own API, signed in as the demo's office,
     yard and mechanic accounts (ROLE_LOGINS.txt of the tenant).

The story must stay true (test_demo_rental_story.py), so an edit is made and taken back:
the history shows both, the row ends as the seed wrote it. No status is touched -- the
automations of the demo listen to those.

The PUBLIC demo (seed_demo_public.py) gets part 2 alone, from its nightly reset
(demo_reset.py calls history()): no technical login there.

Runs on the production host, after seed_demo_northfield.py:

  cd <repo> && set -a && . ./.env && set +a && \\
    PANEL_DATA_DIR=/path/to/edablo-data DEMO_TODAY=2026-12-19 \\
    python3 backend/scripts/seed_demo_northfield_activity.py < <cred file>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import requests  # noqa: E402

from demo_seed_kit import TODAY, ensure_login                   # noqa: E402
from seed_demo_northfield import CFG                            # noqa: E402
from seed_demo_ux_activity import fields, rows, sv              # noqa: E402
from backend import tenant_manager as tm                        # noqa: E402
from backend import tenant_paths as tp                          # noqa: E402
from backend.baserow_admin import _br_j                         # noqa: E402

SHOTS_LOGIN = "claude.nf@example.com"
HOST = os.environ.get("DEMO_RENTAL_HOST", "https://demo-rental.example.com")
OFFICE, YARD, MECH = "Office", "Yard", "Mechanic"

BOOKING_TALK = [
    [(OFFICE, "Called the customer, the date is confirmed."), (YARD, "Ready to go, fuelled and washed.")],
    [(OFFICE, "The customer asks for delivery before 7:00, use the side gate."),
     (YARD, "Noted, the truck is loaded the evening before."), (OFFICE, "Thank you, I told the customer.")],
    [(OFFICE, "The customer asks for two more days. Please check that the machine is free.")],
]
HANDOVER_TALK = [[(YARD, "The bucket is worn, please look at the photos."), (OFFICE, "I will tell the workshop.")]]
SERVICE_TALK = [[(MECH, "The part is ordered, it comes on Monday."), (OFFICE, "The next booking starts on Thursday.")]]


def role_passwords(tenant_id):
    path = os.path.join(tp.tenant_data_root(tenant_id), "ROLE_LOGINS.txt")
    with open(path, encoding="utf-8") as fh:
        return {p[0]: (p[1], p[2]) for p in (line.split() for line in fh) if len(p) == 3}


def sign_in(host, email, password, beta):
    s = requests.Session()
    if beta:
        s.cookies.set("edablo_channel", "beta", domain=host.split("//")[1])
    r = s.post(f"{host}/api/auth/login", timeout=20,
               data={"username": email, "password": password, "remember": "on"})
    if "edablo_session" not in s.cookies and "edablo_session" not in s.cookies:
        raise SystemExit(f"login failed for {email}: http {r.status_code}")
    return s


def main():
    password = sys.stdin.readline().strip()
    if len(password) < 12:
        raise SystemExit("no password (12+ characters) for the technical login on stdin")
    rec = tm.get_tenant(CFG.tenant_id)
    if not rec:
        raise SystemExit(f"{CFG.tenant_id} is not in the registry -- run seed_demo_northfield.py first")
    users_tid, fmap = tm.tenant_users_table(CFG.tenant_id)
    if not ensure_login(CFG.tenant_id, users_tid, fmap, SHOTS_LOGIN, "Anna Lewis", "owner", True, password):
        raise SystemExit("the technical login could not be made")
    del password
    print("technical login ready")
    return history(CFG.tenant_id, HOST)


def history(tenant_id, HOST, beta=True):
    """Comments and there-and-back edits by the demo's office, yard and mechanic. 0 = all taken."""
    rec = tm.get_tenant(tenant_id)
    who = {label: sign_in(HOST, *cred, beta) for label, cred in role_passwords(tenant_id).items()
           if label in (OFFICE, YARD, MECH)}
    T = {t["name"]: t["id"] for t in _br_j(f"/api/database/tables/database/{int(rec['baserow_app_id'])}/")}
    codes = {}

    def count(r):
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        if r.status_code >= 400 and codes[r.status_code] <= 3:
            print(f"  refused {r.status_code}: {r.url.split('?')[0]} {r.text[:200]}")

    def talk(table, row, lines):
        tid = int(T[table])
        have = who[OFFICE].get(f"{HOST}/api/comments", params={"table_id": tid, "row_id": row["id"]},
                               timeout=20).json().get("items") or []
        for label, text in ([] if have else lines):      # re-run safe
            count(who[label].post(f"{HOST}/api/comments", timeout=20, json={
                "table_id": tid, "row_id": int(row["id"]), "body": text}))

    def there_and_back(label, table, row, field, other):
        """The field gets `other` and then its own value again. A row with a history is left alone (re-run safe)."""
        fid = "field_%d" % F[table][field]["id"]
        seen = who[label].get(f"{HOST}/api/audit/record", params={"table_id": int(T[table]), "row_id": row["id"], "limit": 20},
                              timeout=20).json().get("entries") or []
        if any(field in str(e) or fid in str(e) for e in seen):
            return
        now = row.get(field)
        kind = F[table][field]["type"]
        if kind == "link_row":
            now = [x["id"] for x in now or []]
        elif kind == "single_select":
            now = (now or {}).get("id")
        url = f"{HOST}/api/baserow/tables/{T[table]}/data/{row['id']}?widgetId=w_{fid}&recordTableId={T[table]}"
        for value in (other, now):
            count(who[label].patch(url, json={field: value}, timeout=20))

    F = {n: fields(T[n]) for n in ("Bookings", "Equipment", "Customers")}
    day = TODAY.isoformat()
    bookings = rows(T["Bookings"])
    out = [b for b in bookings if sv(b, "Status") == "Out"]
    soon = sorted((b for b in bookings if sv(b, "Status") == "Reserved" and b["From"] >= day), key=lambda b: b["From"])
    office = {e["Full name"]: e["id"] for e in rows(T["Employees"]) if sv(e, "Job") == "Office"}
    billed = [b for b in bookings if sv(b, "Status") == "Invoiced" and b["Invoices"] and b["Handovers"] and b["Deliveries"]]
    for i, b in enumerate(out[:8] + soon[:6] + sorted(billed, key=lambda b: b["id"])[-5:]):
        talk("Bookings", b, BOOKING_TALK[i % len(BOOKING_TALK)])
        mine = {x["id"] for x in b["Adviser"]}
        there_and_back(OFFICE, "Bookings", b, "Adviser", [next(v for v in office.values() if v not in mine)])
        there_and_back(OFFICE, "Bookings", b, "Discount %", "5")
    for e in rows(T["Equipment"])[:8]:
        there_and_back(OFFICE, "Equipment", e, "Daily rate", str(round(float(e["Daily rate"]) * 1.05)))
    for c in rows(T["Customers"])[:8]:
        there_and_back(OFFICE, "Customers", c, "Credit limit", str(round(float(c["Credit limit"]) * 1.5)))
    back = [h for h in rows(T["Handovers"]) if h["Returned on"]]
    for h in sorted(back, key=lambda h: h["Returned on"])[-3:]:
        talk("Handovers", h, HANDOVER_TALK[0])
    for o in [x for x in rows(T["Service orders"]) if sv(x, "Status") not in ("Done", None)][:4]:
        talk("Service orders", o, SERVICE_TALK[0])
    print("http codes:", dict(sorted(codes.items())))
    return 0 if set(codes) <= {200, 201} else 1


if __name__ == "__main__":
    raise SystemExit(main())
