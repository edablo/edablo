# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_northfield.py -- T2396 S2: the rental demo, tables only.

Builds the tenant `demo-rental` (Northfield Rentals, made up) NEXT TO demo-ux, which
stays untouched (the maintainer's decision 2, 2026-12-18). Pages: seed_demo_northfield_pages.py (S3).

What it writes:
  * 17 tables of _t2396/APP_MAP.md section 2, with every computed field as a Baserow
    formula, lookup, rollup or count, a "No." autonumber, select colours;
  * the rows of demo_rental_story.build_story(DEMO_TODAY): one year of a Berlin
    equipment-rental firm, each table in chronological order, so No. follows time;
  * roles Office / Yard / Mechanic / Driver (slots role1..role4), the booking status
    transitions, field rules (prices hidden from Driver, replacement value also from
    Yard, payment habit Office only) and one row rule (a Driver sees his deliveries);
  * then it READS BACK what Baserow computed and compares it with the story's own
    arithmetic -- a formula that disagrees with the story stops the run.

Run on the production host from the serving tree, as every demo seed:
  cd /path/to/edablo && set -a && . ./.env && set +a \
    && PANEL_DATA_DIR=/path/to/edablo-data DEMO_TODAY=2026-12-18 \
       python3 backend/scripts/seed_demo_northfield.py
Re-running empties the domain tables first and writes the story again (the same
thing demo_reset.py demo-rental --yes does). --rebuild via demo_reset drops tables.
"""
import datetime as _dt
import os
import sys
import time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from demo_cad_files import bracket_dxf, bracket_step   # noqa: E402
from demo_seed_kit import (                             # noqa: E402
    BOOL, DATE, EMAIL, LTEXT, MONEY, MSEL, NUM, PHONE, SEL, TEXT, TODAY,
    DemoTenant, batch_rows, ensure_table, table_fields, tables_by_name,
)
import demo_rental_story as story                       # noqa: E402
import seed_demo_ux as H                                # noqa: E402
import seed_demo_ux_fields as gallery                   # noqa: E402
from seed_demo_ux_showcase import ELEMENTS, OPERATIONS, OP_STATUS   # noqa: E402

from backend import row_scope_store                     # noqa: E402
from backend.baserow_admin import _br_j                 # noqa: E402
from backend.tenant_settings import save_tenant_roles   # noqa: E402

CFG = DemoTenant(
    tenant_id="demo-rental",
    subdomain="demo-rental",
    name="Northfield Rentals",
    owner_email=os.environ.get("DEMO_UX_OWNER_EMAIL", "jan.kowalski@example.com"),
    owner_name=os.environ.get("DEMO_UX_OWNER_NAME", "Kowalski Jan"),
    palette="amber", sidebar_tone="tint",
    demo_login_email=os.environ.get("DEMO_LOGIN_EMAIL", "demo@northfield.example"),
    demo_login_role="role5", demo_login_designer=False, demo_login_name="Demo visitor",
    # DEMO_FILMS=0 builds this tenant the way the public demo is built, to check that variant here.
    films=os.environ.get("DEMO_FILMS", "1") != "0",
)

BERLIN = ZoneInfo("Europe/Berlin")
DATETIME = {"type": "date", "date_include_time": True, "date_format": "EU",
            "date_time_format": "24", "date_force_timezone": "Europe/Berlin"}
DURATION = {"type": "duration", "duration_format": "h:mm"}
FILE = {"type": "file"}
MONEY0 = dict(MONEY, number_decimal_places=2)
ROLES = ("Office", "Yard", "Mechanic", "Driver")
OFFICE, YARD, MECH, DRIVER, VISITOR = "role1", "role2", "role3", "role4", "role5"
LABOUR_RATE = 68

CATEGORY = (("Earthmoving", "brown"), ("Access", "orange"), ("Compaction", "yellow"),
            ("Concrete & tools", "green"), ("Power & climate", "red"), ("Attachments", "gray"))
YARDS = (("North yard", "blue"), ("South yard", "cyan"))
FUEL = (("Full", "green"), ("3/4", "light-green"), ("1/2", "yellow"), ("1/4", "orange"))

# Work orders of the attachment workshop (APP_MAP 2.16): the three of demo-ux, the
# customers renamed into this story, plus the scaffold anchor set.
WORK_ORDERS = [
    ("WO-2026-0101", "Ditching bucket 120 cm", None, 6, "In production"),
    ("WO-2026-0102", "Fork transport bracket", "City of Werder Building Yard", 14, "In production"),
    ("WO-2026-0103", "Aluminium ramps 3 m", "Oakfield Groundworks", -4, "Completed"),
    ("WO-2026-0104", "Scaffold anchor set", None, 21, "New"),
]
EXTRA_ELEMENTS = [
    (3, "SA-200", "Scaffold anchor set", None, "Assembly unit", 1, 0, {"Assembly": ("Main hall", "To do")}),
    (3, "SA-200-01", "Anchor plate 10 mm", "SA-200", "Part", 12, 0, {"Laser cutting": ("Laser shop", "To do")}),
    (3, "SA-200-02", "Eye bolt M16", "SA-200", "Part", 12, 0, {"Turning": ("Turning shop", "To do")}),
    (3, "SA-200-03", "Wall plug set", "SA-200", "Part", 12, 0, {}),
    (3, "SA-200-04", "Transport box", "SA-200", "Part", 1, 0, {"Welding": ("Main hall", "To do")}),
    (3, "SA-200-05", "Label plate", "SA-200", "Part", 1, 0, {"Laser cutting": ("Laser shop", "To do")}),
]


# ------------------------------------------------------------- helpers -----

def iso(v):
    """A story value as Baserow takes it: dates ISO, Berlin wall time -> UTC."""
    if isinstance(v, _dt.datetime):
        return v.replace(tzinfo=BERLIN).astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(v, _dt.date):
        return v.isoformat()
    return v


def loc(v):
    import json
    return json.dumps(dict(v, src="coords")) if v else ""


def link_named(tid, name, target, related):
    """A link field whose reverse field on `target` gets a name of our choosing
    (Baserow names it after the table otherwise, and two links collide)."""
    have = {f["name"]: f for f in table_fields(tid)}
    if name in have:
        return
    f = _br_j(f"/api/database/fields/table/{int(tid)}/", "POST",
              {"name": name, "type": "link_row", "link_row_table_id": int(target),
               "has_related_field": bool(related)})
    if related:
        _br_j(f"/api/database/fields/{int(f['link_row_related_field_id'])}/", "PATCH", {"name": related})


def computed(tid, specs):
    """Create the computed fields; a formula Baserow cannot type stops the run here,
    where the field is named, rather than as a wrong number on a page later."""
    fmap = H.ensure_fields(tid, [(n, _resolve(tid, b)) for n, b in specs])
    # ensure_fields leaves a field that is there alone: a formula changed here must reach a
    # tenant that was seeded before the change.
    want = {n: b["formula"] for n, b in specs if b["type"] == "formula"}
    for f in table_fields(tid):
        if f["type"] == "formula" and want.get(f["name"], f["formula"]) != f["formula"]:
            _br_j(f"/api/database/fields/{f['id']}/", "PATCH", {"formula": want[f["name"]]})
            print(f"  ~ formula {f['name']!r} on table {tid}")
    bad = [(f["name"], f.get("error")) for f in table_fields(tid) if f.get("error")]
    if bad:
        raise SystemExit(f"ABORT: formula errors on table {tid}: {bad}")
    return fmap


def own_text(tid, name):
    """A text field the rows fill themselves. An existing table is reused field-for-field
    (ensure_table adds fields only on create), so a tenant seeded while this was a lookup
    (Deliveries.Site address before S3) is converted in place instead of rejecting the rows."""
    f = next((f for f in table_fields(tid) if f["name"] == name), None)
    if f is None:
        _br_j(f"/api/database/fields/table/{int(tid)}/", "POST", {"name": name, "type": "text"})
    elif f["type"] != "text":
        _br_j(f"/api/database/fields/{f['id']}/", "PATCH", {"type": "text"})
        print(f"  -> {name!r} on table {tid}: {f['type']} -> text")


def _resolve(tid, body):
    """`through_field_name` / `target_field_name` -> the ids every Baserow version takes."""
    b = dict(body)
    through = b.pop("through_field_name", None)
    target = b.pop("target_field_name", None)
    if through:
        link = next(f for f in table_fields(tid) if f["name"] == through)
        b["through_field_id"] = link["id"]
        if target:
            b["target_field_id"] = next(f["id"] for f in table_fields(link["link_row_table_id"])
                                        if f["name"] == target)
    return b


def domain_tables(app_id, users_tid):
    return {t["name"]: t["id"] for t in _br_j(f"/api/database/tables/database/{int(app_id)}/")
            if int(t["id"]) != int(users_tid)}


def empty(tid):
    ids = [r["id"] for r in H.all_rows(tid)]
    for i in range(0, len(ids), 100):
        _br_j(f"/api/database/rows/table/{int(tid)}/batch-delete/", "POST", {"items": ids[i:i + 100]},
              timeout=180)   # a booking takes its reverse links and formulas with it
    return len(ids)


def renumber(tid):
    """No. = 1..N in insert order. Baserow's autonumber keeps counting after rows are
    deleted, so a re-seed would start at 2,265; the field is made afresh instead."""
    for f in table_fields(tid):
        if f["name"] == "No.":
            _br_j(f"/api/database/fields/{f['id']}/", "DELETE")
    _br_j(f"/api/database/fields/table/{int(tid)}/", "POST", {"name": "No.", "type": "autonumber"})
    from seed_demo_northfield_s5 import repair_formulas
    repair_formulas(tid)                         # Auto number (S5) counts with this field


class Files:
    """Upload each picture once and hand out its Baserow name. Only pictures that
    exist are used: generated photos from demo_images, invented people from
    screenshots/people and signatures drawn here."""

    DIRS = (H.PHOTO_DIR, os.path.join(os.path.dirname(os.path.realpath(__file__)), "screenshots", "people"))

    def __init__(self):
        self.cache = {}

    def photo(self, key):
        if not key:
            return []
        if key not in self.cache:
            path = next((p for p in (os.path.join(d, f"{key}.jpg") for d in self.DIRS) if os.path.isfile(p)), None)
            self.cache[key] = None
            if path:
                with open(path, "rb") as fh:
                    self.cache[key] = H.upload_file(f"{key}.jpg", fh.read(), "image/jpeg")
        name = self.cache[key]
        return [{"name": name, "visible_name": f"{key}.jpg"}] if name else []

    def photos(self, keys):
        return [f for key in keys for f in self.photo(key)]

    def signature(self, key):
        if key not in self.cache:
            self.cache[key] = H.upload_png(f"signature-{key}.png", H.signature_png(key))
        return [{"name": self.cache[key], "visible_name": "signature.png"}]


# --------------------------------------------------------------- schema ----

def schema(app_id):
    by = tables_by_name(app_id)
    T = {}

    def tbl(name, primary, fields):
        T[name], _f, _c = ensure_table(app_id, by, name, primary, fields)
        return T[name]

    tbl("Employees", "Full name", [
        ("Photo", FILE), ("Job", SEL(("Manager", "purple"), ("Office", "blue"), ("Yard", "green"),
                                     ("Mechanic", "orange"), ("Driver", "cyan"))),
        ("Yard", SEL(*YARDS)), ("Phone", PHONE), ("Email", EMAIL), ("Started on", DATE),
        ("Skills", MSEL(("Forklift", "blue"), ("Crane licence", "purple"), ("Lift operator", "orange"),
                        ("Welding", "red"), ("Hydraulics", "green"))),
        ("Active", BOOL), ("Shift today", SEL(("Early", "yellow"), ("Late", "blue"), ("Off", "gray")))])
    tbl("Customers", "Name", [
        ("Type", SEL(("Construction company", "blue"), ("Installer", "cyan"), ("Landscaping", "green"),
                     ("Public sector", "purple"), ("Private person", "gray"))),
        ("Logo", FILE), ("Address", TEXT), ("City", TEXT), ("VAT number", TEXT), ("Phone", PHONE),
        ("Email", EMAIL), ("Credit limit", MONEY0),
        ("Payment habit", SEL(("On time", "green"), ("Late", "orange"), ("Very late", "red"))),
        ("Status", SEL(("Active", "green"), ("On hold", "orange"), ("Blocked", "red"))),
        ("Notes", {"type": "long_text", "long_text_enable_rich_text": True})])
    tbl("Contacts", "Full name", [
        ("Role", SEL(("Site manager", "blue"), ("Buyer", "green"), ("Accounts", "purple"), ("Owner", "orange"))),
        ("Phone", PHONE), ("Email", EMAIL), ("Main contact", BOOL)])
    tbl("Equipment", "Inventory number", [
        ("Name", TEXT), ("Photo", FILE), ("Category", SEL(*CATEGORY)), ("Maker / Model", TEXT),
        ("Year built", NUM(0)), ("Yard", SEL(*YARDS)),
        ("State", SEL(("Available", "green"), ("Rented", "blue"), ("In service", "orange"), ("Retired", "gray"))),
        ("Daily rate", MONEY0), ("Deposit", MONEY0), ("Replacement value", MONEY0), ("Code", TEXT),
        ("Hour meter at purchase", NUM(1)), ("Service interval [h]", NUM(0)),
        ("Needs statutory inspection", BOOL)])
    tbl("Vehicles", "Plate", [
        ("Kind", SEL(("Low-loader truck", "brown"), ("Van with trailer", "blue"), ("Crane truck", "orange"))),
        ("Photo", FILE), ("Capacity [t]", NUM(1)), ("Next MOT", DATE)])
    tbl("Bookings", "Number", [
        ("Booked on", DATE), ("From", DATE), ("To", DATE), ("Daily rate", MONEY0), ("Discount %", NUM(0)),
        ("Transport", SEL(("Customer collects", "gray"), ("Delivery", "blue"), ("Delivery and pickup", "purple"))),
        ("Transport fee", MONEY0),
        ("Status", SEL(("Reserved", "blue"), ("Out", "orange"), ("Returned", "green"),
                       ("Invoiced", "purple"), ("Cancelled", "red"))),
        ("Site address", TEXT), ("Notes", LTEXT),
        ("Created on", {"type": "created_on", "date_format": "EU", "date_include_time": True}),
        ("Last modified", {"type": "last_modified", "date_format": "EU", "date_include_time": True})])
    tbl("Handovers", "Document", [
        ("Handed over on", DATETIME), ("Hours out", NUM(1)), ("Fuel out", SEL(*FUEL)), ("Photos out", FILE),
        ("Returned on", DATETIME), ("Hours in", NUM(1)), ("Fuel in", SEL(*FUEL)), ("Photos in", FILE),
        ("Condition on return", SEL(("No remarks", "green"), ("Minor damage", "orange"), ("Serious damage", "red"))),
        ("Damage notes", LTEXT), ("Customer signature", FILE)])
    tbl("Deliveries", "Delivery no.", [
        ("Kind", SEL(("Delivery", "blue"), ("Pickup", "purple"))), ("Date", DATE),
        ("Time window", SEL(("07–09", "yellow"), ("09–12", "blue"), ("12–15", "cyan"))),
        ("Stop order", NUM(0)),
        ("Status", SEL(("Planned", "blue"), ("On the way", "orange"), ("Delivered", "green"))),
        ("Delivered at", DATETIME), ("Proof photo", FILE),
        # own copy of the booking's site (S3): the route map needs a location field on the row itself,
        # a lookup of one is not placeable and its list cell printed "[object Object]"
        ("Site address", TEXT)])
    tbl("Service orders", "Order", [
        ("Kind", SEL(("Interval service", "blue"), ("Statutory inspection", "purple"),
                     ("Damage repair", "red"), ("Wear repair", "orange"))),
        ("Planned date", DATE), ("Done on", DATE), ("Hour meter", NUM(1)),
        ("Status", SEL(("Planned", "blue"), ("In progress", "orange"), ("Waiting for parts", "red"), ("Done", "green"))),
        ("Charge the customer", BOOL), ("Description", LTEXT), ("Photos", FILE)])
    tbl("Service work", "Job no.", [
        ("Start", DATETIME), ("End", DATETIME), ("Duration", DURATION),
        ("Kind", SEL(("Diagnosis", "yellow"), ("Repair", "orange"), ("Test", "green"))), ("Note", TEXT)])
    tbl("Parts", "Part no.", [
        ("Name", TEXT), ("Photo", FILE), ("Fits category", MSEL(*CATEGORY)), ("Unit price", MONEY0),
        ("In stock", NUM(0)), ("Reorder level", NUM(0)), ("Supplier", TEXT)])
    tbl("Parts used", "Line", [("Qty", NUM(0))])
    tbl("Invoices", "Number", [
        ("Kind", SEL(("Hire", "blue"), ("Damage charge", "red"))), ("Issued on", DATE), ("Payment due", DATE),
        ("Other charges", MONEY0), ("Paid on", DATE),
        ("Status", SEL(("Issued", "blue"), ("Paid", "green"), ("Overdue", "red"))), ("PDF", FILE)])
    tbl("Enquiries", "Enquiry", [
        ("Received on", DATE), ("Company", TEXT), ("Contact name", TEXT), ("Email", EMAIL), ("Phone", PHONE),
        ("Category wanted", SEL(*CATEGORY[:5])), ("Machine wanted", TEXT), ("From", DATE), ("To", DATE),
        ("Site address", TEXT), ("Message", LTEXT),
        ("Source", SEL(("Web form", "blue"), ("Phone", "green"), ("Email", "purple"))),
        ("Status", SEL(("New", "gray"), ("Quoted", "blue"), ("Won", "green"), ("Lost", "red"))),
        ("Quoted on", DATE),
        ("Lost reason", SEL(("Price", "orange"), ("No availability", "red"), ("No answer", "gray")))])
    tbl("Monthly figures", "Month", [
        ("Month start", DATE), ("Available machine-days", NUM(0)), ("Rented machine-days", NUM(0))])
    tbl("Work orders", "Work order", [
        ("Product", TEXT), ("Due date", DATE),
        ("Status", SEL(("New", "gray"), ("In production", "orange"), ("Completed", "green")))])
    tbl("Work order parts", "Number", [
        ("Name", TEXT), ("Type", SEL(("Assembly unit", "blue"), ("Part", "gray"))),
        ("Quantity", NUM(0)), ("Progress [%]", NUM(0)), ("State", SEL(*OP_STATUS))]
        + [x for name, _i, _h in OPERATIONS for x in ((name, TEXT), (name + " status", SEL(*OP_STATUS)))])
    tbl("Documents", "Document", [
        ("Kind", SEL(("Manual", "blue"), ("CE declaration", "green"), ("3D model", "purple"),
                     ("Drawing", "cyan"), ("Inspection certificate", "orange"))),
        ("Version", TEXT), ("Date", DATE), ("Files", FILE)])

    L = link_named
    L(T["Employees"], "Reports to", T["Employees"], None)
    L(T["Customers"], "Account manager", T["Employees"], "Customers managed")
    L(T["Contacts"], "Customer", T["Customers"], "Contacts")
    L(T["Equipment"], "Part of set", T["Equipment"], None)   # Baserow: a self-link has no reverse
    L(T["Bookings"], "Customer", T["Customers"], "Bookings")
    L(T["Bookings"], "Ordered by", T["Contacts"], "Bookings")
    L(T["Bookings"], "Equipment", T["Equipment"], "Bookings")
    L(T["Bookings"], "Adviser", T["Employees"], "Bookings advised")
    L(T["Handovers"], "Booking", T["Bookings"], "Handovers")
    L(T["Handovers"], "Handed over by", T["Employees"], "Hand-overs out")
    L(T["Handovers"], "Taken back by", T["Employees"], "Hand-overs in")
    L(T["Deliveries"], "Booking", T["Bookings"], "Deliveries")
    L(T["Deliveries"], "Driver", T["Employees"], "Deliveries")
    L(T["Deliveries"], "Vehicle", T["Vehicles"], "Deliveries")
    L(T["Service orders"], "Equipment", T["Equipment"], "Service orders")
    L(T["Service orders"], "Origin handover", T["Handovers"], "Service orders")
    L(T["Service orders"], "Mechanic", T["Employees"], "Service orders")
    L(T["Service work"], "Service order", T["Service orders"], "Service work")
    L(T["Service work"], "Mechanic", T["Employees"], "Service work")
    L(T["Parts used"], "Service order", T["Service orders"], "Parts used")
    L(T["Parts used"], "Part", T["Parts"], "Parts used")
    L(T["Invoices"], "Booking", T["Bookings"], "Invoices")
    L(T["Monthly figures"], "Invoices", T["Invoices"], "Month")
    L(T["Enquiries"], "Customer", T["Customers"], "Enquiries")
    L(T["Enquiries"], "Booking", T["Bookings"], "Enquiry")
    L(T["Work orders"], "Customer", T["Customers"], "Work orders")
    L(T["Work order parts"], "Work order", T["Work orders"], "Parts")
    L(T["Work order parts"], "Parent", T["Work order parts"], None)
    L(T["Documents"], "Equipment", T["Equipment"], "Documents")
    L(T["Documents"], "Work order", T["Work orders"], "Documents")
    return T


def st(name):
    return f"totext(field('{name}'))"


def computed_fields(T):
    """The (C) fields of APP_MAP section 2, in dependency order. Names drop the
    "(C)" marker. Cross-table sums go through Bookings, because an invoice reaches
    its customer through its booking (one link, so the two cannot disagree)."""
    s = st("Status")
    computed(T["Bookings"], [
        ("Machine photo", {"type": "lookup", "through_field_name": "Equipment", "target_field_name": "Photo"}),
        ("Days", {"type": "formula", "formula": "date_diff('dd', field('From'), field('To')) + 1"}),
        ("Value", {"type": "formula", "formula":
                   "round(field('Days') * field('Daily rate') * (1 - field('Discount %') / 100), 2)"}),
        ("Billable days", {"type": "formula", "formula":
                           f"if(or({s} = 'Out', or({s} = 'Returned', {s} = 'Invoiced')), field('Days'), 0)"}),
        ("Billable value", {"type": "formula", "formula":
                            f"if(or({s} = 'Out', or({s} = 'Returned', {s} = 'Invoiced')), field('Value'), 0)"}),
        ("Active to", {"type": "formula", "formula":
                       f"if(or({s} = 'Reserved', {s} = 'Out'), field('To'), todate('', 'YYYY-MM-DD'))"}),
        ("Future from", {"type": "formula", "formula":
                         f"if(and(field('From') > today(), {s} = 'Reserved'), field('From'), todate('', 'YYYY-MM-DD'))"}),
    ])
    k = st("Kind")
    computed(T["Invoices"], [
        ("Customer", {"type": "lookup", "through_field_name": "Booking", "target_field_name": "Customer"}),
        ("Hire amount", {"type": "formula", "formula": f"if({k} = 'Hire', sum(lookup('Booking', 'Value')), 0)"}),
        ("Transport", {"type": "formula", "formula": f"if({k} = 'Hire', sum(lookup('Booking', 'Transport fee')), 0)"}),
        ("Net", {"type": "formula", "formula": "round(field('Hire amount') + field('Transport') + field('Other charges'), 2)"}),
        ("VAT", {"type": "formula", "formula": "round(field('Net') * 0.19, 2)"}),
        ("Gross", {"type": "formula", "formula": "field('Net') + field('VAT')"}),
        ("Open amount", {"type": "formula", "formula": "if(isblank(field('Paid on')), field('Gross'), 0)"}),
        ("Days to pay", {"type": "formula", "formula": "date_diff('dd', field('Issued on'), field('Paid on'))"}),
    ])
    computed(T["Handovers"], [
        ("Equipment", {"type": "lookup", "through_field_name": "Booking", "target_field_name": "Equipment"}),
        ("Customer", {"type": "lookup", "through_field_name": "Booking", "target_field_name": "Customer"}),
        ("Return due", {"type": "lookup", "through_field_name": "Booking", "target_field_name": "To"}),
        # Empty until the machine is back: an empty meter counts as 0, so the plain difference
        # read -2733 h. date_diff of an empty date is the one empty NUMBER a formula can give
        # (todate('') inside date_diff counts from year 1).
        ("Hours used", {"type": "formula", "formula":
                        "if(isblank(field('Hours in')), date_diff('dd', field('Returned on'), field('Returned on')), "
                        "field('Hours in') - field('Hours out'))"}),
        ("Overdue", {"type": "formula", "formula":
                     "and(isblank(field('Returned on')), max(lookup('Booking', 'To')) < today())"}),
    ])
    computed(T["Bookings"], [
        ("Hours in", {"type": "formula", "formula": "max(lookup('Handovers', 'Hours in'))"}),
        ("Invoiced net", {"type": "formula", "formula": "sum(lookup('Invoices', 'Net'))"}),
        ("Open amount", {"type": "formula", "formula": "sum(lookup('Invoices', 'Open amount'))"}),
    ])
    computed(T["Parts used"], [
        ("Unit price", {"type": "lookup", "through_field_name": "Part", "target_field_name": "Unit price"}),
        ("Line cost", {"type": "formula", "formula": "round(field('Qty') * sum(lookup('Part', 'Unit price')), 2)"}),
    ])
    computed(T["Parts"], [
        ("Stock state", {"type": "formula", "formula":
                         "if(field('In stock') <= field('Reorder level'), 'Low', 'OK')"}),
        ("Used", {"type": "formula", "formula": "sum(lookup('Parts used', 'Qty'))"}),
    ])
    computed(T["Service work"], [
        ("Hours", {"type": "formula", "formula": "round(toseconds(field('Duration')) / 3600, 2)"}),
    ])
    computed(T["Service orders"], [
        ("Service hours", {"type": "formula", "formula":
                           f"if(and({k} = 'Interval service', not(isblank(field('Done on')))), field('Hour meter'), 0)"}),
        ("Inspection done", {"type": "formula", "formula":
                             f"if({k} = 'Statutory inspection', field('Done on'), todate('', 'YYYY-MM-DD'))"}),
        ("Parts cost", {"type": "formula", "formula": "sum(lookup('Parts used', 'Line cost'))"}),
        ("Labour hours", {"type": "formula", "formula": "sum(lookup('Service work', 'Hours'))"}),
        ("Labour cost", {"type": "formula", "formula": f"round(field('Labour hours') * {LABOUR_RATE}, 2)"}),
        ("Total cost", {"type": "formula", "formula": "field('Parts cost') + field('Labour cost')"}),
    ])
    computed(T["Equipment"], [
        ("Hour meter", {"type": "formula", "formula":
                        "if(isblank(field('Service interval [h]')), 0, "
                        "greatest(field('Hour meter at purchase'), max(lookup('Bookings', 'Hours in'))))"}),
        ("Hours at last service", {"type": "formula", "formula": "max(lookup('Service orders', 'Service hours'))"}),
        ("Hours to next service", {"type": "formula", "formula":
                                   "if(isblank(field('Service interval [h]')), 0, round(field('Hours at last service') "
                                   "+ field('Service interval [h]') - field('Hour meter'), 1))"}),
        ("Inspection valid until", {"type": "formula", "formula":
                                    "if(field('Needs statutory inspection'), max(lookup('Service orders', 'Inspection done'))"
                                    " + date_interval('365 days'), todate('', 'YYYY-MM-DD'))"}),
        ("Rented days 12 m", {"type": "formula", "formula": "sum(lookup('Bookings', 'Billable days'))"}),
        ("Utilisation 12 m", {"type": "formula", "formula": "round(field('Rented days 12 m') / 365 * 100, 0)"}),
        ("Revenue 12 m", {"type": "formula", "formula": "sum(lookup('Bookings', 'Billable value'))"}),
        ("Booked until", {"type": "formula", "formula": "max(lookup('Bookings', 'Active to'))"}),
        ("Next booking from", {"type": "formula", "formula": "min(lookup('Bookings', 'Future from'))"}),
    ])
    computed(T["Customers"], [
        ("Turnover 12 m", {"type": "formula", "formula": "sum(lookup('Bookings', 'Invoiced net'))"}),
        ("Open balance", {"type": "formula", "formula": "sum(lookup('Bookings', 'Open amount'))"}),
        ("Credit used", {"type": "formula", "formula":
                         "if(field('Credit limit') > 0, round(field('Open balance') / field('Credit limit') * 100, 0), 0)"}),
        ("Bookings count", {"type": "count", "through_field_name": "Bookings"}),
        ("Last booking", {"type": "formula", "formula": "max(lookup('Bookings', 'From'))"}),
    ])
    computed(T["Deliveries"], [
        ("Customer", {"type": "lookup", "through_field_name": "Booking", "target_field_name": "Customer"}),
    ])
    computed(T["Monthly figures"], [
        ("Utilisation %", {"type": "formula", "formula":
                           "round(field('Rented machine-days') / field('Available machine-days') * 100, 0)"}),
        ("Revenue", {"type": "formula", "formula": "sum(lookup('Invoices', 'Net'))"}),
    ])


# ----------------------------------------------------------------- rows ----

def chrono(rows, key):
    return sorted(rows, key=lambda r: (r[key] is None, r[key]))


def write_rows(T, S, files):
    t = S.tables
    ids = {}

    def put(name, rows, primary):
        got = batch_rows(T[name], rows)
        ids[name] = {r[primary]: rid for r, rid in zip(rows, got)}
        print(f"  + {len(got):>5} rows -> {name}")
        return ids[name]

    def one(table, key):
        return [ids[table][key]] if key else []

    emp = put("Employees", [{
        "Full name": r["Full name"], "Photo": files.photo(r["Photo"]), "Job": r["Job"], "Yard": r["Yard"],
        "Phone": r["Phone"], "Email": r["Email"], "Started on": iso(r["Started on"]), "Skills": r["Skills"],
        "Active": r["Active"], "Shift today": r["Shift today"]} for r in chrono(t["Employees"], "Started on")],
        "Full name")
    H.patch_rows(T["Employees"], [(emp[r["Full name"]], {"Reports to": [emp[r["Reports to"]]]})
                                  for r in t["Employees"] if r["Reports to"]])
    put("Customers", [{
        "Name": r["Name"], "Type": r["Type"], "Address": loc(r["Address"]), "City": r["City"],
        "VAT number": r["VAT number"], "Phone": r["Phone"], "Email": r["Email"],
        "Account manager": one("Employees", r["Account manager"]), "Credit limit": r["Credit limit"],
        "Payment habit": r["Payment habit"], "Status": r["Status"], "Notes": r["Notes"]}
        for r in sorted(t["Customers"], key=lambda r: r["_rank"])], "Name")
    con = batch_rows(T["Contacts"], [{
        "Full name": r["Full name"], "Customer": one("Customers", r["Customer"]), "Role": r["Role"],
        "Phone": r["Phone"], "Email": r["Email"], "Main contact": r["Main contact"]} for r in t["Contacts"]])
    ids["Contacts"] = {(r["Customer"], r["Full name"]): rid for r, rid in zip(t["Contacts"], con)}
    print(f"  + {len(con):>5} rows -> Contacts")
    eq = put("Equipment", [{
        "Inventory number": r["Inventory number"], "Name": r["Name"], "Photo": files.photo(r["Photo"]),
        "Category": r["Category"], "Maker / Model": r["Maker / Model"], "Year built": r["Year built"],
        "Yard": r["Yard"], "State": r["State"], "Daily rate": r["Daily rate"], "Deposit": r["Deposit"],
        "Replacement value": r["Replacement value"], "Code": r["Code"],
        "Hour meter at purchase": r["Hour meter at purchase"], "Service interval [h]": r["Service interval [h]"],
        "Needs statutory inspection": r["Needs statutory inspection"]} for r in t["Equipment"]], "Inventory number")
    H.patch_rows(T["Equipment"], [(eq[r["Inventory number"]], {"Part of set": [eq[r["Part of set"]]]})
                                  for r in t["Equipment"] if r["Part of set"]])
    put("Vehicles", [{"Plate": r["Plate"], "Kind": r["Kind"], "Photo": files.photo(r["Photo"]),
                      "Capacity [t]": r["Capacity [t]"], "Next MOT": iso(r["Next MOT"])} for r in t["Vehicles"]], "Plate")
    site_of = {r["Number"]: r["Site address"] for r in t["Bookings"]}
    put("Bookings", [{
        "Number": r["Number"], "Customer": one("Customers", r["Customer"]),
        "Ordered by": [ids["Contacts"][(r["Customer"], r["Ordered by"])]] if r["Ordered by"] else [],
        "Equipment": one("Equipment", r["Equipment"]), "Booked on": iso(r["Booked on"]),
        "From": iso(r["From"]), "To": iso(r["To"]), "Daily rate": r["Daily rate"], "Discount %": r["Discount %"],
        "Transport": r["Transport"], "Transport fee": r["Transport fee"], "Status": r["Status"],
        "Adviser": one("Employees", r["Adviser"]), "Site address": loc(r["Site address"]), "Notes": r["Notes"]}
        for r in chrono(t["Bookings"], "Booked on")], "Number")
    put("Handovers", [{
        "Document": r["Document"], "Booking": one("Bookings", r["Booking"]),
        "Handed over on": iso(r["Handed over on"]), "Handed over by": one("Employees", r["Handed over by"]),
        "Hours out": r["Hours out"], "Fuel out": r["Fuel out"], "Photos out": files.photos(r["Photos out"]),
        "Returned on": iso(r["Returned on"]), "Taken back by": one("Employees", r["Taken back by"]),
        "Hours in": r["Hours in"], "Fuel in": r["Fuel in"], "Photos in": files.photos(r["Photos in"]),
        "Condition on return": r["Condition on return"], "Damage notes": r["Damage notes"],
        "Customer signature": files.signature(r["Customer signature"]) if r["Customer signature"] else []}
        for r in chrono(t["Handovers"], "Handed over on")], "Document")
    put("Service orders", [{
        "Order": r["Order"], "Equipment": one("Equipment", r["Equipment"]), "Kind": r["Kind"],
        "Origin handover": one("Handovers", (r["Origin handover"] or {}).get("Document")), "Planned date": iso(r["Planned date"]),
        "Done on": iso(r["Done on"]), "Hour meter": r["Hour meter"], "Mechanic": one("Employees", r["Mechanic"]),
        "Status": r["Status"], "Charge the customer": r["Charge the customer"], "Description": r["Description"],
        "Photos": files.photos(r["Photos"])}
        for r in chrono(t["Service orders"], "Order")], "Order")
    put("Service work", [{
        "Job no.": r["Job no."], "Service order": one("Service orders", r["Service order"]),
        "Mechanic": one("Employees", r["Mechanic"]), "Start": iso(r["Start"]), "End": iso(r["End"]),
        "Duration": r["Duration"], "Kind": r["Kind"], "Note": r["Note"]}
        for r in chrono(t["Service work"], "Start")], "Job no.")
    put("Parts", [{
        "Part no.": r["Part no."], "Name": r["Name"], "Photo": files.photo(r["Photo"]),
        "Fits category": r["Fits category"], "Unit price": r["Unit price"], "In stock": r["In stock"],
        "Reorder level": r["Reorder level"], "Supplier": r["Supplier"]} for r in t["Parts"]], "Part no.")
    put("Parts used", [{
        "Line": r["Line"], "Service order": one("Service orders", r["Service order"]),
        "Part": one("Parts", r["Part"]), "Qty": r["Qty"]} for r in chrono(t["Parts used"], "_date")], "Line")
    put("Invoices", [{
        "Number": r["Number"], "Booking": one("Bookings", r["Booking"]), "Kind": r["Kind"],
        "Issued on": iso(r["Issued on"]), "Payment due": iso(r["Payment due"]),
        "Other charges": r["Other charges"], "Paid on": iso(r["Paid on"]), "Status": r["Status"]}
        for r in chrono(t["Invoices"], "Issued on")], "Number")
    put("Deliveries", [{
        "Delivery no.": r["Delivery no."], "Booking": one("Bookings", r["Booking"]), "Kind": r["Kind"],
        "Date": iso(r["Date"]), "Time window": r["Time window"], "Stop order": r["Stop order"],
        "Driver": one("Employees", r["Driver"]), "Vehicle": one("Vehicles", r["Vehicle"]),
        "Status": r["Status"], "Delivered at": iso(r["Delivered at"]), "Proof photo": files.photos(r["Proof photo"]),
        "Site address": loc(site_of.get(r["Booking"]))}
        for r in chrono(t["Deliveries"], "Delivery no.")], "Delivery no.")
    put("Enquiries", [{
        "Enquiry": r["Enquiry"], "Received on": iso(r["Received on"]), "Company": r["Company"],
        "Contact name": r["Contact name"], "Email": enquiry_email(r), "Phone": enquiry_phone(r),
        "Category wanted": r["Category wanted"], "Machine wanted": r["Machine wanted"],
        "From": iso(r["From"]), "To": iso(r["To"]), "Site address": loc(r["Site address"]),
        "Message": r["Message"], "Source": r["Source"], "Status": r["Status"], "Quoted on": iso(r["Quoted on"]),
        "Lost reason": r["Lost reason"], "Customer": one("Customers", r["Customer"]),
        "Booking": one("Bookings", r["Booking"])} for r in chrono(t["Enquiries"], "Enquiry")], "Enquiry")
    inv_month = {}
    for r in t["Invoices"]:
        inv_month.setdefault(r["Issued on"].strftime("%Y-%m"), []).append(ids["Invoices"][r["Number"]])
    put("Monthly figures", [{
        "Month": r["Month"], "Month start": iso(r["Month start"]),
        "Available machine-days": r["Available machine-days"], "Rented machine-days": r["Rented machine-days"],
        "Invoices": inv_month.get(r["Month"], [])} for r in chrono(t["Monthly figures"], "Month start")], "Month")
    return ids


def enquiry_email(r):
    slug = "".join(c for c in (r["Company"] or "private").lower() if c.isalnum())
    return f"{(r['Contact name'] or 'info').split()[0].lower()}@{slug}.example"


def enquiry_phone(r):
    return "+49 30 23125 %03d" % (400 + int(r["Enquiry"][-4:]) % 600)


def workshop_rows(T, ids):
    """Attachment workshop and documents (APP_MAP 2.16, 2.17)."""
    wo = batch_rows(T["Work orders"], [{
        "Work order": nr, "Product": what, "Customer": [ids["Customers"][c]] if c else [],
        "Due date": (TODAY + _dt.timedelta(days=due)).isoformat(), "Status": stt}
        for nr, what, c, due, stt in WORK_ORDERS])
    elements = list(ELEMENTS) + EXTRA_ELEMENTS
    items = []
    for o, nr, name, _parent, typ, qty, pct, ops in elements:
        it = {"Number": nr, "Name": name, "Work order": [wo[o]], "Type": typ, "Quantity": qty,
              "Progress [%]": pct, "State": "Finished" if pct == 100 else ("To do" if pct == 0 else "In progress")}
        for op, (who, s) in ops.items():
            it[op], it[op + " status"] = who, s
        items.append(it)
    el = dict(zip([e[1] for e in elements], batch_rows(T["Work order parts"], items)))
    H.patch_rows(T["Work order parts"], [(el[nr], {"Parent": [el[parent]]})
                                         for _o, nr, _n, parent, *_r in elements if parent])
    print(f"  + {len(wo):>5} rows -> Work orders, {len(el)} -> Work order parts")

    step = H.upload_file("bracket-fb-120.step", bracket_step(), "application/step")
    dxf = H.upload_file("bracket-fb-120.dxf", bracket_dxf(), "application/dxf")
    day = (TODAY - _dt.timedelta(days=12)).isoformat()
    docs = [
        {"Document": "Bracket FB-120: 3D model", "Kind": "3D model", "Version": "B", "Date": day,
         "Work order": [wo[1]], "Files": [{"name": step, "visible_name": "bracket-fb-120.step"}]},
        {"Document": "Bracket FB-120: drawing", "Kind": "Drawing", "Version": "B", "Date": day,
         "Work order": [wo[1]], "Files": [{"name": dxf, "visible_name": "bracket-fb-120.dxf"}]},
    ]
    kinds = {}
    for e in story_equipment(T):
        kinds.setdefault(e["Name"], e)
    for name, e in list(kinds.items())[:9]:
        docs.append({"Document": f"Operator manual: {name}", "Kind": "Manual", "Version": "A",
                     "Date": "2025-03-01", "Equipment": [ids["Equipment"][e["Inventory number"]]]})
    for name, e in list(kinds.items())[:4]:
        docs.append({"Document": f"CE declaration: {name}", "Kind": "CE declaration", "Version": "A",
                     "Date": "2025-03-01", "Equipment": [ids["Equipment"][e["Inventory number"]]]})
    return docs, wo


_STORY = {}


def story_equipment(_T):
    return _STORY["S"].tables["Equipment"]


def document_rows(T, ids, docs, S):
    lifts = [so for so in S.tables["Service orders"]
             if so["Kind"] == "Statutory inspection" and so["Done on"]]
    for so in sorted(lifts, key=lambda r: r["Done on"], reverse=True)[:5]:
        docs.append({"Document": f"Inspection certificate {so['Order']}", "Kind": "Inspection certificate",
                     "Version": "A", "Date": so["Done on"].isoformat(),
                     "Equipment": [ids["Equipment"][so["Equipment"]]]})
    got = batch_rows(T["Documents"], docs)
    print(f"  + {len(got):>5} rows -> Documents")


# --------------------------------------------------------- rules / roles ---

def rules(tenant, T):
    save_tenant_roles(tenant, {"role%d" % i: {"label": ROLES[i - 1] if i <= len(ROLES) else "",
                                              "active": i <= len(ROLES)} for i in range(1, 21)})
    f = {name: {x["name"]: x["id"] for x in table_fields(tid)} for name, tid in T.items()}

    def meta(table, entries):
        H.write_field_meta(tenant, T[table], {"field_%d" % f[table][k]: v for k, v in entries.items()})

    not_driver = {"roleAccess": [OFFICE, YARD, MECH, VISITOR]}
    not_driver_yard = {"roleAccess": [OFFICE, MECH, VISITOR]}
    office = {"roleAccess": [OFFICE, VISITOR]}
    meta("Equipment", {"Replacement value": not_driver_yard, "Daily rate": not_driver, "Deposit": not_driver})
    meta("Customers", {"Credit limit": not_driver, "Payment habit": office,
                       "Address": {"location": True}})
    meta("Bookings", {"Daily rate": not_driver, "Transport fee": not_driver,
                      "Site address": {"location": True},
                      "Status": {"transitions": [
                          {"role": "*", "from": "Reserved", "to": "Out"},
                          {"role": "*", "from": "Out", "to": "Returned"},
                          {"role": "*", "from": "Returned", "to": "Invoiced"},
                          {"role": "*", "from": "Reserved", "to": "Cancelled"}]}})
    meta("Invoices", {"Other charges": not_driver})
    meta("Parts", {"Unit price": not_driver})
    meta("Enquiries", {"Site address": {"location": True}})
    meta("Deliveries", {"Site address": {"location": True}})
    # A rebuild gives every table a new id; a rule left on a dropped id protects
    # nothing and only misleads whoever reads the file, so it goes.
    live = {int(x) for x in T.values()}
    for tid, per_role in row_scope_store.load(tenant).items():
        if int(tid) not in live:
            for role in list(per_role):
                row_scope_store.set_rule(tenant, tid, role, None)
    # A Driver sees his own deliveries: the link Driver -> Employees resolved through
    # the people table (T1762), the login address matched on Employees.Email.
    row_scope_store.set_identity_map(tenant, T["Employees"], "field_%d" % f["Employees"]["Email"])
    row_scope_store.set_rule(tenant, T["Deliveries"], DRIVER, {
        "logicalOperator": "and", "conditions": [{
            "id": "c1", "type": "condition", "field": "field_%d" % f["Deliveries"]["Driver"],
            "operator": "link_row_has", "value": "{{currentUser}}"}]})
    print("  -> roles, field rules, transitions, row rule written")


# ----------------------------------------------------------------- verify --

def verify(T, S):
    """What Baserow computed must equal the story's own arithmetic."""
    by_no = {b["Number"]: b for b in S.tables["Bookings"]}
    stats = story.machine_stats(S)
    bad = []

    def rows(name):
        return {r[PRIMARY[name]]: r for r in H.all_rows(T[name])}

    def num(v):
        return round(float(v or 0), 2)

    br = rows("Bookings")
    for no, b in by_no.items():
        r = br[no]
        if num(r["Value"]) != story.calc_value(b) or int(r["Days"]) != story.calc_days(b):
            bad.append(("Bookings", no, r["Value"], story.calc_value(b)))
    ir = rows("Invoices")
    for inv in S.tables["Invoices"]:
        r = ir[inv["Number"]]
        if num(r["Gross"]) != story.calc_invoice_gross(inv, by_no):
            bad.append(("Invoices", inv["Number"], r["Gross"], story.calc_invoice_gross(inv, by_no)))
    er = rows("Equipment")
    for e in S.tables["Equipment"]:
        r, m = er[e["Inventory number"]], stats[e["Inventory number"]]
        if e["_metered"] and num(r["Hour meter"]) != round(m["hour_meter"], 2):
            bad.append(("Equipment hour meter", e["Inventory number"], r["Hour meter"], m["hour_meter"]))
        if e["_metered"] and abs(num(r["Hours to next service"]) - m["hours_to_next"]) > 0.11:
            bad.append(("Equipment to next", e["Inventory number"], r["Hours to next service"], m["hours_to_next"]))
        want = m.get("inspection_valid_until")
        if e["Needs statutory inspection"] and (r["Inspection valid until"] or None) != (want.isoformat() if want else None):
            bad.append(("Equipment inspection", e["Inventory number"], r["Inspection valid until"], want))
    pr = rows("Parts")
    used = {}
    for u in S.tables["Parts used"]:
        used[u["Part"]] = used.get(u["Part"], 0) + u["Qty"]
    for p in S.tables["Parts"]:
        if int(num(pr[p["Part no."]]["Used"])) != used.get(p["Part no."], 0):
            bad.append(("Parts used", p["Part no."], pr[p["Part no."]]["Used"], used.get(p["Part no."], 0)))
    cr = rows("Customers")
    for c in S.tables["Customers"]:
        if abs(num(cr[c["Name"]]["Open balance"]) - round(c["_open"], 2)) > 0.02:
            bad.append(("Customer open", c["Name"], cr[c["Name"]]["Open balance"], c["_open"]))
    if bad:
        for b in bad[:20]:
            print("  MISMATCH", b)
        raise SystemExit(f"ABORT: {len(bad)} computed values disagree with the story")
    print("  -> computed fields agree with the story (bookings, invoices, meters, "
          "inspections, parts, customer balances)")


PRIMARY = {"Bookings": "Number", "Invoices": "Number", "Equipment": "Inventory number",
           "Parts": "Part no.", "Customers": "Name"}


# ------------------------------------------------------------------- main --

def checked_story():
    """The story of TODAY, or a refusal. demo_reset.py asks for it BEFORE it empties a table:
    a story that does not add up must leave yesterday's demo standing."""
    S = story.build_story(TODAY)
    fails = story.check_story(S)
    if fails:
        raise SystemExit("ABORT: story inconsistent: %s" % fails[:5])
    return S


def main(cfg=CFG):
    """`cfg` names the tenant: demo-rental, or demo-public (seed_demo_public.py)."""
    t0 = time.time()
    if not cfg.tenant_id.startswith("demo-"):
        raise SystemExit("ABORT: a demo seed writes only demo-* tenants")
    S = _STORY["S"] = checked_story()
    print(f"story for {TODAY}: " + ", ".join(f"{k} {v}" for k, v in S.counts().items()))

    from demo_seed_kit import ensure_tenant, finish
    app_id, users_tid, _ufmap, _owner = ensure_tenant(cfg)
    if "--verify-only" in sys.argv:      # read back and compare, write nothing
        verify(domain_tables(app_id, users_tid), S)
        return 0
    print("schema:")
    T = schema(app_id)
    own_text(T["Deliveries"], "Site address")     # before the rows: they write it
    print("emptying the domain tables:")
    have = domain_tables(app_id, users_tid)
    import seed_demo_northfield_s5 as S5
    S5.stop(cfg, have)                           # or every row written below runs an automation
    for name in ["Field gallery"] + list(reversed(list(T))):   # children first: fewer cascades
        tid = have.get(name)
        if tid:
            n = empty(tid)
            if n:
                print(f"  - {name}: {n} rows")
    print("rows:")
    files = Files()
    ids = write_rows(T, S, files)
    docs, _wo = workshop_rows(T, ids)
    document_rows(T, ids, docs, S)
    print("computed fields:")
    computed_fields(T)
    print("field gallery:")
    gallery.NAME = "Field gallery"
    gctx = {"cfg": cfg, "app_id": app_id, "T": {"kli": T["Customers"], "rez": T["Bookings"]},
            "F": {"rez": {"Days": _fid(T["Bookings"], "Days")}, "kli": {"City": _fid(T["Customers"], "City")}},
            "LAYOUTS": {}, "PG": {}, "PAGES": {}, "SECTIONS": []}
    gallery_tid = gallery.add_field_examples(gctx, H)["fld"]
    T["Field gallery"] = gallery_tid
    print("numbering:")
    for name, tid in T.items():
        if name != "Field gallery":
            renumber(tid)
    print("rules:")
    rules(cfg.tenant_id, T)
    print("pages (S3):")
    import seed_demo_northfield_pages as pages
    pages.build_and_write(cfg, {k: v for k, v in T.items() if k != "Field gallery"})
    print("verify:")
    verify(T, S)
    print("automations (S5):")
    S5.morning(T)
    S5.start(cfg, T, pages.Fields(T))
    H.clear_seed_history(cfg.tenant_id, app_id)
    finish(cfg)
    counts = {name: _count(tid) for name, tid in T.items()}
    print("rows per table: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    print(f"seed run time: {time.time() - t0:.0f} s")
    return 0


def _fid(tid, name):
    return next(f["id"] for f in table_fields(tid) if f["name"] == name)


def _count(tid):
    return _br_j(f"/api/database/rows/table/{int(tid)}/?size=1").get("count")


if __name__ == "__main__":
    raise SystemExit(main())
