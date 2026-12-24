#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_ux_activity.py -- T2024: fill the History,
Activity and Comments widgets of `demo-ux` the only honest way -- through the
panel's own API, as a logged-in user.

Those three widgets read what the PANEL recorded (panel.audit_log,
panel.comments), not the rows, so seed_demo_ux.py cannot fill them by writing
data. This script logs in as the tenant's technical demo login and makes a
few dozen ordinary edits and comments, each through the same endpoint a click
uses, with the record-widget context the server's per-widget gate asks for
(T1269): `widgetId` = the record widget that shows the field, `recordTableId` =
its table. Edits stay inside the business story (a reservation confirmed, a
machine returned early, a note added); nothing is invented that the data
contradicts.

Runs on the production host (it needs Baserow for the row ids). The password
arrives on stdin and is never printed:

  cd <repo> && set -a && . ./.env && set +a && \\
    PANEL_DATA_DIR=/path/to/edablo-data \\
    python3 backend/scripts/seed_demo_ux_activity.py <login email> < <cred file>
"""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import requests  # noqa: E402

from backend import tenant_manager as tm          # noqa: E402
from backend.baserow_admin import _br_j           # noqa: E402

TENANT = "demo-ux"
HOST = os.environ.get("DEMO_UX_HOST", "https://demo-ux.example.com")
RNG = random.Random(7)

NOTES = [
    "The customer asks for delivery before 7:00, use the side gate.",
    "Confirmed by phone, deposit by bank transfer.",
    "The customer provides a licensed operator.",
    "Check the fuel level on return.",
    "Coming back early, the customer finished ahead of time.",
]
COMMENTS = [
    "Called the customer, the date is confirmed.",
    "Ready to go, fuelled and washed.",
    "Note: the site can only be entered from the south.",
    "The customer asks for two more days. Please check that the machine is free.",
    "Advance invoice sent.",
    "Take photos of the bucket on return, there was a complaint last time.",
]


def fields(tid):
    return {f["name"]: f for f in _br_j(f"/api/database/fields/table/{int(tid)}/")}


def rows(tid):
    out, p = [], 1
    while True:
        r = _br_j(f"/api/database/rows/table/{int(tid)}/?user_field_names=true&size=200&page={p}")
        got = r.get("results") or []
        out += got
        if len(got) < 200:
            return out
        p += 1


def sv(row, name):
    v = row.get(name)
    return (v or {}).get("value") if isinstance(v, dict) else v


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: seed_demo_ux_activity.py <login email>  (password on stdin)")
    login = sys.argv[1]
    password = sys.stdin.readline().strip()
    if not password:
        raise SystemExit("no password on stdin")

    rec = tm.get_tenant(TENANT)
    if not rec:
        raise SystemExit(f"{TENANT} is not in the registry -- run seed_demo_ux.py first")
    app = int(rec["baserow_app_id"])
    T = {t["name"]: t["id"] for t in _br_j(f"/api/database/tables/database/{app}/")}
    t_rez, t_spr, t_wyd = T["Bookings"], T["Equipment"], T["Handovers"]
    f_rez, f_spr = fields(t_rez), fields(t_spr)

    s = requests.Session()
    r = s.post(f"{HOST}/api/auth/login", timeout=20,
               data={"username": login, "password": password, "remember": "on"})
    del password
    if "edablo_session" not in s.cookies and "edablo_session" not in s.cookies:
        raise SystemExit(f"login failed: http {r.status_code}")
    print("login OK")

    def patch(tid, rid, body, widget_id):
        q = f"?widgetId={widget_id}&recordTableId={tid}"
        resp = s.patch(f"{HOST}/api/baserow/tables/{tid}/data/{rid}{q}", json=body, timeout=20)
        return resp.status_code

    def comment(tid, rid, text):
        resp = s.post(f"{HOST}/api/comments", timeout=20,
                      json={"table_id": int(tid), "row_id": int(rid), "body": text})
        return resp.status_code

    status_f = "field_%d" % f_rez["Status"]["id"]
    opt = {o["value"]: o["id"] for o in f_rez["Status"]["select_options"]}
    notes_f = "field_%d" % f_rez["Notes"]["id"]
    codes = {}

    rez = rows(t_rez)
    # 1. stage moves the transition table allows: Rezerwacja -> Potwierdzona
    for row in [x for x in rez if sv(x, "Status") == "Requested"][:8]:
        c = patch(t_rez, row["id"], {status_f: opt["Confirmed"]}, "w_stages")
        codes[c] = codes.get(c, 0) + 1
    # 2. notes on a handful of bookings (the layout's field widget for Uwagi)
    for row in RNG.sample(rez, min(10, len(rez))):
        c = patch(t_rez, row["id"], {notes_f: RNG.choice(NOTES)}, "w_" + notes_f)
        codes[c] = codes.get(c, 0) + 1
    # 3. comments, two or three per record on the busiest bookings -- and a note
    # on the same records, so the cards people open first carry BOTH halves
    for row in [x for x in rez if sv(x, "Status") in ("Handed over", "Confirmed")][:8]:
        have = s.get(f"{HOST}/api/comments", params={"table_id": t_rez, "row_id": row["id"]},
                     timeout=20).json().get("items") or []
        for text in ([] if have else RNG.sample(COMMENTS, RNG.randint(2, 3))):   # re-run safe
            c = comment(t_rez, row["id"], text)
            codes[c] = codes.get(c, 0) + 1
        c = patch(t_rez, row["id"], {notes_f: RNG.choice(NOTES)}, "w_" + notes_f)
        codes[c] = codes.get(c, 0) + 1
    # 4. a price change on the fleet, so equipment cards carry history too
    rate_f = "field_%d" % f_spr["Daily rate [€]"]["id"]
    for row in RNG.sample(rows(t_spr), 6):
        new = round(float(row.get("Daily rate [€]") or 100) * 1.05)
        c = patch(t_spr, row["id"], {rate_f: new}, "w_" + rate_f)
        codes[c] = codes.get(c, 0) + 1
    print("http codes:", dict(sorted(codes.items())))
    print("tables:", t_rez, t_spr, t_wyd)
    return 0 if set(codes) <= {200, 201} else 1


if __name__ == "__main__":
    raise SystemExit(main())
