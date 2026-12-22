#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_ux.py -- T2024: the `demo-ux` tenant for the
external UX audit (the maintainer 2026-10-24).

WHAT IT IS. The business model of seed_demo_rental (Northfield Rentals,
an invented construction-equipment hire, in English since T2369), plus a layer of pages, fields and data on top, so
that EVERY widget type, every data view and every record widget the panel ships
is on screen at least once -- on rows that look like work, not on lorem ipsum.

WHY A TENANT OF ITS OWN. demo-rental is a sales demo; an
auditor clicks, drags, signs and deletes. A separate tenant (own Baserow
workspace and app) cannot touch the demo and cannot see any client data, and
`demo_reset.py demo-ux` puts it back after each session.

HOW. seed_demo_rental.main(cfg, extend) builds the whole rental tenant under
CFG below and calls `extend(ctx)` after its tables, rows, layouts, forms and pages
exist and BEFORE anything is written; this file is that `extend`. It adds:
  * fields   Equipment.Photo, Equipment.Part of set (self-link -> tree),
             Handovers.Customer signature
  * tables   Deliveries (address with location meta -> map / route),
             Service work (start/end/duration -> timer)
  * rows     ~4x the fleet and bookings, accessories, invoices over three months,
             edge cases (a long client name, an empty client, two double
             bookings, returns past due)
  * pages    Fleet planner, Take a booking, Logistics, Fleet structure,
             Counter, Handovers (details), My day -- and richer existing ones
  * layouts  stages, buttons, tabs, stat, text, history, comments, signature,
             linked master-detail / pivot / scheduler / list
Contact data is fictional by construction (the German range reserved for
fiction, +49 30 23125 ..., VAT DE00000xxxx, *.example / example.com).

History, Activity and Comments read what the PANEL recorded, so this seed cannot
fill them by writing rows; seed_demo_ux_activity.py does that through the panel
API afterwards.

  cd <repo> && set -a && . ./.env && set +a \\
    && PANEL_DATA_DIR=/path/to/edablo-data \\
       DEMO_LOGIN_EMAIL=<technical login> DEMO_LOGIN_PASSWORD=<from a 0600 file, via stdin> \\
       python3 backend/scripts/seed_demo_ux.py
"""

import datetime as _dt
import io
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import seed_demo_rental as W  # noqa: E402
from seed_demo_ux_showcase import add_showcase  # noqa: E402  (T2350)
from seed_demo_ux_fields import add_field_examples  # noqa: E402  (T2369)
from demo_seed_kit import (  # noqa: E402
    DemoTenant, D, ensure_table, fk, SEL, LINK, TEXT, LTEXT,
    DATE, table_fields, batch_rows, page, data_widget, stat_widget,
    cond, filters, wid, vid, RULES_NEUTRAL, TODAY_TOKEN, TODAY,
    record_layout, record_form, RL_DEFAULT_ID,
)
from backend import tenant_paths as tp            # noqa: E402
from backend import recordlayout_schema as rls    # noqa: E402
from backend.atomic_json import write_json_atomic  # noqa: E402
from backend.baserow_admin import _br_j           # noqa: E402

CFG = DemoTenant(
    tenant_id="demo-ux",
    subdomain="demo-ux",
    name="Northfield Rentals",
    # The auditor becomes the owner once her address is known (T2024); until then
    # the tenant is the maintainer's, like every demo.
    owner_email=os.environ.get("DEMO_UX_OWNER_EMAIL", "jan.kowalski@example.com"),
    owner_name=os.environ.get("DEMO_UX_OWNER_NAME", "Kowalski Jan"),
    palette="amber", sidebar_tone="tint",
    demo_login_email=os.environ.get("DEMO_LOGIN_EMAIL", "claude.ux@example.com"),
)

RNG = random.Random(2024)
DATETIME = {"type": "date", "date_include_time": True, "date_format": "EU",
            "date_time_format": "24"}
DURATION = {"type": "duration", "duration_format": "h:mm"}
FILE = {"type": "file"}
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


# ------------------------------------------------------------- helpers -----

def ensure_fields(tid, specs):
    """Add the fields of `specs` [(name, body)] the table does not have yet.
    Returns the fresh name -> id map."""
    have = {f["name"] for f in table_fields(tid)}
    for name, body in specs:
        if name not in have:
            b = {"name": name}
            b.update(body)
            _br_j(f"/api/database/fields/table/{int(tid)}/", "POST", b)
            print(f"  + field {name!r} on table {tid}")
    return {f["name"]: f["id"] for f in table_fields(tid)}


def all_rows(tid):
    out, page_no = [], 1
    while True:
        r = _br_j(f"/api/database/rows/table/{int(tid)}/?user_field_names=true"
                  f"&size=200&page={page_no}")
        got = r.get("results") or []
        out += got
        if len(got) < 200:
            return out
        page_no += 1


def add_missing(tid, primary, items, label):
    """Insert the items whose primary value is not in the table yet; return
    {primary: row id} over the whole table afterwards (idempotent re-runs)."""
    have = {str(r.get(primary) or ""): r["id"] for r in all_rows(tid)}
    new = [it for it in items if str(it[primary]) not in have]
    if new:
        ids = batch_rows(tid, new)
        print(f"  + {len(ids)} rows -> {label!r}")
        for it, rid in zip(new, ids):
            have[str(it[primary])] = rid
    else:
        print(f"  = {label!r}: nothing to add")
    return have


def patch_rows(tid, updates):
    items = [dict(id=rid, **vals) for rid, vals in updates]
    for i in range(0, len(items), 100):
        _br_j(f"/api/database/rows/table/{int(tid)}/batch/?user_field_names=true",
              "PATCH", {"items": items[i:i + 100]})


def link_field_to(tid, target_tid):
    """The ONE link field on `tid` that points at `target_tid` (Baserow names
    reverse links itself, so a name guess is a KeyError waiting in production)."""
    hits = [f for f in table_fields(tid) if f.get("type") == "link_row"
            and int(f.get("link_row_table_id") or 0) == int(target_tid)]
    if len(hits) != 1:
        raise SystemExit(f"expected one link {tid} -> {target_tid}, found {len(hits)}")
    return "field_%d" % hits[0]["id"]


def option_id(tid, field_name, value):
    f = next(x for x in table_fields(tid) if x["name"] == field_name)
    return next(o["id"] for o in f.get("select_options") or [] if o["value"] == value)


def upload_png(name, data):
    return upload_file(name, data, "image/png")


def upload_file(name, data, mime):
    import requests
    from backend.router_baserow import _br_internal_url, BASEROW_TOKEN
    from backend.baserow_client import br_host_headers
    r = requests.post(f"{_br_internal_url()}/api/user-files/upload-file/",
                      headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}"),
                      files={"file": (name, data, mime)}, timeout=60)
    r.raise_for_status()
    return r.json()["name"]


def write_field_meta(tenant_id, tid, fields_meta):
    """Merge `fields_meta` into field_meta/<tid>.json (flat, not namespaced)."""
    path = os.path.join(tp.field_meta_dir(tenant_id), f"{int(tid)}.json")
    cur = {"_v": 1, "tableId": int(tid), "fields": {}}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            cur = json.load(fh)
    cur.setdefault("fields", {})
    for k, v in fields_meta.items():
        cur["fields"].setdefault(k, {}).update(v)
    write_json_atomic(path, cur, ensure_ascii=False, indent=2)


def sv(row, name):
    """A single-select value read with user_field_names comes back as a dict."""
    v = row.get(name)
    return (v or {}).get("value") if isinstance(v, dict) else v


def days_from_today(iso):
    return (_dt.date.fromisoformat(iso) - TODAY).days


def clear_seed_history(tenant_id, app_id):
    """Drop Baserow's own row history (database_rowhistory) of THIS tenant's tables.

    The record History widget merges panel.audit_log with database_rowhistory
    (T1980), and every row the seed writes goes through the Baserow token -- so
    each card opened on a history of identical "Updated via Baserow" entries
    signed with the TOKEN OWNER'S real name (measured 2026-10-24: ten copies of
    one link change on BK-2026-0301, all attributed to the maintainer). That is seed
    plumbing, not the story of the record, and an external auditor should see
    neither. Data rows, tables and the panel's own audit log are left alone.

    Guarded twice: refuses any tenant but demo-ux, its public twin demo-public
    (T2386) and the rental demo demo-rental (T2396), and takes the table ids from the tenant's own Baserow app, never from
    an argument."""
    if tenant_id not in ("demo-ux", "demo-public", "demo-rental"):   # T2396: the rental demo
        raise SystemExit(f"clear_seed_history refuses tenant {tenant_id!r}")
    from backend.pg import pg_connect
    tids = [int(t["id"]) for t in _br_j(f"/api/database/tables/database/{int(app_id)}/")]
    if not tids:
        return
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM database_rowhistory WHERE table_id = ANY(%s)", (tids,))
            print(f"  -> seed row history cleared: {cur.rowcount} entries on {len(tids)} tables")
    finally:
        conn.close()


def dt(off_days, hh, mm=0):
    return f"{D(off_days)}T{hh:02d}:{mm:02d}:00Z"


# ------------------------------------------------------------- pictures ----
# Drawn here rather than fetched: no licence to check, no network the
# production host may not have, and the same picture every run.

CAT_COLOR = {"Earthmoving": (146, 98, 57), "Lifts": (234, 132, 37),
             "Compactors": (214, 170, 31), "Scaffolding": (59, 113, 196),
             "Tools": (52, 150, 92), "Site power": (196, 62, 62)}


def _font(path, size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


# T2369: generated photographs (no real maker, no people, no lettering), one per KIND
# of machine; the key is the start of the machine's name. A name without a picture
# falls back to the drawing below.
PHOTO_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "demo_images")
PHOTOS = (
    ("Mini excavator", "mini-excavator"), ("Crawler excavator", "crawler-excavator"),
    ("Skid steer loader", "skid-steer"), ("Backhoe loader", "backhoe-loader"),
    ("Site dumper", "site-dumper"), ("Wheel loader", "wheel-loader"),
    ("Scissor lift", "scissor-lift"), ("Boom lift", "boom-lift"),
    ("Articulated boom lift", "boom-lift"), ("Telescopic handler", "telehandler"),
    ("Plate compactor", "plate-compactor"), ("Reversible compactor", "plate-compactor"),
    ("Vibratory roller", "roller"), ("Facade scaffolding", "scaffolding"),
    ("Frame scaffolding", "scaffolding"), ("Mobile tower", "mobile-tower"),
    ("Aluminium tower", "mobile-tower"), ("Generator", "generator"),
    ("Light tower", "light-tower"), ("Demolition hammer", "demolition-hammer"),
    ("Concrete saw", "concrete-saw"), ("Compressor", "compressor"),
    ("Truck-mounted lift", "truck-lift"), ("Spider lift", "spider-lift"),
    ("Mast lift", "mast-lift"), ("Diamond core drill", "core-drill"),
    ("Concrete grinder", "concrete-grinder"), ("Laser level", "laser-level"),
    ("Oil heater", "oil-heater"), ("Tamping rammer", "rammer"),
    ("Site dehumidifier", "dehumidifier"),
)


def machine_photo(name):
    """(bytes, extension, mime) of the photograph for a machine, or None."""
    hit = next((f for start, f in PHOTOS if name.startswith(start)), None)
    path = os.path.join(PHOTO_DIR, f"{hit}.jpg")
    if not hit or not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        return fh.read(), "jpg", "image/jpeg"


def machine_png(number, name, category, maker):
    from PIL import Image, ImageDraw
    w, h = 640, 420
    base = CAT_COLOR.get(category, (90, 90, 90))
    img = Image.new("RGB", (w, h), base)
    d = ImageDraw.Draw(img)
    for i in range(0, w + h, 36):                       # hazard stripes
        d.line([(i, h), (i - 140, h - 140)], fill=tuple(min(255, c + 28) for c in base), width=14)
    d.rounded_rectangle([40, 40, w - 40, h - 150], radius=24, fill=(250, 250, 248))
    # a simple machine silhouette: body, cab, wheels
    d.rounded_rectangle([110, 120, 400, 210], radius=14, fill=base)
    d.rectangle([300, 80, 380, 130], fill=tuple(max(0, c - 40) for c in base))
    for cx in (160, 350):
        d.ellipse([cx - 34, 190, cx + 34, 258 - 4], fill=(40, 40, 40))
    d.line([(400, 150), (520, 100), (560, 170)], fill=(60, 60, 60), width=12)
    d.text((60, h - 135), number, font=_font(FONT_B, 34), fill=(255, 255, 255))
    d.text((60, h - 90), name[:34], font=_font(FONT_B, 26), fill=(255, 255, 255))
    d.text((60, h - 52), f"{maker} · {category}", font=_font(FONT_R, 20), fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def logo_png():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (720, 240), (255, 251, 235))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([30, 40, 190, 200], radius=30, fill=(217, 119, 6))
    d.polygon([(70, 160), (110, 80), (150, 160)], fill=(255, 255, 255))
    d.text((220, 62), "Northfield", font=_font(FONT_B, 72), fill=(120, 53, 15))
    d.text((224, 150), "Construction equipment rental", font=_font(FONT_R, 26), fill=(146, 64, 14))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def signature_png(seed):
    from PIL import Image, ImageDraw
    rng = random.Random(seed)
    img = Image.new("RGBA", (600, 200), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    pts, x = [], 40
    while x < 540:
        y = 110 + 45 * math.sin(x / rng.uniform(18, 34)) + rng.uniform(-18, 18)
        pts.append((x, y))
        x += rng.uniform(5, 11)
    d.line(pts, fill=(20, 40, 120, 255), width=4, joint="curve")
    d.line([(60, 160), (520, 150)], fill=(20, 40, 120, 255), width=3)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- data -----

EXTRA_FLEET = [
    # (nr, name, category, maker, model, year, rate, deposit, value, udt, branch)
    ("EM-004", "Mini excavator 1.0 t", "Earthmoving", "Terrano", "T10", 2023, 340, 2500, 120000, False, "North yard"),
    ("EM-005", "Crawler excavator 5 t", "Earthmoving", "Terrano", "T50", 2022, 890, 6000, 390000, False, "North yard"),
    ("EM-006", "Backhoe loader", "Earthmoving", "Hillmark", "H80", 2020, 980, 6000, 420000, False, "South yard"),
    ("EM-007", "Site dumper 3 t", "Earthmoving", "Groundline", "D30", 2021, 560, 4000, 160000, False, "North yard"),
    ("EM-008", "Wheel loader", "Earthmoving", "Hillmark", "H75", 2023, 610, 4000, 210000, False, "South yard"),
    ("LF-004", "Scissor lift 12 m", "Lifts", "Liftwell", "S12", 2022, 450, 3000, 140000, True, "North yard"),
    ("LF-005", "Articulated boom lift 20 m", "Lifts", "Upreach", "A20", 2020, 980, 6000, 520000, True, "North yard"),
    ("LF-006", "Truck-mounted lift 18 m", "Lifts", "Upreach", "V18", 2019, 1150, 6000, 480000, True, "South yard"),
    ("LF-007", "Telescopic handler 14 m", "Lifts", "Upreach", "R14", 2021, 1050, 6000, 460000, True, "North yard"),
    ("LF-008", "Spider lift 17 m", "Lifts", "Liftwell", "C17", 2022, 870, 5000, 330000, True, "South yard"),
    ("CP-003", "Reversible compactor 500 kg", "Compactors", "Groundline", "P500", 2021, 260, 1500, 48000, False, "North yard"),
    ("CP-004", "Vibratory roller 1.5 t", "Compactors", "Groundline", "V15", 2020, 450, 3000, 115000, False, "South yard"),
    ("CP-005", "Plate compactor 160 kg", "Compactors", "Groundline", "P160", 2023, 150, 800, 23000, False, "North yard"),
    ("SC-002", "Frame scaffolding 200 m²", "Scaffolding", "Scaffold One", "F200", 2021, 160, 3000, 64000, False, "North yard"),
    ("SC-003", "Mobile tower 8 m", "Scaffolding", "Scaffold One", "M8R", 2022, 120, 1500, 18500, False, "North yard"),
    ("SC-004", "Aluminium tower 6 m", "Scaffolding", "Scaffold One", "A6", 2023, 90, 1000, 12000, False, "South yard"),
    ("TL-002", "Concrete saw 350 mm", "Tools", "Stonebit", "C350", 2022, 160, 900, 6800, False, "North yard"),
    ("TL-003", "Diamond core drill", "Tools", "Stonebit", "D250", 2021, 210, 1500, 21000, False, "North yard"),
    ("TL-004", "Concrete grinder", "Tools", "Stonebit", "G450", 2020, 280, 2000, 38000, False, "South yard"),
    ("TL-005", "Laser level", "Tools", "Stonebit", "L680", 2023, 120, 1500, 9600, False, "North yard"),
    ("TL-006", "Oil heater 30 kW", "Tools", "Voltara", "H30K", 2022, 95, 800, 5200, False, "South yard"),
    ("PW-003", "Generator 60 kVA", "Site power", "Voltara", "G60", 2020, 520, 4000, 115000, False, "North yard"),
    ("PW-004", "Compressor 5 m³/min", "Site power", "Voltara", "A50", 2019, 330, 2500, 86000, False, "North yard"),
    ("PW-005", "Light tower", "Site power", "Voltara", "L9", 2022, 210, 1500, 52000, False, "South yard"),
    ("PW-006", 'Trash pump 3"', "Site power", "Voltara", "W30", 2023, 90, 600, 7200, False, "North yard"),
]

# children for the TREE: (nr, name, maker, parent nr) -- three levels deep on EM-002
ACCESSORIES = [
    ("EM-001-L1", "Digging bucket 30 cm", "Terrano", "EM-001"),
    ("EM-001-L2", "Ditching bucket 80 cm", "Terrano", "EM-001"),
    ("EM-002-M1", "Hydraulic breaker 250 kg", "Voltara", "EM-002"),
    ("EM-002-M1-D1", "Flat chisel", "Voltara", "EM-002-M1"),
    ("EM-002-M1-D2", "Pointed chisel", "Voltara", "EM-002-M1"),
    ("EM-002-W1", "Earth auger", "Hillmark", "EM-002"),
    ("PW-003-K1", "Extension lead 25 m, 32 A", "Voltara", "PW-003"),
    ("PW-003-R1", "Site power board", "Voltara", "PW-003"),
    ("SC-002-P1", "Steel decks (set)", "Scaffold One", "SC-002"),
    ("SC-002-S1", "Safety net 50 m²", "Scaffold One", "SC-002"),
]

EXTRA_CLIENTS = [
    ("Riverside Construction and Assembly Company, Investments and Property Development Division, Limited Partnership",
     "Construction company", "Grace Wellington-Sheppard", "Berlin", 150000, "Active"),
    ("Smith Electrical", "Installer", "Richard Smith", "Ludwigsfelde", 25000, "Active"),
    ("Lakeside Council", "Public sector", "Agatha Powell", "Erkner", 90000, "Active"),
    ("Topline Roofing", "Installer", "Luke Squires", "Hennigsdorf", 18000, "Active"),
    ("Cherry Paving", "Construction company", "Adam Cherry", "Königs Wusterhausen", 22000, "Active"),
    ("Agnes Owen", "Private person", "Agnes Owen", "Berlin", 3000, "Active"),
    ("Southern Roads and Bridges", "Construction company", "Henry Barrier", "Potsdam", 200000, "Active"),
    ("Warmhome Heating", "Installer", "Cameron White", "Strausberg", 15000, "Blocked"),
    ("Tom Field", "Private person", "", "", 0, "Active"),   # the empty one, on purpose
    ("Green Terrace Homes", "Construction company", "Monica Reeve", "Berlin", 60000, "Active"),
]

DEPOT = {"address": "Gartenfelder Strasse 29, 13599 Berlin", "lat": 52.5466, "lng": 13.2389, "src": "coords"}
SITES = [
    ("Alexanderplatz 1, 10178 Berlin", 52.5219, 13.4132),
    ("Tempelhofer Damm 1, 12101 Berlin", 52.4840, 13.3860),
    ("Potsdamer Platz 1, 10785 Berlin", 52.5096, 13.3759),
    ("Frankfurter Allee 100, 10247 Berlin", 52.5139, 13.4750),
    ("Müllerstrasse 100, 13349 Berlin", 52.5495, 13.3530),
    ("Carl-Schurz-Strasse 2, 13597 Berlin", 52.5350, 13.1990),
    ("Schlossstrasse 80, 12165 Berlin", 52.4610, 13.3230),
    ("Breite Strasse 24, 13187 Berlin", 52.5680, 13.4060),
    ("Bahnhofstrasse 20, 12555 Berlin", 52.4560, 13.5760),
    ("Karl-Marx-Strasse 80, 12043 Berlin", 52.4790, 13.4390),
]


def fake_phone(i):
    return "+49 30 23125 %03d" % i


def fake_nip(i):
    return "DE00000%04d" % i


# ------------------------------------------------------------- card parts --

def cells(*field_ids):
    """Card cells as the renderer reads them: objects, not bare ids (T2350: every
    list card of this tenant showed its title alone)."""
    return [{"fieldId": f} for f in field_ids]


def linked_widget(field_id, child_tid, vtype, view_id, tc, title):
    return {"type": "linked", "config": {
        "fieldId": field_id, "title": title, "size": "default", "titleMode": "visible",
        "descriptionMode": "off", "defaultViewType": vtype, "displayMode": view_id,
        "envelope": {"_v": 2, "type": "data",
                     "shared": {"databaseId": "baserow", "tableId": int(child_tid),
                                "developerFilter": filters(), "permissions": {}},
                     "views": [{"viewId": view_id, "name": title, "type": vtype, "userFilter": {},
                                "visibleFields": [], "sort": [], "group": [], "typeConfig": tc}],
                     "viewAccess": {"enabledTypes": [vtype], "defaultViewId": view_id,
                                    "allowUserSwitch": False}}}}


def card_section(sid, title, widget_id, height, widget):
    """One record-layout section holding one full-width widget."""
    return {"id": sid, "header": {"visible": bool(title), "title": title, "frameStyle": "none",
                                  "bgColor": "none", "buttons": [], "print": True},
            "body": {"kind": "composer", "grid": [{"i": widget_id, "x": 0, "y": 0, "w": 24, "h": height}],
                     "widgets": {widget_id: widget}}}


# ------------------------------------------------------------- extension ---

def extend(ctx):
    T, F, ROWS = ctx["T"], ctx["F"], ctx["ROWS"]
    PG, PAGES, SECTIONS = ctx["PG"], ctx["PAGES"], ctx["SECTIONS"]
    LAYOUTS, FORMS = ctx["LAYOUTS"], ctx["FORMS"]
    app_id, tenant = ctx["app_id"], ctx["cfg"].tenant_id
    t_pra, t_kli, t_spr, t_rez = T["pra"], T["kli"], T["spr"], T["rez"]
    t_wyd, t_usz, t_fak = T["wyd"], T["usz"], T["fak"]

    print("T2024 extension: schema")
    # into F as well: add_showcase reads it, and on fresh tables its map lacks these fields (T2369)
    f_spr = F["spr"] = ensure_fields(t_spr, [("Photo", FILE), ("Part of set", LINK(t_spr))])
    f_wyd = F["wyd"] = ensure_fields(t_wyd, [("Customer signature", FILE)])
    by = {t["name"]: t["id"] for t in _br_j(f"/api/database/tables/database/{app_id}/")}
    t_dos, f_dos, _ = ensure_table(app_id, by, "Deliveries", "Delivery no.", [
        ("Booking", LINK(t_rez)), ("Site address", LTEXT), ("Date", DATE),
        ("Time", TEXT), ("Driver", LINK(t_pra)),
        ("Status", SEL(("Planned", "blue"), ("On the way", "orange"), ("Delivered", "green")))])
    t_pse, f_pse, _ = ensure_table(app_id, by, "Service work", "Job no.", [
        ("Report", LINK(t_usz)), ("Mechanic", LINK(t_pra)),
        ("Start", DATETIME), ("End", DATETIME), ("Duration", DURATION), ("Note", TEXT),
        ("Kind", SEL(("Diagnosis", "blue"), ("Repair", "orange"), ("Test", "green")))])
    f_rez, f_kli, f_pra, f_usz, f_fak = F["rez"], F["kli"], F["pra"], F["usz"], F["fak"]

    print("T2024 extension: fictional contact data")
    pra_rows, kli_rows = all_rows(t_pra), all_rows(t_kli)
    patch_rows(t_pra, [(r["id"], {"Phone": fake_phone(100 + i)}) for i, r in enumerate(pra_rows)])

    print("T2024 extension: rows")
    kli = add_missing(t_kli, "Name", [
        {"Name": n, "Type": typ, "Contact person": who, "City": city,
         "Credit limit [€]": lim, "Status": st,
         "Email": ("" if not who else "contact%02d@customer.example" % i)}
        for i, (n, typ, who, city, lim, st) in enumerate(EXTRA_CLIENTS)], "Customers")
    kli_rows = all_rows(t_kli)
    patch_rows(t_kli, [(r["id"], {"Phone": (fake_phone(200 + i) if r.get("Contact person") else ""),
                                  "VAT number": (fake_nip(i + 1) if sv(r, "Type") != "Private person" else "")})
                       for i, r in enumerate(kli_rows)])

    fleet_items = []
    for nr, name, cat, maker, model, year, rate, dep, val, udt, branch in EXTRA_FLEET:
        it = {"Inventory number": nr, "Name": name, "Category": cat, "Maker": maker,
              "Model": model, "Year built": year, "Daily rate [€]": rate,
              "Deposit [€]": dep, "Replacement value [€]": val, "Needs inspection": udt,
              "Yard": branch, "State": "Available"}
        if udt:
            it["Inspection valid until"] = D(RNG.choice([-3, 15, 33, 70, 120, 200]))
        fleet_items.append(it)
    spr = add_missing(t_spr, "Inventory number", fleet_items, "Equipment")
    spr = add_missing(t_spr, "Inventory number", [
        {"Inventory number": nr, "Name": name, "Category": "Tools", "Maker": maker,
         "Daily rate [€]": 40, "Deposit [€]": 200, "Yard": "North yard", "State": "Available"}
        for nr, name, maker, _p in ACCESSORIES], "Equipment (attachments)")
    patch_rows(t_spr, [(spr[nr], {"Part of set": [spr[parent]]}) for nr, _n, _m, parent in ACCESSORIES])

    # bookings: a run per machine from two months back to six weeks ahead
    kli_names = [r["Name"] for r in kli_rows if sv(r, "Status") == "Active"]
    advisers = [r["id"] for r in pra_rows if sv(r, "Job") in ("Adviser", "Manager")]
    fleet_rows = {r["Inventory number"]: r for r in all_rows(t_spr)}
    rate_of = {nr: float(r.get("Daily rate [€]") or 100) for nr, r in fleet_rows.items()}
    # runs only on the machines THIS file adds: the original twelve already carry
    # demo-rental's hand-written bookings around today, and a generated run on
    # top of them would turn every one into a double booking
    main_fleet = [e[0] for e in EXTRA_FLEET]
    bookings, n = [], 401
    for nr in sorted(main_fleet):
        day = -62 + RNG.randint(0, 6)
        while day < 45:
            length = RNG.choice([2, 3, 4, 5, 7, 7, 10, 14])
            start, end = day, day + length
            if end < 0:
                status = RNG.choice(["Returned"] * 7 + ["Cancelled"])
            elif start <= 0:
                status = "Handed over"
            else:
                status = RNG.choice(["Confirmed", "Confirmed", "Requested"])
            rate = rate_of[nr]
            bookings.append({
                "Number": "BK-2026-%04d" % n, "Customer": [kli[RNG.choice(kli_names)]],
                "Equipment": [spr[nr]], "From": D(start), "To": D(end), "Status": status,
                "Daily rate [€]": rate, "Days": length, "Value [€]": rate * length,
                "Transport": RNG.choice(["Customer collects", "Delivery", "Delivery and pickup"]),
                "Adviser": [RNG.choice(advisers)]})
            n += 1
            day = end + RNG.randint(2, 12)
    # two deliberate double bookings -- the failure the timeline exists to show
    for nr, s, e in (("LF-004", 2, 6), ("EM-005", -1, 3)):
        bookings.append({"Number": "BK-2026-%04d" % n, "Customer": [kli[kli_names[0]]],
                         "Equipment": [spr[nr]], "From": D(s), "To": D(e), "Status": "Confirmed",
                         "Daily rate [€]": rate_of[nr], "Days": e - s,
                         "Value [€]": rate_of[nr] * (e - s), "Transport": "Delivery",
                         "Adviser": [advisers[0]],
                         "Notes": "CONFLICT: overlaps another booking of this machine."})
        n += 1
    rez = add_missing(t_rez, "Number", bookings, "Bookings")
    out_now = {b["Equipment"][0] for b in bookings if b["Status"] == "Handed over"}
    patch_rows(t_spr, [(rid, {"State": "Rented"}) for rid in out_now])

    # issues/returns for every booking that left the yard
    wz, wn = [], 501
    keepers = [r["id"] for r in pra_rows if sv(r, "Job") in ("Yard keeper", "Mechanic")]
    for b in bookings:
        if b["Status"] not in ("Handed over", "Returned"):
            continue
        it = {"Document": "HO-2026-%04d" % wn, "Booking": [rez[b["Number"]]],
              "Equipment": b["Equipment"], "Customer": b["Customer"], "Handed over on": b["From"],
              "Return due": b["To"], "Handed over by": [RNG.choice(keepers)],
              "Hours at handover": round(RNG.uniform(100, 4000), 1)}
        if b["Status"] == "Returned":
            it["Returned on"] = b["To"]
            it["Hours at return"] = it["Hours at handover"] + RNG.randint(4, 60)
            it["Condition on return"] = RNG.choice(["No remarks"] * 6 + ["Minor damage"])
        wz.append(it)
        wn += 1
    wyd = add_missing(t_wyd, "Document", wz, "Handovers")

    # invoices for returned bookings -> three months of history for pivot/chart
    fv, fn = [], 801
    for b in bookings:
        if b["Status"] != "Returned":
            continue
        end_off = days_from_today(b["To"])
        due = end_off + 15
        status = "Paid" if due < -5 and RNG.random() < 0.85 else ("Overdue" if due < 0 else "Issued")
        netto = round(b["Value [€]"], 2)
        fv.append({"Number": "INV/2026/%04d" % fn, "Customer": b["Customer"], "Booking": [rez[b["Number"]]],
                   "Issued on": D(end_off + 1), "Payment due": D(due),
                   "Net [€]": netto, "Gross [€]": round(netto * 1.19, 2), "Status": status})
        fn += 1
    add_missing(t_fak, "Number", fv, "Invoices")

    # deliveries: today and the next days, on bookings that ship
    pra_by_name = {r["Full name"]: r["id"] for r in pra_rows}
    ship = [b for b in bookings if b["Transport"] != "Customer collects"
            and -1 <= days_from_today(b["From"]) <= 6][:len(SITES)]
    dos_items = []
    for i, (b, (addr, lat, lng)) in enumerate(zip(ship, SITES)):
        off = days_from_today(b["From"])
        dos_items.append({
            "Delivery no.": "DL-2026-%04d" % (901 + i), "Booking": [rez[b["Number"]]],
            "Site address": json.dumps({"address": addr, "lat": lat, "lng": lng, "src": "map"},
                                       ensure_ascii=False),
            "Date": D(max(off, 0)), "Time": "%02d:00" % (7 + i),
            "Driver": [pra_by_name.get("Paul Harris") or keepers[0]],
            "Status": "Delivered" if off < 0 else ("On the way" if off == 0 and i < 2 else "Planned")})
    add_missing(t_dos, "Delivery no.", dos_items, "Deliveries")

    # service work for the timer
    usz_rows = all_rows(t_usz)
    techs = [r["id"] for r in pra_rows if sv(r, "Job") == "Mechanic"] or keepers
    pse_items, pn = [], 1
    for u in usz_rows:
        if sv(u, "Status") == "New":
            continue
        for k, kind in enumerate(("Diagnosis", "Repair", "Test")):
            off = -RNG.randint(1, 20)
            h0 = 7 + 3 * k
            mins = RNG.choice([35, 50, 80, 120, 150])
            pse_items.append({"Job no.": "WK-%03d %s" % (pn, kind.lower()), "Report": [u["id"]],
                              "Mechanic": [RNG.choice(techs)], "Kind": kind,
                              "Start": dt(off, h0), "End": dt(off, h0 + mins // 60, mins % 60),
                              "Duration": mins * 60, "Note": f"{kind}: {u.get('Report')}"})
            pn += 1
    # two stretches TODAY, so the timer's "today" list is not empty on the day of a session
    open_usz = [u for u in usz_rows if sv(u, "Status") == "In repair"] or usz_rows
    for i, (h0, mins, kind) in enumerate(((7, 45, "Diagnosis"), (9, 70, "Repair"))):
        pse_items.append({"Job no.": "WK-T%02d %s (today)" % (i + 1, kind.lower()),
                          "Report": [open_usz[0]["id"]], "Mechanic": [techs[0]], "Kind": kind,
                          "Start": dt(0, h0), "End": dt(0, h0 + mins // 60, mins % 60),
                          "Duration": mins * 60, "Note": f"{kind}: {open_usz[0].get('Report')}"})
    pse = add_missing(t_pse, "Job no.", pse_items, "Service work")
    # the manager also does diagnostics: gives "My day" (Thomas Reed) both halves
    boss = next((r["id"] for r in pra_rows if sv(r, "Job") == "Manager"), None)
    if boss:
        patch_rows(t_pse, [(rid, {"Mechanic": [boss]}) for name, rid in sorted(pse.items())
                           if "diagnosis" in name])

    print("T2024 extension: pictures")
    for nr, r in fleet_rows.items():
        if r.get("Photo"):
            continue
        shown = r.get("Name") or nr
        data, ext, mime = machine_photo(shown) or (
            machine_png(nr, shown, sv(r, "Category") or "", r.get("Maker") or ""), "png", "image/png")
        name = upload_file(f"{nr}.{ext}", data, mime)
        _br_j(f"/api/database/rows/table/{t_spr}/{r['id']}/?user_field_names=true", "PATCH",
              {"Photo": [{"name": name}]})
    signed = 0
    for r in all_rows(t_wyd):
        if signed >= 8:
            break
        if r.get("Customer signature") or not r.get("Returned on"):
            continue
        name = upload_png(f"signature-{r['Document']}.png", signature_png(r['Document']))
        _br_j(f"/api/database/rows/table/{t_wyd}/{r['id']}/?user_field_names=true", "PATCH",
              {"Customer signature": [{"name": name}]})
        signed += 1
    logo_name = upload_png("northfield-logo.png", logo_png())

    print("T2024 extension: row history")
    clear_seed_history(tenant, app_id)

    print("T2024 extension: field meta")
    write_field_meta(tenant, t_dos, {fk(f_dos, "Site address"): {"location": True}})
    transitions = [
        {"role": "*", "from": "Requested", "to": "Confirmed"},
        {"role": "*", "from": "Confirmed", "to": "Handed over"},
        {"role": "*", "from": "Handed over", "to": "Returned"},
        {"role": "*", "from": "Requested", "to": "Cancelled"},
        {"role": "*", "from": "Confirmed", "to": "Cancelled"},
    ]
    write_field_meta(tenant, t_rez, {fk(f_rez, "Status"): {"transitions": transitions}})

    # ---------------------------------------------------- record layouts ---
    print("T2024 extension: record layouts")
    rl_pse = record_layout(t_pse, f_pse, [
        ("Job no.", [("Job no.", 12), ("Kind", 6), ("Mechanic", 6),
                   ("Report", 12), ("Duration", 12), ("Start", 12), ("End", 12)]),
        ("Note", [("Note", 24)])])
    rl_dos = record_layout(t_dos, f_dos, [
        ("Delivery no.", [("Delivery no.", 8), ("Status", 8), ("Driver", 8),
                     ("Booking", 12), ("Date", 6), ("Time", 6),
                     ("Site address", 24, 12)])])
    LAYOUTS[t_pse], LAYOUTS[t_dos] = rl_pse, rl_dos

    rez_to_fak = link_field_to(t_rez, t_fak)
    rez_to_wyd = link_field_to(t_rez, t_wyd)
    rez_to_dos = link_field_to(t_rez, t_dos)
    buttons = [
        {"id": "b_confirm", "label": "Confirm", "action": {"kind": "setValues", "values": {
            fk(f_rez, "Status"): "Confirmed"}},
         "confirm": {"required": False, "message": ""}},
        {"id": "b_issue", "label": "Hand over", "action": {"kind": "setValues", "values": {
            fk(f_rez, "Status"): "Handed over"}},
         "confirm": {"required": True, "message": "Hand the equipment over to the customer?"}},
        {"id": "b_return", "label": "Take back", "action": {"kind": "setValues", "values": {
            fk(f_rez, "Status"): "Returned"}},
         "confirm": {"required": True, "message": "Confirm that the equipment is back?"}},
        {"id": "b_cancel", "label": "Cancel booking", "action": {"kind": "setValues", "values": {
            fk(f_rez, "Status"): "Cancelled"}},
         "confirm": {"required": True, "message": "Cancel this booking?"}},
    ]

    def sec(sid, title, grid, widgets):
        return {"id": sid, "header": {"visible": bool(title), "title": title, "frameStyle": "none",
                                      "bgColor": "none", "buttons": [], "print": True},
                "body": {"kind": "composer", "grid": grid, "widgets": widgets}}

    env = LAYOUTS[t_rez]
    lay = next(x for x in env["layouts"] if x.get("default"))
    lay["sections"] = [
        sec("sec_rez_flow", "", [
            {"i": "w_stages", "x": 0, "y": 0, "w": 24, "h": 6},
            {"i": "w_buttons", "x": 0, "y": 6, "w": 24, "h": 4}], {
            "w_stages": {"type": "stages", "config": {"fieldId": fk(f_rez, "Status"),
                                                      "transitions": transitions}},
            "w_buttons": {"type": "buttons", "config": {"buttons": buttons}}}),
        # a record layout has no section_header BODY widget: the validator absorbs
        # it into the section's own header, so the heading is the section title
        sec("sec_rez_summary", "Summary", [
            {"i": "w_txt", "x": 0, "y": 0, "w": 16, "h": 6},
            {"i": "w_stat_fv", "x": 16, "y": 0, "w": 8, "h": 6}], {
            "w_txt": {"type": "text", "config": {"title": "", "titleMode": "hidden",
                      "description": "Booking **{{%s}}** for {{%s}}: {{%s}} from {{%s}} to {{%s}} "
                                     "({{%s}} days)." % (fk(f_rez, "Number"), fk(f_rez, "Customer"),
                                                        fk(f_rez, "Equipment"), fk(f_rez, "From"),
                                                        fk(f_rez, "To"), fk(f_rez, "Days"))}},
            "w_stat_fv": {"type": "stat", "config": {"fieldId": rez_to_fak, "stat": {
                "title": "Invoiced (gross)", "aggregation": "sum",
                "field": fk(f_fak, "Gross [€]"), "textSize": "lg", "align": "center",
                "titleMode": "visible", "onClick": {"action": "list"}}}}}),
    ] + lay["sections"] + [
        sec("sec_rez_related", "Related documents", [
            {"i": "w_tabs", "x": 0, "y": 0, "w": 24, "h": 14}], {
            "w_tabs": {"type": "tabs", "config": {"tabs": [
                {"tabId": "t_wyd", "fieldId": rez_to_wyd, "label": "Handovers",
                 "display": "table", "visibleFields": []},
                {"tabId": "t_fak", "fieldId": rez_to_fak, "label": "Invoices",
                 "display": "table", "visibleFields": []},
                {"tabId": "t_dos", "fieldId": rez_to_dos, "label": "Deliveries",
                 "display": "table", "visibleFields": []}]}}}),
        sec("sec_rez_log", "History and comments", [
            {"i": "w_hist", "x": 0, "y": 0, "w": 12, "h": 20},
            {"i": "w_comm", "x": 12, "y": 0, "w": 12, "h": 20}], {
            "w_hist": {"type": "history", "config": {"title": "Change history", "titleMode": "visible"}},
            "w_comm": {"type": "comments", "config": {}}}),
    ]

    # issue document: the customer signs on the handover
    env = LAYOUTS[t_wyd]
    lay = next(x for x in env["layouts"] if x.get("default"))
    lay["sections"].append(sec("sec_wyd_sig", "Customer signature", [
        {"i": "w_sig", "x": 0, "y": 0, "w": 12, "h": 8}], {
        "w_sig": {"type": "signature", "config": {"fieldId": fk(f_wyd, "Customer signature"),
                                                  "mode": "replace", "penWidth": 2.2,
                                                  "editable": True}}}))

    # equipment: photo, the accessories tree, its own bookings on a scheduler
    spr_to_rez = link_field_to(t_spr, t_rez)
    env = LAYOUTS[t_spr]
    lay = next(x for x in env["layouts"] if x.get("default"))
    lay["sections"] += [
        sec("sec_spr_photo", "Photo and set", [
            {"i": "w_photo", "x": 0, "y": 0, "w": 12, "h": 12},
            {"i": "w_set", "x": 12, "y": 0, "w": 12, "h": 4}], {
            "w_photo": {"type": "field", "config": {"fieldId": fk(f_spr, "Photo"), "lastKnownTitle": "Photo"}},
            "w_set": {"type": "field", "config": {"fieldId": fk(f_spr, "Part of set"), "lastKnownTitle": "Part of set"}}}),
        sec("sec_spr_busy", "Bookings of this machine", [
            {"i": "w_busy", "x": 0, "y": 0, "w": 24, "h": 12}], {
            "w_busy": {"type": "linked", "config": {
                "fieldId": spr_to_rez, "title": "Bookings", "size": "default",
                "titleMode": "hidden", "descriptionMode": "off", "defaultViewType": "scheduler",
                "displayMode": "v_spr_busy",
                "envelope": {"_v": 2, "type": "data",
                             "shared": {"databaseId": "baserow", "tableId": int(t_rez),
                                        "developerFilter": filters(), "permissions": {}},
                             "views": [{"viewId": "v_spr_busy", "name": "Scheduler", "type": "scheduler",
                                        "userFilter": {}, "visibleFields": [], "sort": [], "group": [],
                                        "typeConfig": {"startFieldId": fk(f_rez, "From"),
                                                       "endFieldId": fk(f_rez, "To"),
                                                       "labelFieldId": fk(f_rez, "Number"),
                                                       # one machine's bookings, one row per client
                                                       "resourceFieldId": fk(f_rez, "Customer"), "scale": "month",
                                                       "allowDragEdit": False, "showUnassigned": True,
                                                       "recordLayoutId": RL_DEFAULT_ID}}],
                             "viewAccess": {"enabledTypes": ["scheduler"], "defaultViewId": "v_spr_busy",
                                            "allowUserSwitch": False}}}}}),
        sec("sec_spr_hist", "History", [{"i": "w_hist", "x": 0, "y": 0, "w": 24, "h": 16}], {
            "w_hist": {"type": "history", "config": {"title": "Change history", "titleMode": "visible"}}}),
    ]

    # client: issues as master-detail, invoices as a monthly pivot
    kli_to_wyd = link_field_to(t_kli, t_wyd)
    kli_to_fak = link_field_to(t_kli, t_fak)

    env = LAYOUTS[t_kli]
    lay = next(x for x in env["layouts"] if x.get("default"))
    lay["sections"] += [
        sec("sec_kli_md", "Handovers", [{"i": "w_md", "x": 0, "y": 0, "w": 24, "h": 16}], {
            "w_md": linked_widget(kli_to_wyd, t_wyd, "master_detail", "v_kli_md",
                           {"recordLayoutId": RL_DEFAULT_ID,
                            "slot1FieldId": fk(f_wyd, "Document"),
                            "slot2Fields": cells(fk(f_wyd, "Handed over on"), fk(f_wyd, "Condition on return"))},
                           "Handovers")}),
        sec("sec_kli_piv", "Monthly turnover", [{"i": "w_piv", "x": 0, "y": 0, "w": 24, "h": 12}], {
            "w_piv": linked_widget(kli_to_fak, t_fak, "pivot", "v_kli_piv", {
                "rows": {"fieldId": fk(f_fak, "Issued on"), "dateBucket": "month", "order": "asc"},
                "metrics": [{"_id": "m1", "label": "Invoices", "agg": "count"},
                            {"_id": "m2", "label": "Gross [€]", "agg": "sum",
                             "fieldId": fk(f_fak, "Gross [€]")}]}, "Monthly turnover")}),
    ]

    # people: their bookings as a list, their service work as a table
    pra_to_rez = link_field_to(t_pra, t_rez)
    pra_to_pse = link_field_to(t_pra, t_pse)
    LAYOUTS[t_pra] = record_layout(t_pra, f_pra, [
        ("Employee", [("Full name", 12), ("Job", 6), ("Yard", 6),
                       ("Phone", 12), ("Email", 12)])])
    lay = LAYOUTS[t_pra]["layouts"][0]
    lay["sections"] += [
        sec("sec_pra_rez", "My bookings", [{"i": "w_rez", "x": 0, "y": 0, "w": 24, "h": 14}], {
            "w_rez": linked_widget(pra_to_rez, t_rez, "list", "v_pra_rez",
                            {"recordLayoutId": RL_DEFAULT_ID, "allowEnlarge": True,
                             "slot1FieldId": fk(f_rez, "Number"),
                             "slot2Fields": cells(fk(f_rez, "From"), fk(f_rez, "To"), fk(f_rez, "Status"))},
                            "My bookings")}),
        sec("sec_pra_pse", "My service work", [{"i": "w_pse", "x": 0, "y": 0, "w": 24, "h": 12}], {
            "w_pse": linked_widget(pra_to_pse, t_pse, "table", "v_pra_pse",
                            {"colOrder": [fk(f_pse, "Job no."), fk(f_pse, "Start"), fk(f_pse, "Duration")],
                             "columns": {fk(f_pse, x): {"visible": True} for x in ("Job no.", "Start", "Duration")}},
                            "My service work")}),
    ]
    for tid, env in LAYOUTS.items():
        errs = rls.validate_record_layouts(env)
        if errs:
            raise SystemExit(f"T2024 layout {tid} invalid: {'; '.join(errs)}")

    # ---------------------------------------------------------- the wizard --
    wiz = record_form(t_rez, f_rez, [
        ("Customer", [("Number", 12), ("Customer", 12), ("Adviser", 12)]),
        ("Equipment and dates", [("Equipment", 24), ("From", 8), ("To", 8), ("Transport", 8)]),
        ("Billing", [("Daily rate [€]", 8), ("Days", 8), ("Value [€]", 8),
                         ("Notes", 24, 8)]),
    ], "Take a booking", required=("Number", "Customer", "Equipment", "From", "To"))
    step1 = wiz["forms"][0]["sections"][0]["body"]
    for g in step1["grid"]:
        g["y"] += 6
    step1["grid"].insert(0, {"i": "w_hint", "x": 0, "y": 0, "w": 24, "h": 6})
    step1["widgets"]["w_hint"] = {"type": "text", "config": {
        "title": "New booking, step by step", "titleMode": "visible",
        "description": "The customer first, then the equipment and the dates, billing last. "
                       "The calculator next to this form works out the price."}}
    wiz["forms"][0]["formId"] = "fm_wizard"
    wiz["forms"][0]["submitLabel"] = "Create booking"
    FORMS[t_rez]["forms"].append(wiz["forms"][0])
    errs = rls.validate_record_forms(FORMS[t_rez])
    if errs:
        raise SystemExit(f"T2024 forms invalid: {'; '.join(errs)}")

    # -------------------------------------------------------------- pages ---
    print("T2024 extension: pages")
    tc_pse = [fk(f_pse, x) for x in ("Job no.", "Report", "Mechanic", "Kind", "Start", "End", "Duration")]
    tc_dos = [fk(f_dos, x) for x in ("Delivery no.", "Date", "Time", "Booking", "Driver", "Status")]

    def lay_of(pid):
        return PG[pid]["views"][0]["sections"][0]["body"]["layout"]

    # Pulpit: a second half under the tiles and the issues table
    rev = stat_widget(0, 32, t_fak, "Revenue (gross)", "Total of invoices, month over month",
                      [], RULES_NEUTRAL, w=8, h=10)
    rev["config"].update({"aggregation": "sum", "field": fk(f_fak, "Gross [€]"),
                          "dateField": fk(f_fak, "Issued on"), "dateFieldUidt": "Date",
                          "comparison": {"enabled": True, "period": "month", "goodDirection": "up"},
                          "sparkline": {"enabled": True}, "decimals": 0})
    lay_of("pg_wyn001").extend([
        {"id": wid(), "type": "section_header", "x": 0, "y": 28, "w": 24, "h": 4,
         "config": {"title": "Finance and alerts", "description": "The last three months",
                    "headingSize": "sm"}},
        rev,
        {"id": wid(), "type": "chart", "x": 8, "y": 32, "w": 16, "h": 20, "config": {
            "tableId": str(t_fak), "chartType": "line", "orientation": "vertical", "stacking": "none",
            "legend": "bottom", "title": "Gross revenue per month", "titleMode": "visible",
            "headingSize": "sm", "align": "left", "print": True,
            "x": {"fieldId": fk(f_fak, "Issued on"), "fieldLabel": "Issued on",
                  "dateBucket": "month", "sort": "x", "order": "asc", "includeEmpty": False, "filter": None},
            "y": {"agg": "sum", "fieldId": fk(f_fak, "Gross [€]"), "fieldLabel": "Gross [€]", "label": "Gross"},
            "y2": None, "group": None, "filters": filters()}},
        {"id": wid(), "type": "image", "x": 0, "y": 42, "w": 8, "h": 10, "config": {
            "srcMode": "upload", "fileName": logo_name, "mimeType": "image/png", "fit": "contain",
            "align": "center", "alt": "Northfield", "titleMode": "hidden"}},
        {"id": wid(), "type": "alerts", "x": 0, "y": 52, "w": 12, "h": 18, "config": {
            "title": "Needs attention", "titleMode": "visible", "showQuiet": True, "refreshSec": 60,
            "rules": [
                {"key": "r_udt", "label": "Overdue inspections", "tableId": str(t_spr),
                 "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "red",
                 "filters": filters(cond(f_spr["Inspection valid until"], "Date", "date_is_before", TODAY_TOKEN, "Inspection valid until")),
                 "quietLabel": "All inspections are up to date"},
                {"key": "r_ret", "label": "Overdue returns", "tableId": str(t_wyd),
                 "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "red",
                 "filters": filters(cond(f_wyd["Return due"], "Date", "date_is_before", TODAY_TOKEN, "Return due"),
                                    cond(f_wyd["Returned on"], "Date", "empty", "", "Returned on"))},
                {"key": "r_fv", "label": "Overdue invoices", "tableId": str(t_fak),
                 "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "amber",
                 "filters": filters(cond(f_fak["Status"], "SingleSelect", "equal", "Overdue", "Status"))},
                {"key": "r_new", "label": "New service reports", "tableId": str(t_usz),
                 "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "amber",
                 "filters": filters(cond(f_usz["Status"], "SingleSelect", "equal", "New", "Status"))},
                {"key": "r_srv", "label": "Equipment in service", "tableId": str(t_spr),
                 "aggregation": "count_records", "op": "gt", "threshold": 3, "severity": "info",
                 "filters": filters(cond(f_spr["State"], "SingleSelect", "equal", "In service", "State")),
                 "quietLabel": "The fleet is in good order"}]}},
        {"id": wid(), "type": "activity", "x": 12, "y": 52, "w": 12, "h": 18, "config": {
            "title": "Latest changes", "titleMode": "visible",
            "tableIds": [int(t_rez), int(t_spr), int(t_wyd), int(t_usz)],
            "window": "30d", "limit": 25, "showRowEvents": True, "recordLayoutId": RL_DEFAULT_ID}},
        {"id": wid(), "type": "text", "x": 0, "y": 70, "w": 24, "h": 6, "config": {
            "title": "How to read this dashboard", "titleMode": "visible", "headingSize": "sm",
            "description": "The tiles at the top count live, a click opens the list. **Needs attention** "
                           "collects limits from several tables. **Latest changes** shows who changed what."}},
    ])

    # Planer floty: the scheduler as a widget and as a view
    PG["pg_ux_plan"] = page("pg_ux_plan", [
        {"id": wid(), "type": "scheduler", "x": 0, "y": 0, "w": 24, "h": 28, "config": {
            "title": "Fleet planner", "titleMode": "visible", "tableId": str(t_rez),
            "resourceFieldId": fk(f_rez, "Equipment"), "startFieldId": fk(f_rez, "From"),
            "endFieldId": fk(f_rez, "To"), "labelFieldId": fk(f_rez, "Customer"), "scale": "week",
            "allowDragEdit": True, "showUnassigned": True, "recordLayoutId": RL_DEFAULT_ID}},
    ])
    md = data_widget(0, 28, 24, 24, t_rez, "scheduler", {
        "resourceFieldId": fk(f_rez, "Adviser"), "startFieldId": fk(f_rez, "From"),
        "endFieldId": fk(f_rez, "To"), "labelFieldId": fk(f_rez, "Number"), "scale": "month",
        "allowDragEdit": False, "showUnassigned": True}, name="Advisers", record_layout_id=RL_DEFAULT_ID)
    lay_of("pg_ux_plan").append(md)

    # Rezerwacje: one widget, three views the user switches between
    for w in lay_of("pg_wyn005"):
        if w.get("type") != "data":
            continue
        w["views"] += [
            {"viewId": vid(), "name": "List", "type": "list", "userFilter": {}, "visibleFields": [],
             "sort": [{"id": fk(f_rez, "From"), "desc": False}], "group": [], "typeConfig": {
                 "slot1FieldId": fk(f_rez, "Number"),
                 "slot2Fields": cells(fk(f_rez, "Customer"), fk(f_rez, "Equipment"), fk(f_rez, "Status")),
                 "recordLayoutId": RL_DEFAULT_ID, "allowEnlarge": True}},
            {"viewId": vid(), "name": "Calendar", "type": "calendar", "userFilter": {},
             "visibleFields": [], "sort": [], "group": [], "typeConfig": {
                 "dateFieldId": fk(f_rez, "From"), "dateFieldLabel": "From",
                 "titleFieldId": fk(f_rez, "Number"), "titleFieldLabel": "Number", "eventSize": "M",
                 "size": "auto", "recordLayoutId": RL_DEFAULT_ID,
                 "colorRules": {"backgroundField": fk(f_rez, "Status"), "backgroundFieldLabel": "Status"}}}]
        w["viewAccess"]["enabledTypes"] = ["table", "list", "calendar"]
        w["viewAccess"]["allowUserSwitch"] = True

    # Take a booking: the wizard beside the calculator
    PG["pg_ux_przyj"] = page("pg_ux_przyj", [
        {"id": wid(), "type": "wizard", "x": 0, "y": 0, "w": 14, "h": 30, "config": {
            "title": "New booking", "titleMode": "visible", "tableId": str(t_rez), "formId": "fm_wizard"}},
        {"id": wid(), "type": "calculator", "x": 14, "y": 0, "w": 10, "h": 30, "config": {
            "title": "Rental quote", "titleMode": "visible",
            "inputs": [
                {"key": "rate", "label": "Daily rate", "kind": "number", "default": 420, "min": 0},
                {"key": "days", "label": "Number of days", "kind": "number", "default": 7, "min": 1, "step": 1},
                {"key": "disc", "label": "Discount %", "kind": "number", "default": 5, "min": 0, "step": 1},
                {"key": "trans", "label": "Transport", "kind": "select", "options": [
                    {"value": "0", "label": "Customer collects"}, {"value": "180", "label": "Delivery"},
                    {"value": "320", "label": "Delivery and pickup"}]},
                {"key": "dep", "label": "Deposit", "kind": "number", "default": 3000, "min": 0}],
            "outputs": [
                {"key": "net", "label": "Net",
                 "formula": "field('Daily rate') * field('Number of days') * (1 - field('Discount %') / 100) + field('Transport')",
                 "suffix": "€", "decimals": 2},
                {"key": "gross", "label": "Gross", "formula": "field('Net') * 1.19", "suffix": "€", "decimals": 2},
                {"key": "total", "label": "To pay at handover",
                 "formula": "field('Gross') + field('Deposit')", "suffix": "€", "decimals": 2}]}},
    ])

    # Logistyka: today's run on the map, and the same rows as a route view
    PG["pg_ux_log"] = page("pg_ux_log", [
        {"id": wid(), "type": "map", "x": 0, "y": 0, "w": 24, "h": 30, "config": {
            "title": "Deliveries to sites", "titleMode": "visible", "tableId": str(t_dos),
            "locationFieldId": fk(f_dos, "Site address"), "labelFieldId": fk(f_dos, "Delivery no."),
            "start": json.dumps(DEPOT, ensure_ascii=False), "endMode": "same",
            "recordLayoutId": RL_DEFAULT_ID}},
    ])
    lay_of("pg_ux_log").append(data_widget(0, 30, 24, 24, t_dos, "table", {},
                                           visible_fields=tc_dos, name="Deliveries",
                                           sort=[{"id": fk(f_dos, "Date"), "desc": False}],
                                           record_layout_id=RL_DEFAULT_ID))
    route = data_widget(0, 54, 24, 26, t_dos, "route", {
        "locationFieldId": fk(f_dos, "Site address"), "labelFieldId": fk(f_dos, "Delivery no."),
        "start": json.dumps(DEPOT, ensure_ascii=False),   # without it the view asks for one
        "endMode": "same", "strategy": "time", "recordLayoutId": RL_DEFAULT_ID}, name="Route")
    lay_of("pg_ux_log").append(route)

    # Flota: gallery first, then table / tree / matrix views of the same rows
    tc_spr = None
    for w in lay_of("pg_wyn004"):
        if w.get("type") != "data":
            continue
        tc_spr = w["views"][0]
        gal = {"viewId": vid(), "name": "Gallery", "type": "gallery", "userFilter": {}, "visibleFields": [],
               "sort": [], "group": [], "typeConfig": {
                   "photoFieldId": fk(f_spr, "Photo"), "recordLayoutId": RL_DEFAULT_ID, "allowEnlarge": True,
                   "lines": [{"size": "main", "fields": [{"fieldId": fk(f_spr, "Name")}], "visibility": "always"},
                             {"size": "small", "fields": [{"fieldId": fk(f_spr, "Inventory number")},
                                                          {"fieldId": fk(f_spr, "State")}], "visibility": "always"}]}}
        tree = {"viewId": vid(), "name": "Sets", "type": "tree", "userFilter": {}, "visibleFields": [],
                "sort": [], "group": [], "typeConfig": {
                    "parentFieldId": fk(f_spr, "Part of set"), "slot1FieldId": fk(f_spr, "Name"),
                    "rowHeight": 2, "startOpen": "roots", "showCounts": True, "recordLayoutId": RL_DEFAULT_ID}}
        mx = {"viewId": vid(), "name": "Category × state", "type": "matrix", "userFilter": {}, "visibleFields": [],
              "sort": [], "group": [], "typeConfig": {
                  "rowFieldId": fk(f_spr, "Category"), "colFieldId": fk(f_spr, "State"),
                  "labelFieldId": fk(f_spr, "Name"), "showEmpty": True, "allowDragEdit": True,
                  "recordLayoutId": RL_DEFAULT_ID}}
        # the TABLE view stays first: fill_stat_lists / add_related_lists copy a
        # table's columns from the first view of its widget (demo_seed_kit.table_views);
        # the gallery is what opens, via defaultViewId
        w["views"] = [tc_spr, gal, tree, mx]
        w["viewAccess"] = {"enabledTypes": ["gallery", "table", "tree", "matrix"],
                           "defaultViewId": gal["viewId"], "allowUserSwitch": True}

    # Struktura floty: the standalone tree and matrix widgets
    PG["pg_ux_struk"] = page("pg_ux_struk", [
        {"id": wid(), "type": "tree", "x": 0, "y": 0, "w": 10, "h": 30, "config": {
            "title": "Equipment and attachments", "titleMode": "visible", "tableId": str(t_spr),
            "parentFieldId": fk(f_spr, "Part of set"), "slot1FieldId": fk(f_spr, "Name"),
            "extraFieldId": fk(f_spr, "State"), "startOpen": "all", "showCounts": True,
            "recordLayoutId": RL_DEFAULT_ID}},
        {"id": wid(), "type": "matrix", "x": 10, "y": 0, "w": 14, "h": 30, "config": {
            "title": "Fleet: category × yard", "titleMode": "visible", "tableId": str(t_spr),
            "rowFieldId": fk(f_spr, "Category"), "colFieldId": fk(f_spr, "Yard"),
            "labelFieldId": fk(f_spr, "Name"), "allowDragEdit": True, "showEmpty": True,
            "recordLayoutId": RL_DEFAULT_ID}},
        {"id": wid(), "type": "chart", "x": 0, "y": 30, "w": 24, "h": 18, "config": {
            "tableId": str(t_spr), "chartType": "bar", "orientation": "vertical", "stacking": "standard",
            "legend": "bottom", "title": "Fleet by category and state", "titleMode": "visible",
            "headingSize": "sm", "align": "left", "print": True,
            "x": {"fieldId": fk(f_spr, "Category"), "fieldLabel": "Category", "sort": "x", "order": "asc",
                  "includeEmpty": False, "filter": None},
            "y": {"agg": "count", "fieldId": "", "fieldLabel": "", "label": ""}, "y2": None,
            "group": {"fieldId": fk(f_spr, "State"), "fieldLabel": "State"}, "filters": filters()}},
    ])

    # Wydawka: the scanner over the fleet and today's documents as a list
    tc_wyd = [fk(f_wyd, x) for x in ("Document", "Equipment", "Customer", "Handed over on", "Return due",
                                      "Returned on", "Condition on return")]
    PG["pg_ux_wyd"] = page("pg_ux_wyd", [
        {"id": wid(), "type": "scanner", "x": 0, "y": 0, "w": 10, "h": 24, "config": {
            "title": "Scan an inventory number", "titleMode": "visible", "tableId": str(t_spr),
            "codeFieldId": fk(f_spr, "Inventory number"), "labelFieldId": fk(f_spr, "Name"),
            "onHit": "card", "allowAppend": False, "recordLayoutId": RL_DEFAULT_ID}},
        data_widget(10, 0, 14, 24, t_wyd, "list", {
            "slot1FieldId": fk(f_wyd, "Document"),
            "slot2Fields": cells(fk(f_wyd, "Equipment"), fk(f_wyd, "Customer"), fk(f_wyd, "Return due")),
            "photoFieldId": fk(f_wyd, "Customer signature"), "allowEnlarge": True},
            name="Documents", sort=[{"id": fk(f_wyd, "Handed over on"), "desc": True}],
            record_layout_id=RL_DEFAULT_ID),
    ])

    # Handovers (details): the full-page master-detail
    PG["pg_ux_wmd"] = page("pg_ux_wmd", [
        {"id": wid(), "type": "master_detail", "x": 0, "y": 0, "w": 24, "h": 48, "config": {
            "recordLayoutId": RL_DEFAULT_ID,   # on the widget, not in the list's typeConfig
            "envelope": {
            "_v": 2, "type": "data",
            "shared": {"databaseId": "baserow", "tableId": str(t_wyd), "developerFilter": filters(),
                       "permissions": {}},
            "views": [{"viewId": "default", "name": "Documents", "type": "list", "userFilter": {},
                       "visibleFields": [], "sort": [{"id": fk(f_wyd, "Handed over on"), "desc": True}],
                       "group": [], "typeConfig": {
                           "slot1FieldId": fk(f_wyd, "Document"),
                           "slot2Fields": cells(fk(f_wyd, "Customer"), fk(f_wyd, "Condition on return")),
                           "recordLayoutId": RL_DEFAULT_ID}}],
            "viewAccess": {"enabledTypes": ["list"], "defaultViewId": "default", "allowUserSwitch": False}}}},
    ])

    # Uszkodzenia: the stopwatch for the mechanic and the work it wrote
    lay_of("pg_wyn006").extend([
        {"id": wid(), "type": "timer", "x": 0, "y": 26, "w": 10, "h": 26, "config": {
            "title": "Mechanic's work time", "titleMode": "visible", "tableId": str(t_pse),
            "startFieldId": fk(f_pse, "Start"), "endFieldId": fk(f_pse, "End"),
            "durationFieldId": fk(f_pse, "Duration"), "noteFieldId": fk(f_pse, "Note"),
            "linkFieldId": fk(f_pse, "Report"), "showToday": True, "recordLayoutId": RL_DEFAULT_ID,
            "colorRules": {"background": [], "leftBorder": [], "backgroundField": fk(f_pse, "Kind"),
                           "leftBorderField": None}}},
        data_widget(10, 26, 14, 26, t_pse, "table", {}, visible_fields=tc_pse, name="Service work",
                    sort=[{"id": fk(f_pse, "Start"), "desc": True}], record_layout_id=RL_DEFAULT_ID),
    ])

    # Faktury: the monthly pivot and the status split
    lay_of("pg_wyn008").extend([
        {"id": wid(), "type": "pivot", "x": 0, "y": 26, "w": 16, "h": 20, "config": {
            "tableId": str(t_fak), "title": "Invoices per month", "titleMode": "visible",
            "rows": {"fieldId": fk(f_fak, "Issued on"), "dateBucket": "month", "order": "asc"},
            "metrics": [
                {"_id": "m1", "label": "Invoices", "agg": "count"},
                {"_id": "m2", "label": "Gross [€]", "agg": "sum", "fieldId": fk(f_fak, "Gross [€]")},
                {"_id": "m3", "label": "Paid [€]", "agg": "sum", "fieldId": fk(f_fak, "Gross [€]"),
                 "filter": filters(cond(f_fak["Status"], "SingleSelect", "equal", "Paid", "Status"))},
                {"_id": "m4", "label": "Overdue [€]", "agg": "sum", "fieldId": fk(f_fak, "Gross [€]"),
                 "filter": filters(cond(f_fak["Status"], "SingleSelect", "equal", "Overdue", "Status"))}]}},
        {"id": wid(), "type": "chart", "x": 16, "y": 26, "w": 8, "h": 20, "config": {
            "tableId": str(t_fak), "chartType": "pie", "orientation": "vertical", "stacking": "none",
            "legend": "bottom", "title": "Invoices by status", "titleMode": "visible", "headingSize": "sm",
            "align": "left", "print": True,
            "x": {"fieldId": fk(f_fak, "Status"), "fieldLabel": "Status", "sort": "x", "order": "asc",
                  "includeEmpty": False, "filter": None},
            "y": {"agg": "count", "fieldId": "", "fieldLabel": "", "label": ""}, "y2": None, "group": None,
            "filters": filters()}},
    ])

    # My day: one record as a page -- the manager, who has bookings AND service work
    rd = data_widget(0, 0, 24, 8, t_pra, "record_detail", {"recordLayoutId": RL_DEFAULT_ID},
                     name="My day",
                     dev_filter=filters(cond(f_pra["Full name"], "Text", "equal", "Thomas Reed",
                                             "Full name")))
    rd["config"] = {"_initViewType": "record_detail", "fillPage": True}
    PG["pg_ux_dzien"] = page("pg_ux_dzien", [rd])

    PAGES.update({
        "planner":  ("pg_ux_plan",  "Fleet planner",          "CalendarRange"),
        "intake":   ("pg_ux_przyj", "Take a booking",  "ClipboardPlus"),
        "logistics":     ("pg_ux_log",   "Logistics",             "Map"),
        "structure":   ("pg_ux_struk", "Fleet structure",       "Network"),
        "counter": ("pg_ux_wyd",   "Counter",               "ScanBarcode"),
        "handovers":     ("pg_ux_wmd",   "Handovers (details)",   "PanelsLeftRight"),
        "my-day":   ("pg_ux_dzien", "My day",             "UserRound"),
    })
    sect = {s[0]: s for s in SECTIONS}
    SECTIONS[:] = [
        sect["start"],
        ("rental", "Rental", "GanttChart", ["timeline", "planner", "board", "bookings", "intake", "logistics"]),
        ("fleet", "Fleet", "Truck", ["fleet", "structure", "counter", "handovers", "service", "inspections"]),
        sect["finance"],
        ("team", "Team", "HardHat", ["employees", "my-day"]),
    ]
    # T2350: the widget types and variants the list above does not show yet
    show = add_showcase(ctx, sys.modules[__name__])
    show.update(add_field_examples(ctx, sys.modules[__name__]))   # T2369: every field type, for the manual

    # The kit writes grouping as {"id", "desc"}; the Designer -- and therefore the
    # renderer (ViewRouter: flat.grouping = view.group) -- speaks {"fieldId",
    # "fieldName", "desc"}. Measured 2026-10-24 on this tenant: every grouped table
    # showed ONE group, "Empty", holding all rows. Normalised here for demo-ux; the
    # kit itself (all six sales demos) is a separate change (T2024 note).
    names = {}
    for tid in list(T.values()) + [t_dos, t_pse] + list(show.values()):
        for f in table_fields(tid):
            names["field_%d" % f["id"]] = f["name"]

    def _fix_groups(o):
        if isinstance(o, dict):
            if "viewId" in o and o.get("group"):
                o["group"] = [({"fieldId": g["id"], "fieldName": names.get(g["id"], ""),
                                "desc": bool(g.get("desc"))} if "id" in g and "fieldId" not in g else g)
                              for g in o["group"]]
            for v in o.values():
                _fix_groups(v)
        elif isinstance(o, list):
            for v in o:
                _fix_groups(v)
    _fix_groups(PG)
    print("T2024 extension: done (%d pages)" % len(PG))


if __name__ == "__main__":
    raise SystemExit(W.main(CFG, extend))
