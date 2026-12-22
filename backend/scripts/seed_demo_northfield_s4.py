# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_northfield_s4.py -- T2396 S4: the rest of the rental demo.

Logistics (Deliveries), Workshop (Service, Parts, Attachment workshop), Finance
(Invoices, Customers, Reports), Team and Admin (Documents, Field gallery) of
_t2396/APP_MAP.md section 4 (P14-P23); the cards Invoice, Service order, Delivery,
Employee and Part of section 4b and their forms; the four role logins; money shown
as money everywhere. seed_demo_northfield_pages.build_and_write() calls in here, so
the same command that rewrites S3 rewrites this.

Three things here are not pages, and each says why where it is done:
  * extra_schema()  -- the fields the pages need that the S2 schema has no reason to
                       carry (the "demo stand-in" behind "me" for the Visitor, the
                       holidays the service calendar marks, a category per booking);
  * money()         -- every money field gets "€" and thousands separators at the
                       FIELD, so tiles, tables, charts and pivots inherit one format
                       instead of each widget repeating it;
  * role_logins()   -- one account per role (Office, Yard, Mechanic, Driver), made the
                       way the Users screen makes one. Passwords: ROLE_LOGINS.txt,
                       0600, next to the tenant data on the serving host; never printed.
"""
import json
import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from demo_seed_kit import (                               # noqa: E402
    DATE, EMAIL, RL_DEFAULT_ID, RULES_GREEN, RULES_NEUTRAL, RULES_ZERO_GOOD, batch_rows, cond,
    data_widget, ensure_login, ensure_table, filters, record_form, record_layout, table_fields,
    tables_by_name, wid,
)
import demo_rental_story as story                         # noqa: E402
import seed_demo_ux as H                                  # noqa: E402
from seed_demo_northfield import CATEGORY, computed       # noqa: E402
from seed_demo_northfield_pages import (                  # noqa: E402
    DRIVER, MECH, OFFICE, VISITOR, YARD, btn, cells, chart, csec, fsec, history_sec, label_pdf, linked,
    mkpage, open_form, psec, set_values, stat, table, table_tc, tabs_cfg,
)
from seed_demo_ux_showcase import _prodtree_config        # noqa: E402

from backend import tenant_manager as tm                  # noqa: E402
from backend import tenant_paths as tp                    # noqa: E402
from backend.baserow_admin import _br_j                   # noqa: E402

FORM_PLAN = "fm_plan_delivery"
FORM_ADD_PART = "fm_add_part"
FORM_SERVICE = "fm_service_order"
HOLIDAYS = "Public holidays"

# Who signs in for each role: employees of the story, by their Employees.Email (the
# people map matches the login on it, so "me" filters and the Driver's row rule find them).
ROLE_PEOPLE = (("Office", OFFICE, "Emma Clarke"), ("Yard", YARD, "Paul Harris"),
               ("Mechanic", MECH, "Ryan Brooks"), ("Driver", DRIVER, "Daniel Kraus"))
# The Visitor walks the mechanic's and the driver's day as these two people (APP_MAP 3).
# Olivia: the story gives her two stops on its first day and Daniel one.
STAND_IN = {"Mechanic": story.MY_DAY_MECHANIC, "Driver": "Olivia Hart"}

# Money fields, per table: plain numbers and formulas alike carry "€" at the field.
MONEY_FIELDS = {
    "Equipment": ("Daily rate", "Deposit", "Replacement value", "Revenue 12 m"),
    "Customers": ("Credit limit", "Turnover 12 m", "Open balance"),
    "Bookings": ("Daily rate", "Transport fee", "Value", "Billable value", "Invoiced net", "Open amount"),
    "Invoices": ("Other charges", "Hire amount", "Transport", "Net", "VAT", "Gross", "Open amount"),
    "Parts": ("Unit price",),
    "Parts used": ("Line cost",),
    "Service orders": ("Parts cost", "Labour cost", "Total cost"),
    "Monthly figures": ("Revenue",),
}


# A bare number says nothing on a card: the unit stands at the field, so every page, card
# and print shows it.
UNIT_FIELDS = {
    "h": {"Equipment": ("Hour meter", "Hours to next service", "Hours at last service"),
          "Handovers": ("Hours out", "Hours in", "Hours used"), "Service orders": ("Hour meter", "Labour hours")},
    "%": {"Equipment": ("Utilisation 12 m",), "Customers": ("Credit used",), "Monthly figures": ("Utilisation %",)},
    "days": {"Equipment": ("Rented days 12 m",), "Invoices": ("Days to pay",)},
    "t": {"Vehicles": ("Capacity [t]",)},
    "pcs": {"Parts": ("In stock", "Reorder level", "Used"), "Parts used": ("Qty",)},
}


VISITOR_NAME = "Demo visitor"


def email_of(name):
    first, last = name.split(" ", 1)
    return f"{first.lower()}.{last.lower()}@northfield.example"


# --------------------------------------------------------------- schema ---

def extra_schema(app_id, T, visitor_email):
    """Idempotent: a field that is there is left alone, the holiday rows are rewritten."""
    computed(T["Employees"], [("Demo stand-in", EMAIL)])
    emp = {r["Full name"]: r["id"] for r in H.all_rows(T["Employees"])}
    if VISITOR_NAME not in emp:
        # The people table is the panel's map from a login to a person. A login without a row
        # leaves {{currentUser}} on a link unresolved: the condition is dropped with a warning
        # on every read (GlitchTip 387-391). Not active, no job: the Visitor is not staff.
        batch_rows(T["Employees"], [{"Full name": VISITOR_NAME, "Email": visitor_email, "Active": False}])
    H.patch_rows(T["Employees"], [(rid, {"Demo stand-in": visitor_email if name in STAND_IN.values() else ""})
                                  for name, rid in emp.items()])
    login = "join(totext(lookup('%s', 'Demo stand-in')), '')"
    computed(T["Service orders"], [
        ("Equipment photo", {"type": "lookup", "through_field_name": "Equipment", "target_field_name": "Photo"}),
        ("Mechanic stand-in", {"type": "formula", "formula": login % "Mechanic"})])
    computed(T["Service work"], [("Mechanic stand-in", {"type": "formula", "formula": login % "Mechanic"})])
    computed(T["Deliveries"], [("Driver stand-in", {"type": "formula", "formula": login % "Driver"})])
    computed(T["Bookings"], [("Category", {"type": "formula", "formula":
                                           "join(totext(lookup('Equipment', 'Category')), '')"})])
    computed(T["Parts used"], [
        ("Used on", {"type": "formula", "formula": "max(lookup('Service order', 'Done on'))"}),
        ("Work kind", {"type": "formula", "formula": "join(totext(lookup('Service order', 'Kind')), '')"})])
    T[HOLIDAYS], _f, _c = ensure_table(app_id, tables_by_name(app_id), HOLIDAYS, "Holiday", [("Date", DATE)])
    old = [r["id"] for r in H.all_rows(T[HOLIDAYS])]
    if old:
        _br_j(f"/api/database/rows/table/{int(T[HOLIDAYS])}/batch-delete/", "POST", {"items": old})
    today = story.dt.date.fromisoformat(os.environ.get("DEMO_TODAY") or story.dt.date.today().isoformat())
    rows = [{"Holiday": name, "Date": day.isoformat()}
            for year in (today.year - 1, today.year, today.year + 1)
            for day, name in sorted(story.berlin_holidays(year).items())]
    batch_rows(T[HOLIDAYS], rows)
    print(f"  -> S4 schema: stand-ins, photos, categories, {len(rows)} public holidays")


def money(T):
    """'€' and 1,234.50 on every money field (a formula is patched with its own formula,
    which Baserow requires to change a formula field's number format)."""
    n = 0
    for name, fields in MONEY_FIELDS.items():
        by = {f["name"]: f for f in table_fields(T[name])}
        for fname in fields:
            fd = by.get(fname)
            if fd is None:
                raise SystemExit(f"ABORT: money field {name}.{fname} does not exist")
            if fd.get("number_prefix") == "€" and fd.get("number_separator") == "COMMA_PERIOD":
                continue
            body = {"number_prefix": "€", "number_separator": "COMMA_PERIOD"}
            if fd["type"] == "formula":
                body.update({"type": "formula", "formula": fd["formula"]})
            _br_j(f"/api/database/fields/{fd['id']}/", "PATCH", body)
            n += 1
    print(f"  -> money format set on {n} field(s)")


def units(T):
    n = 0
    for unit, tables in UNIT_FIELDS.items():
        for name, fields in tables.items():
            by = {f["name"]: f for f in table_fields(T[name])}
            for fname in fields:
                fd = by.get(fname)
                if fd is None:
                    raise SystemExit(f"ABORT: unit field {name}.{fname} does not exist")
                if fd.get("number_suffix") == unit:
                    continue
                body = {"number_suffix": unit}
                if fd["type"] == "formula":
                    body.update({"type": "formula", "formula": fd["formula"]})
                _br_j(f"/api/database/fields/{fd['id']}/", "PATCH", body)
                n += 1
    print(f"  -> unit set on {n} field(s)")


def price_sight(cfg, T):
    """Workshop costs are prices too, and the Driver sees no prices (APP_MAP 3). S2 hid
    the price fields; a cost computed from HOURS (Labour cost) does not inherit that, so
    the cost fields are named here outright."""
    hide = {"roleAccess": [OFFICE, YARD, MECH, VISITOR]}
    for tname, names in (("Service orders", ("Labour cost", "Parts cost", "Total cost")),
                         ("Parts used", ("Line cost",)), ("Monthly figures", ("Revenue",))):
        ids = {x["name"]: x["id"] for x in table_fields(T[tname])}
        H.write_field_meta(cfg.tenant_id, T[tname], {"field_%d" % ids[n]: hide for n in names})
    print("  -> workshop costs hidden from the Driver")


def role_logins(cfg):
    """One account per role. A password already on file is kept (the nightly reset must
    not lock a presenter out); a new one is random. Never printed."""
    users_tid, fmap = tm.tenant_users_table(cfg.tenant_id)
    path = os.path.join(tp.tenant_data_root(cfg.tenant_id), "ROLE_LOGINS.txt")
    have = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            parts = line.split()
            if len(parts) == 3:
                have[parts[1]] = parts[2]
    lines = []
    for label, role, person in ROLE_PEOPLE:
        email = email_of(person)
        pw = have.get(email) or secrets.token_urlsafe(12)
        if not ensure_login(cfg.tenant_id, users_tid, fmap, email, person, role, False, pw):
            raise SystemExit(f"ABORT: login for {label} could not be made")
        lines.append(f"{label} {email} {pw}\n")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.writelines(lines)
    os.chmod(path, 0o600)
    print(f"  -> role logins: {', '.join(p for _l, _r, p in ROLE_PEOPLE)} ({path}, 0600)")


# --------------------------------------------------------------- filters ---

def me_or_stand_in(f, table, link, stand_in):
    """"me" for a person who signs in, the stand-in's rows for the Visitor (APP_MAP 3):
    link has {{currentUser}} (resolved to the caller's Employees row) OR the stand-in
    formula equals the caller's login address."""
    return {"id": "g" + secrets.token_hex(3), "type": "group", "logicalOperator": "or", "conditions": [
        cond(f(table, link)[6:], "LinkToAnotherRecord", "link_row_has", "{{currentUser}}", link),
        cond(f(table, stand_in)[6:], "Formula", "equal", "{{currentUser.email}}", stand_in)]}


def me_employee(f):
    E = "Employees"
    return {"logicalOperator": "and", "conditions": [       # the Visitor's own row is not a mechanic's
        cond(f(E, "Job")[6:], "SingleSelect", "equal", "Mechanic", "Job"),
        {"id": "g" + secrets.token_hex(3), "type": "group", "logicalOperator": "or", "conditions": [
            cond(f(E, n)[6:], "Email", "equal", "{{currentUser.email}}", n) for n in ("Email", "Demo stand-in")]}]}


# ----------------------------------------------------------------- pages ---

def full_months(f, table, field, uidt="Date"):
    """The twelve months Monthly figures has. The story starts in the middle of the month
    before them, with the opening service of every machine on its first days: drawn as a
    month, that piece reads as a peak in parts and a slump in bookings."""
    t = story.dt.date.fromisoformat(os.environ.get("DEMO_TODAY") or story.dt.date.today().isoformat())
    first = story.dt.date(t.year - (t.month < 12), t.month % 12 + 1, 1)
    return cond(f(table, field)[6:], uidt, "date_is_on_or_after", f"exact_date::{first}", field)


def pivot(x, y, w, h, tid, title, rows_field, metrics, flt=None):
    return {"id": wid(), "type": "pivot", "x": x, "y": y, "w": w, "h": h, "config": {
        "tableId": str(tid), "title": title, "titleMode": "visible", "filters": flt or filters(),
        "rows": {"fieldId": rows_field, "dateBucket": "month", "order": "asc"}, "metrics": metrics}}


def axis(widget, **x):
    """Change the category axis of a chart() widget (`x` is chart()'s grid position)."""
    widget["config"]["x"].update(x)
    return widget


def per_value(f, table, field, values, agg, value_field, uidt="SingleSelect"):
    """One pivot column per value: a metric with its own filter (the pivot has rows only)."""
    return [{"_id": "m%d" % i, "label": v, "agg": agg, "fieldId": value_field,
             "filter": filters(cond(f(table, field)[6:], uidt, "equal", v, field))}
            for i, v in enumerate(values)]


def pages(T, F):
    f = F
    D, SO, P, PU, INV, C, B, E, EMP = ("Deliveries", "Service orders", "Parts", "Parts used", "Invoices",
                                       "Customers", "Bookings", "Equipment", "Employees")

    def c(table, field, uidt, op, value=""):
        return cond(f(table, field)[6:], uidt, op, value, field)

    PG = {}
    cats = [x for x, _c in CATEGORY[:5]]

    # ------------------------------------------------------------ P14 Deliveries
    dl_cols = [f(D, x) for x in ("Delivery no.", "Kind", "Date", "Time window", "Customer", "Site address",
                                 "Driver", "Vehicle", "Status")]
    dl_tabs = tabs_cfg([
        ("t_today", "Today", "CalendarCheck", [c(D, "Date", "Date", "date_is", "today")]),
        ("t_tom", "Tomorrow", "CalendarPlus", [c(D, "Date", "Date", "date_is", "tomorrow")]),
        ("t_week", "This week", "CalendarRange", [c(D, "Date", "Date", "date_is", "this_week")]),
        ("t_done", "Done", "CheckCheck", [c(D, "Status", "SingleSelect", "equal", "Delivered")])],
        default="t_today")
    vh = data_widget(0, 0, 24, 20, T["Vehicles"], "gallery", {
        "photoFieldId": f("Vehicles", "Photo"), "cardSize": "S", "recordLayoutId": RL_DEFAULT_ID, "allowEnlarge": True,
        "slot1FieldId": f("Vehicles", "Plate"),
        "slot2Fields": cells(f("Vehicles", "Kind"), f("Vehicles", "Capacity [t]")),
        "lines": [{"size": "main", "visibility": "always", "fields": [{"fieldId": f("Vehicles", "Plate")}]}] + [
            {"size": "sub", "visibility": "always", "fields": [{"fieldId": f("Vehicles", x)}]}
            for x in ("Kind", "Capacity [t]")]},
        name="Vehicles", record_layout_id=RL_DEFAULT_ID)
    PG["nf_deliveries"] = mkpage("nf_deliveries", [
        psec("Today's routes", "Every stop of the day from the North yard and back", "Route", [
            data_widget(0, 0, 24, 44, T[D], "route", {
                "locationFieldId": f(D, "Site address"), "labelFieldId": f(D, "Delivery no."),
                "start": json.dumps(story.DEPOT, ensure_ascii=False), "endMode": "same",
                "strategy": "time", "orderFieldId": f(D, "Stop order"), "recordLayoutId": RL_DEFAULT_ID},
                name="Today's routes", record_layout_id=RL_DEFAULT_ID,
                dev_filter=filters(c(D, "Date", "Date", "date_is", "today")),
                sort=[{"id": f(D, "Stop order"), "desc": False}])]),
        psec("Deliveries", "Plan delivery opens the form; a row opens the stop", "Truck", [
            table(0, 0, 24, 30, T[D], dl_cols, "Deliveries", sort=[{"id": f(D, "Date"), "desc": True}],
                  tabs=dl_tabs, form=FORM_PLAN, widths={f(D, k): w for k, w in (
                      ("Delivery no.", 130), ("Kind", 100), ("Date", 110), ("Time window", 110), ("Customer", 340),
                      ("Site address", 380), ("Driver", 140), ("Vehicle", 110), ("Status", 120))})]),
        psec("Vehicles", "Our three trucks", "Truck", [vh], collapsed=True),
    ])

    # ------------------------------------------------------------ P15 Service
    so_cols = [f(SO, x) for x in ("Order", "Equipment", "Kind", "Mechanic", "Planned date", "Done on",
                                  "Status", "Total cost")]
    so_tabs = tabs_cfg([
        ("t_open", "Open", "CircleDot", [c(SO, "Status", "SingleSelect", "not_equal", "Done")]),
        ("t_int", "Interval service", "Gauge", [c(SO, "Kind", "SingleSelect", "equal", "Interval service")]),
        ("t_stat", "Statutory", "ShieldCheck", [c(SO, "Kind", "SingleSelect", "equal", "Statutory inspection")]),
        ("t_dmg", "Damage", "TriangleAlert", [c(SO, "Kind", "SingleSelect", "equal", "Damage repair")]),
        ("t_done", "Done", "CheckCheck", [c(SO, "Status", "SingleSelect", "equal", "Done")])], default="t_open")
    kinds = ("Interval service", "Statutory inspection", "Damage repair", "Wear repair")
    PG["nf_service"] = mkpage("nf_service", [
        psec("Service", "What the workshop has on, and what is due", "Wrench", [
            stat(0, 0, T[E], "Service due < 25 h", "Hours to next service below 25",
                 [c(E, "Service interval [h]", "Number", "not_empty"),
                  c(E, "Hours to next service", "FormulaNumber", "lower_than", "25")], RULES_ZERO_GOOD),
            stat(6, 0, T[E], "Inspections due in 30 days", "Statutory inspection valid until within 30 days",
                 [c(E, "Inspection valid until", "FormulaDate", "date_is_on_or_before", "days_from_now::30")],
                 RULES_ZERO_GOOD),
            stat(12, 0, T[SO], "In progress", "Orders a mechanic works on",
                 [c(SO, "Status", "SingleSelect", "equal", "In progress")], RULES_NEUTRAL),
            stat(18, 0, T[SO], "Waiting for parts", "Orders stopped by a missing part",
                 [c(SO, "Status", "SingleSelect", "equal", "Waiting for parts")], RULES_ZERO_GOOD),
            table(0, 8, 24, 30, T[SO], so_cols, "Service orders",
                  sort=[{"id": f(SO, "Planned date"), "desc": True}], tabs=so_tabs, form=FORM_SERVICE, widths={f(SO, "Kind"): 180, f(SO, "Equipment"): 260}),
        ]),
        psec("Service calendar", "Planned work by day; public holidays in Berlin are marked", "CalendarDays", [
            data_widget(0, 0, 16, 34, T[SO], "calendar", {
                "dateFieldId": f(SO, "Planned date"), "dateFieldLabel": "Planned date",
                "titleFieldId": f(SO, "Equipment"), "titleFieldLabel": "Equipment",
                "labelImageFieldId": f(SO, "Equipment photo"), "labelImageSide": "left",
                "defaultWeekendMode": "collapse", "eventSize": "M", "size": "auto",
                "recordLayoutId": RL_DEFAULT_ID,
                "colorRules": {"backgroundField": f(SO, "Kind"), "background": [], "leftBorder": []},
                "specialDays": {"tableId": str(T[HOLIDAYS]), "dateFieldId": f(HOLIDAYS, "Date"),
                                "labelFieldId": f(HOLIDAYS, "Holiday")}},
                name="Service calendar", record_layout_id=RL_DEFAULT_ID),
            chart(16, 0, 8, 12, T[SO], "progress", "Service orders planned this month", f(SO, "Status"),
                  "Status", legend="bottom", progress={"label": "count", "roles": {"Done": "done"}},
                  filters=filters(c(SO, "Planned date", "Date", "date_is", "this_month"))),
        ]),
        psec("Repair cost", "Total cost per month, by kind of work", "Euro", [
            pivot(0, 0, 24, 24, T[SO], "Repair cost per month", f(SO, "Done on"),
                  per_value(f, SO, "Kind", kinds, "sum", f(SO, "Total cost")),
                  filters(full_months(f, SO, "Done on")))], collapsed=True),
    ])

    # ------------------------------------------------------------ P16 Parts
    PG["nf_parts"] = mkpage("nf_parts", [
        psec("Parts", "Stock in the workshop; a card opens the part", "Package", [
            stat(0, 0, T[P], "Below reorder level", "In stock at or under the reorder level",
                 [c(P, "Stock state", "Formula", "equal", "Low")], RULES_ZERO_GOOD,
                 lst=[f(P, x) for x in ("Part no.", "Name", "In stock", "Reorder level", "Supplier")]),
            data_widget(0, 8, 24, 36, T[P], "gallery", {
                "photoFieldId": f(P, "Photo"), "cardSize": "S", "recordLayoutId": RL_DEFAULT_ID,
                "allowEnlarge": True, "allowUserSearch": True, "userFilterButton": True,
                "slot1FieldId": f(P, "Name"),
                "slot2Fields": cells(f(P, "Part no."), f(P, "In stock"), f(P, "Stock state")),
                "lines": [{"size": "main", "visibility": "always", "fields": [{"fieldId": f(P, "Name")}]}] + [
                    {"size": "sub", "visibility": "always", "fields": [{"fieldId": f(P, x)}]}
                    for x in ("Part no.", "In stock", "Stock state")]},
                name="Parts", record_layout_id=RL_DEFAULT_ID, sort=[{"id": f(P, "Part no."), "desc": False}]),
        ]),
        psec("Stock list and labels", "Select parts and press the printer: one barcode label per part", "Barcode", [
            table(0, 0, 24, 30, T[P], [f(P, x) for x in ("Part no.", "Name", "Supplier", "In stock", "Reorder level",
                                                         "Stock state")],
                  "Stock list", sort=[{"id": f(P, "Part no."), "desc": False}],
                  extra={"rowHeight": 1, "pdf": label_pdf(f(P, "Part no."), "Part no.", "code128")},
                  widths={f(P, "Part no."): 190, f(P, "Name"): 280, f(P, "Supplier"): 200},
                  codes={f(P, "Part no."): "code128"})], collapsed=True),
        psec("Parts used", "Quantity per month, by kind of work", "BarChart3", [
            pivot(0, 0, 24, 24, T[PU], "Parts used per month", f(PU, "Used on"),
                  # an inspection uses no parts: its column would be all 0
                  per_value(f, PU, "Work kind", [k for k in kinds if k != "Statutory inspection"], "sum",
                            f(PU, "Qty"), uidt="Formula"),
                  filters(full_months(f, PU, "Used on", "FormulaDate")))], collapsed=True),
    ])

    # ------------------------------------------------------------ P17 Attachment workshop
    WP = "Work order parts"
    fe = F.fmap(WP)
    wp_cols = [f(WP, x) for x in ("Number", "Name", "Type", "Quantity", "Progress [%]", "State", "Work order")]
    wp_tabs = tabs_cfg([(k, v, icon, [c(WP, "State", "SingleSelect", "equal", v)])
                        for k, v, icon in (("t_todo", "To do", "Circle"), ("t_run", "In progress", "Play"),
                                           ("t_done", "Finished", "Check"))])
    prog = {"legend": "bottom", "progress": {"label": "count", "roles": {"Finished": "done"}}}
    PG["nf_attach"] = mkpage("nf_attach", [
        psec("What can I work on", "Parts whose previous step is done; a click opens the part", "Hammer", [
            data_widget(0, 0, 24, 30, T[WP], "prodtree", _prodtree_config(fe, "work"),
                        name="What can I work on")]),
        psec("Structure", "Every work order, part by part", "Network", [
            data_widget(0, 0, 24, 30, T[WP], "prodtree", _prodtree_config(fe, "advanced"), name="Structure"),
            chart(0, 30, 24, 22, T[WP], "progress", "Progress by work order", f(WP, "Work order"), "Work order",
                  group={"fieldId": f(WP, "State"), "fieldLabel": "State"}, **prog)], collapsed=True),
        psec("Part list", "Every part with its progress", "ListChecks", [
            table(0, 0, 24, 28, T[WP], wp_cols, "Part list", sort=[{"id": f(WP, "Number"), "desc": False}],
                  tabs=wp_tabs, extra={"fieldFormats": {f(WP, "Progress [%]"): {"progressMode": "barValue"}}})]),
    ])

    # ------------------------------------------------------------ P18 Invoices
    inv_cols = [f(INV, x) for x in ("Number", "Customer", "Kind", "Issued on", "Payment due", "Net", "Gross",
                                    "Paid on", "Status")]
    inv_tabs = tabs_cfg([(k, v, icon, [c(INV, "Status", "SingleSelect", "equal", v)])
                         for k, v, icon in (("t_iss", "Issued", "Send"), ("t_over", "Overdue", "AlarmClock"),
                                            ("t_paid", "Paid", "CheckCheck"))])
    gross = f(INV, "Gross")
    paid_when = lambda st: filters(c(INV, "Status", "SingleSelect", "equal", st))   # noqa: E731
    PG["nf_invoices"] = mkpage("nf_invoices", [
        psec("Invoices", "Issued, paid and overdue; a row opens the invoice, which prints", "Receipt", [
            stat(0, 0, T[INV], "Issued this month", "Gross of invoices issued this month",
                 [c(INV, "Issued on", "Date", "date_is", "this_month")], RULES_NEUTRAL,
                 aggregation="sum", field=gross),
            stat(6, 0, T[INV], "Paid this month", "Gross paid this month",
                 [c(INV, "Paid on", "Date", "date_is", "this_month")], RULES_GREEN,
                 aggregation="sum", field=gross),
            stat(12, 0, T[INV], "Overdue", "Unpaid after the due date",
                 [c(INV, "Status", "SingleSelect", "equal", "Overdue")], RULES_ZERO_GOOD),
            stat(18, 0, T[INV], "Average days to pay", "From issue to payment, paid invoices",
                 [c(INV, "Paid on", "Date", "not_empty")], RULES_NEUTRAL,
                 aggregation="avg", field=f(INV, "Days to pay"), suffix=" days"),
            table(0, 8, 24, 32, T[INV], inv_cols, "Invoices", sort=[{"id": f(INV, "Issued on"), "desc": True}],
                  tabs=inv_tabs),
        ]),
        psec("Per month", "Gross by month and status", "BarChart3", [
            pivot(0, 0, 16, 24, T[INV], "Invoices per month", f(INV, "Issued on"), [
                {"_id": "m1", "label": "Invoices", "agg": "count"},
                {"_id": "m2", "label": "Gross", "agg": "sum", "fieldId": gross},
                {"_id": "m3", "label": "Paid", "agg": "sum", "fieldId": gross, "filter": paid_when("Paid")},
                {"_id": "m4", "label": "Overdue", "agg": "sum", "fieldId": gross, "filter": paid_when("Overdue")}]),
            chart(16, 0, 8, 24, T[INV], "pie", "Invoices by status", f(INV, "Status"), "Status")]),
    ])

    # ------------------------------------------------------------ P19 Customers
    PG["nf_customers"] = mkpage("nf_customers", [
        psec("Customers", "Pick a customer to open the card", "Building2", [
            {"id": wid(), "type": "master_detail", "x": 0, "y": 0, "w": 24, "h": 48, "config": {
                "recordLayoutId": RL_DEFAULT_ID,
                "envelope": {"_v": 2, "type": "data",
                             "shared": {"databaseId": "baserow", "tableId": str(T[C]),
                                        "developerFilter": filters(), "permissions": {}},
                             "views": [{"viewId": "default", "name": "Customers", "type": "list",
                                        "userFilter": {}, "visibleFields": [],
                                        "sort": [{"id": f(C, "Turnover 12 m"), "desc": True}], "group": [],
                                        "typeConfig": {
                                            "slot1FieldId": f(C, "Name"),
                                            "slot2Fields": cells(f(C, "City"), f(C, "Status"), f(C, "Open balance")),
                                            "allowUserSearch": True, "allowUserSort": True,
                                            "userFilterButton": True, "recordLayoutId": RL_DEFAULT_ID}}],
                             "viewAccess": {"enabledTypes": ["list"], "defaultViewId": "default",
                                            "allowUserSwitch": False}}}}]),
        psec("Top 10 customers", "By turnover, last 12 months", "Trophy", [
            axis(chart(0, 0, 24, 22, T[C], "bar", "Top 10 customers by turnover", f(C, "Name"), "Customer",
                       "sum", f(C, "Turnover 12 m"), "Turnover 12 m", orientation="horizontal", legend="none"),
                 sort="value", order="desc", limit=10)]),
    ])

    # ------------------------------------------------------------ P20 Reports
    MF = "Monthly figures"
    rev12 = stat(0, 0, T[MF], "Revenue 12 months", "Net invoiced, last 12 months, against the goal", [],
                 RULES_GREEN, w=12, h=10, aggregation="sum", field=f(MF, "Revenue"),
                 goal={"enabled": True, "target": 1450000},
                 lst=[f(MF, x) for x in ("Month", "Rented machine-days", "Utilisation %", "Revenue")])
    year = [full_months(f, B, "From"), c(B, "From", "Date", "date_is_on_or_before", "today")]
    rented = per_value(f, B, "Category", cats, "sum", f(B, "Billable days"), uidt="Formula")
    PG["nf_reports"] = mkpage("nf_reports", [
        psec("Revenue", "The year in money and in rented days", "TrendingUp", [
            rev12, vs_last_month(12, 0, T, f, w=12, h=10),
            chart(0, 10, 24, 24, T[MF], "bar", "Revenue and utilisation per month", f(MF, "Month start"), "Month",
                  "sum", f(MF, "Revenue"), "Revenue", bucket="month",
                  y2={"agg": "max", "fieldId": f(MF, "Utilisation %"), "fieldLabel": "Utilisation %",
                      "label": "Utilisation %"}, y2Type="line"),
            chart(0, 34, 24, 24, T[B], "bar", "Revenue by category per month", f(B, "From"), "Month",
                  "sum", f(B, "Billable value"), "Revenue", bucket="month", stacking="standard",
                  group={"fieldId": f(B, "Category"), "fieldLabel": "Category"},
                  filters=filters(*year)),
        ]),
        psec("Fleet", "Which machines earn, and where the fleet stands", "Truck", [
            axis(chart(0, 0, 12, 24, T[E], "bar", "Top 10 machines by revenue", f(E, "Name"), "Machine",
                       "sum", f(E, "Revenue 12 m"), "Revenue 12 m", orientation="horizontal", legend="none"),
                 sort="value", order="desc", limit=10),
            chart(12, 0, 12, 24, T[E], "bar", "State by category", f(E, "Category"), "Category",
                  group={"fieldId": f(E, "State"), "fieldLabel": "State"}, stacking="100"),
            pivot(0, 24, 24, 24, T[B], "Rented days per month", f(B, "From"), rented,
                  filters(*year)),
        ], collapsed=True),
        psec("Customers", "Who brings the money, and how they get the machines", "Users", [
            chart(0, 0, 10, 24, T[C], "donut", "Turnover by customer type", f(C, "Type"), "Type",
                  "sum", f(C, "Turnover 12 m"), "Turnover 12 m"),
            chart(10, 0, 14, 24, T[B], "bar", "Bookings per month by transport", f(B, "From"), "Month",
                  bucket="month", group={"fieldId": f(B, "Transport"), "fieldLabel": "Transport"},
                  filters=filters(*year)),
        ], collapsed=True),
        psec("Sales", "From the first question to the booking", "Inbox", [
            axis(chart(0, 0, 10, 24, T["Enquiries"], "bar", "Enquiries by status", f("Enquiries", "Status"),
                       "Status", orientation="horizontal", legend="none"), sort="options"),
            chart(10, 0, 14, 24, T["Enquiries"], "line", "Enquiries per month", f("Enquiries", "Received on"),
                  "Month", bucket="month", filters=filters(full_months(f, "Enquiries", "Received on"))),
        ], collapsed=True),
    ])

    # ------------------------------------------------------------ P21 Team
    staff = filters(cond(f(EMP, "Active")[6:], "Checkbox", "boolean", "true", "Active"))    # not the Visitor's login row
    PG["nf_team"] = mkpage("nf_team", [
        psec("Our team", "Twelve people in two yards; a card opens the person", "Users", [
            data_widget(0, 0, 24, 34, T[EMP], "gallery", {
                "photoFieldId": f(EMP, "Photo"), "cardSize": "M", "recordLayoutId": RL_DEFAULT_ID,
                "allowEnlarge": True, "slot1FieldId": f(EMP, "Full name"),
                "slot2Fields": cells(f(EMP, "Job"), f(EMP, "Yard"), f(EMP, "Phone")),
                "lines": [{"size": "main", "visibility": "always", "fields": [{"fieldId": f(EMP, "Full name")}]}] + [
                    {"size": "sub", "visibility": "always", "fields": [{"fieldId": f(EMP, x)}]}
                    for x in ("Job", "Yard", "Phone")]},
                name="Our team", record_layout_id=RL_DEFAULT_ID, dev_filter=staff, sort=[{"id": f(EMP, "Started on"), "desc": False}])]),
        psec("Who reports to whom", "", "Network", [
            {"id": wid(), "type": "tree", "x": 0, "y": 0, "w": 24, "h": 30, "config": {
                "title": "Who reports to whom", "titleMode": "hidden", "tableId": str(T[EMP]),
                "parentFieldId": f(EMP, "Reports to"), "slot1FieldId": f(EMP, "Full name"),
                "extraFieldId": f(EMP, "Job"), "slot2Fields": cells(f(EMP, "Job"), f(EMP, "Yard")), "filters": staff,
                "rowHeight": 2, "startOpen": "all", "showCounts": True, "recordLayoutId": RL_DEFAULT_ID}}]),
    ])

    # ------------------------------------------------------------ P22 Documents
    DOC = "Documents"
    PG["nf_documents"] = mkpage("nf_documents", [
        psec("Documents", "Manuals, certificates, drawings and 3D models; files preview in the row", "FileText", [
            table(0, 0, 24, 40, T[DOC], [f(DOC, x) for x in ("Document", "Kind", "Version", "Date", "Files",
                                                              "Equipment", "Work order")],
                  "Documents", sort=[{"id": f(DOC, "Date"), "desc": True}],
                  group=[{"fieldId": f(DOC, "Kind"), "fieldName": "Kind", "desc": False}],
                  extra={"rowHeight": 1}, widths={f(DOC, "Document"): 300, f(DOC, "Equipment"): 260})]),
    ])
    return PG


def vs_last_month(x, y, T, f, w=6, h=10):
    """Revenue this month against last month, in % -- its own tile, because a tile's
    comparison is ANDed with its filter and "this month" leaves last month empty."""
    INV = "Invoices"

    def src(token, *more):
        return {"tableId": str(T[INV]), "field": f(INV, "Net"), "fn": "sum",
                "filters": filters(cond(f(INV, "Issued on")[6:], "Date", "date_is", token, "Issued on"), *more)}
    # Like for like: month-to-date against the same days of last month -- the whole of
    # November against 18 days of December reads as a slump that is only the calendar.
    same_days = cond(f(INV, "Issued on")[6:], "Date", "date_is_on_or_before", "days_ago::30", "Issued on")
    s = stat(x, y, T[INV], "Revenue vs last month", "Month to date against the same days last month",
             [], [{"id": "up", "operator": ">=", "value": "0", "color": "#22c55e", "applyBg": True},
                  {"id": "otherwise", "operator": "otherwise", "color": "#f59e0b", "applyBg": True}],
             w=w, h=h, decimals=0, suffix="%", prefix=None)
    s["config"]["multiAgg"] = {"sources": {"A": src("this_month"), "B": src("last_month", same_days)},
                               "formula": "(A-B)/B*100"}
    s["config"]["onClick"] = {"action": "none"}
    return s


# ------------------------------------------------------------ record cards ---

def layouts(T, F):
    f = F
    out = {}
    INV, SO, D, EMP, P = "Invoices", "Service orders", "Deliveries", "Employees", "Parts"

    # Invoice
    fm = F.fmap(INV)
    inv = record_layout(T[INV], fm, [("Invoice", [("Number", 6)])])
    first = fsec(T[INV], 0, "Invoice", "Receipt", "amber", False, [
        ("Number", 8), ("Kind", 8), ("Status", 8), ("Customer", 12), ("Booking", 12),
        ("Issued on", 8), ("Payment due", 8)], fm)
    inv["layouts"][0]["sections"] = [
        first,
        fsec(T[INV], 1, "Amounts", "Euro", "green", True, [
            ("Hire amount", 8), ("Transport", 8), ("Other charges", 8), ("Net", 8), ("VAT", 8), ("Gross", 8)], fm),
        fsec(T[INV], 2, "Payment", "Banknote", "blue", True, [
            ("Paid on", 8), ("Days to pay", 8), ("Open amount", 8)], fm, below=[
            ("w_pay", 4, {"type": "buttons", "config": {"buttons": [
                btn("b_paid", "Mark paid", "CheckCheck", "green",
                    set_values({f(INV, "Paid on"): {"mode": "dynamic", "src": "today"},
                                f(INV, "Status"): "Paid"}), "Mark this invoice as paid today?")]}})]),
        history_sec("sec_inv_hist", comments=False)]
    out[T[INV]] = inv

    # Service order
    fm = F.fmap(SO)
    so = record_layout(T[SO], fm, [("Order", [("Order", 6)])])
    sw_cols = [f("Service work", x) for x in ("Job no.", "Mechanic", "Start", "End", "Duration", "Kind")]
    pu_cols = [f("Parts used", x) for x in ("Line", "Part", "Qty", "Line cost")]
    so["layouts"][0]["sections"] = [
        fsec(T[SO], 0, "Order", "Wrench", "orange", False, [
            ("Order", 8), ("Kind", 8), ("Mechanic", 8), ("Equipment", 12), ("Planned date", 6), ("Done on", 6),
            ("Hour meter", 8), ("Charge the customer", 8)], fm,
            below=[("w_st", 6, {"type": "stages", "config": {"fieldId": f(SO, "Status")}})]),
        fsec(T[SO], 1, "Work", "Timer", "blue", True, [("Labour hours", 8)], fm, below=[
            ("w_sw", 12, linked(f(SO, "Service work"), T["Service work"], "table", table_tc(sw_cols),
                                "Service work", "v_so_sw"))]),
        csec("sec_so_parts", "Parts", "Package", "purple", True, [
            {"i": "w_pu", "x": 0, "y": 0, "w": 24, "h": 12}, {"i": "w_btn", "x": 0, "y": 12, "w": 24, "h": 4}], {
            "w_pu": linked(f(SO, "Parts used"), T["Parts used"], "table", table_tc(pu_cols), "Parts used",
                           "v_so_pu"),
            "w_btn": {"type": "buttons", "config": {"buttons": [
                btn("b_addpart", "Add part", "PackagePlus", "purple", open_form(T["Parts used"], FORM_ADD_PART))]}}}),
        fsec(T[SO], 3, "Cost", "Euro", "green", True, [("Parts cost", 8), ("Labour cost", 8), ("Total cost", 8)], fm),
        fsec(T[SO], 4, "Photos", "Camera", "slate", True, [("Description", 24, 8), ("Photos", 24, 10)], fm),
        history_sec("sec_so_hist")]
    out[T[SO]] = so

    # Delivery
    fm = F.fmap(D)
    dl = record_layout(T[D], fm, [("Stop", [("Delivery no.", 6)])])
    dst = f(D, "Status")
    dl["layouts"][0]["sections"] = [
        fsec(T[D], 0, "Stop", "MapPin", "blue", False, [
            ("Delivery no.", 8), ("Kind", 8), ("Status", 8), ("Date", 6), ("Time window", 6), ("Stop order", 6),
            ("Vehicle", 6), ("Driver", 12), ("Customer", 12), ("Site address", 24, 12)], fm, below=[
            ("w_btn", 4, {"type": "buttons", "config": {"buttons": [
                btn("b_way", "On the way", "Truck", "orange", set_values({dst: "On the way"})),
                btn("b_done", "Delivered", "CheckCircle2", "green",
                    set_values({dst: "Delivered", f(D, "Delivered at"): {"mode": "dynamic", "src": "now"}}))]}})]),
        fsec(T[D], 1, "Proof", "Camera", "green", True, [("Delivered at", 12), ("Proof photo", 24, 12)], fm),
        history_sec("sec_dl_hist", comments=False)]
    out[T[D]] = dl

    # Employee
    fm = F.fmap(EMP)
    em = record_layout(T[EMP], fm, [("Person", [("Full name", 6)])])
    bk_cols = [f("Bookings", x) for x in ("Number", "Customer", "Equipment", "From", "Status")]
    sw_cols2 = [f("Service work", x) for x in ("Job no.", "Service order", "Start", "Duration", "Kind")]
    em["layouts"][0]["sections"] = [
        fsec(T[EMP], 0, "Person", "UserRound", "amber", False, [
            ("Photo", 8, 14), ("Full name", 16), ("Job", 8), ("Yard", 8), ("Phone", 8), ("Email", 8),
            ("Reports to", 8), ("Started on", 8), ("Shift today", 8), ("Skills", 24)], fm),
        csec("sec_em_bk", "My bookings", "CalendarClock", "blue", True,
             [{"i": "w_bk", "x": 0, "y": 0, "w": 24, "h": 14}],
             {"w_bk": linked(f(EMP, "Bookings advised"), T["Bookings"], "table", table_tc(bk_cols),
                             "Bookings", "v_em_bk", newest=f("Bookings", "From"))}),
        csec("sec_em_sw", "My service work", "Timer", "orange", True,
             [{"i": "w_sw", "x": 0, "y": 0, "w": 24, "h": 14}],
             {"w_sw": linked(f(EMP, "Service work"), T["Service work"], "table", table_tc(sw_cols2),
                             "Service work", "v_em_sw", newest=f("Service work", "Start"))}),
        history_sec("sec_em_hist", comments=False)]
    out[T[EMP]] = em

    # Part
    fm = F.fmap(P)
    pt = record_layout(T[P], fm, [("Part", [("Part no.", 6)])])
    pu_cols2 = [f("Parts used", x) for x in ("Line", "Service order", "Qty", "Used on", "Line cost")]
    pt["layouts"][0]["sections"] = [
        fsec(T[P], 0, "Part", "Package", "purple", False, [
            ("Photo", 8, 12), ("Name", 16), ("Part no.", 8), ("Stock state", 8), ("In stock", 6),
            ("Reorder level", 6), ("Unit price", 6), ("Used", 6), ("Supplier", 12), ("Fits category", 12)], fm),
        csec("sec_pt_used", "Used in", "Wrench", "blue", True, [{"i": "w_pu", "x": 0, "y": 0, "w": 24, "h": 14}],
             {"w_pu": linked(f(P, "Parts used"), T["Parts used"], "table", table_tc(pu_cols2), "Used in",
                             "v_pt_pu", newest=f("Parts used", "Used on"))}),
        history_sec("sec_pt_hist", comments=False)]
    out[T[P]] = pt
    return out


def forms(T, F):
    SO, PU, D = "Service orders", "Parts used", "Deliveries"
    sof = record_form(T[SO], F.fmap(SO), [
        ("Order", [("Order", 12), ("Equipment", 12), ("Kind", 12), ("Mechanic", 12), ("Planned date", 12),
                   ("Status", 12), ("Charge the customer", 12), ("Description", 24, 8)]),
    ], "New service order", required=("Order", "Equipment", "Kind"))
    sof["forms"][0]["formId"] = FORM_SERVICE
    puf = record_form(T[PU], F.fmap(PU), [
        ("Part", [("Line", 12), ("Service order", 12), ("Part", 12), ("Qty", 12)]),
    ], "Add part", required=("Line", "Service order", "Part", "Qty"))
    puf["forms"][0]["formId"] = FORM_ADD_PART
    dlf = record_form(T[D], F.fmap(D), [
        ("Stop", [("Delivery no.", 12), ("Booking", 12), ("Kind", 8), ("Date", 8), ("Time window", 8),
                  ("Driver", 12), ("Vehicle", 12), ("Stop order", 8), ("Status", 8), ("Site address", 24, 10)]),
    ], "Plan delivery", required=("Delivery no.", "Booking", "Kind", "Date"))
    dlf["forms"][0]["formId"] = FORM_PLAN
    return {T[SO]: sof, T[PU]: puf, T[D]: dlf}


# ----------------------------------------------------------- sight / roles ---

PAGES = {
    "deliveries": ("nf_deliveries", "Deliveries", "Truck", [OFFICE, YARD, VISITOR]),
    "service": ("nf_service", "Service", "Wrench", [MECH, OFFICE, VISITOR]),
    "parts": ("nf_parts", "Parts", "Package", [MECH, OFFICE, VISITOR]),
    "attach": ("nf_attach", "Attachment workshop", "Hammer", [MECH, OFFICE, VISITOR]),
    "invoices": ("nf_invoices", "Invoices", "Receipt", [OFFICE, VISITOR]),
    "customers": ("nf_customers", "Customers", "Building2", [OFFICE, VISITOR]),
    "reports": ("nf_reports", "Reports", "TrendingUp", [OFFICE, VISITOR]),
    "team": ("nf_team", "Team", "Users", [OFFICE, YARD, MECH, DRIVER, VISITOR]),
    "documents": ("nf_documents", "Documents", "FileText", [OFFICE, YARD, MECH, VISITOR]),
    "fields": ("pg_ux_fld", "Field gallery", "Shapes", []),     # owner and designer only (ownerOnly)
}
SECTIONS = [
    ("logistics", "Logistics", "Truck", ["deliveries"]),
    ("workshop", "Workshop", "Wrench", ["service", "parts", "attach"]),
    ("finance", "Finance", "Euro", ["invoices", "customers", "reports"]),
    ("team", "Team", "Users", ["team"]),
    ("admin", "Admin", "FolderOpen", ["documents", "fields"]),
]
OWNER_ONLY = {"pg_ux_fld"}
# Workshop tables: the office reads, the mechanic (and the Visitor) work (APP_MAP 3).
WORKSHOP_EDIT = {"Service orders": [MECH, VISITOR], "Service work": [MECH, VISITOR],
                 "Parts": [MECH, VISITOR], "Parts used": [MECH, VISITOR], "Work order parts": [MECH, VISITOR]}
