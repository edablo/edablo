# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_ux_fields.py -- T2369: the demo table "Field examples".

One column for every field type a designer can add, plus the ways one value can look
(plain text, link, link with a text, button; number, bar, bar with the value; plain
address, address with a map). The user manual takes its field pictures here, so the
table lives on a page of demo-ux and on a record card of its own.
Also the roles of the tenant (Office, Service, Driver), which the pictures of
permissions need. Called by seed_demo_ux.py.
"""

import json

from demo_seed_kit import (BOOL, DATE, EMAIL, LINK, LTEXT, MSEL, NUM, PHONE, RL_DEFAULT_ID,
                           SEL, TEXT, D, data_widget, ensure_table, fk, page, record_layout,
                           tables_by_name)

from backend.tenant_settings import save_tenant_roles

NAME = "Field examples"
ROLES = ("Office", "Service", "Driver")
REPORT = "## Yearly service\n\nEverything works. **Two things** to watch:\n\n- left track tension\n- hydraulic oil, change in spring"
SITES = (("Depot Berlin", "Gartenfelder Strasse 29, 13599 Berlin", 52.5466, 13.2389),
         ("Site Potsdam", "Friedrich-Ebert-Strasse 79, 14469 Potsdam", 52.4045, 13.0574),
         ("Site Oranienburg", "Bernauer Strasse 18, 16515 Oranienburg", 52.7547, 13.2430))


def specs(t_kli, t_rez):
    """Fields that need nothing of this table; the calculated ones come after them."""
    return [
        ("Short text", TEXT), ("Long text", LTEXT),
        ("Formatted text", {"type": "long_text", "long_text_enable_rich_text": True}),
        ("Address as text", TEXT), ("Address with a map", TEXT),
        ("Link as text", TEXT), ("Link", {"type": "url"}), ("Link with a text", {"type": "url"}),
        ("Email", EMAIL), ("Phone", PHONE),
        ("Number", NUM(0)),
        ("Price", {"type": "number", "number_decimal_places": 2, "number_separator": "COMMA_PERIOD",
                   "number_prefix": "€ "}),
        ("Paid", {"type": "number", "number_decimal_places": 0, "number_suffix": " %"}),
        ("Paid as a bar", {"type": "number", "number_decimal_places": 0, "number_suffix": " %"}),
        ("Paid as a bar with value", {"type": "number", "number_decimal_places": 0, "number_suffix": " %"}),
        ("Rating", {"type": "rating", "max_value": 5, "color": "dark-orange", "style": "star"}),
        ("Duration", {"type": "duration", "duration_format": "h:mm"}),
        ("Autonumber", {"type": "autonumber"}),
        ("Single select", SEL(("New", "blue"), ("In progress", "orange"), ("Done", "green"))),
        ("Multiple select", MSEL(("Diesel", "brown"), ("Electric", "cyan"), ("Indoor", "purple"), ("Outdoor", "green"))),
        ("Checkbox", BOOL), ("Date", DATE),
        ("Date and time", {"type": "date", "date_format": "EU", "date_include_time": True, "date_time_format": "24"}),
        ("Files", {"type": "file"}),
        ("Customer", LINK(t_kli)), ("Bookings", LINK(t_rez)),
        ("Collaborators", {"type": "multiple_collaborators", "notify_user_when_added": False}),
        ("Created on", {"type": "created_on", "date_format": "EU", "date_include_time": True}),
        ("Last modified", {"type": "last_modified", "date_format": "EU", "date_include_time": True}),
        ("Created by", {"type": "created_by"}), ("Last modified by", {"type": "last_modified_by"}),
        ("UUID", {"type": "uuid"}),
    ]


def add_field_examples(ctx, H):
    """Table, rows, record card and page. Returns {"fld": table id}."""
    tenant, app_id, T, F = ctx["cfg"].tenant_id, ctx["app_id"], ctx["T"], ctx["F"]
    save_tenant_roles(tenant, {"role%d" % i: {"label": ROLES[i - 1] if i <= len(ROLES) else "",
                                              "active": i <= len(ROLES)} for i in range(1, 21)})
    t, f, _ = ensure_table(app_id, tables_by_name(app_id), NAME, "Name", specs(T["kli"], T["rez"]))
    f = H.ensure_fields(t, [
        ("Formula", {"type": "formula", "formula": "field('Price') * 1.19"}),
        ("Formula as a select", {"type": "formula", "formula": "if(field('Paid') >= 100, 'Paid', 'Open')"}),
        ("Button", {"type": "formula", "formula": "button(field('Link as text'), 'Open manual')"}),
        ("Count", {"type": "count", "through_field_id": f["Bookings"]}),
        ("Rollup", {"type": "rollup", "through_field_id": f["Bookings"], "target_field_id": F["rez"]["Days"], "rollup_function": "sum"}),
        ("Lookup", {"type": "lookup", "through_field_id": f["Customer"], "target_field_id": F["kli"]["City"]}),
    ])
    kli = [r["id"] for r in H.all_rows(T["kli"])]
    rez = [r["id"] for r in H.all_rows(T["rez"])]
    items = []
    for i, (name, addr, lat, lng) in enumerate(SITES):
        photo = H.machine_photo(("Mini excavator 1.8 t", "Scissor lift 8 m", "Plate compactor 90 kg")[i])
        up = H.upload_file("example-%d.jpg" % (i + 1), photo[0], "image/jpeg") if photo else None
        manual = "https://docs.example.com/manuals/%d" % (i + 1)
        paid = (35, 70, 100)[i]
        items.append({
            "Name": name, "Short text": ("Gate code 4812", "Ask at the office", "Key at reception")[i],
            "Long text": "Access from the north side only.\nUnloading between 7:00 and 15:00.",
            "Formatted text": REPORT, "Address as text": addr, "Address with a map": json.dumps({"address": addr, "lat": lat, "lng": lng, "src": "coords"}),
            "Link as text": manual, "Link": manual, "Link with a text": manual,
            "Email": ("depot", "potsdam", "oranienburg")[i] + "@northfield.example", "Phone": "+49 30 555 01%02d" % (i + 10),
            "Number": (12, 4, 27)[i], "Price": (1250, 89.5, 12400)[i],
            "Paid": paid, "Paid as a bar": paid, "Paid as a bar with value": paid,
            "Rating": (5, 3, 4)[i], "Duration": (5400, 2700, 12600)[i],
            "Single select": ("New", "In progress", "Done")[i],
            "Multiple select": (["Diesel", "Outdoor"], ["Electric", "Indoor"], ["Diesel"])[i],
            "Checkbox": i != 1, "Date": D(i - 3), "Date and time": D(i) + "T%02d:30:00Z" % (6 + i),
            "Files": [{"name": up, "visible_name": "machine-%d.jpg" % (i + 1)}] if up else [],
            "Customer": [kli[i]], "Bookings": rez[-9:][i * 3:i * 3 + 3]})   # the last ones: the history of the first is photographed
    ids = H.add_missing(t, "Name", items, NAME)
    H.write_field_meta(tenant, t, {
        fk(f, "Address with a map"): {"location": True},
        fk(f, "Link with a text"): {"linkReplacementText": "Open manual"},
    })

    groups = [
        ("Text", ["Name", "Short text", "Long text", "Formatted text", "Email", "Phone"]),
        ("One address, two ways", ["Address as text", "Address with a map"]),
        ("One link, four ways", ["Link as text", "Link", "Link with a text", "Button"]),
        ("Numbers", ["Number", "Price", "Paid", "Paid as a bar", "Paid as a bar with value", "Rating", "Duration", "Autonumber"]),
        ("Choices", ["Single select", "Multiple select", "Checkbox"]),
        ("Dates", ["Date", "Date and time", "Created on", "Last modified"]),
        ("Linked records", ["Customer", "Bookings", "Count", "Rollup", "Lookup"]),
        ("Calculated and system", ["Formula", "Formula as a select", "Collaborators", "Created by", "Last modified by", "UUID"]),
        ("Files", ["Files"]),
    ]
    tall = {"Long text": 8, "Formatted text": 14, "Files": 14, "Address with a map": 6}
    ctx["LAYOUTS"][t] = record_layout(t, f, [
        (title, [(n, 12, tall[n]) if n in tall else (n, 12) for n in names]) for title, names in groups])
    bars = {fk(f, "Paid as a bar"): {"progressMode": "bar"}, fk(f, "Paid as a bar with value"): {"progressMode": "barValue"}}
    ctx["PG"]["pg_ux_fld"] = page("pg_ux_fld", [
        data_widget(0, 14 * i, 24, 14, t, "table", {"fieldFormats": bars}, name=title,
                    visible_fields=[fk(f, n) for n in (["Name"] if "Name" not in names else []) + names],
                    record_layout_id=RL_DEFAULT_ID)
        for i, (title, names) in enumerate(groups)])
    ctx["PAGES"]["fields"] = ("pg_ux_fld", NAME, "Shapes")
    for n, s in enumerate(ctx["SECTIONS"]):
        if s[0] == "workshop":
            ctx["SECTIONS"][n] = (s[0], s[1], s[2], list(s[3]) + ["fields"])
    print("T2369 field examples: %d rows" % len(ids))
    return {"fld": t}
